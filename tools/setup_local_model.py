"""Fetch the official SDXL weights after ComfyUI portable is extracted. No paid APIs."""
import hashlib,os,sys,subprocess,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HOME=Path(os.getenv("AF_COMFYUI_HOME",str(ROOT.parent/"ComfyUI_windows_portable")))
URL="https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors"
SHA="31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b"
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def install_portable():
    if HOME.exists():raise SystemExit("Existing incomplete ComfyUI directory; inspect without overwriting: "+str(HOME))
    if HOME.name!="ComfyUI_windows_portable":raise SystemExit("For a custom path, extract the official portable package manually.")
    exe=shutil.which("7z.exe")
    if not exe:
        candidate=Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"7-Zip"/"7z.exe"
        if candidate.is_file():exe=str(candidate)
    if not exe:raise SystemExit("7-Zip required. Install: winget install --id 7zip.7zip -e")
    HOME.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(HOME.parent).free<40*1024**3:raise SystemExit("At least 40 GiB free disk recommended for portable setup.")
    archive=HOME.parent/"ComfyUI_windows_portable_nvidia_cu126.7z"
    url="https://github.com/Comfy-Org/ComfyUI/releases/latest/download/ComfyUI_windows_portable_nvidia_cu126.7z"
    print("Official CUDA 12.6 portable build will be downloaded from Comfy-Org; no Windows update or Docker.",flush=True)
    if input("Type INSTALL to download and extract ComfyUI: ").strip()!="INSTALL":raise SystemExit("Cancelled.")
    if not archive.is_file():
        part=archive.with_suffix(".part")
        subprocess.run(["curl.exe","--fail","--location","--retry","3","--continue-at","-","--output",str(part),url],check=True)
        part.replace(archive)
    subprocess.run([exe,"t",str(archive)],check=True)
    subprocess.run([exe,"x",str(archive),"-o"+str(HOME.parent),"-aos"],check=True)
    if not (HOME/"python_embeded"/"python.exe").is_file() or not (HOME/"ComfyUI"/"main.py").is_file():raise SystemExit("Portable layout differs; inspect the extracted folder.")
def main():
    if not (HOME/"python_embeded"/"python.exe").is_file() or not (HOME/"ComfyUI"/"main.py").is_file():
        install_portable()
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
