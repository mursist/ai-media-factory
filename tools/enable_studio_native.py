"""One-time native setup for automated studio. Only a read-only cost check, never generation."""
import os,re,sys,tempfile
from pathlib import Path
import psycopg
from host_bridge import config,cli,cost,ROOT

def main():
    cfg=config()
    if cfg.get("PGHOST")!="127.0.0.1":raise SystemExit("Native localhost setup required.")
    if not cfg.get("YOUTUBE_DATA_API_KEY") or not cfg.get("LLM_API_KEY") or cfg.get("WORKER_ENABLED")!="true":
        raise SystemExit("YouTube research and Groq setup required.")
    with psycopg.connect(host=cfg["PGHOST"],port=cfg.get("PGPORT","5432"),dbname=cfg["PGDATABASE"],user=cfg["PGUSER"],password=cfg["PGPASSWORD"]) as c:
        ids=[x[0] for x in c.execute("SELECT external_channel_id FROM channels WHERE platform='YouTube'").fetchall()]
    folder=ROOT/"secrets"/"youtube"
    if not ids or any(not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",x or "") or not (folder/(x+".json")).is_file() for x in ids):
        raise SystemExit("YouTube OAuth files do not match all registered channel IDs.")
    try:
        v=cli("generate","cost","seedance_2_5","--mode","t2v","--resolution","720p","--prompt","A single yellow pencil on a wooden table, soft daylight, static camera.","--duration","5","--aspect_ratio","9:16")
        quote=cost(v)
    except Exception as exc:
        print("Higgsfield read-only quote check failed:",type(exc).__name__)
        if isinstance(exc, __import__("subprocess").CalledProcessError):
            print("CLI exit code:",exc.returncode)
        print("No generation was requested. No configuration was changed.")
        raise SystemExit(1)
    env=ROOT/".env"
    updates={"HIGGSFIELD_BRIDGE_ENABLED":"true","YOUTUBE_BRIDGE_ENABLED":"true","YOUTUBE_TOKEN_DIR":folder.as_posix()}
    lines=[line for line in env.read_text(encoding="utf-8-sig").splitlines() if line.split("=",1)[0] not in updates]
    lines.extend(k+"="+v for k,v in updates.items())
    fd,name=tempfile.mkstemp(prefix=".env.",suffix=".tmp",dir=ROOT)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:f.write("\n".join(lines)+"\n")
        os.replace(name,env)
    finally:
        Path(name).unlink(missing_ok=True)
    print("Higgsfield quote check OK:",quote,"credits (estimate only; no generation).")
    print("YouTube saved authorization files:",len(ids))
    print("Studio bridges enabled. Restart native_start.py. Paid scenes and upload still require individual owner approval.")
if __name__=="__main__":main()
