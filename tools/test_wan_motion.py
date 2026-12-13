"""One-scene motion benchmark on the existing loopback ComfyUI. No cloud or upload."""
import argparse,json,sys,time,uuid,subprocess,secrets
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from local_engine import request

UNET="wan2.2_ti2v_5B_fp16.safetensors"
CLIP="umt5_xxl_fp8_e4m3fn_scaled.safetensors"
VAE="wan2.2_vae.safetensors"
PRESETS={
"wildhaven":"Photorealistic cinematic close medium shot of an adult cabin builder in a dark green jacket, brown work gloves and tan trousers, already in the center of the frame from the very first frame, holding a rough horizontal pine log just above two stacked logs of an unfinished low cabin wall. He immediately lowers the log into place with both hands; its weight settles visibly onto the wall, a little sawdust falls, and he adjusts it firmly with his gloves. The action is visible and completes within the shot. No finished cabin, no roof yet. Mossy woodland clearing, warm morning side light, natural wood texture, steady camera, realistic movement, single continuous shot.",
"tinyforge":"Macro cinematic miniature workshop. Three tiny adult workers in blue overalls push a giant yellow pencil into a miniature wooden conveyor cradle, visibly moving the pencil together. Satisfying coordinated action, realistic miniature scale, warm studio light, steady camera.",
"pebble":"Original gentle pastel 3D cartoon. A small orange fox and a small cream rabbit roll a colorful ball toward each other in a sunny meadow, then smile. Consistent characters, simple joyful action, soft lighting, no text.",
"littletale":"Cinematic fictional short film. An elderly man in a gray sweater unfolds a letter by a rainy window, his expression slowly changes from sadness to a gentle smile. Close-up, subtle natural motion, steady framing, warm interior light."
}
def graph(prompt,seed,prefix,width=384,height=640,length=81):
    def n(kind,**inputs):return {"class_type":kind,"inputs":inputs}
    return {"1":n("UNETLoader",unet_name=UNET,weight_dtype="default"),
    "2":n("CLIPLoader",clip_name=CLIP,type="wan",device="default"),
    "3":n("VAELoader",vae_name=VAE),
    "4":n("ModelSamplingSD3",model=["1",0],shift=8),
    "5":n("CLIPTextEncode",clip=["2",0],text=prompt),
    "6":n("CLIPTextEncode",clip=["2",0],text="still image, static subjects, morphing, inconsistent characters, flicker, jump cut, deformed anatomy, watermark, text, blurry"),
    "7":n("Wan22ImageToVideoLatent",vae=["3",0],width=width,height=height,length=length,batch_size=1),
    "8":n("KSampler",model=["4",0],positive=["5",0],negative=["6",0],latent_image=["7",0],seed=seed,steps=20,cfg=5.0,sampler_name="uni_pc",scheduler="simple",denoise=1.0),
    "9":n("VAEDecode",samples=["8",0],vae=["3",0]),
    "10":n("CreateVideo",images=["9",0],fps=24),
    "11":n("SaveVideo",video=["10",0],filename_prefix=prefix,format="auto",codec="auto")}
def main():
    p=argparse.ArgumentParser();p.add_argument("--channel",choices=PRESETS,default="wildhaven");p.add_argument("--seed",type=int);p.add_argument("--seconds",type=int,choices=(3,5),default=3);p.add_argument("--portrait",action="store_true",help="432x768, more GPU memory than the verified pilot");args=p.parse_args()
    for kind,field,value in [("UNETLoader","unet_name",UNET),("CLIPLoader","clip_name",CLIP),("VAELoader","vae_name",VAE)]:
        info=request("/object_info/"+kind)
        if value not in info[kind]["input"]["required"][field][0]:raise SystemExit("Model unavailable: "+value)
    for kind in ("Wan22ImageToVideoLatent","CreateVideo","SaveVideo"):
        if kind not in request("/object_info/"+kind):raise SystemExit("Missing native ComfyUI node: "+kind)
    q=request("/queue")
    if q.get("queue_running") or q.get("queue_pending"):raise SystemExit("ComfyUI already busy. Finish the existing run first.")
    uid=uuid.uuid4().hex;prefix="factory_motion_"+uid
    seed=args.seed if args.seed is not None else secrets.randbits(32)
    if not 0<=seed<2**64:raise SystemExit("Invalid seed")
    width,height=(432,768) if args.portrait else (384,640)
    length=121 if args.seconds==5 else 81
    print(f"Seed={seed} | {width}x{height} | {length} frames | 24 fps",flush=True)
    job=request("/prompt",{"prompt":graph(PRESETS[args.channel],seed,prefix,width,height,length),"client_id":uid})
    pid=str(uuid.UUID(job["prompt_id"]));print("Local Wan job:",pid,flush=True)
    deadline=time.monotonic()+5400
    while time.monotonic()<deadline:
        h=request("/history/"+pid).get(pid)
        if h:
            if h.get("status",{}).get("status_str")=="error":
                print(json.dumps(h.get("status",{}),ensure_ascii=False)[:4000])
                raise SystemExit("Wan generation failed; no paid fallback.")
            if not h.get("status",{}).get("completed"):time.sleep(5);continue
            outputs=h.get("outputs",{}).get("11",{})
            files=[v for group in outputs.values() if isinstance(group,list) for v in group if isinstance(v,dict) and v.get("type")=="output" and v.get("filename","").startswith(prefix)]
            if len(files)!=1:raise SystemExit("Unexpected video output; inspect ComfyUI history.")
            from urllib.parse import urlencode
            raw=request("/view?"+urlencode({k:files[0].get(k,"") for k in ("filename","subfolder","type")}),binary=True,timeout=120)
            folder=ROOT/"media"/"motion-tests";folder.mkdir(parents=True,exist_ok=True)
            dest=folder/(args.channel+"-"+uid+".mp4")
            with dest.open("xb") as f:f.write(raw)
            subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=width,height,codec_type","-of","json",str(dest)],check=True)
            print("Motion demo:",dest)
            return
        time.sleep(10)
    raise SystemExit("Test timed out; inspect ComfyUI queue. Do not submit again blindly.")
if __name__=="__main__":main()
