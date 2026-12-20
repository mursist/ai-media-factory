import os
import secrets
import hashlib
import hmac
import uuid
import json
from research import research
import render_center
import generation_center
import publication_center
import planner
import studio_ui
import studio_flow
import command_center
import flow_handoff
import re
from portfolio import seed
from office import render as render_office, CSS as OFFICE_CSS
from contextlib import asynccontextmanager
from html import escape
import psycopg
from fastapi import FastAPI, Depends, HTTPException, Form
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse, RedirectResponse

STAGES = ["Fikir", "Araştırma", "Senaryo", "Prompt", "Video", "Montaj", "Onay", "Planlandı", "Yayınlandı"]
PLATFORMS = ["YouTube", "Instagram", "TikTok"]
AGENTS = [("ATLAS","Müdür"),("SCOUT","Araştırma"),("NEXUS","Strateji"),("NOVA","Senaryo"),("PIXEL","Kreatif"),("ECHO","Montaj"),("GUARD","Kalite"),("PULSE","Yayın")]
security = HTTPBasic()

def auth(c: HTTPBasicCredentials = Depends(security)):
    user = os.environ["ADMIN_USER"]
    pw = os.environ["ADMIN_PASSWORD"]
    if len(pw) < 16 or pw.startswith("replace-with"):
        raise HTTPException(503, "Configure a strong admin password")
    valid_user = secrets.compare_digest(c.username.encode(), user.encode())
    valid_pw = secrets.compare_digest(c.password.encode(), pw.encode())
    if not (valid_user and valid_pw):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate":"Basic"})
    return hmac.new(pw.encode(), b"media-factory-csrf", hashlib.sha256).hexdigest()

def check(token, expected):
    if not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(403, "Invalid form token")

