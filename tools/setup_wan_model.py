"""Download the official Wan2.2 5B model set with revision-specific LFS verification."""
import hashlib,json,os,re,shutil,subprocess
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import quote
ROOT=Path(__file__).resolve().parents[1]
HOME=Path(os.getenv("AF_COMFYUI_HOME",str(ROOT.parent/"ComfyUI_windows_portable")))
REPO22="Comfy-Org/Wan_2.2_ComfyUI_Repackaged"
REPO21="Comfy-Org/Wan_2.1_ComfyUI_repackaged"
FILES=[(REPO22,"diffusion_models","wan2.2_ti2v_5B_fp16.safetensors"),(REPO21,"text_encoders","umt5_xxl_fp8_e4m3fn_scaled.safetensors"),(REPO22,"vae","wan2.2_vae.safetensors")]

def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    if not (HOME/"ComfyUI"/"main.py").is_file():raise SystemExit("Existing ComfyUI portable installation required")
    metadata={}
    tasks=[]
    for repo,folder,name in FILES:
        if repo not in metadata:
            with urlopen("https://huggingface.co/api/models/"+repo+"?blobs=true",timeout=60) as r:metadata[repo]=json.load(r)
        info=metadata[repo]
        revision=info["sha"]
        if not re.fullmatch(r"[0-9a-f]{40}",revision):raise RuntimeError("Invalid revision")
        path="split_files/"+folder+"/"+name
        entry=next(v for v in info["siblings"] if v["rfilename"]==path)
        size=entry["lfs"]["size"];sha=entry["lfs"]["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}",sha) or size<=0:raise RuntimeError("Missing trusted LFS metadata")
        dest=HOME/"ComfyUI"/"models"/folder/name
        if dest.exists():
            if dest.stat().st_size!=size or digest(dest)!=sha:raise SystemExit("Existing file differs; no overwrite: "+str(dest))
            print("Verified existing:",name,flush=True);continue
        tasks.append((dest,size,sha,"https://huggingface.co/"+repo+"/resolve/"+revision+"/"+quote(path,safe="/")))
    need=sum(t[1] for t in tasks)
    print("Total model downloads: %.2f GB"%(need/1e9),flush=True)
    if not tasks:return
    if shutil.disk_usage(HOME).free<need+5*1024**3:raise SystemExit("Not enough free disk space")
    if input("Type DOWNLOAD to install the official Wan models: ").strip()!="DOWNLOAD":raise SystemExit("Cancelled")
    for dest,size,sha,url in tasks:
        dest.parent.mkdir(parents=True,exist_ok=True)
        part=dest.with_name(dest.name+"."+sha[:12]+".part")
        subprocess.run(["curl.exe","--fail","--location","--retry","3","--continue-at","-","--output",str(part),url],check=True)
        if part.stat().st_size!=size or digest(part)!=sha:raise SystemExit("Model verification failed: "+str(part))
        part.replace(dest)
        print("Verified:",dest.name,flush=True)
    print("Wan weights verified. Restart Factory after current work completes.")
if __name__=="__main__":main()
