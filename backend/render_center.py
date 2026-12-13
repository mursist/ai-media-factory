"""Authenticated local render queue. No external posting or premium generation."""
import os,json,uuid,hashlib,subprocess,sys
from pathlib import Path
from html import escape
from fastapi import Form,Depends,HTTPException
from fastapi.responses import RedirectResponse,FileResponse
import psycopg

ROOT=Path(os.getenv("MEDIA_ROOT","/media"))

def inside(rel, suffixes):
    if not isinstance(rel,str) or not rel or len(rel)>240: raise ValueError("Invalid path")
    p=Path(rel)
    if p.is_absolute() or ".." in p.parts: raise ValueError("Relative media paths only")
    target=(ROOT/p).resolve(strict=True)
    if not target.is_relative_to(ROOT.resolve()) or not target.is_file() or target.suffix.lower() not in suffixes:
        raise ValueError("Invalid local media file")
    return target

def migrate(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS renders (
      id TEXT PRIMARY KEY, content_id BIGINT NOT NULL REFERENCES contents(id),
      manifest JSONB NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
      error TEXT, sha256 TEXT, created_at TIMESTAMPTZ DEFAULT now(),
      started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ)""")
    conn.execute("ALTER TABLE renders ADD COLUMN IF NOT EXISTS quality_report JSONB")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS render_active ON renders(content_id) WHERE status IN ('queued','running')")

def panel(conn,token,options):
    rows=conn.execute("SELECT r.id,c.title,r.status,r.error FROM renders r JOIN contents c ON c.id=r.content_id ORDER BY r.created_at DESC LIMIT 30").fetchall()
    cards=[]
    for rid,title,status,error in rows:
        action=""
        if status in ("ready","approved"):
            action=f'<a href="/renders/{rid}/video">MP4 indir / izle</a> · <a href="/renders/{rid}/cover">Kapak görseli</a>'
        if status=="ready":
            action+=f'<form method="post" action="/renders/{rid}/approve"><input type="hidden" name="token" value="{token}"><label><input type="checkbox" name="reviewed" value="yes" required> Videoyu izledim ve kontrol ettim</label><button>Yerel videoyu onayla</button></form>'
        cards.append(f"<article><b>{escape(title)}</b><p>{escape(status)} · {escape(error or '')}</p>{action}</article>")
    return f"""<h2>Video üretim merkezi</h2><p>media klasöründeki izinli kliplerden montaj. Yollar media klasörüne göre yazılır. Ücretli video üretimi ve yayın tetiklenmez.</p>
<form method="post" action="/renders"><input type="hidden" name="token" value="{token}"><select name="content_id" required>{options}</select><textarea name="clips" rows="3" required placeholder="clip1.mp4&#10;clip2.mp4"></textarea><textarea name="narration" rows="3" maxlength="12000" placeholder="İsteğe bağlı anlatım metni"></textarea><label>Ses <select name="voice"><option value="local">Ücretsiz yerel taslak</option><option value="hannah">Groq Hannah (ücret/kota)</option><option value="troy">Groq Troy (ücret/kota)</option></select></label><label><input type="checkbox" name="transcribe" value="yes"> Groq ile altyazı (ses gönderilir)</label><label><input type="checkbox" name="reviewed" value="yes" required> Kaynakların haklarını ve uygunluğunu kontrol ettim</label><button>Montaj kuyruğuna ekle</button></form><div class="grid">{''.join(cards)}</div>"""

def register(app,auth,check):
    @app.post("/renders")
    def queue(content_id:int=Form(...),clips:str=Form(...),narration:str=Form(""),transcribe:str=Form(""),voice:str=Form("local"),reviewed:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if reviewed!="yes" or len(narration)>12000 or len(clips)>7500: raise HTTPException(422,"Source review or input invalid")
        if voice not in ("local","hannah","troy") or (voice!="local" and not 1<=len(narration.strip())<=200):raise HTTPException(422,"Neural voice requires 1–200 English characters")
        paths=[x.strip() for x in clips.splitlines() if x.strip()]
        try:
            if not 1<=len(paths)<=30: raise ValueError()
            for p in paths: inside(p,{".mp4",".mov",".webm"})
        except (ValueError,OSError): raise HTTPException(422,"Invalid local media paths")
        if transcribe=="yes" and not narration.strip(): raise HTTPException(422,"Narration required for transcription")
        with psycopg.connect() as conn:
            row=conn.execute("SELECT c.id,coalesce(ch.language,'English') FROM contents c LEFT JOIN channels ch ON c.channel_id=ch.id WHERE c.id=%s FOR UPDATE OF c",(content_id,)).fetchone()
            if not row: raise HTTPException(404,"Content not found")
            lang="tr" if row[1].lower() in ("turkish","türkçe","tr") else "en"
            if voice!="local" and lang!="en":raise HTTPException(422,"Neural voice is English only")
            manifest={"voice":voice,"clips":paths,"narration":narration,"transcribe":transcribe=="yes","language":lang}
            if not conn.execute("INSERT INTO renders(id,content_id,manifest) VALUES (%s,%s,%s::jsonb) ON CONFLICT DO NOTHING RETURNING id",(uuid.uuid4().hex,content_id,json.dumps(manifest))).fetchone():
                raise HTTPException(409,"An active render already exists")
        return RedirectResponse("/",303)
    def lookup(rid):
        if len(rid)!=32 or any(c not in "0123456789abcdef" for c in rid): raise HTTPException(404)
        with psycopg.connect() as conn:
            row=conn.execute("SELECT status,sha256 FROM renders WHERE id=%s",(rid,)).fetchone()
        if not row or row[0] not in ("ready","approved"): raise HTTPException(404)
        try: p=inside("renders/"+rid+"/final.mp4",{".mp4"})
        except (ValueError,OSError): raise HTTPException(404)
        return p,row
    @app.get("/renders/{rid}/video")
    def video(rid:str,inline:bool=False,expected:str=Depends(auth)):
        p,row=lookup(rid)
        return FileResponse(p,media_type="video/mp4",filename="final.mp4",content_disposition_type="inline" if inline else "attachment")
    @app.get("/renders/{rid}/cover")
    def cover(rid:str,expected:str=Depends(auth)):
        lookup(rid)
        try:p=inside("renders/"+rid+"/cover.jpg",{".jpg"})
        except (ValueError,OSError):raise HTTPException(404,"Cover unavailable for this render")
        return FileResponse(p,media_type="image/jpeg",filename="cover.jpg")
    @app.get("/renders/{rid}/quality")
    def quality(rid:str,expected:str=Depends(auth)):
        lookup(rid)
        with psycopg.connect() as c:
            row=c.execute("SELECT quality_report FROM renders WHERE id=%s",(rid,)).fetchone()
        if not row or not row[0]:raise HTTPException(404,"Bu eski montaj için teknik rapor yok")
        return row[0]
    @app.post("/renders/{rid}/approve")
    def approve(rid:str,reviewed:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if reviewed!="yes": raise HTTPException(422)
        p,row=lookup(rid)
        with p.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        if digest!=row[1]: raise HTTPException(409,"Video changed; render again")
        with psycopg.connect() as conn:
            report=conn.execute("SELECT quality_report FROM renders WHERE id=%s FOR UPDATE",(rid,)).fetchone()[0]
            if report and report.get("errors"):raise HTTPException(409,"Technical QC failed")
            conn.execute("UPDATE renders SET status='approved' WHERE id=%s AND status='ready'",(rid,))
        return RedirectResponse("/",303)

def tick():
    with psycopg.connect() as conn:
        conn.execute("UPDATE renders SET status='failed',error='Interrupted render; inspect files before retry',finished_at=now() WHERE status='running' AND started_at<now()-interval '3 hours'")
        if conn.execute("SELECT paused FROM factory_settings WHERE id=1").fetchone()[0]: return False
        row=conn.execute("SELECT id,manifest FROM renders WHERE status='queued' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not row:return False
        conn.execute("UPDATE renders SET status='running',started_at=now() WHERE id=%s",(row[0],))
    rid,m=row
    report=None
    try:
        root=ROOT/"renders"/rid
        root.mkdir(parents=True,exist_ok=False)
        clips=[str(inside(p,{".mp4",".mov",".webm"})) for p in m["clips"]]
        if m.get("ai_edit"):
            from ai_edit import plan_and_trim
            clips=plan_and_trim(clips,root)
        voice=None; captions=None
        if m["narration"].strip():
            text=root/"narration.txt";text.write_text(m["narration"],encoding="utf-8")
            voice=root/"voice.wav"
            if m.get("voice","local")!="local":
                from neural_voice import synthesize
                synthesize(m["narration"],voice,m["voice"])
            else:
                subprocess.run([sys.executable,str(Path(__file__).with_name("voice.py")),str(text),str(voice),"--language","tr" if m["language"]=="tr" else "en-us"],check=True,timeout=120)
            if m["transcribe"]:
                from captions import transcribe
                captions=root/"captions.srt";transcribe(voice,captions,m["language"])
        from media import assemble
        out=root/"final.mp4";assemble(clips,out,voice,captions,preserve_audio=m.get('preserve_audio',False))
        from quality import assess,save
        report=assess(out,studio=bool(m.get("studio")))
        edit_path=root/"ai-edit.json"
        if edit_path.is_file():
            report["ai_edit"]=json.loads(edit_path.read_text(encoding="utf-8"))
        save(root/"quality.json",report)
        # Actual video frame, not an unrelated or misleading thumbnail.
        subprocess.run(["ffmpeg","-nostdin","-v","error","-ss",str(max(0,min(report["duration"]-0.25,report["duration"]*0.7))),"-i",str(out),"-frames:v","1","-vf","scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2","-q:v","2",str(root/"cover.jpg")],check=True,timeout=60)
        with out.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        status,error="ready",None
    except Exception as exc:
        status,error,digest="failed",type(exc).__name__,None
    with psycopg.connect() as conn:
        conn.execute("UPDATE renders SET status=%s,error=%s,sha256=%s,quality_report=%s::jsonb,finished_at=now() WHERE id=%s AND status='running'",(status,error,digest,json.dumps(report,ensure_ascii=False) if report is not None else None,rid))
    return True

if __name__=="__main__":
    import time
    while True:
        try: worked=tick()
        except Exception as exc:
            print("Render worker:",type(exc).__name__,flush=True);worked=False
        time.sleep(3 if worked else 10)