@asynccontextmanager
async def lifespan(app):
    with psycopg.connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS contents (
          id BIGSERIAL PRIMARY KEY, title VARCHAR(200) NOT NULL,
          platform VARCHAR(30) NOT NULL, stage VARCHAR(30) NOT NULL DEFAULT 'Fikir',
          created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        conn.execute("""CREATE TABLE IF NOT EXISTS channels (
          id BIGSERIAL PRIMARY KEY, name VARCHAR(100) NOT NULL UNIQUE,
          platform VARCHAR(30) NOT NULL, language VARCHAR(40) NOT NULL,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        conn.execute("ALTER TABLE contents ADD COLUMN IF NOT EXISTS channel_id BIGINT REFERENCES channels(id)")
        conn.execute("ALTER TABLE contents ADD COLUMN IF NOT EXISTS scheduled_at TIMESTAMPTZ")
        conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
          id BIGSERIAL PRIMARY KEY, content_id BIGINT NOT NULL REFERENCES contents(id),
          agent VARCHAR(20) NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'queued',
          result TEXT, created_at TIMESTAMPTZ DEFAULT now(), finished_at TIMESTAMPTZ)""")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS jobs_active ON jobs(content_id,agent) WHERE status IN ('queued','running')")
        conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ")
        conn.execute("CREATE TABLE IF NOT EXISTS factory_settings (id INTEGER PRIMARY KEY CHECK(id=1), paused BOOLEAN NOT NULL DEFAULT true)")
        conn.execute("INSERT INTO factory_settings(id) VALUES (1) ON CONFLICT DO NOTHING")
        conn.execute("""CREATE TABLE IF NOT EXISTS ledger (
          id BIGSERIAL PRIMARY KEY, kind VARCHAR(10) NOT NULL CHECK(kind IN ('income','expense','credits')),
          amount NUMERIC(14,3) NOT NULL CHECK(amount>0), note VARCHAR(200) NOT NULL,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        conn.execute("ALTER TABLE contents ADD COLUMN IF NOT EXISTS research_snapshot JSONB")
        conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS pipeline_id TEXT")
        conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS depends_on BIGINT REFERENCES jobs(id)")
        conn.execute("ALTER TABLE channels ADD COLUMN IF NOT EXISTS profile JSONB NOT NULL DEFAULT '{}'::jsonb")
        conn.execute("ALTER TABLE channels ADD COLUMN IF NOT EXISTS external_channel_id TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS unique_external_channel ON channels(external_channel_id) WHERE external_channel_id IS NOT NULL")
        render_center.migrate(conn)
        generation_center.migrate(conn)
        publication_center.migrate(conn)
        planner.migrate(conn)
        studio_flow.migrate(conn)
        if os.environ.get('SEED_PORTFOLIO','true').lower() == 'true':
            seed(conn)
    yield

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

@app.get("/health")
def health():
    with psycopg.connect() as conn:
        conn.execute("SELECT 1")
    return {"status":"ok"}

@app.get("/", response_class=HTMLResponse)
def dashboard(token: str = Depends(auth)):
    with psycopg.connect() as conn:
        rows = conn.execute("SELECT id,title,platform,stage FROM contents ORDER BY id DESC").fetchall()
        channels = conn.execute("SELECT id,name,platform,language,profile FROM channels ORDER BY name").fetchall()
        external_ids = dict(conn.execute("SELECT id,external_channel_id FROM channels").fetchall())
        jobs = conn.execute("SELECT j.id,c.title,j.agent,j.status,j.result FROM jobs j JOIN contents c ON c.id=j.content_id ORDER BY j.id DESC LIMIT 50").fetchall()
        snapshots = conn.execute("SELECT id,title,research_snapshot FROM contents WHERE research_snapshot IS NOT NULL ORDER BY id DESC LIMIT 20").fetchall()
        paused,auto_drafts,draft_limit = conn.execute("SELECT paused,auto_drafts,draft_limit FROM factory_settings WHERE id=1").fetchone()
        totals = dict(conn.execute("SELECT kind,sum(amount) FROM ledger GROUP BY kind").fetchall())
        calendar = conn.execute("SELECT title,platform,scheduled_at FROM contents WHERE scheduled_at IS NOT NULL ORDER BY scheduled_at").fetchall()
        render_options = "".join(f'<option value="{i}">{escape(t)}</option>' for i,t,p,st in rows)
        render_panel = render_center.panel(conn,token,render_options)
        generation_panel = generation_center.panel(conn,token,render_options)
        publication_panel = publication_center.panel(conn,token)
        automation_panel = studio_flow.panel(conn,token,render_options)
        alerts = conn.execute("""SELECT 'Metin görevi hatası',count(*) FROM jobs WHERE status='failed' UNION ALL SELECT 'Montaj hatası',count(*) FROM renders WHERE status='failed' UNION ALL SELECT 'Video inceleme bekliyor',count(*) FROM renders WHERE status='ready' UNION ALL SELECT 'Higgsfield kontrol gerekli',count(*) FROM generations WHERE status IN ('failed','unknown') UNION ALL SELECT 'YouTube kontrol gerekli',count(*) FROM publication_outbox WHERE status IN ('failed','unknown')""").fetchall()
        alert_panel = "".join(f"<article><b>{escape(label)}</b><p>{count}</p></article>" for label,count in alerts)
    agents = "".join(f"<article><b>{name}</b><p>{role}</p><small>{sum(1 for j in jobs if j[2]==name and j[3]=='queued')} bekleyen görev (son 50)</small></article>" for name,role in AGENTS)
    research_cards = "".join(f"<article><b>{escape(title)}</b><p>{escape(snap.get('retrieved_at',''))} · {len(snap.get('videos',[]))} sonuç</p>" + "".join(f"<p>{escape(str(v.get('title') or 'Başlık yok'))} · {v.get('views')} izlenme · günlük ortalama {v.get('average_views_per_day')}</p>" for v in snap.get('videos',[])[:5]) + "</article>" for _,title,snap in snapshots)
    office = render_office(AGENTS, jobs, paused)
    channel_options = '<option value="">Kanal seçilmedi</option>' + "".join(f'<option value="{i}">{escape(n)} · {escape(p)}</option>' for i,n,p,l,profile in channels)
    channel_cards = ""
    for i,n,p,l,profile in channels:
        external=external_ids.get(i)
        state=f'<span class="channel-state created">Kanal kimliği kayıtlı · OAuth ayrı doğrulanır</span><p><a href="https://www.youtube.com/channel/{escape(external)}" target="_blank" rel="noopener noreferrer">YouTube kanalını aç</a></p>' if external else '<span class="channel-state">Yerel taslak · henüz bağlanmadı</span>'
        connect=f'<form method="post" action="/channels/{i}/identity"><input type="hidden" name="token" value="{token}"><input name="external_id" placeholder="UC... kanal kimliği" required maxlength="24"><button>Kanal kimliğini kaydet</button></form>' if p=="YouTube" and not external else ""
        channel_cards+=f'<article class="channel-card"><h3>{escape(n)}</h3><div class="handle">{escape(profile.get("handle",""))} · {escape(p)} · {escape(l)}</div>{state}<p>{escape(profile.get("tagline",""))}</p><details><summary>Kanal açıklaması</summary><p>{escape(profile.get("description",""))}</p></details>{connect}</article>'
    content_options = "".join(f'<option value="{i}">{escape(t)}</option>' for i,t,p,st in rows)
    agent_options = "".join(f"<option>{n}</option>" for n,role in AGENTS)
    status_tr={"queued":"Sırada","running":"Çalışıyor","completed":"Tamamlandı","failed":"Hata","cancelled":"İptal"}
    job_cards = "".join(f'<article><b>#{i} · {escape(a)} · {escape(status_tr.get(st,st))}</b><p>{escape(t)}</p><details><summary>Rapor / hata ayrıntısı</summary><pre>{escape(res or "Henüz çıktı yok")}</pre></details>' + (f'<form method="post" action="/jobs/{i}/cancel"><input type="hidden" name="token" value="{token}"><button>İptal et</button></form>' if st=="queued" else "") + "</article>" for i,t,a,st,res in jobs)
    calendar_cards = "".join(f"<article><b>{escape(t)}</b><p>{escape(p)} · {dt.astimezone(__import__("zoneinfo").ZoneInfo("Europe/Istanbul")).isoformat()}</p></article>" for t,p,dt in calendar)
    columns = ""
    for stage in STAGES:
        cards = ""
        for id,title,platform,current in rows:
            if current != stage: continue
            opts = "".join(f'<option {"selected" if s == current else ""}>{s}</option>' for s in STAGES)
            cards += f'<article><b>{escape(title)}</b><p>{escape(platform)}</p><form method="post" action="/content/{id}/stage"><input type="hidden" name="token" value="{token}"><select name="stage">{opts}</select><button>Taşı</button></form></article>'
        columns += f'<section class="column"><h3>{stage}</h3>{cards}</section>'
    overview = f'<div class="hero"><h2>İçerik stüdyonuza hoş geldiniz</h2><p>Fikirden onaya kadar bütün işleri tek merkezden yönetin. Ücretli üretim ve dış yükleme yalnızca ayrı onayla başlar.</p></div><div class="kpi-grid"><article><small>Kanal taslağı / kayıtlı kimlik</small><strong>{len(channels)} / {sum(bool(x) for x in external_ids.values())}</strong></article><article><small>İçerik fikirleri ve işler</small><strong>{len(rows)}</strong></article><article><small>AI ajanları</small><strong>{len(AGENTS)}</strong></article><article><small>Metin kuyruğu</small><strong>{"Duraklatıldı" if paused else "Açık"}</strong></article></div>'
    platforms = "".join(f"<option>{p}</option>" for p in PLATFORMS)
    return f"""<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AI Media Factory</title><style>
    *{{box-sizing:border-box}}body{{margin:0;background:#101827;color:#e8edf7;font:15px system-ui}}header,main{{padding:24px;max-width:1500px;margin:auto}}header{{border-bottom:1px solid #34435a}}h1{{margin:0;color:#a5f3cf}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}}article,.column{{background:#1c293d;border:1px solid #34435a;padding:14px;border-radius:12px}}article{{margin-bottom:10px}}small{{color:#b9c8da}}.board{{display:flex;gap:12px;overflow:auto;padding-bottom:15px}}.column{{min-width:220px}}input,select,button{{padding:10px;margin:4px;border-radius:6px;border:1px solid #63758e;max-width:100%}}button{{background:#a5f3cf;color:#142034;cursor:pointer}}p{{overflow-wrap:anywhere}}
    {OFFICE_CSS}{studio_ui.CSS}</style></head><body><div class="factory-shell"><main class="factory-main"><div class="factory-top"><div><h1>AI Media Factory</h1><p>Yaratıcı üretim stüdyosu · PC kontrol modu</p></div><div class="local-status"><a href="/command-center">✦ Mursist Studios</a> · ● Yerel sunucu</div></div><section class="factory-page" id="automation">{automation_panel}</section><details id="advanced-settings" class="advanced-settings"><summary>Teknik ayarlar ve arşiv</summary>{studio_ui.navigation()}<section class="factory-page" id="home">{overview}<h2>Komuta merkezi</h2><p>Telegram gerekli değildir. Üretim, onay ve hata durumlarını bu panelden yönetin.</p><h3>Bildirim merkezi</h3><div class="grid">{alert_panel}</div><form method="post" action="/worker/control"><input type="hidden" name="token" value="{token}"><button name="mode" value="{'resume' if paused else 'pause'}">{'Kuyruğu başlat' if paused else 'Yeni görevleri durdur'}</button></form><p>Kuyruk: {'Duraklatıldı' if paused else 'Açık'} · Devam eden çağrılar tamamlanabilir.</p><form method="post" action="/planner"><input type="hidden" name="token" value="{token}"><label><input type="checkbox" name="enabled" value="yes" {'checked' if auto_drafts else ''}> Günlük otomatik metin taslağı</label><label>Günlük içerik sınırı <input type="number" name="limit" min="1" max="4" value="{draft_limit}" required></label><button>Planlayıcıyı kaydet</button></form><p>Yalnızca metin görevleri. Ücretli üretim veya yayın başlatmaz.</p></section><section class="factory-page" id="office"><h2>AI Office</h2><p>Gerçek görev durumları · <a style="color:#a5f3cf" href="/#office">Yenile</a></p>{office}<div class="grid">{agents}</div></section><section class="factory-page" id="channels"><details><summary>Kanal yönetimi</summary><div class="section-body"><h2>Kanal yönetimi</h2><p>Bu kayıtlar YouTube kanalı oluşturmaz. Önce gerçek kanalı açın, ardından kanal kimliğini kaydedin. OAuth bağlantısı ayrıca gerekir.</p><p><a href="https://www.youtube.com/channel_switcher" target="_blank" rel="noopener noreferrer">YouTube’da kanal oluştur / değiştir</a> · <a href="https://www.youtube.com/account_advanced" target="_blank" rel="noopener noreferrer">Kanal kimliğini öğren</a></p><form method="post" action="/channels"><input type="hidden" name="token" value="{token}"><input name="name" maxlength="100" required placeholder="Kanal adı"><select name="platform">{platforms}</select><input name="language" maxlength="40" required placeholder="Dil"><button>Kanal ekle</button></form><div class="grid">{channel_cards}</div></div></details></section><section class="factory-page" id="production"><details><summary>İçerik havuzu</summary><div class="section-body"><h2>Üretim hattı · {len(rows)} içerik</h2><p>Aşamalar manuel kayıt içindir; yayın veya kredi harcaması tetiklemez.</p><form method="post" action="/content"><input type="hidden" name="token" value="{token}"><input name="title" maxlength="200" required placeholder="Yeni içerik fikri"><select name="platform">{platforms}</select><select name="channel_id">{channel_options}</select><button>Fikir ekle</button></form><div class="board">{columns}</div></div></details></section><section class="factory-page" id="jobs"><details><summary>Ajan raporları ve manuel görevler</summary><div class="section-body"><h2>Görev merkezi</h2><p>Görevler kalıcı kuyruğa alınır. Worker yalnızca yapılandırılır ve başlatılırsa metin taslakları üretir.</p><form method="post" action="/jobs"><input type="hidden" name="token" value="{token}"><select name="content_id" required>{content_options}</select><select name="agent">{agent_options}</select><button>Görev oluştur</button></form><form method="post" action="/pipelines"><input type="hidden" name="token" value="{token}"><select name="content_id" required>{content_options}</select><button>8 ajanlı taslak zinciri oluştur</button></form><form method="get" action="/draft-export"><select name="content_id" required>{content_options}</select><button>Taslakları JSON indir</button></form><p>Bağımlı görevler önceki ajan başarılı olana kadar bekler. Video ve yayın tetiklenmez.</p><div class="grid">{job_cards}</div></div></details></section><section class="factory-page" id="research"><details><summary>Araştırma ayrıntıları</summary><div class="section-body"><h2>YouTube araştırması</h2><p>Son 30 günlük arama örneklemi; günlük ortalama gerçek zamanlı trend hızı değildir. API anahtarı gereklidir. Her içerik için 24 saatte bir sorgu.</p><form method="post" action="/research"><input type="hidden" name="token" value="{token}"><select name="content_id" required>{content_options}</select><button>Araştırma verisini al</button></form><div class="grid">{research_cards}</div></div></details></section><section class="factory-page" id="generation"><details><summary>Higgsfield · manuel üretim ve bütçe</summary><div class="section-body">{generation_panel}</div></details></section><section class="factory-page" id="render"><details><summary>Montaj arşivi</summary><div class="section-body">{render_panel}</div></details></section><section class="factory-page" id="publish"><details><summary>YouTube yükleme arşivi</summary><div class="section-body">{publication_panel}</div></details></section><section class="factory-page" id="calendar"><details><summary>Yayın takvimi</summary><div class="section-body"><h2>Yayın takvimi</h2><form method="post" action="/schedule"><input type="hidden" name="token" value="{token}"><select name="content_id" required>{content_options}</select><label>Türkiye saati <input type="datetime-local" name="when" required></label><button>Planla</button></form><div class="grid">{calendar_cards}</div></div></details></section><section class="factory-page" id="finance"><details><summary>Gelir ve kredi</summary><div class="section-body"><h2>Gelir ve kredi merkezi</h2><p>Gelir: {totals.get('income',0)} USD · Gider: {totals.get('expense',0)} USD · Net: {totals.get('income',0)-totals.get('expense',0)} USD · Kredi: {totals.get('credits',0)}</p><form method="post" action="/ledger"><input type="hidden" name="token" value="{token}"><select name="kind"><option value="income">Gelir USD</option><option value="expense">Gider USD</option><option value="credits">Harcanan kredi</option></select><input name="amount" type="number" min="0.001" step="0.001" required><input name="note" maxlength="200" required placeholder="Açıklama"><button>Kaydet</button></form><p>Manuel kayıtlar; sağlayıcı bakiyesi değildir.</p></div></details></section></details></main></div>{studio_ui.JS}</body></html>"""

@app.post("/content")
def create(title: str = Form(...), platform: str = Form(...), channel_id: str = Form(""), token: str = Form(...), expected: str = Depends(auth)):
    check(token, expected)
    title = title.strip()
    if not 1 <= len(title) <= 200 or platform not in PLATFORMS:
        raise HTTPException(422, "Invalid content")
    with psycopg.connect() as conn:
        cid = None
        if channel_id:
            if not channel_id.isdigit() or len(channel_id)>18:
                raise HTTPException(422,"Invalid channel")
            cid = int(channel_id)
            if not conn.execute("SELECT id FROM channels WHERE id=%s AND platform=%s",(cid,platform)).fetchone():
                raise HTTPException(422,"Channel/platform mismatch")
        conn.execute("INSERT INTO contents(title,platform,channel_id) VALUES (%s,%s,%s)", (title,platform,cid))
    return RedirectResponse("/",303)

@app.post("/content/{id}/stage")
def move(id: int, stage: str = Form(...), token: str = Form(...), expected: str = Depends(auth)):
    check(token, expected)
    if stage not in STAGES:
        raise HTTPException(422, "Invalid stage")
    with psycopg.connect() as conn:
        result = conn.execute("UPDATE contents SET stage=%s WHERE id=%s",(stage,id))
        if not result.rowcount:
            raise HTTPException(404,"Not found")
    return RedirectResponse("/",303)

@app.post("/channels")
def add_channel(name: str=Form(...), platform: str=Form(...), language: str=Form(...), token: str=Form(...), expected: str=Depends(auth)):
    check(token,expected)
    name,language=name.strip(),language.strip()
    if not 1<=len(name)<=100 or not 1<=len(language)<=40 or platform not in PLATFORMS:
        raise HTTPException(422,"Invalid channel")
    with psycopg.connect() as conn:
        if not conn.execute("INSERT INTO channels(name,platform,language) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",(name,platform,language)).fetchone():
            raise HTTPException(409,"Channel exists")
    return RedirectResponse("/",303)

@app.post("/jobs")
def add_job(content_id: int=Form(...), agent: str=Form(...), token: str=Form(...), expected: str=Depends(auth)):
    check(token,expected)
    if agent not in dict(AGENTS):
        raise HTTPException(422,"Invalid agent")
    with psycopg.connect() as conn:
        if not conn.execute("SELECT id FROM contents WHERE id=%s FOR UPDATE",(content_id,)).fetchone():
            raise HTTPException(404,"Content not found")
        if not conn.execute("INSERT INTO jobs(content_id,agent) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING id",(content_id,agent)).fetchone():
            raise HTTPException(409,"Active job exists")
    return RedirectResponse("/",303)

@app.post("/jobs/{id}/cancel")
def cancel_job(id: int, token: str=Form(...), expected: str=Depends(auth)):
    check(token,expected)
    with psycopg.connect() as conn:
        if not conn.execute("UPDATE jobs SET status='cancelled',finished_at=now() WHERE id=%s AND status='queued'",(id,)).rowcount:
            raise HTTPException(409,"Job is not queued")
    return RedirectResponse("/",303)

@app.post("/schedule")
def schedule(content_id: int=Form(...), when: str=Form(...), token: str=Form(...), expected: str=Depends(auth)):
    from datetime import datetime, timezone
    check(token,expected)
    try:
        from zoneinfo import ZoneInfo
        dt=datetime.strptime(when,"%Y-%m-%dT%H:%M").replace(tzinfo=ZoneInfo("Europe/Istanbul"))
    except ValueError:
        raise HTTPException(422,"Invalid UTC date")
    if dt<=datetime.now(timezone.utc):
        raise HTTPException(422,"Date must be in the future")
    with psycopg.connect() as conn:
        if not conn.execute("UPDATE contents SET scheduled_at=%s WHERE id=%s",(dt,content_id)).rowcount:
            raise HTTPException(404,"Content not found")
    return RedirectResponse("/",303)

@app.post("/worker/control")
def worker_control(mode: str=Form(...), token: str=Form(...), expected: str=Depends(auth)):
    check(token,expected)
    if mode not in ("pause","resume"):
        raise HTTPException(422,"Invalid mode")
    with psycopg.connect() as conn:
        conn.execute("UPDATE factory_settings SET paused=%s WHERE id=1",(mode=="pause",))
    return RedirectResponse("/",303)

@app.post("/ledger")
def ledger(kind: str=Form(...), amount: str=Form(...), note: str=Form(...), token: str=Form(...), expected: str=Depends(auth)):
    from decimal import Decimal, InvalidOperation
    check(token,expected)
    try:
        val=Decimal(amount)
        if not val.is_finite() or not Decimal("0.001")<=val<=Decimal("99999999999") or val!=val.quantize(Decimal("0.001")):
            raise ValueError()
    except (InvalidOperation, ValueError):
        raise HTTPException(422,"Invalid amount")
    if kind not in ("income","expense","credits") or not 1<=len(note.strip())<=200:
        raise HTTPException(422,"Invalid entry")
    with psycopg.connect() as conn:
        conn.execute("INSERT INTO ledger(kind,amount,note) VALUES (%s,%s,%s)",(kind,val,note.strip()))
    return RedirectResponse("/",303)


@app.post("/pipelines")
def add_pipeline(content_id: int=Form(...), token: str=Form(...), expected: str=Depends(auth)):
    check(token,expected)
    order=("SCOUT","NEXUS","ATLAS","NOVA","PIXEL","ECHO","GUARD","PULSE")
    with psycopg.connect() as conn:
        if not conn.execute("SELECT id FROM contents WHERE id=%s FOR UPDATE",(content_id,)).fetchone():
            raise HTTPException(404,"Content not found")
        if conn.execute("SELECT 1 FROM jobs WHERE content_id=%s AND status IN ('queued','running')",(content_id,)).fetchone():
            raise HTTPException(409,"Cancel or complete existing jobs first")
        pipeline_id=uuid.uuid4().hex
        previous=None
        for agent in order:
            previous=conn.execute("INSERT INTO jobs(content_id,agent,pipeline_id,depends_on) VALUES (%s,%s,%s,%s) RETURNING id",(content_id,agent,pipeline_id,previous)).fetchone()[0]
    return RedirectResponse("/",303)


@app.post("/research")
def research_content(content_id: int=Form(...), token: str=Form(...), expected: str=Depends(auth)):
    check(token,expected)
    if not os.getenv("YOUTUBE_DATA_API_KEY"):
        raise HTTPException(503,"YouTube Data API key not configured")
    from datetime import datetime,timezone,timedelta
    with psycopg.connect() as conn:
        row=conn.execute("SELECT title,research_snapshot FROM contents WHERE id=%s FOR UPDATE",(content_id,)).fetchone()
        if not row: raise HTTPException(404,"Content not found")
        if row[1] and datetime.fromisoformat(row[1]["retrieved_at"])>datetime.now(timezone.utc)-timedelta(hours=24):
            raise HTTPException(409,"Research snapshot already refreshed in past 24 hours")
        try: snapshot=research(row[0])
        except Exception: raise HTTPException(502,"Research provider request failed; check credentials and quota")
        conn.execute("UPDATE contents SET research_snapshot=%s::jsonb WHERE id=%s",(json.dumps(snapshot),content_id))
    return RedirectResponse("/",303)

render_center.register(app,auth,check)
generation_center.register(app,auth,check)
studio_flow.register(app,auth,check)
publication_center.register(app,auth,check)
command_center.register(app,auth,AGENTS)
flow_handoff.register(app,auth,check)


@app.post("/planner")
def planner_settings(enabled:str=Form(""),limit:int=Form(...),token:str=Form(...),expected:str=Depends(auth)):
    check(token,expected)
    if not 1<=limit<=4:raise HTTPException(422,"Daily limit 1–4")
    with psycopg.connect() as conn:
        conn.execute("UPDATE factory_settings SET auto_drafts=%s,draft_limit=%s WHERE id=1",(enabled=="yes",limit))
    return RedirectResponse("/",303)

@app.get("/draft-export")
def draft_export(content_id:int,expected:str=Depends(auth)):
    from fastapi.responses import Response
    with psycopg.connect() as conn:
        row=conn.execute("SELECT c.title,c.platform,coalesce(ch.profile,'{}'::jsonb) FROM contents c LEFT JOIN channels ch ON ch.id=c.channel_id WHERE c.id=%s",(content_id,)).fetchone()
        if not row:raise HTTPException(404)
        jobs=conn.execute("SELECT agent,status,result,pipeline_id FROM jobs WHERE content_id=%s ORDER BY id",(content_id,)).fetchall()
    payload={"title":row[0],"platform":row[1],"channel_profile":row[2],"drafts":[dict(zip(("agent","status","result","pipeline_id"),j)) for j in jobs],"review_required":True}
    return Response(json.dumps(payload,ensure_ascii=False,indent=2),media_type="application/json",headers={"Content-Disposition":f'attachment; filename="content-{content_id}-drafts.json"'})

@app.post("/channels/{id}/identity")
def save_channel_identity(id:int,external_id:str=Form(...),token:str=Form(...),expected:str=Depends(auth)):
    check(token,expected)
    external_id=external_id.strip()
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",external_id):raise HTTPException(422,"Invalid YouTube channel ID")
    with psycopg.connect() as c:
        try:
            if not c.execute("UPDATE channels SET external_channel_id=%s WHERE id=%s AND platform='YouTube' AND external_channel_id IS NULL RETURNING id",(external_id,id)).fetchone():
                raise HTTPException(409,"Channel not found or already linked")
        except psycopg.errors.UniqueViolation:raise HTTPException(409,"This channel ID is already registered")
    return RedirectResponse("/#channels",303)
