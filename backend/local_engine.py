"""Local SDXL storyboard clips via a loopback-only ComfyUI instance. No paid nodes."""
import os,json,time,uuid,hashlib,subprocess
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
from urllib.parse import urlencode
import psycopg

BASE="http://127.0.0.1:8188"
MODEL="sd_xl_base_1.0.safetensors"
ROOT=Path(os.getenv("MEDIA_ROOT","/media"))
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError("Redirect blocked")
HTTP=build_opener(ProxyHandler({}),NoRedirect())

def request(path,data=None,binary=False,timeout=20):
    body=json.dumps(data).encode() if data is not None else None
    req=Request(BASE+path,data=body,headers={"Content-Type":"application/json"} if body is not None else {})
    with HTTP.open(req,timeout=timeout) as r:
        raw=r.read(32*1024*1024+1)
    if len(raw)>32*1024*1024:raise ValueError("Local API response too large")
    return raw if binary else json.loads(raw)

def engine_name():
    return "mac_wan" if os.getenv("AF_LOCAL_BACKEND")=="mac_wan" else "local"

def ready():
    if engine_name()=="mac_wan":
        import mac_motion
        return mac_motion.ready()
    try:
        info=request("/object_info/CheckpointLoaderSimple",timeout=3)
        return MODEL in info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    except Exception:return False

def graph(prompt,seed,prefix):
    # Fixed graph, no model-supplied node names or executable content.
    def node(kind,**inputs):return {"class_type":kind,"inputs":inputs}
    return {
      "1":node("CheckpointLoaderSimple",ckpt_name=MODEL),
      "2":node("CLIPTextEncode",clip=["1",1],text="Cinematic still frame, high detail, coherent composition, professional lighting, vertical portrait. "+prompt),
      "3":node("CLIPTextEncode",clip=["1",1],text="watermark, subtitles, lettering, logos, blurry, low quality, malformed anatomy, duplicate subjects, distorted objects"),
      "4":node("EmptyLatentImage",width=768,height=1344,batch_size=1),
      "5":node("KSampler",model=["1",0],positive=["2",0],negative=["3",0],latent_image=["4",0],seed=seed,steps=28,cfg=6.0,sampler_name="dpmpp_2m",scheduler="karras",denoise=1.0),
      "6":node("VAEDecode",samples=["5",0],vae=["1",2]),
      "7":node("SaveImage",images=["6",0],filename_prefix=prefix)
    }

def make_clip(gid,prompt,duration):
    if duration!=5 or not 30<=len(prompt)<=3500:raise ValueError("Invalid local scene")
    gid=uuid.UUID(gid).hex
    folder=ROOT/"generated";folder.mkdir(parents=True,exist_ok=True)
    dest=folder/(gid+".mp4");still=folder/(gid+".png")
    if dest.exists():raise FileExistsError("Existing clip needs review")
    seed=int(hashlib.sha256(gid.encode()).hexdigest()[:12],16)
    pid=request("/prompt",{"prompt":graph(prompt,seed,"factory_"+gid),"client_id":gid})["prompt_id"]
    pid=str(uuid.UUID(pid))
    deadline=time.monotonic()+1200
    while time.monotonic()<deadline:
        h=request("/history/"+pid).get(pid)
        if h:
            if h.get("status",{}).get("status_str")=="error":raise RuntimeError("ComfyUI generation failed")
            images=h.get("outputs",{}).get("7",{}).get("images",[])
            if len(images)!=1:raise RuntimeError("Expected one image")
            im=images[0]
            if im.get("type")!="output" or not im.get("filename","").startswith("factory_"+gid):raise ValueError("Unexpected image")
            raw=request("/view?"+urlencode({k:im.get(k,"") for k in ("filename","subfolder","type")}),binary=True)
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):raise ValueError("Invalid image")
            with still.open("xb") as f:f.write(raw)
            break
        time.sleep(3)
    else:raise TimeoutError("Local generation timed out; check ComfyUI queue")
    tmp=folder/(gid+".part.mp4")
    try:
        # Subtle eased push-in, not synthesized object motion. Oversampling reduces jitter.
        vf="scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,zoompan=z='1+0.075*(1-cos(PI*on/149))/2':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=150:s=720x1280:fps=30,format=yuv420p"
        subprocess.run(["ffmpeg","-nostdin","-v","error","-i",str(still),"-vf",vf,"-frames:v","150","-an","-c:v","libx264","-crf","18","-preset","medium","-movflags","+faststart",str(tmp)],check=True,timeout=240)
        tmp.replace(dest)
    finally:tmp.unlink(missing_ok=True)

def tick():
    if not ready():return False
    engine=engine_name()
    with psycopg.connect() as c:
        c.execute("SELECT id FROM factory_settings WHERE id=1 FOR UPDATE")
        if c.execute("SELECT paused FROM factory_settings WHERE id=1").fetchone()[0]:return False
        c.execute("UPDATE generations SET status='failed',error='Local generation interrupted; inspect engine before retry',updated_at=now() WHERE status='local_running' AND engine=%s AND updated_at<now()-interval '30 minutes'",(engine,))
        if c.execute("SELECT 1 FROM generations WHERE status='local_running' LIMIT 1").fetchone():return False
        row=c.execute("""SELECT g.id,g.prompt,g.duration,g.studio_run_id,g.scene_no FROM generations g JOIN studio_runs s ON s.id=g.studio_run_id
          WHERE g.status='local_queued' AND g.engine=%s AND s.status='generating' AND NOT EXISTS(SELECT 1 FROM generations bad WHERE bad.studio_run_id=s.id AND bad.status IN ('failed','unknown','cancelled'))
          AND NOT EXISTS(SELECT 1 FROM generations earlier WHERE earlier.studio_run_id=g.studio_run_id AND earlier.scene_no<g.scene_no AND earlier.status<>'downloaded')
          ORDER BY g.created_at,g.scene_no FOR UPDATE OF g SKIP LOCKED LIMIT 1""",(engine,)).fetchone()
        if not row:return False
        gid,prompt,duration,rid,scene=row
        previous=None
        if scene>1 and engine=="mac_wan":
            prev=c.execute("SELECT id FROM generations WHERE studio_run_id=%s AND scene_no=%s AND engine=%s AND status='downloaded'",(rid,scene-1,engine)).fetchone()
            if not prev:raise RuntimeError("Missing preceding scene")
            previous=prev[0]
        c.execute("UPDATE generations SET status='local_running',updated_at=now() WHERE id=%s",(gid,))
    def heartbeat():
        with psycopg.connect() as c:
            if not c.execute("UPDATE generations SET updated_at=now() WHERE id=%s AND status='local_running'",(gid,)).rowcount:raise RuntimeError("Scene no longer running")
    try:
        if engine=="mac_wan":
            import mac_motion
            mac_motion.make_clip(gid,prompt,duration,previous,heartbeat)
        else:make_clip(gid,prompt,duration)
        state,error="downloaded",None
    except Exception as exc:
        state,error="failed","Yerel motor: "+type(exc).__name__
        print(error, str(exc)[:200] if isinstance(exc,(RuntimeError,TimeoutError)) else "",flush=True)
    with psycopg.connect() as c:
        c.execute("UPDATE generations SET status=%s,error=%s,updated_at=now() WHERE id=%s AND status='local_running'",(state,error,gid))
    return True

if __name__=="__main__":
    while True:
        try:worked=tick()
        except Exception as exc:print("Local engine:",type(exc).__name__,flush=True);worked=False
        time.sleep(2 if worked else 10)
