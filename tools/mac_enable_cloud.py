"""Mac cloud-mode setup. Quotes only; no production or upload."""
import os,sys,fcntl,socket,tempfile,subprocess
from pathlib import Path
from decimal import Decimal
from host_bridge import config,cli,cost,ROOT
import psycopg

def main():
    if sys.platform!="darwin":raise SystemExit("macOS only")
    os.umask(0o077)
    lock=(ROOT/"native.lock").open("a+b")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit("Stop the factory with Ctrl+C first")
    for port in (8000,8766):
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex(("127.0.0.1",port))==0:raise SystemExit(f"Port {port} is still running; stop the old service first")
    cfg=config()
    if (cfg.get("PGHOST"),cfg.get("PGDATABASE"),cfg.get("PGUSER"))!=("127.0.0.1","ai_media_factory_mac","ai_media_factory_mac"):raise SystemExit("Expected isolated Mac database")
    try:
        quote=cost(cli("generate","cost","wan3_0","--resolution","720p","--generate_audio","true","--prompt","A wooden toy rolls across a table in soft daylight.","--duration","5","--aspect_ratio","9:16"))
    except Exception as exc:
        print("Higgsfield quote check failed:",type(exc).__name__)
        if isinstance(exc,subprocess.CalledProcessError):print("CLI exit code:",exc.returncode)
        raise SystemExit("No changes made. Verify CLI login and model parameters.")
    if quote>Decimal("8"):raise SystemExit("Quote exceeds 8 credit scene ceiling. No changes made.")
    print("Five-second Wan 3.0 720p quote:",quote,"credits. No generation requested.")
    if input("Stop abandoned Mac local runs, keep files, enable quote-only cloud workflow? Type ENABLE: ").strip()!="ENABLE":raise SystemExit("Cancelled")
    with psycopg.connect(host=cfg["PGHOST"],port=cfg.get("PGPORT","5432"),dbname=cfg["PGDATABASE"],user=cfg["PGUSER"],password=cfg["PGPASSWORD"]) as c:
        c.execute("SELECT id FROM factory_settings WHERE id=1 FOR UPDATE")
        c.execute("UPDATE studio_runs SET status='rejected',error='Yerel üretim kullanıcı tarafından durduruldu; dosyalar korundu.',updated_at=now() WHERE status IN ('generating','local_review','montage_review') AND EXISTS(SELECT 1 FROM generations g WHERE g.studio_run_id=studio_runs.id AND g.engine='mac_wan')")
        c.execute("UPDATE generations SET status='cancelled',updated_at=now() WHERE engine='mac_wan' AND status IN ('local_planned','local_queued','local_running') AND EXISTS(SELECT 1 FROM studio_runs s WHERE s.id=studio_run_id AND s.status='rejected')")
        c.execute("UPDATE factory_settings SET paused=true WHERE id=1")
    updates={"HIGGSFIELD_BRIDGE_ENABLED":"true","LOCAL_ENGINE_ENABLED":"false","YOUTUBE_BRIDGE_ENABLED":"false"}
    env=ROOT/".env"
    lines=[l for l in env.read_text(encoding="utf-8-sig").splitlines() if l.split("=",1)[0] not in updates]
    lines.extend(k+"="+v for k,v in updates.items())
    fd,name=tempfile.mkstemp(prefix=".env.",dir=ROOT)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:f.write("\n".join(lines)+"\n")
        os.replace(name,env)
    finally:Path(name).unlink(missing_ok=True)
    print("Cloud mode ready. Start mac_start.py. Explicit cost approval required; uploads disabled.")
if __name__=="__main__":main()
