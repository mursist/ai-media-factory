"""Foreground native Windows supervisor. Ctrl+C stops only its own children."""
import os,sys,time,subprocess,shutil,urllib.request,msvcrt
from pathlib import Path
root=Path(__file__).resolve().parents[1]
lock=(root/"native.lock").open("a+b");lock.seek(0)
try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
except OSError:raise SystemExit("Factory is already running")
if not (root/".env").exists():raise SystemExit("Run native_setup.py first")
env=os.environ.copy()
for line in (root/".env").read_text(encoding="utf-8-sig").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k,v=line.split("=",1);env[k.strip()]=v.strip()
if env.get("PGHOST")!="127.0.0.1":raise SystemExit("Native local configuration required")
env["MEDIA_ROOT"]=str(root/"media")
env["PYTHONUTF8"]="1"
if not shutil.which("ffmpeg"):raise SystemExit("FFmpeg missing from PATH; open a new PowerShell")
backend=root/"backend";children={}
spec={"app":([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8000"],backend),
      "worker":([sys.executable,"worker.py"],backend),"renderer":([sys.executable,"render_center.py"],backend),
      "bridge":([sys.executable,str(root/"tools"/"host_bridge.py")],root)}
def start(name):
    args,cwd=spec[name]
    children[name]=subprocess.Popen(args,cwd=cwd,env=env,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
def healthy():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/health",timeout=3) as r:return r.status==200
    except Exception:return False
try:
    if healthy():raise SystemExit("Port 8000 already serves an app; stop it first")
    start("app")
    for _ in range(60):
        if children["app"].poll() is not None:raise RuntimeError("App exited")
        if healthy():break
        time.sleep(1)
    else:raise RuntimeError("App health failed")
    for name in ("worker","renderer","bridge"):start(name)
    os.startfile("http://127.0.0.1:8000")
    print("Factory running. Keep this window open. Ctrl+C stops the supervisor and its workers.")
    while True:
        time.sleep(10)
        if children["app"].poll() is not None:raise RuntimeError("App stopped; check console and restart")
        for name in ("worker","renderer","bridge"):
            if children[name].poll() is not None:start(name)
except KeyboardInterrupt:pass
finally:
    for p in reversed(list(children.values())):
        if p.poll() is None:p.terminate()
    for p in children.values():
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:p.kill()
