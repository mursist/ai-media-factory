"""Initialize an isolated macOS factory database. Never modify other databases."""
import getpass,os,secrets,sys
from pathlib import Path
import psycopg
from psycopg import sql

ROOT=Path(__file__).resolve().parents[1]
ENV=ROOT/".env"
DB=ROLE="ai_media_factory_mac"

def main():
    if sys.platform!="darwin":raise SystemExit("macOS only")
    if ENV.exists():raise SystemExit("Existing .env preserved; use mac_start.py")
    os.umask(0o077)
    groq=getpass.getpass("Groq API key (Enter to skip): ").strip()
    youtube=getpass.getpass("YouTube Data API key (Enter to skip): ").strip()
    if groq and (not groq.startswith("gsk_") or not all(c.isalnum() or c in "_-" for c in groq)):raise SystemExit("Unexpected Groq key format")
    if youtube and not all(c.isalnum() or c in "_-" for c in youtube):raise SystemExit("Unexpected YouTube key format")
    pw=secrets.token_hex(32)
    web=secrets.token_hex(32)
    # Homebrew PostgreSQL normally uses the current macOS user over a local socket.
    with psycopg.connect(host="/tmp",port=5432,dbname="postgres",user=getpass.getuser(),autocommit=True,connect_timeout=5) as c:
        listen=c.execute("SHOW listen_addresses").fetchone()[0]
        if not listen or any(x.strip() not in ("localhost","127.0.0.1","::1") for x in listen.split(",")):
            raise SystemExit("PostgreSQL must already listen only on loopback. No configuration changed.")
        if c.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(ROLE,)).fetchone() or c.execute("SELECT 1 FROM pg_database WHERE datname=%s",(DB,)).fetchone():
            raise SystemExit("Factory role/database already exists. Recover its configuration; nothing overwritten.")
        c.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(ROLE),sql.Literal(pw)))
        c.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(DB),sql.Identifier(ROLE)))
    # Save configuration even if TCP authentication subsequently needs attention.
    data={"PGHOST":"127.0.0.1","PGPORT":"5432","PGDATABASE":DB,"PGUSER":ROLE,"PGPASSWORD":pw,"ADMIN_USER":"admin","ADMIN_PASSWORD":web,"WORKER_ENABLED":"true" if groq else "false","LLM_API_KEY":groq,"LLM_MODEL":"openai/gpt-oss-20b","LLM_BASE_URL":"https://api.groq.com/openai/v1","YOUTUBE_DATA_API_KEY":youtube,"SEED_PORTFOLIO":"true","HIGGSFIELD_BRIDGE_ENABLED":"false","YOUTUBE_BRIDGE_ENABLED":"false","LOCAL_ENGINE_ENABLED":"false"}
    with ENV.open("x",encoding="utf-8") as f:f.write("".join(f"{k}={v}\n" for k,v in data.items()))
    (ROOT/"media").mkdir(exist_ok=True)
    with psycopg.connect(host="127.0.0.1",port=5432,dbname=DB,user=ROLE,password=pw,connect_timeout=5) as c:
        c.execute("SELECT 1")
    print("Factory database ready. Dashboard user: admin")
    print("Dashboard password is stored in private .env. Never send it to chat.")
if __name__=="__main__":main()
