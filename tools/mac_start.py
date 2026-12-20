"""Foreground macOS supervisor, local-only dashboard; no GPU service assumed."""
import os,sys,time,subprocess,shutil,urllib.request,fcntl,socket,webbrowser,signal
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def main():
    if sys.platform!="darwin":raise SystemExit("macOS only")
    os.umask(0o077)
    def terminate(_signum,_frame):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,terminate)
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

    # Cloud rendering by default; never restart the rejected local video queue.
    env["AF_LOCAL_BACKEND"]="cloud"
    env["LOCAL_ENGINE_ENABLED"]="false"
    if env.get("AF_FLOW_HANDOFF")=="true":
        env["HIGGSFIELD_BRIDGE_ENABLED"]="false"
        env["YOUTUBE_PUBLIC_ENABLED"]="false"
    env["HIGGSFIELD_BRIDGE_ENABLED"]=env.get("HIGGSFIELD_BRIDGE_ENABLED","false")
    env["YOUTUBE_BRIDGE_ENABLED"]=env.get("YOUTUBE_BRIDGE_ENABLED","false")
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1",8000))==0:raise SystemExit("Port 8000 is occupied; stop the old server first")
    backend=ROOT/"backend"
    children={}
    spec={"app":[sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8000"],
          "worker":[sys.executable,"worker.py"],
          "renderer":[sys.executable,"render_center.py"],
          "bridge":[sys.executable,str(ROOT/"tools/host_bridge.py")]}
    def start(name):
        children[name]=subprocess.Popen(spec[name],cwd=backend,env=env,start_new_session=True)
    def healthy():
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/health",timeout=2) as r:return r.status==200
        except Exception:return False
    try:
        start("app")
        for _ in range(60):
            if children["app"].poll() is not None:raise RuntimeError("Dashboard exited; check logs")
            if healthy():break
            time.sleep(1)
        else:raise RuntimeError("Dashboard health check failed")
        start("worker")
        start("renderer")
        start("bridge")
        if os.getenv("AF_KEEP_AWAKE")=="1":children["awake"]=subprocess.Popen(["/usr/bin/caffeinate","-s","-w",str(os.getpid())],cwd=ROOT,env=env,start_new_session=True)
        print("Mac factory: http://127.0.0.1:8000 | Ctrl+C to stop",flush=True)
        print("Cloud video mode: explicit quote approval and private upload only.",flush=True)
        if os.getenv("AF_NO_BROWSER")!="1":webbrowser.open("http://127.0.0.1:8000")
        while True:
            time.sleep(5)
            if any(p.poll() is not None for p in children.values()):
                raise RuntimeError("A factory process stopped; inspect terminal output before restarting")
    except KeyboardInterrupt:pass
    finally:
        for p in reversed(list(children.values())):
            if p.poll() is None:p.terminate()
        for p in children.values():
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill();p.wait()
if __name__=="__main__":main()
