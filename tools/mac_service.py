"""Optional per-user macOS login service. Never modifies other launch agents."""
import argparse,os,sys,plistlib,subprocess,socket
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
LABEL="com.mursist.mediafactory"
DOMAIN=f"gui/{os.getuid()}"
PLIST=Path.home()/"Library"/"LaunchAgents"/(LABEL+".plist")
LOG=ROOT/"logs"

def call(*args,check=True):
    return subprocess.run(["/bin/launchctl",*args],check=check,capture_output=True,text=True)

def running():
    return call("print",DOMAIN+"/"+LABEL,check=False).returncode==0

def main():
    if sys.platform!="darwin":raise SystemExit("macOS only")
    p=argparse.ArgumentParser();p.add_argument("action",choices=["install","status","stop"]);a=p.parse_args()
    if a.action=="status":
        print("Login service loaded:" if running() else "Login service not loaded:",LABEL);return
    if a.action=="stop":
        if running():call("bootout",DOMAIN+"/"+LABEL)
        if PLIST.is_file():
            data=plistlib.loads(PLIST.read_bytes())
            if data.get("Label")!=LABEL or str(ROOT/"tools/mac_start.py") not in data.get("ProgramArguments",[]):raise SystemExit("Unexpected existing plist; left untouched")
            PLIST.unlink()
        print("Factory login service removed; existing media and database retained.");return
    if running():raise SystemExit("Service already loaded")
    with socket.socket() as sock:
        sock.settimeout(1)
        if sock.connect_ex(("127.0.0.1",8000))==0:raise SystemExit("Stop the foreground factory first; wait for active paid work to complete.")
    if not (ROOT/".env").is_file() or not (ROOT/".venv/bin/python").is_file():raise SystemExit("Factory setup missing")
    if PLIST.exists():raise SystemExit("Existing plist found. Inspect or use stop before reinstalling.")
    os.umask(0o077)
    LOG.mkdir(mode=0o700,exist_ok=True)
    PLIST.parent.mkdir(parents=True,exist_ok=True)
    data={"Label":LABEL,"ProgramArguments":["/usr/bin/caffeinate","-s",str(ROOT/".venv/bin/python"),str(ROOT/"tools/mac_start.py")],"WorkingDirectory":str(ROOT),"RunAtLoad":True,"KeepAlive":{"SuccessfulExit":False},"ThrottleInterval":60,"StandardOutPath":str(LOG/"factory.out.log"),"StandardErrorPath":str(LOG/"factory.err.log"),"EnvironmentVariables":{"AF_NO_BROWSER":"1","PATH":str(Path.home()/".local/bin")+":/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"}}
    with PLIST.open("xb") as f:plistlib.dump(data,f)
    try:call("bootstrap",DOMAIN,str(PLIST))
    except subprocess.CalledProcessError:
        PLIST.unlink(missing_ok=True);raise SystemExit("LaunchAgent bootstrap failed; no service installed")
    print("Login service enabled. Dashboard: http://127.0.0.1:8000. Keep Mac plugged in and awake; no external network listener.")
if __name__=="__main__":main()
