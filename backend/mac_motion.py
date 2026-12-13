"""Loopback Wan API adapter for Apple Silicon. No paid or remote fallback."""
import base64, hashlib, json, os, re, subprocess, tempfile, time, uuid
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

BASE="http://127.0.0.1:8766"
ROOT=Path(os.getenv("MEDIA_ROOT","/media"))
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError("Redirect blocked")
HTTP=build_opener(ProxyHandler({}),NoRedirect())
def request(path,data=None,key=None,binary=False,timeout=20):
    headers={"Accept":"video/mp4" if binary else "application/json"}
    if data is not None:headers["Content-Type"]="application/json"
    if key:headers["Idempotency-Key"]=key
    req=Request(BASE+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
    with HTTP.open(req,timeout=timeout) as r:
        raw=r.read(64*1024*1024+1 if binary else 1024*1024+1)
    if len(raw)>(64*1024*1024 if binary else 1024*1024):raise ValueError("Oversize local response")
    return raw if binary else json.loads(raw)
def ready():
    try:
        h=request("/v1/health",timeout=2)
        return h.get("status")=="ok"
    except Exception:return False

def make_clip(gid,prompt,duration,previous=None,heartbeat=lambda:None):
    gid=uuid.UUID(gid).hex
    if duration!=5 or not 30<=len(prompt)<=3500:raise ValueError("Invalid scene")
    folder=ROOT/"generated";folder.mkdir(parents=True,exist_ok=True)
    dest=folder/(gid+".mp4")
    if dest.exists():raise FileExistsError("Existing scene requires review")
    body={"prompt":prompt+" One continuous shot, meaningful visible action from the first frame, stable identity and physical environment.","negative_prompt":"still photo, slideshow, only camera zoom, flicker, sudden morphing, broken anatomy, duplicate objects, text, watermark","duration_seconds":5,"output":{"width":432,"height":768},"quality":"draft","seed":int(hashlib.sha256(gid.encode()).hexdigest()[:8],16)%2147483648}
    if previous:
        prev=folder/(uuid.UUID(previous).hex+".mp4")
        if not prev.is_file():raise FileNotFoundError("Previous scene missing")
        with tempfile.TemporaryDirectory() as tmp:
            ref=Path(tmp)/"ref.png"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-sseof","-0.12","-i",str(prev),"-frames:v","1",str(ref)],check=True,timeout=45)
            raw=ref.read_bytes()
            if len(raw)>20*1024*1024:raise ValueError("Reference too large")
            body["start_image"]={"data":base64.b64encode(raw).decode(),"media_type":"image/png"}
    if len(body["prompt"])>4000:raise ValueError("Prompt too long")
    heartbeat()
    job=request("/v1/workflows/wan2.2-ti2v-5b/jobs",body,key="factory-"+gid,timeout=60)
    jid=job["id"]
    if not isinstance(jid,str) or not re.fullmatch(r"job_[A-Za-z0-9_-]{1,80}",jid):raise ValueError("Unexpected job id")
    print("Mac Wan scene",gid,"job",jid,flush=True)
    deadline=time.monotonic()+10800
    while time.monotonic()<deadline:
        heartbeat()
        job=request("/v1/jobs/"+jid,timeout=20)
        st=job.get("status")
        if st in ("failed","canceled"):
            error=job.get("error") or {}
            raise RuntimeError("Wan job "+st+": "+str(error.get("code","unknown"))[:80])
        if st=="succeeded":
            raw=request("/v1/jobs/"+jid+"/output",binary=True,timeout=120)
            if len(raw)<12 or raw[4:8]!=b"ftyp":raise ValueError("Invalid MP4")
            part=folder/(gid+".part.mp4")
            try:
                with part.open("xb") as f:f.write(raw)
                probe=subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=codec_name,width,height:format=duration","-of","json",str(part)],capture_output=True,text=True,check=True,timeout=30)
                info=json.loads(probe.stdout);v=info["streams"][0]
                if v["codec_name"]!="h264" or (v["width"],v["height"])!=(432,768) or abs(float(info["format"]["duration"])-5)>0.08:raise ValueError("Unexpected video properties")
                if dest.exists():raise FileExistsError(dest)
                part.rename(dest)
            finally:part.unlink(missing_ok=True)
            return
        if st not in ("queued","running"):raise RuntimeError("Unknown local job state")
        time.sleep(15)
    raise TimeoutError("Wan job timed out; inspect server before restarting")
