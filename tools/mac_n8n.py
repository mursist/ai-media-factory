"""Start existing Mac factory in safe Flow mode, plus isolated Docker n8n.

Run with the existing project virtualenv. No credentials are sent to GitHub.
"""
import argparse, json, os, secrets, shutil, socket, subprocess, sys, tempfile
from pathlib import Path
from datetime import datetime

ROOT=Path(__file__).resolve().parents[1]
ENV=ROOT/".env"
COMPOSE=["docker","compose","--env-file","/dev/null","-p","mursist-n8n","-f",str(ROOT/"n8n"/"compose.yaml")]
def config():
    if not ENV.is_file():raise SystemExit("Existing Mac .env not found; run mac_setup.py first.")
    return dict(line.split("=",1) for line in ENV.read_text(encoding="utf-8-sig").splitlines() if "=" in line and not line.lstrip().startswith("#"))
def run(args,**kw):
    return subprocess.run(args,check=True,**kw)
def open_port(port):
    with socket.socket() as s:
        s.settimeout(1);return s.connect_ex(("127.0.0.1",port))==0
def setup():
    if open_port(8000) or open_port(8766):raise SystemExit("Stop existing factory normally (Ctrl+C); no processes were killed.")
    if not shutil.which("docker"):raise SystemExit("Install and start Docker Desktop for Apple Silicon first.")
    run(["docker","info"],stdout=subprocess.DEVNULL)
    cfg=config()
    if (cfg.get("PGHOST"),cfg.get("PGDATABASE"),cfg.get("PGUSER"))!=("127.0.0.1","ai_media_factory_mac","ai_media_factory_mac"):raise SystemExit("Expected isolated Mac database; unchanged.")
    import psycopg
    with psycopg.connect(host=cfg["PGHOST"],port=cfg.get("PGPORT","5432"),dbname=cfg["PGDATABASE"],user=cfg["PGUSER"],password=cfg["PGPASSWORD"],connect_timeout=5) as c:
        c.execute("SELECT 1")
    for exe in ("ffmpeg","ffprobe"):
        if not shutil.which(exe):raise SystemExit(exe+" missing; restore the original Mac setup first.")
    token=cfg.get("AF_N8N_TOKEN") or secrets.token_hex(32)
    if len(token)<32:raise SystemExit("Existing automation token too short.")
    first=cfg.get("AF_FLOW_HANDOFF")!="true" or cfg.get("AF_N8N_ENABLED")!="true"
    updates={"AF_FLOW_HANDOFF":"true","AF_N8N_ENABLED":"true","AF_N8N_TOKEN":token,"HIGGSFIELD_BRIDGE_ENABLED":"false","LOCAL_ENGINE_ENABLED":"false","YOUTUBE_BRIDGE_ENABLED":"false" if first else cfg.get("YOUTUBE_BRIDGE_ENABLED","false"),"YOUTUBE_PUBLIC_ENABLED":"false"}
    # Backup only if configuration actually changes. Owner-only directory outside repo.
    if any(cfg.get(k)!=v for k,v in updates.items()):
        backup=Path.home()/".mursist-studios"/"backups"
        backup.mkdir(parents=True,exist_ok=True,mode=0o700)
        if backup.is_symlink():raise SystemExit("Unsafe backup directory")
        os.chmod(backup,0o700)
        saved=backup/("factory-env-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        with saved.open("xb") as f:f.write(ENV.read_bytes())
        lines=[l for l in ENV.read_text(encoding="utf-8-sig").splitlines() if l.split("=",1)[0].strip() not in updates]
        lines.extend(k+"="+v for k,v in updates.items())
        with tempfile.NamedTemporaryFile(mode="w",dir=ROOT,prefix=".env.",delete=False,encoding="utf-8") as f:
            f.write("\n".join(lines)+"\n");tmp=Path(f.name)
        try:os.chmod(tmp,0o600);os.replace(tmp,ENV)
        finally:tmp.unlink(missing_ok=True)
    # Keep scheduling and existing queue paused until the owner reviews the new mode.
    with psycopg.connect(host=cfg["PGHOST"],port=cfg.get("PGPORT","5432"),dbname=cfg["PGDATABASE"],user=cfg["PGUSER"],password=cfg["PGPASSWORD"],connect_timeout=5) as c:
        if first and c.execute("SELECT to_regclass('factory_settings')").fetchone()[0]:
            c.execute("UPDATE factory_settings SET paused=true,studio_auto=false,auto_drafts=false,studio_auto_montage=false WHERE id=1")
    run(COMPOSE+["up","-d"])
    print("n8n: http://localhost:5678 — create the local owner account once.")
    print("Factory: http://localhost:8000/command-center — existing login.")
    print("After owner setup, in a second terminal run: .venv/bin/python tools/mac_n8n.py connect")
    print("Paid video API and public release disabled. Initial setup does not enable private upload.",flush=True)
    run([sys.executable,str(ROOT/"tools"/"mac_start.py")],env={**os.environ,"AF_KEEP_AWAKE":"1"})

def connect():
    cfg=config();token=cfg.get("AF_N8N_TOKEN","")
    if len(token)<32 or cfg.get("AF_N8N_ENABLED")!="true":raise SystemExit("Run start first.")
    # The narrow token is imported into n8n's encrypted credential store, not into workflow JSON.
    cid=run(COMPOSE+["ps","-q","n8n"],capture_output=True,text=True).stdout.strip()
    if not cid:raise SystemExit("n8n is not running.")
    # Connectivity check does not create jobs.
    run(["docker","exec",cid,"node","-e","fetch('http://host.docker.internal:8000/health').then(r=>{if(!r.ok)throw Error('HTTP '+r.status);console.log('Factory reachable')}).catch(()=>{console.error('Factory not reachable; start factory and check Docker Desktop host connectivity');process.exit(1)})"])
    marker=Path.home()/".mursist-studios"/"n8n-imported"
    if marker.exists():raise SystemExit("Workflow was already imported; manage it from n8n. No overwrite.")
    credential=[{"id":"MursistToken2027","name":"Mursist narrow planner token","type":"httpHeaderAuth","data":{"name":"X-Factory-Token","value":token}}]
    remote_cred="/tmp/mursist-"+secrets.token_hex(8)+".json"
    remote_wf="/tmp/mursist-"+secrets.token_hex(8)+".json"
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"credential.json";p.write_text(json.dumps(credential),encoding="utf-8");os.chmod(p,0o600)
        try:
            # stdin is written by the container's node user; no host permissions mismatch.
            with p.open("rb") as src:run(["docker","exec","-i",cid,"sh","-c","umask 077; cat > "+remote_cred],stdin=src)
            with (ROOT/"n8n"/"four-channel-planner.json").open("rb") as src:run(["docker","exec","-i",cid,"sh","-c","umask 077; cat > "+remote_wf],stdin=src)
            run(["docker","exec",cid,"n8n","import:credentials","--input="+remote_cred])
            run(["docker","exec",cid,"n8n","import:workflow","--input="+remote_wf])
        finally:subprocess.run(["docker","exec",cid,"rm","-f",remote_cred,remote_wf],check=False)
    marker.parent.mkdir(mode=0o700,exist_ok=True);marker.touch(mode=0o600)
    print("Imported. Open n8n, manually test workflow, then Publish. Enable daily studio planning only after review.")
    print("If credential ownership fails, create the local owner account in n8n first.")
def main():
    os.umask(0o077)
    if sys.platform!="darwin":raise SystemExit("Mac only")
    parser=argparse.ArgumentParser();parser.add_argument("action",choices=["start","connect"]);args=parser.parse_args()
    (setup if args.action=="start" else connect)()
if __name__=="__main__":main()
