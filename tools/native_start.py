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
comfy=Path(os.getenv("AF_COMFYUI_HOME",str(root.parent/"ComfyUI_windows_portable")))
local_ready=(comfy/"python_embeded"/"python.exe").is_file() and (comfy/"ComfyUI"/"models"/"checkpoints"/"sd_xl_base_1.0.safetensors").is_file()
env["LOCAL_ENGINE_ENABLED"]="true" if local_ready else "false"
spec={"app":([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port","8000"],backend),
      "worker":([sys.executable,"worker.py"],backend),"renderer":([sys.executable,"render_center.py"],backend),
      "bridge":([sys.executable,str(root/"tools"/"host_bridge.py")],root)}
if local_ready:
    spec["comfy"] = ([str(comfy/"python_embeded"/"python.exe"),"-s",str(comfy/"ComfyUI"/"main.py"),"--listen","127.0.0.1","--port","8188","--lowvram","--windows-standalone-build"],comfy)
    spec["local"] = ([sys.executable,"local_engine.py"],backend)
def start(name):
    args,cwd=spec[name]
    child_env=os.environ.copy() if name=="comfy" else env
    if name=="comfy":
        for key in ("LLM_API_KEY","GROQ_API_KEY","YOUTUBE_DATA_API_KEY","PGPASSWORD","ADMIN_PASSWORD","TELEGRAM_BOT_TOKEN","INSTAGRAM_ACCESS_TOKEN","TIKTOK_ACCESS_TOKEN","AF_SETUP_GROQ_KEY"):
            child_env.pop(key,None)
    children[name]=subprocess.Popen(args,cwd=cwd,env=child_env,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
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
    if local_ready:
        start("comfy");start("local")
        print("Local SDXL engine starting on loopback port 8188.")
    os.startfile("http://127.0.0.1:8000")
    print("Factory running. Keep this window open. Ctrl+C stops the supervisor and its workers.")
    comfy_reported=False
    while True:
        time.sleep(10)
        if children["app"].poll() is not None:raise RuntimeError("App stopped; check console and restart")
        for name in ("worker","renderer","bridge"):
            if children[name].poll() is not None:start(name)
        if local_ready and children["local"].poll() is not None:start("local")
        if local_ready and children["comfy"].poll() is not None:
            if not comfy_reported:
                print("ComfyUI stopped; dashboard remains running. Check GPU/model logs before restarting.",flush=True)
                comfy_reported=True
except KeyboardInterrupt:pass
finally:
    for p in reversed(list(children.values())):
        if p.poll() is None:p.terminate()
    for p in children.values():
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:p.kill()
