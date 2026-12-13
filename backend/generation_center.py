"""Paid scene queue: explicit quote approval, conservative credit reservations, no replay of unknown submissions."""
import json,uuid,re,os
from decimal import Decimal,InvalidOperation
from html import escape
from fastapi import Depends,Form,HTTPException,Body
from fastapi.responses import RedirectResponse
import psycopg
from render_center import inside

def migrate(c):
    c.execute("ALTER TABLE factory_settings ADD COLUMN IF NOT EXISTS credit_day INTEGER NOT NULL DEFAULT 0")
    c.execute("ALTER TABLE factory_settings ADD COLUMN IF NOT EXISTS credit_month INTEGER NOT NULL DEFAULT 0")
    c.execute("""CREATE TABLE IF NOT EXISTS generations (
      id TEXT PRIMARY KEY, content_id BIGINT NOT NULL REFERENCES contents(id),
      prompt TEXT NOT NULL, duration INTEGER NOT NULL CHECK(duration BETWEEN 5 AND 10),
      narration TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'quote_queued',
      cost NUMERIC(12,3), reserved_at TIMESTAMPTZ, job_id TEXT, error TEXT,
      created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now())""")
    c.execute("ALTER TABLE generations ADD COLUMN IF NOT EXISTS provider_model TEXT NOT NULL DEFAULT 'seedance_2_5'")
    c.execute("ALTER TABLE generations ADD COLUMN IF NOT EXISTS continuity BOOLEAN NOT NULL DEFAULT false")
    c.execute("ALTER TABLE generations ADD COLUMN IF NOT EXISTS production_started_at TIMESTAMPTZ")
    c.execute("ALTER TABLE generations ADD COLUMN IF NOT EXISTS production_finished_at TIMESTAMPTZ")
    # Native studio migration replaces the legacy index with per-run scene uniqueness.

def money(value):
    try:
        n=Decimal(str(value))
        if not n.is_finite() or not Decimal('0.001')<=n<=100000 or n!=n.quantize(Decimal('0.001')):raise ValueError()
        return n
    except (InvalidOperation,ValueError,TypeError):raise HTTPException(422,"Invalid quote")

def usage(c):
    return c.execute("""SELECT coalesce(sum(cost) FILTER (WHERE (reserved_at AT TIME ZONE 'Europe/Istanbul')::date=(now() AT TIME ZONE 'Europe/Istanbul')::date),0),
      coalesce(sum(cost) FILTER (WHERE date_trunc('month',reserved_at AT TIME ZONE 'Europe/Istanbul')=date_trunc('month',now() AT TIME ZONE 'Europe/Istanbul')),0)
      FROM generations WHERE reserved_at IS NOT NULL""").fetchone()

def panel(c,token,options):
    day,month=c.execute("SELECT credit_day,credit_month FROM factory_settings WHERE id=1").fetchone()
    used_day,used_month=usage(c)
    cards=[]
    for rid,title,status,cost,err,prompt in c.execute("SELECT g.id,c.title,g.status,g.cost,g.error,g.prompt FROM generations g JOIN contents c ON c.id=g.content_id WHERE g.studio_run_id IS NULL ORDER BY g.created_at DESC LIMIT 30").fetchall():
        action=""
        if status=="quoted":
            action=f'<form method="post" action="/generations/{rid}/approve"><input type="hidden" name="token" value="{token}"><label><input type="checkbox" name="reviewed" value="yes" required> Bu promptu ve {cost} kredi fiyatını onaylıyorum</label><button>Ücretli üretimi onayla</button></form>'
        if status in ("quote_queued","quoted","approved"):
            action+=f'<form method="post" action="/generations/{rid}/cancel"><input type="hidden" name="token" value="{token}"><button>İptal</button></form>'
        cards.append(f"<article><b>{escape(title)}</b><p>{escape(status)} · {cost if cost is not None else 'Fiyat bekleniyor'} · {escape(err or '')}</p><details><summary>Prompt</summary>{escape(prompt)}</details>{action}</article>")
    return f"""<h2>Higgsfield üretim ve kredi merkezi</h2><p>Yerel bütçe: bugün {used_day}/{day}, ay {used_month}/{month} kredi rezerve. Sağlayıcı bakiyesi değildir; belirsiz işlemler de rezerve kalır. Limit 0 ise harcama kapalı.</p>
<form method="post" action="/generations/budget"><input type="hidden" name="token" value="{token}"><label>Günlük <input type="number" name="day" min="0" max="100000" value="{day}" required></label><label>Aylık <input type="number" name="month" min="0" max="100000" value="{month}" required></label><button>Bütçeyi kaydet</button></form>
<form method="post" action="/generations"><input type="hidden" name="token" value="{token}"><select name="content_id" required>{options}</select><textarea name="prompt" maxlength="4000" required placeholder="Kontrol edilmiş Seedance 2.5 sahne promptu"></textarea><select name="duration"><option>5</option><option>10</option></select><textarea name="narration" maxlength="12000" placeholder="İsteğe bağlı kısa anlatım"></textarea><button>Ücretsiz fiyat sorgula</button></form><p>PC köprüsü açık olmalı. Tamamlanan tek sahne otomatik yerel montaja gider. Yayın yapılmaz.</p><div class="grid">{''.join(cards)}</div>"""

