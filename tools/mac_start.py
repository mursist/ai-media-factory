"""Foreground macOS supervisor, local-only dashboard; no GPU service assumed."""
import os,sys,time,subprocess,shutil,urllib.request,fcntl,socket,webbrowser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def main():
    if sys.platform!="darwin":raise SystemExit("macOS only")
    os.umask(0o077)
    lock=(ROOT/"native.lock").open("a+b")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit("Factory is already running")
    config=ROOT/".env"
    if not config.is_file():raise SystemExit("Run tools/mac_setup.py first")
    env=os.environ.copy()
    for line in config.read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k,v=line.split("=",1);env[k.strip()]=v.strip()
    if env.get("PGHOST")!="127.0.0.1" or env.get("PGDATABASE")!="ai_media_factory_mac" or env.get("PGUSER")!="ai_media_factory_mac":
        raise SystemExit("Expected isolated macOS database; no changes made")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):raise SystemExit("FFmpeg / FFprobe required in PATH")
    env["MEDIA_ROOT"]=str(ROOT/"media")
    env["PYTHONUTF8"]="1"
    # Homebrew/managed Python may lack the system CA bundle. Preserve explicitly configured trust.
    if not env.get("SSL_CERT_FILE"):
        try:
            import certifi
            env["SSL_CERT_FILE"]=certifi.where()
        except ImportError:pass

    wan=Path.home()/".local/bin/wan-api"
    if not wan.is_file():raise SystemExit("Install Wan API and complete its smoke test first")
    env["AF_LOCAL_BACKEND"]="mac_wan"
    env["LOCAL_ENGINE_ENABLED"]="true"
    env["HIGGSFIELD_BRIDGE_ENABLED"]="false"
    env["YOUTUBE_BRIDGE_ENABLED"]="false"
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1",8000))==0:raise SystemExit("Port 8000 is occupied; stop the old server first")
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1",8766))==0:raise SystemExit("Port 8766 is occupied; stop the existing Wan API before starting the factory")
    backend=ROOT/"backend"
    children={}
    spec={"app":[sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8000"],
          "worker":[sys.executable,"worker.py"],
          "renderer":[sys.executable,"render_center.py"],
          "local":[sys.executable,"local_engine.py"],
          "wan":[str(wan),"serve"]}
    def start(name):
        child_env=env
        if name=="wan":
            child_env={k:os.environ[k] for k in ("HOME","PATH","TMPDIR","USER","LOGNAME","LANG","LC_ALL","HF_HOME","HF_HUB_CACHE","XDG_CONFIG_HOME","XDG_DATA_HOME") if k in os.environ}
            child_env.update({"WAN_API_HOST":"127.0.0.1","WAN_API_PORT":"8766","HF_HUB_OFFLINE":"1"})
        children[name]=subprocess.Popen(spec[name],cwd=backend,env=child_env,start_new_session=True)
    def healthy():
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/health",timeout=2) as r:return r.status==200
        except Exception:return False
    try:
        start("wan")
        start("app")
        for _ in range(60):
            if children["app"].poll() is not None:raise RuntimeError("Dashboard exited; check logs")
            if healthy():break
            time.sleep(1)
        else:raise RuntimeError("Dashboard health check failed")
        start("worker")
        start("renderer")
        start("local")
        print("Mac factory: http://127.0.0.1:8000 | Ctrl+C to stop",flush=True)
        print("Wan MLX motion engine; YouTube upload and paid engines disabled.",flush=True)
        webbrowser.open("http://127.0.0.1:8000")
        wan_warned=False
        while True:
            time.sleep(5)
            if children["wan"].poll() is not None and not wan_warned:
                print("Wan server stopped. Dashboard remains available; inspect logs before restarting.",flush=True)
                wan_warned=True
            if any(p.poll() is not None for name,p in children.items() if name!="wan"):
                raise RuntimeError("A factory process stopped; inspect terminal output before restarting")
    except KeyboardInterrupt:pass
    finally:
        for p in reversed(list(children.values())):
            if p.poll() is None:p.terminate()
        for p in children.values():
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill();p.wait()
if __name__=="__main__":main()
