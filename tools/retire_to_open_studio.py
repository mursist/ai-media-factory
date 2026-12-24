"""Retire the old native Mac factory, preserve data, and install the pinned upstream agent.
Run with the OLD .venv from a script outside the old project directory.
No old secrets or YouTube tokens are supplied to the new container.
"""
import fcntl, json, os, shutil, socket, subprocess, sys, time, urllib.request
from datetime import datetime
from pathlib import Path

OLD=Path.home()/"Projects"/"ai-media-factory"
HOME=Path.home()/".mursist-studios"
NEW=Path.home()/"Projects"/"mursist-open-studio"
UPSTREAM="https://github.com/darkzOGx/youtube-automation-agent.git"
PIN="81e0d5474d734f2fca85d297756c4b9db259d3a7"
IMAGE="mursist/youtube-agent:"+PIN[:12]
CONTAINER="mursist-youtube-agent"
PORT=3456

def run(args, **kwargs):
    return subprocess.run([str(x) for x in args],check=True,**kwargs)
def port_open(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1",port))==0
def env_read(path):
    return {k.strip():v.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if "=" in line and not line.lstrip().startswith("#") for k,v in [line.split("=",1)]}
def private_dir(p):
    p.mkdir(parents=True,mode=0o700,exist_ok=True)
    if p.is_symlink():raise RuntimeError("Unsafe archive directory")
    p.chmod(0o700)
def pg_tool(name):
    p=shutil.which(name)
    if p:return p
    for folder in ("/opt/homebrew/opt/postgresql@16/bin","/opt/homebrew/opt/postgresql@17/bin","/opt/homebrew/opt/postgresql@18/bin","/opt/homebrew/bin","/usr/local/opt/postgresql@16/bin"):
        candidate=Path(folder)/name
        if candidate.is_file():return str(candidate)
    raise RuntimeError(name+" missing; no project files were removed.")
def docker_exists(name):
    return subprocess.run(["docker","container","inspect",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
def verify_health():
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(90):
        try:
            with opener.open("http://127.0.0.1:3456/health",timeout=2) as r:
                if r.status==200:
                    health=json.load(r)
                    if health.get("setupRequired") is True:
                        print("New agent health: setup_required (no credentials)",flush=True)
                        return
        except Exception:pass
        time.sleep(2)
    raise RuntimeError("New agent health check failed; old project is still in place. Check docker logs "+CONTAINER)
def api(method,path,data=None,workspace=None):
    headers={"Content-Type":"application/json"}
    if workspace:headers["x-workspace-id"]=workspace
    req=urllib.request.Request("http://127.0.0.1:3456"+path,headers=headers,method=method,data=json.dumps(data).encode() if data is not None else None)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=30) as r:
        result=json.load(r)
    if not result.get("success"):raise RuntimeError("New agent rejected workspace setup")
    return result

def configure_channels(channels):
    # Only editorial metadata is sent to the new app; OAuth IDs stay in private archive.
    slugs={"WildHaven Builds":"wildhaven-builds","Pebble & Pip Kids":"pebble-pip-kids","Little Tale Cinema":"little-tale-cinema","Tiny Forge Worlds":"tiny-forge-worlds"}
    if {x[0] for x in channels}!=set(slugs) or len(channels)!=4:raise RuntimeError("Unexpected channel portfolio; old project retained.")
    ordered=sorted(channels,key=lambda x:x[0]!="WildHaven Builds")
    for n,(name,_cid,lang,profile) in enumerate(ordered):
        p=profile if isinstance(profile,dict) else {}
        kids=name=="Pebble & Pip Kids"
        desc=str(p.get("description") or name)
        guardrails=p.get("guardrails") or []
        if not isinstance(guardrails,list):guardrails=[]
        audience="Children and families; made-for-kids review required" if kids else "General English-speaking audience"
        editorial={"goal":desc[:500],"targetAudience":audience,"brandVoice":("Gentle, original, educational, no manipulative calls to action" if kids else "Original cinematic storytelling, clearly disclose fictional AI visuals when required"),"defaultStyle":"storytelling","visualStyle":str(p.get("style") or "")[:500],"timezone":"Europe/Istanbul","callToAction":""}
        wid="default" if n==0 else slugs[name]
        if n==0:
            api("PUT","/api/profile",{**editorial,"channelName":name},workspace=wid)
        else:
            api("POST","/api/workspaces",{**editorial,"id":wid,"name":name,"isolatedCredentials":True,"approvalRequired":True,"automationPaused":True})
        api("PUT","/api/settings",{"approval_required":True},workspace=wid)
        api("POST","/api/workspaces/"+wid+"/automation/pause",{})
    workspaces=api("GET","/api/workspaces").get("workspaces",[])
    if {x.get("name") for x in workspaces}!=set(slugs) or len(workspaces)!=4:
        raise RuntimeError("Workspace verification incomplete; old project retained.")
    print("Four channel workspaces created and paused; no YouTube accounts connected.",flush=True)

def retire():
    if sys.platform!="darwin":raise SystemExit("Mac only")
    os.umask(0o077)
    if not OLD.is_dir() or OLD.is_symlink():raise SystemExit("Expected original Mac project directory")
    if Path(__file__).resolve().is_relative_to(OLD.resolve()):raise SystemExit("Copy this script outside old directory first.")
    if port_open(8000):raise SystemExit("Stop the old factory with Ctrl+C in its original terminal, then rerun.")
    lock=(OLD/"native.lock").open("a+b")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit("Old factory still running. Stop it normally.")
    run(["docker","info"],stdout=subprocess.DEVNULL)
    if port_open(PORT) or docker_exists(CONTAINER):raise SystemExit("New agent port/container already in use. No overwrite.")
    if NEW.exists():raise SystemExit("New checkout path already exists. No overwrite.")
    cfg=env_read(OLD/".env")
    if (cfg.get("PGHOST"),cfg.get("PGDATABASE"),cfg.get("PGUSER"))!=("127.0.0.1","ai_media_factory_mac","ai_media_factory_mac"):
        raise SystemExit("Unexpected old database. Refusing changes.")
    dump=pg_tool("pg_dump")
    restore=pg_tool("pg_restore")
    # Stop only our old n8n project; preserve its database volume and workflow credentials.
    run(["docker","compose","--env-file","/dev/null","-p","mursist-n8n","-f",OLD/"n8n"/"compose.yaml","stop"])
    print("Old n8n stopped; volumes retained.",flush=True)
    import psycopg
    db_args=dict(host=cfg["PGHOST"],port=cfg.get("PGPORT","5432"),dbname=cfg["PGDATABASE"],user=cfg["PGUSER"],password=cfg["PGPASSWORD"],connect_timeout=5)
    private_dir(HOME)
    archive_base=HOME/"retired"
    private_dir(archive_base)
    archive=archive_base/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    private_dir(archive)
    with psycopg.connect(**db_args) as c:
        c.execute("UPDATE factory_settings SET paused=true,studio_auto=false,auto_drafts=false,studio_auto_montage=false WHERE id=1")
        channels=c.execute("SELECT name,external_channel_id,language,profile FROM channels WHERE platform='YouTube' ORDER BY name").fetchall()
        uncertain=c.execute("SELECT count(*) FROM generations WHERE status IN ('submitting','submitted','polling','unknown')").fetchone()[0]
        pending_pub=c.execute("SELECT count(*) FROM publication_outbox WHERE status IN ('uploading','unknown')").fetchone()[0]
    (archive/"channels.json").write_text(json.dumps([dict(name=n,channel_id=i,language=l,profile=p) for n,i,l,p in channels],ensure_ascii=False,indent=2),encoding="utf-8")
    pg_env={**os.environ,"PGPASSWORD":cfg["PGPASSWORD"]}
    backup=archive/"factory.pgcustom"
    run([dump,"-h",cfg["PGHOST"],"-p",cfg.get("PGPORT","5432"),"-U",cfg["PGUSER"],"-d",cfg["PGDATABASE"],"-Fc","--no-owner","--no-acl","-f",backup],env=pg_env)
    run([restore,"--list",backup],stdout=subprocess.DEVNULL)
    if not backup.stat().st_size:raise RuntimeError("Empty database archive")
    print("Verified archive listing; channels exported:",len(channels),flush=True)
    if uncertain or pending_pub:
        print("WARNING: unresolved old provider/upload records:",uncertain,pending_pub,". Check the original provider/YouTube Studio; stopping locally does not cancel remote jobs.",flush=True)
    # Install upstream into a NEW checkout, without reading/copying any credentials.
    run(["git","clone","--no-checkout",UPSTREAM,NEW])
    run(["git","-C",NEW,"checkout","--detach",PIN])
    sha=run(["git","-C",NEW,"rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()
    if sha!=PIN:raise RuntimeError("Unexpected checkout")
    run(["docker","build","--tag",IMAGE,NEW])
    # Real setup mode, no provider credentials, no old files mounted, localhost only.
    run(["docker","run","-d","--name",CONTAINER,"--restart","unless-stopped",
         "--cap-drop","ALL","--security-opt","no-new-privileges",
         "-p","127.0.0.1:3456:3456","-e","DEMO_MODE=0","-e","ALLOW_UNAUTHENTICATED_NETWORK=1",
         "-e","ANONYMOUS_TELEMETRY_ENABLED=false","-e","VIDEO_PROVIDER=slideshow",
         "-e","DEFAULT_PRIVACY_STATUS=private",
         "-v","mursist_yaa_data:/app/data","-v","mursist_yaa_config:/app/config",
         "-v","mursist_yaa_logs:/app/logs","-v","mursist_yaa_uploads:/app/uploads",
         IMAGE])
    try:
        verify_health()
        configure_channels(channels)
    except Exception:
        subprocess.run(["docker","stop",CONTAINER],check=False)
        raise
    # Move the complete retired tree (including untracked skills, media, .env and tokens)
    # only AFTER the new service is reachable. Old database is deliberately not dropped.
    target=archive/"ai-media-factory"
    if target.exists():raise RuntimeError("Archive destination already exists")
    os.rename(OLD,target)
    print("\nOld project archived:",target,flush=True)
    print("Database backup:",backup,flush=True)
    print("New setup: http://127.0.0.1:3456",flush=True)
    print("n8n retained but stopped. No old credentials imported; reconnect verified channels later.",flush=True)
    print("Four workspaces paused; no automatic production or publishing enabled; no paid API keys supplied.",flush=True)
    print("Rollback: stop the new container and move the archived directory back to its original path.",flush=True)
    subprocess.run(["open","http://127.0.0.1:3456"],check=False)
if __name__=="__main__":
    try:retire()
    except (RuntimeError,subprocess.CalledProcessError,OSError) as exc:
        # Avoid exposing configuration/password values.
        print("Migration stopped:",type(exc).__name__,str(exc) if isinstance(exc,RuntimeError) else "inspect local command output",file=sys.stderr)
        sys.exit(1)