def register(app,auth,check):
    @app.post("/generations/budget")
    def budget(day:int=Form(...),month:int=Form(...),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if not 0<=day<=month<=100000:raise HTTPException(422,"Invalid limits")
        with psycopg.connect() as c:c.execute("UPDATE factory_settings SET credit_day=%s,credit_month=%s WHERE id=1",(day,month))
        return RedirectResponse("/",303)
    @app.post("/generations")
    def create(content_id:int=Form(...),prompt:str=Form(...),duration:int=Form(...),narration:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if not 1<=len(prompt.strip())<=4000 or duration not in (5,10) or len(narration)>12000:raise HTTPException(422,"Invalid scene")
        with psycopg.connect() as c:
            if not c.execute("SELECT 1 FROM contents WHERE id=%s",(content_id,)).fetchone():raise HTTPException(404)
            if not c.execute("INSERT INTO generations(id,content_id,prompt,duration,narration) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",(uuid.uuid4().hex,content_id,prompt.strip(),duration,narration)).fetchone():raise HTTPException(409,"Existing active generation")
        return RedirectResponse("/",303)
    @app.post("/generations/{rid}/approve")
    def approve(rid:str,reviewed:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if reviewed!="yes":raise HTTPException(422)
        with psycopg.connect() as c:
            paused,d,m=c.execute("SELECT paused,credit_day,credit_month FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()
            row=c.execute("SELECT cost,status,updated_at>now()-interval '30 minutes' FROM generations WHERE id=%s AND studio_run_id IS NULL FOR UPDATE",(rid,)).fetchone()
            if not row or row[1]!="quoted" or not row[2]:raise HTTPException(409,"Quote unavailable or expired; cancel and request again")
            ud,um=usage(c)
            if paused or row[0]+ud>d or row[0]+um>m:raise HTTPException(409,"Queue paused or budget exceeded")
            c.execute("UPDATE generations SET status='approved',reserved_at=now(),updated_at=now() WHERE id=%s",(rid,))
        return RedirectResponse("/",303)
    @app.post("/generations/{rid}/cancel")
    def cancel(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            if not c.execute("UPDATE generations SET status='cancelled',reserved_at=NULL,updated_at=now() WHERE id=%s AND studio_run_id IS NULL AND status IN ('quote_queued','quoted','approved')",(rid,)).rowcount:raise HTTPException(409,"Already started")
        return RedirectResponse("/",303)
    @app.post("/bridge/claim")
    def claim(token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            paused,d,m=c.execute("SELECT paused,credit_day,credit_month FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()
            c.execute("UPDATE generations SET status='unknown',error='Interrupted submission; reconcile with provider',updated_at=now() WHERE status='submitting' AND updated_at<now()-interval '10 minutes'")
            c.execute("UPDATE generations SET status='quote_queued',updated_at=now() WHERE status='quoting' AND updated_at<now()-interval '5 minutes'")
            c.execute("UPDATE generations SET status='submitted',updated_at=now() WHERE status='polling' AND updated_at<now()-interval '5 minutes'")
            cloud=os.getenv("AF_LOCAL_BACKEND")=="cloud"
            inflight=c.execute("SELECT count(*) FROM generations WHERE status IN ('submitting','submitted','polling')").fetchone()[0] if cloud else 0
            row=c.execute("""SELECT id,prompt,duration,status,cost,job_id,provider_model,CASE WHEN continuity AND scene_no>1 THEN (SELECT prev.id FROM generations prev WHERE prev.studio_run_id=generations.studio_run_id AND prev.scene_no=generations.scene_no-1 AND prev.status='downloaded') END FROM generations
              WHERE (status='quote_queued' AND (studio_run_id IS NULL OR EXISTS(SELECT 1 FROM studio_runs s WHERE s.id=studio_run_id AND s.status='quotes'))) OR (status='submitted' AND updated_at<now()-interval '20 seconds')
              OR (status='approved' AND (studio_run_id IS NULL OR EXISTS(SELECT 1 FROM studio_runs s WHERE s.id=studio_run_id AND s.status='generating')) AND NOT EXISTS(SELECT 1 FROM generations bad WHERE bad.studio_run_id=generations.studio_run_id AND bad.status IN ('failed','unknown','cancelled')) AND (NOT continuity OR scene_no=1 OR EXISTS(SELECT 1 FROM generations prev WHERE prev.studio_run_id=generations.studio_run_id AND prev.scene_no=generations.scene_no-1 AND prev.status='downloaded')) AND NOT %s AND (reserved_at AT TIME ZONE 'Europe/Istanbul')::date=(now() AT TIME ZONE 'Europe/Istanbul')::date AND updated_at>now()-interval '30 minutes')
              ORDER BY CASE WHEN %s AND status='approved' THEN -1 WHEN status='submitted' THEN 0 WHEN status='quote_queued' THEN 1 ELSE 2 END,updated_at FOR UPDATE SKIP LOCKED LIMIT 1""",(paused or (cloud and inflight>=2),cloud)).fetchone()
            if not row:return {"job":None}
            rid,prompt,duration,state,cost,jid,model,previous=row
            if state=="approved":
                ud,um=usage(c)
                if ud>d or um>m:return {"job":None}
            new={"quote_queued":"quoting","approved":"submitting","submitted":"polling"}[state]
            c.execute("UPDATE generations SET status=%s,production_started_at=CASE WHEN %s=\'submitting\' THEN coalesce(production_started_at,now()) ELSE production_started_at END,updated_at=now() WHERE id=%s",(new,new,rid))
        return {"job":{"id":rid,"prompt":prompt,"duration":duration,"action":new,"cost":str(cost) if cost is not None else None,"job_id":jid,"model":model,"previous_scene":previous}}
    @app.post("/bridge/report")
    def report(data:dict=Body(...),expected:str=Depends(auth)):
        check(str(data.get("token","")),expected)
        rid=data.get("id");action=data.get("action");result=data.get("result")
        with psycopg.connect() as c:
            row=c.execute("SELECT status,content_id,narration,studio_run_id FROM generations WHERE id=%s FOR UPDATE",(rid,)).fetchone()
            if not row or row[0]!=action:raise HTTPException(409,"Job state mismatch")
            if action=="quoting" and result=="quoted":
                cost=money(data.get("cost"))
                c.execute("UPDATE generations SET status='quoted',cost=%s,error=NULL,updated_at=now() WHERE id=%s",(cost,rid))
            elif action=="submitting" and result=="submitted":
                jid=str(data.get("job_id",""))
                try:jid=str(uuid.UUID(jid))
                except ValueError:raise HTTPException(422,"Invalid provider job")
                c.execute("UPDATE generations SET status='submitted',job_id=%s,updated_at=now() WHERE id=%s",(jid,rid))
            elif action=="polling" and result=="ready":
                path="generated/"+rid+".mp4"
                try:inside(path,{".mp4"})
                except (ValueError,OSError):raise HTTPException(422,"Media not available")
                if row[3]:
                    c.execute("UPDATE generations SET status=\'downloaded\',production_finished_at=now(),updated_at=now() WHERE id=%s",(rid,))
                    return {"ok":True}
                manifest={"clips":[path],"narration":row[2],"transcribe":False,"language":"en"}
                render_id=uuid.uuid4().hex
                if not c.execute("INSERT INTO renders(id,content_id,manifest) VALUES (%s,%s,%s::jsonb) ON CONFLICT DO NOTHING RETURNING id",(render_id,row[1],json.dumps(manifest))).fetchone():
                    c.execute("UPDATE generations SET status='downloaded',production_finished_at=now(),error='Existing render active; clip available in media/generated',updated_at=now() WHERE id=%s",(rid,))
                else:c.execute("UPDATE generations SET status='downloaded',production_finished_at=now(),updated_at=now() WHERE id=%s",(rid,))
            elif action=="polling" and result=="pending":
                c.execute("UPDATE generations SET status='submitted',updated_at=now() WHERE id=%s",(rid,))
            elif result in ("failed","unknown","price_changed"):
                # Never release an uncertain reservation automatically.
                state="unknown" if action=="submitting" and result!="price_changed" else "failed"
                c.execute("UPDATE generations SET status=%s,error=%s,production_finished_at=CASE WHEN production_started_at IS NOT NULL THEN now() ELSE production_finished_at END,updated_at=now() WHERE id=%s",(state,str(result),rid))
            else:raise HTTPException(422,"Invalid report")
        return {"ok":True}
