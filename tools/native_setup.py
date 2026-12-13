"""Native Windows setup. Existing data/config is never overwritten."""
import getpass,os,secrets,sys
from pathlib import Path
import psycopg
from psycopg import sql

root=Path(__file__).resolve().parents[1]
env=root/".env"
if env.exists():raise SystemExit("Existing .env preserved. Use native-start.py if already configured.")
if os.name!="nt":raise SystemExit("Windows only")
if not (root/"media").exists():(root/"media").mkdir()
print("PostgreSQL 16 must be running on localhost port 5432.")
admin=getpass.getpass("PostgreSQL postgres administrator password: ")
key=os.environ.pop("AF_SETUP_GROQ_KEY", "").strip()
if not key:
    key=getpass.getpass("Groq API key (Enter to skip): ").strip()
if key and (not key.startswith("gsk_") or not all(c.isalnum() or c in "_-" for c in key)):raise SystemExit("Unexpected key format")
db="ai_media_factory";role="ai_media_factory"
pw=secrets.token_hex(32);web=secrets.token_hex(32)
with psycopg.connect(host="127.0.0.1",port=5432,dbname="postgres",user="postgres",password=admin,autocommit=True,connect_timeout=5) as c:
    listen=c.execute("SHOW listen_addresses").fetchone()[0]
    if any(x.strip() not in ("localhost","127.0.0.1","::1") for x in listen.split(",")):
        raise SystemExit("PostgreSQL is not loopback-only. Configure local-only listening before continuing; no changes made.")
    if c.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(role,)).fetchone() or c.execute("SELECT 1 FROM pg_database WHERE datname=%s",(db,)).fetchone():
        raise SystemExit("Existing factory role/database detected. No changes made; recover configuration first.")
    c.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(pw)))
    c.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(db),sql.Identifier(role)))
data={"PGHOST":"127.0.0.1","PGPORT":"5432","PGDATABASE":db,"PGUSER":role,"PGPASSWORD":pw,"ADMIN_USER":"admin","ADMIN_PASSWORD":web,"WORKER_ENABLED":"true" if key else "false","LLM_API_KEY":key,"LLM_MODEL":"openai/gpt-oss-20b","LLM_BASE_URL":"https://api.groq.com/openai/v1","SEED_PORTFOLIO":"true","HIGGSFIELD_BRIDGE_ENABLED":"false","YOUTUBE_BRIDGE_ENABLED":"false"}
with env.open("x",encoding="utf-8") as f:f.write("".join(f"{k}={v}\n" for k,v in data.items()))
print("Dashboard admin password:",web)
print("Keep .env private. Do not send the password or key to chat.")
