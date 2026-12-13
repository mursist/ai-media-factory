"""Download the three official Wan 2.2 5B model files; no custom nodes or paid API."""
import hashlib,json,os,shutil,subprocess
from pathlib import Path
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parents[1]
HOME=Path(os.getenv("AF_COMFYUI_HOME",str(ROOT.parent/"ComfyUI_windows_portable")))
FILES=[
("Comfy-Org/Wan_2.2_ComfyUI_Repackaged","diffusion_models","wan2.2_ti2v_5B_fp16.safetensors"),
("Comfy-Org/Wan_2.1_ComfyUI_repackaged","text_encoders","umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
("Comfy-Org/Wan_2.2_ComfyUI_Repackaged","vae","wan2.2_vae.safetensors")]
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main():
    models=HOME/"ComfyUI"/"models"
    if not models.is_dir():raise SystemExit("ComfyUI installation not found.")
    items=[]
    for repo,folder,name in FILES:
        rel=f"split_files/{folder}/{name}"
        with urlopen(f"https://huggingface.co/api/models/{repo}?blobs=true",timeout=45) as r:info=json.load(r)
        meta=next((x for x in info["siblings"] if x["rfilename"]==rel),None)
        if not meta or not meta.get("lfs",{}).get("sha256"):raise SystemExit("Official file metadata unavailable: "+name)
        target=models/folder/name
        items.append((repo,info["sha"],rel,target,meta["lfs"]["sha256"],meta["lfs"]["size"]))
    needed=sum(size for _,_,_,p,_,size in items if not p.exists())
    print(f"Official model downloads: {needed/1e9:.2f} GB; no Higgsfield credits.")
    if shutil.disk_usage(models).free<needed+8*1024**3:raise SystemExit("Insufficient disk space.")
    if needed and input("Type DOWNLOAD to install Wan models: ").strip()!="DOWNLOAD":raise SystemExit("Cancelled")
    for repo,rev,rel,p,sha,size in items:
        p.parent.mkdir(parents=True,exist_ok=True)
        if p.exists():
            if p.stat().st_size!=size or digest(p)!=sha:raise SystemExit("Existing file mismatch, not overwritten: "+str(p))
            continue
        part=p.with_suffix(".part")
        subprocess.run(["curl.exe","--fail","--location","--retry","3","--continue-at","-","--output",str(part),f"https://huggingface.co/{repo}/resolve/{rev}/{rel}"],check=True)
        if part.stat().st_size!=size or digest(part)!=sha:raise SystemExit("Incomplete or invalid download: "+str(part))
        part.replace(p)
    print("Wan models verified. Restart ComfyUI before the motion test.")
if __name__=="__main__":main()
