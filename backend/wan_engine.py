"""Native Wan2.2 TI2V 5B video generation. No cloud nodes, no paid calls.
Graph adapted from the official ComfyUI 5B template (see docs/wan).
"""
import os,time,uuid,hashlib,subprocess,shutil
from pathlib import Path
from urllib.parse import urlencode
from local_engine import request,ROOT

FILES={"UNETLoader":("unet_name","wan2.2_ti2v_5B_fp16.safetensors"),
       "CLIPLoader":("clip_name","umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
       "VAELoader":("vae_name","wan2.2_vae.safetensors")}
_checked=0
_ready=False

def ready():
    global _checked,_ready
    if not os.getenv("AF_COMFY_INPUT"):return False
    if time.monotonic()-_checked<15:return _ready
    _checked=time.monotonic()
    try:
        for node,(field,name) in FILES.items():
            info=request("/object_info/"+node,timeout=2)
            if name not in info[node]["input"]["required"][field][0]:
                _ready=False
                return False
        for node in ("Wan22ImageToVideoLatent","CreateVideo","SaveVideo"):
            if node not in request("/object_info/"+node,timeout=2):
                _ready=False
                return False
        _ready=True
    except Exception:_ready=False
    return _ready

def graph(prompt,seed,prefix,reference=None):
    def n(kind,**kw):return {"class_type":kind,"inputs":kw}
    g={
      "1":n("UNETLoader",unet_name=FILES["UNETLoader"][1],weight_dtype="default"),
      "2":n("CLIPLoader",clip_name=FILES["CLIPLoader"][1],type="wan",device="default"),
      "3":n("VAELoader",vae_name=FILES["VAELoader"][1]),
      "4":n("ModelSamplingSD3",model=["1",0],shift=8.0),
      "5":n("CLIPTextEncode",clip=["2",0],text=prompt+" Continuous visible physical action, stable subject, cinematic natural movement, coherent environment, no abrupt scene changes."),
      "6":n("CLIPTextEncode",clip=["2",0],text="static photo, slideshow, only zoom, frozen subjects, flicker, abrupt cuts, morphing, warped anatomy, duplicate objects, text, watermark, low quality"),
      "7":n("Wan22ImageToVideoLatent",vae=["3",0],width=416,height=736,length=81,batch_size=1),
      "8":n("KSampler",model=["4",0],positive=["5",0],negative=["6",0],latent_image=["7",0],seed=seed,steps=20,cfg=5.0,sampler_name="uni_pc",scheduler="simple",denoise=1.0),
      "9":n("VAEDecode",samples=["8",0],vae=["3",0]),
      "10":n("CreateVideo",images=["9",0],fps=16.0),
      "11":n("SaveVideo",video=["10",0],filename_prefix=prefix,format="mp4",codec="auto")
    }
    if reference:
        g["12"]=n("LoadImage",image=reference)
        g["7"]["inputs"]["start_image"]=["12",0]
    return g

def make_clip(gid,prompt,duration,previous=None):
    if duration!=5 or not 30<=len(prompt)<=3500:raise ValueError("Invalid motion scene")
    if not ready():raise RuntimeError("Wan model not ready")
    gid=uuid.UUID(gid).hex
    folder=ROOT/"generated";folder.mkdir(parents=True,exist_ok=True)
    out=folder/(gid+".mp4")
    if out.exists():raise FileExistsError("Existing clip requires review")
    ref=None
    if previous:
        prev=folder/(uuid.UUID(previous).hex+".mp4")
        if not prev.is_file():raise FileNotFoundError("Previous scene missing")
        ref="factory_wan_"+gid+".png"
        target=Path(os.environ["AF_COMFY_INPUT"])/ref
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():raise FileExistsError("Reference already exists")
        subprocess.run(["ffmpeg","-nostdin","-v","error","-sseof","-0.12","-i",str(prev),"-frames:v","1",str(target)],check=True,timeout=60)
    prefix="factory_wan_"+gid
    seed=int(hashlib.sha256(gid.encode()).hexdigest()[:12],16)
    pid=str(uuid.UUID(request("/prompt",{"prompt":graph(prompt,seed,prefix,ref),"client_id":gid})["prompt_id"]))
    print("Wan job",gid,"Comfy prompt",pid,flush=True)
    deadline=time.monotonic()+7200
    while time.monotonic()<deadline:
        h=request("/history/"+pid).get(pid)
        if h:
            if h.get("status",{}).get("status_str")=="error":
                raise RuntimeError("Wan ComfyUI generation failed; see GPU console")
            if not h.get("status",{}).get("completed"):time.sleep(5);continue
            node=h.get("outputs",{}).get("11",{})
            results=[v for seq in node.values() if isinstance(seq,list) for v in seq if isinstance(v,dict) and v.get("type")=="output" and str(v.get("filename","")).startswith(prefix) and str(v["filename"]).endswith(".mp4")]
            if len(results)!=1:raise RuntimeError("Expected one generated MP4")
            im=results[0]
            raw=request("/view?"+urlencode({k:im.get(k,"") for k in ("filename","subfolder","type")}),binary=True,timeout=60)
            if len(raw)<12 or raw[4:8]!=b"ftyp":raise ValueError("Invalid MP4")
            tmp=folder/(gid+".source.mp4")
            with tmp.open("xb") as f:f.write(raw)
            part=folder/(gid+".part.mp4")
            try:
                subprocess.run(["ffmpeg","-nostdin","-v","error","-i",str(tmp),"-t","5","-vf","scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30","-an","-c:v","libx264","-crf","18","-pix_fmt","yuv420p","-movflags","+faststart",str(part)],check=True,timeout=240)
                out=part.rename(out)
            finally:part.unlink(missing_ok=True)
            return out
        time.sleep(5)
    raise TimeoutError("Wan timed out; inspect ComfyUI queue before retry")
