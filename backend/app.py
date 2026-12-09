import os
import secrets
import hashlib
import hmac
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
    agents = "".join(f"<article><b>{name}</b><p>{role}</p><small>Entegrasyon bekliyor</small></article>" for name,role in AGENTS)
    columns = ""
    for stage in STAGES:
        cards = ""
        for id,title,platform,current in rows:
            if current != stage: continue
            opts = "".join(f'<option {"selected" if s == current else ""}>{s}</option>' for s in STAGES)
            cards += f'<article><b>{escape(title)}</b><p>{escape(platform)}</p><form method="post" action="/content/{id}/stage"><input type="hidden" name="token" value="{token}"><select name="stage">{opts}</select><button>Taşı</button></form></article>'
        columns += f'<section class="column"><h3>{stage}</h3>{cards}</section>'
    platforms = "".join(f"<option>{p}</option>" for p in PLATFORMS)
    return f"""<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AI Media Factory</title><style>
    *{{box-sizing:border-box}}body{{margin:0;background:#101827;color:#e8edf7;font:15px system-ui}}header,main{{padding:24px;max-width:1500px;margin:auto}}header{{border-bottom:1px solid #34435a}}h1{{margin:0;color:#a5f3cf}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}}article,.column{{background:#1c293d;border:1px solid #34435a;padding:14px;border-radius:12px}}article{{margin-bottom:10px}}small{{color:#b9c8da}}.board{{display:flex;gap:12px;overflow:auto;padding-bottom:15px}}.column{{min-width:220px}}input,select,button{{padding:10px;margin:4px;border-radius:6px;border:1px solid #63758e;max-width:100%}}button{{background:#a5f3cf;color:#142034;cursor:pointer}}p{{overflow-wrap:anywhere}}
    </style></head><body><header><h1>AI MEDIA FACTORY OS</h1><p>Komuta merkezi · MVP / Manuel mod</p></header><main><h2>AI Office</h2><div class="grid">{agents}</div><h2>Üretim hattı · {len(rows)} içerik</h2><p>Aşamalar manuel kayıt içindir; yayın veya kredi harcaması tetiklemez.</p><form method="post" action="/content"><input type="hidden" name="token" value="{token}"><input name="title" maxlength="200" required placeholder="Yeni içerik fikri"><select name="platform">{platforms}</select><button>Fikir ekle</button></form><div class="board">{columns}</div></main></body></html>"""

@app.post("/content")
def create(title: str = Form(...), platform: str = Form(...), token: str = Form(...), expected: str = Depends(auth)):
    check(token, expected)
    title = title.strip()
    if not 1 <= len(title) <= 200 or platform not in PLATFORMS:
        raise HTTPException(422, "Invalid content")
    with psycopg.connect() as conn:
        conn.execute("INSERT INTO contents(title,platform) VALUES (%s,%s)", (title,platform))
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
