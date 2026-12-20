"""Local-only Flow import + narrowly scoped n8n scheduling. No paid API calls."""
import os, secrets, re, json, subprocess, tempfile
from pathlib import Path
from html import escape
from fastapi import Depends, Form, Header, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
import psycopg
import studio_flow
from render_center import ROOT

def enabled():
    return os.getenv("AF_FLOW_HANDOFF")=="true"

def verify_video(path):
    r=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration,format_name:stream=codec_type,width,height","-of","json",str(path)],capture_output=True,text=True,timeout=20,check=True)
    info=json.loads(r.stdout)
    duration=float(info["format"]["duration"])
    video=next(s for s in info["streams"] if s["codec_type"]=="video")
    if not 4.5<=duration<=12 or "mp4" not in info["format"].get("format_name","") or not 240<=video["width"]<=4096 or not 240<=video["height"]<=4096 or video["height"]<=video["width"]:
        raise ValueError("4.5–12 saniye, dikey MP4 gerekli")
    return duration

def register(app,auth,check):
    @app.post("/automation/n8n/tick")
    def tick(x_factory_token:str=Header("")):
        key=os.getenv("AF_N8N_TOKEN","")
        if not enabled() or os.getenv("AF_N8N_ENABLED")!="true" or len(key)<32 or not secrets.compare_digest(key,x_factory_token):
            raise HTTPException(403,"Disabled or invalid automation token")
        if not all(os.getenv(k) for k in ("YOUTUBE_DATA_API_KEY","LLM_API_KEY")) or os.getenv("WORKER_ENABLED")!="true":
            raise HTTPException(409,"Research/LLM configuration missing")
        with psycopg.connect() as c:
            count=studio_flow.schedule_studio(c)
            paused,auto=c.execute("SELECT paused,studio_auto FROM factory_settings WHERE id=1").fetchone()
            pending,=c.execute("SELECT count(*) FROM generations WHERE engine='flow_import' AND status='flow_waiting'").fetchone()
        return {"queued":count,"paused":paused,"auto":auto,"flow_clips_waiting":pending,"paid_generation":False,"publishing":False}

    @app.get("/flow-inbox",response_class=HTMLResponse)
    def inbox(token:str=Depends(auth)):
        if not enabled():raise HTTPException(409,"Start with Flow mode")
        with psycopg.connect() as c:
            rows=c.execute("""SELECT g.id,g.scene_no,g.prompt,g.status,ch.name,x.title FROM generations g JOIN studio_runs s ON s.id=g.studio_run_id JOIN contents x ON x.id=s.content_id JOIN channels ch ON ch.id=x.channel_id WHERE g.engine='flow_import' AND s.status='flow_waiting' ORDER BY ch.name,s.created_at,g.scene_no""").fetchall()
        cards=[]
        for gid,n,prompt,state,ch,title in rows:
            form=f'<form method="post" enctype="multipart/form-data" action="/flow-inbox/{gid}"><input type="hidden" name="token" value="{escape(token)}"><input type="file" name="clip" accept="video/mp4,.mp4" required><label><input type="checkbox" name="reviewed" value="yes" required> Doğru sahne ve kullanım haklarını kontrol ettim</label><button>MP4 içe aktar</button></form>' if state=="flow_waiting" else '<p>Video alındı.</p>'
            cards.append(f'<article><h3>{escape(ch)} · {escape(title)} · Sahne {n}</h3><textarea readonly rows="5">{escape(prompt)}</textarea><button type="button" onclick="this.previousElementSibling.select();document.execCommand(\'copy\')">Promptu kopyala</button>{form}</article>')
        return HTMLResponse('<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Flow Inbox</title><style>body{font:15px system-ui;background:#12121b;color:#eee;max-width:950px;margin:25px auto;padding:16px}article{background:#252536;border:1px solid #45425c;padding:18px;margin:12px 0;border-radius:12px}textarea{width:100%;box-sizing:border-box;background:#151520;color:#eee;padding:10px}button,a{color:#d6c8ff}button{background:#35304c;border:1px solid #70658b;padding:9px;margin:8px}label{display:block}form{margin-top:10px}</style><h1>Google Flow · Sahne teslimi</h1><p><a href="/command-center">Stüdyo</a> · <a href="/#automation">Montaj ve onay</a> · <a href="https://labs.google/fx/tools/flow" target="_blank" rel="noopener noreferrer">Flow aç</a></p><p>Promptları Flow içinde 9:16 video olarak üretin. Ek kredi satın almayın. İndirilen doğru MP4 dosyasını sahnesine ekleyin. Dört sahne tamamlanınca mevcut montaj kuyruğu devralır. Bu sayfa Flow hesabına otomatik giriş yapmaz.</p>'+("".join(cards) or "<p>Bekleyen sahne yok. Stüdyo ekranından dört kanalı planlayın.</p>")+"</html>",headers={"Cache-Control":"no-store"})

    @app.post("/flow-inbox/{gid}")
    def ingest(gid:str,clip:UploadFile=File(...),reviewed:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if not enabled() or reviewed!="yes" or not re.fullmatch(r"[a-f0-9]{32}",gid):raise HTTPException(422)
        target=ROOT/"generated";target.mkdir(parents=True,exist_ok=True)
        if not target.resolve().is_relative_to(ROOT.resolve()):raise HTTPException(409,"Unsafe media directory")
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=target,suffix=".mp4",delete=False) as f:
                tmp=Path(f.name);size=0
                while chunk:=clip.file.read(1024*1024):
                    size+=len(chunk)
                    if size>80*1024*1024:raise HTTPException(413,"80 MB limit")
                    f.write(chunk)
            try:verify_video(tmp)
            except (ValueError,KeyError,StopIteration,subprocess.SubprocessError,OSError):raise HTTPException(422,"Geçerli 4.5–12 sn dikey MP4 gerekli")
            with psycopg.connect() as c:
                ridrow=c.execute("SELECT studio_run_id FROM generations WHERE id=%s AND engine='flow_import'",(gid,)).fetchone()
                if not ridrow:raise HTTPException(404)
                rid=ridrow[0]
                run=c.execute("SELECT status FROM studio_runs WHERE id=%s FOR UPDATE",(rid,)).fetchone()
                row=c.execute("SELECT status FROM generations WHERE id=%s FOR UPDATE",(gid,)).fetchone()
                if not run or run[0]!="flow_waiting" or not row or row[0]!="flow_waiting":raise HTTPException(409,"Scene already handled")
                dest=target/(gid+".mp4")
                os.replace(tmp,dest);tmp=None
                c.execute("UPDATE generations SET status='downloaded',production_finished_at=now(),updated_at=now() WHERE id=%s",(gid,))
                n,total=c.execute("SELECT count(*) FILTER (WHERE status='downloaded'),count(*) FROM generations WHERE studio_run_id=%s",(rid,)).fetchone()
                if n==total==4:
                    c.execute("UPDATE studio_runs SET status='generating',updated_at=now() WHERE id=%s",(rid,))
            return RedirectResponse("/flow-inbox",303)
        finally:
            if tmp:tmp.unlink(missing_ok=True)
            clip.file.close()
