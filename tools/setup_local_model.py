"""Fetch the official SDXL weights after ComfyUI portable is extracted. No paid APIs."""
import hashlib,os,sys,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HOME=Path(os.getenv("AF_COMFYUI_HOME",str(ROOT.parent/"ComfyUI_windows_portable")))
URL="https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors"
SHA="31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b"
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main():
    if not (HOME/"python_embeded"/"python.exe").is_file() or not (HOME/"ComfyUI"/"main.py").is_file():
        raise SystemExit("Extract official ComfyUI portable into "+str(HOME)+" first.")
    folder=HOME/"ComfyUI"/"models"/"checkpoints"
    folder.mkdir(parents=True,exist_ok=True)
    model=folder/"sd_xl_base_1.0.safetensors"
    if model.exists():
        if digest(model)!=SHA:raise SystemExit("Existing SDXL file checksum mismatch; no overwrite.")
    else:
        import shutil
        if shutil.disk_usage(folder).free<12*1024**3:raise SystemExit("At least 12 GiB free disk required for model.")
        part=model.with_suffix(".part")
        print("Downloading official SDXL weights (6.94 GB). Review the model license at the official model page.",flush=True)
        if input("Type DOWNLOAD to accept the download and continue: ").strip()!="DOWNLOAD":raise SystemExit("Cancelled.")
        subprocess.run(["curl.exe","--fail","--location","--retry","3","--continue-at","-","--output",str(part),URL],check=True)
        if digest(part)!=SHA:raise SystemExit("Checksum mismatch; delete the partial file and retry.")
        part.replace(model)
    print("SDXL SHA256 verified. Run native_start.py to launch the local engine.")
if __name__=="__main__":main()
