"""Authenticated publication outbox. Only private YouTube uploads; no public publishing."""
import json,uuid,re,hashlib,os
from html import escape
from fastapi import Form,Depends,Body,HTTPException
from fastapi.responses import RedirectResponse
import psycopg
from render_center import inside

def migrate(c):
    c.execute("""CREATE TABLE IF NOT EXISTS publication_outbox (
      id TEXT PRIMARY KEY, render_id TEXT NOT NULL REFERENCES renders(id),
      channel_id TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL,
      made_for_kids BOOLEAN NOT NULL, synthetic_media BOOLEAN NOT NULL,
      digest TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
      remote_id TEXT, updated_at TIMESTAMPTZ DEFAULT now(), UNIQUE(render_id,channel_id))""")

    c.execute("ALTER TABLE publication_outbox ADD COLUMN IF NOT EXISTS release_status TEXT")
    c.execute("ALTER TABLE publication_outbox ADD COLUMN IF NOT EXISTS release_at TIMESTAMPTZ")
    c.execute("ALTER TABLE publication_outbox ADD COLUMN IF NOT EXISTS release_requested_at TIMESTAMPTZ")
    c.execute("ALTER TABLE publication_outbox ADD COLUMN IF NOT EXISTS release_error TEXT")
    c.execute("ALTER TABLE publication_outbox ADD COLUMN IF NOT EXISTS performance JSONB")
    c.execute("ALTER TABLE publication_outbox ADD COLUMN IF NOT EXISTS metrics_checked_at TIMESTAMPTZ")
    c.execute("""CREATE TABLE IF NOT EXISTS publication_metrics_daily(publication_id TEXT REFERENCES publication_outbox(id), observed_day DATE, metrics JSONB NOT NULL, PRIMARY KEY(publication_id,observed_day))""")

def panel(c,token):
    rows=c.execute("SELECT r.id,c.title,coalesce(ch.profile->>'audience','') FROM renders r JOIN contents c ON c.id=r.content_id LEFT JOIN channels ch ON ch.id=c.channel_id WHERE r.status='approved' AND c.platform='YouTube' ORDER BY r.created_at DESC LIMIT 50").fetchall()
    opts="".join(f'<option value="{rid}">{escape(title)} · {escape(audience)}</option>' for rid,title,audience in rows)
    cards="".join(f"<article><b>{escape(t)}</b><p>{escape(st)} · {escape(remote or '')}</p></article>" for t,st,remote in c.execute("SELECT title,status,remote_id FROM publication_outbox ORDER BY updated_at DESC LIMIT 20").fetchall())
    metrics="".join(f"<article><b>{escape(t)}</b><p>{escape(str(m.get('privacy','')))} · {escape(str(m.get('views','—')))} görüntülenme · {escape(str(m.get('likes','—')))} beğeni</p><small>{escape(str(m.get('retrieved_at','')))}</small></article>" for t,m in c.execute("SELECT title,performance FROM publication_outbox WHERE performance IS NOT NULL ORDER BY metrics_checked_at DESC LIMIT 20").fetchall())
    return f"""<h2>YouTube yayın merkezi</h2><p>Onaylı yerel video, doğrulanmış UC kanal kimliği ve OAuth gerektirir. Sadece gizli yükleme; yayın için YouTube Studio kullanılır.</p><form method="post" action="/publications"><input type="hidden" name="token" value="{token}"><select name="render_id" required>{opts}</select><input name="channel_id" required placeholder="UC... kanal kimliği"><input name="title" maxlength="100" required placeholder="Video başlığı"><textarea name="description" maxlength="5000" placeholder="Açıklama"></textarea><label>Çocuklara özel <select name="kids" required><option value="">Seçin</option><option value="yes">Evet</option><option value="no">Hayır</option></select></label><label>Sentetik medya beyanı <select name="synthetic" required><option value="">Seçin</option><option value="yes">Evet</option><option value="no">Hayır</option></select></label><label><input type="checkbox" name="reviewed" value="yes" required> Bu hesaba gizli yüklemeyi onaylıyorum</label><button>Gizli yükleme kuyruğu</button></form><div class="grid">{cards}</div><h3>Performans ölçümleri</h3><p>Yalnızca kendi yüklemeleriniz; gizli videoların sayıları kamuya açık içerik stratejisi için kullanılmaz.</p><div class="grid">{metrics}</div>"""

