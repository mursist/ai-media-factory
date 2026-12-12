"""One-command assembly from reviewed source clips and narration. No publishing."""
import argparse,json,subprocess,sys
from pathlib import Path
from media import assemble
from captions import transcribe

def build(manifest):
    data=json.loads(Path(manifest).read_text(encoding="utf-8"))
    if data.get("reviewed") is not True: raise ValueError("Review source materials first")
    root=Path(data["output_dir"]).resolve()
    root.mkdir(parents=True,exist_ok=False)
    voice=None; captions=None
    if data.get("narration"):
        voice=root/"voice.wav"
        subprocess.run([sys.executable,str(Path(__file__).with_name("voice.py")),data["narration"],str(voice),"--language",data.get("voice_language","en-us")],check=True,timeout=120)
        if data.get("transcribe") is True:
            captions=root/"captions.srt"
            transcribe(voice,captions,data.get("language","en"))
    assemble(data["clips"],root/"final.mp4",voice,captions)
    (root/"review.json").write_text(json.dumps({"state":"awaiting_review","publication_enabled":False,"video":"final.mp4","captions":bool(captions)},indent=2),encoding="utf-8")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("manifest");a=p.parse_args();build(a.manifest)