def register(app,auth,check):
    @app.post("/publications")
    def queue(render_id:str=Form(...),channel_id:str=Form(...),title:str=Form(...),description:str=Form(""),kids:str=Form(...),synthetic:str=Form(...),reviewed:str=Form(...),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if reviewed!="yes" or kids not in ("yes","no") or synthetic not in ("yes","no") or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",channel_id) or not 1<=len(title.strip())<=100 or len(description)>5000:raise HTTPException(422,"Invalid publication")
        with psycopg.connect() as c:
            row=c.execute("SELECT r.sha256,coalesce(ch.profile->>'audience',''),r.status FROM renders r JOIN contents x ON x.id=r.content_id LEFT JOIN channels ch ON ch.id=x.channel_id WHERE r.id=%s AND x.platform='YouTube' FOR UPDATE OF r",(render_id,)).fetchone()
            if not row or row[2]!="approved" or not row[0]:raise HTTPException(409,"Render approval required")
            if row[1]=="made_for_kids" and kids!="yes":raise HTTPException(422,"Kids channel requires made-for-kids flag")
            p=inside("renders/"+render_id+"/final.mp4",{".mp4"})
            with p.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
            if digest!=row[0]:raise HTTPException(409,"Approved video changed")
            if not c.execute("INSERT INTO publication_outbox(id,render_id,channel_id,title,description,made_for_kids,synthetic_media,digest) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",(uuid.uuid4().hex,render_id,channel_id,title.strip(),description,kids=="yes",synthetic=="yes",digest)).fetchone():raise HTTPException(409,"Already queued or submitted")
        return RedirectResponse("/",303)
    @app.post("/publication-bridge/claim")
    def claim(token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            paused=c.execute("SELECT paused FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()[0]
            c.execute("UPDATE publication_outbox SET status='unknown',updated_at=now() WHERE status='uploading' AND updated_at<now()-interval '4 hours'")
            if paused:return {"job":None}
            row=c.execute("SELECT id,render_id,channel_id,title,description,made_for_kids,synthetic_media,digest FROM publication_outbox WHERE status='queued' ORDER BY updated_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
            if not row:return {"job":None}
            c.execute("UPDATE publication_outbox SET status='uploading',updated_at=now() WHERE id=%s",(row[0],))
        return {"job":dict(zip(("id","render_id","channel_id","title","description","made_for_kids","synthetic_media","digest"),row))}
    @app.post("/publication-bridge/report")
    def report(data:dict=Body(...),expected:str=Depends(auth)):
        check(str(data.get("token","")),expected)
        status=data.get("status");remote=data.get("remote_id")
        if status not in ("private_uploaded","unknown","failed") or (status=="private_uploaded" and not re.fullmatch(r"[A-Za-z0-9_-]{11}",str(remote))):raise HTTPException(422)
        with psycopg.connect() as c:
            if not c.execute("UPDATE publication_outbox SET status=%s,remote_id=%s,updated_at=now() WHERE id=%s AND status='uploading'",(status,remote if status=="private_uploaded" else None,data.get("id"))).rowcount:raise HTTPException(409)
        return {"ok":True}

    @app.post("/release-bridge/claim")
    def release_claim(token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if os.getenv("YOUTUBE_PUBLIC_ENABLED")!="true":return {"job":None}
        with psycopg.connect() as c:
            paused=c.execute("SELECT paused FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()[0]
            c.execute("UPDATE publication_outbox SET release_status='unknown',release_error='Interrupted release; check YouTube Studio' WHERE release_status='sending' AND updated_at<now()-interval '10 minutes'")
            if paused:return {"job":None}
            c.execute("UPDATE publication_outbox SET release_status='expired',release_error='Approval expired; no publication submitted' WHERE release_status='queued' AND (release_requested_at<now()-interval '15 minutes' OR (release_at IS NOT NULL AND release_at<now()+interval '5 minutes'))")
            row=c.execute("SELECT id,channel_id,remote_id,made_for_kids,synthetic_media,release_at FROM publication_outbox WHERE status='private_uploaded' AND release_status='queued' AND remote_id IS NOT NULL ORDER BY release_requested_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
            if not row:return {"job":None}
            c.execute("UPDATE publication_outbox SET release_status='sending',updated_at=now() WHERE id=%s",(row[0],))
        job=dict(zip(("id","channel_id","remote_id","made_for_kids","synthetic_media","release_at"),row))
        if job["release_at"]:job["release_at"]=job["release_at"].isoformat()
        return {"job":job}

    @app.post("/release-bridge/report")
    def release_report(data:dict=Body(...),expected:str=Depends(auth)):
        check(str(data.get("token","")),expected)
        state=data.get("status")
        if state not in ("public","scheduled","failed","unknown"):raise HTTPException(422)
        error=data.get("error")
        if error is not None and (not isinstance(error,str) or len(error)>200):raise HTTPException(422)
        with psycopg.connect() as c:
            if not c.execute("UPDATE publication_outbox SET release_status=%s,release_error=%s,metrics_checked_at=NULL,updated_at=now() WHERE id=%s AND release_status='sending'",(state,error,data.get("id"))).rowcount:raise HTTPException(409)
        return {"ok":True}

    @app.post("/metrics-bridge/claim")
    def metrics_claim(token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            row=c.execute("SELECT id,channel_id,remote_id FROM publication_outbox WHERE status='private_uploaded' AND remote_id IS NOT NULL AND (metrics_checked_at IS NULL OR metrics_checked_at<now()-interval '24 hours') ORDER BY metrics_checked_at NULLS FIRST FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
            if not row:return {"job":None}
            c.execute("UPDATE publication_outbox SET metrics_checked_at=now() WHERE id=%s",(row[0],))
        return {"job":dict(zip(("id","channel_id","remote_id"),row))}
    @app.post("/metrics-bridge/report")
    def metrics_report(data:dict=Body(...),expected:str=Depends(auth)):
        check(str(data.get("token","")),expected)
        from datetime import datetime,timezone
        m=data.get("metrics",{})
        if not isinstance(m,dict) or m.get("privacy") not in ("private","unlisted","public"):raise HTTPException(422)
        clean={"privacy":m["privacy"],"retrieved_at":datetime.now(timezone.utc).isoformat()}
        for key in ("views","likes","comments"):
            val=m.get(key)
            if val is not None:
                if type(val) is not int or not 0<=val<=10**15:raise HTTPException(422)
                clean[key]=val
        analytics=m.get("analytics")
        if analytics is not None:
            from datetime import date,timedelta
            import math
            if not isinstance(analytics,dict) or not isinstance(analytics.get("values"),dict):raise HTTPException(422)
            try:
                start=date.fromisoformat(analytics["start"]);end=date.fromisoformat(analytics["end"])
                if not 0<=(end-start).days<=31 or end>date.today():raise ValueError()
            except (ValueError,KeyError,TypeError):raise HTTPException(422)
            values={}
            for key in ("estimatedMinutesWatched","averageViewDuration","averageViewPercentage","subscribersGained","subscribersLost"):
                val=analytics["values"].get(key)
                if val is not None:
                    if type(val) not in (float,int) or not math.isfinite(val) or not 0<=val<=10**15:raise HTTPException(422)
                    values[key]=val
            if values:clean["analytics"]={"start":str(start),"end":str(end),"values":values}
        with psycopg.connect() as c:
            if not c.execute("UPDATE publication_outbox SET performance=%s::jsonb,metrics_checked_at=now() WHERE id=%s AND status='private_uploaded'",(json.dumps(clean),data.get("id"))).rowcount:raise HTTPException(404)
            c.execute("INSERT INTO publication_metrics_daily(publication_id,observed_day,metrics) VALUES (%s,(now() AT TIME ZONE 'Europe/Istanbul')::date,%s::jsonb) ON CONFLICT(publication_id,observed_day) DO UPDATE SET metrics=EXCLUDED.metrics",(data.get("id"),json.dumps(clean)))
            c.execute("DELETE FROM publication_metrics_daily WHERE observed_day < (now() AT TIME ZONE 'Europe/Istanbul')::date-90")
        return {"ok":True}
