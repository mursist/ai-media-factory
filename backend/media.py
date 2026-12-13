"""Offline video assembly. Inputs must be local, reviewed media."""
import argparse, json, subprocess, tempfile
from pathlib import Path

def run(args, cwd=None):
    subprocess.run(args,check=True,stdin=subprocess.DEVNULL,timeout=900,cwd=cwd)

def assemble(clips, output, voice=None, captions=None, preserve_audio=False):
    clips=[Path(p).resolve(strict=True) for p in clips]
    if not 1<=len(clips)<=30: raise ValueError("1–30 clips required")
    output=Path(output).resolve()
    if output.exists(): raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        for i,clip in enumerate(clips):
            args=["ffmpeg","-nostdin","-v","error","-i",str(clip)]
            audio=preserve_audio and voice is None
            if audio:
                probe=subprocess.run(["ffprobe","-v","error","-select_streams","a:0","-show_entries","stream=index","-of","csv=p=0",str(clip)],capture_output=True,text=True,check=True,timeout=30)
                if probe.stdout.strip():
                    args+=["-map","0:v:0","-map","0:a:0","-af","apad"]
                else:
                    args+=["-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-map","0:v:0","-map","1:a:0"]
                args+=["-c:a","aac","-ar","48000","-ac","2","-shortest"]
            else:args+=["-map","0:v:0","-an"]
            run(args+["-vf","scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30","-c:v","libx264","-pix_fmt","yuv420p",str(root/f"{i}.mp4")])
        listing=root/"clips.txt"
        listing.write_text("".join(f"file '{i}.mp4'\n" for i in range(len(clips))),encoding="utf-8")
        merged=root/"merged.mp4"
        run(["ffmpeg","-nostdin","-v","error","-f","concat","-safe","1","-i",str(listing),"-c","copy",str(merged)])
        args=["ffmpeg","-nostdin","-v","error","-i",str(merged)]
        if voice:
            args+=["-i",str(Path(voice).resolve(strict=True)),"-map","0:v","-map","1:a:0","-af","apad","-shortest","-c:a","aac"]
        elif preserve_audio:
            args+=["-map","0:v","-map","0:a:0","-c:a","aac"]
        else:
            args+=["-map","0:v","-an"]
        if captions:
            import shutil
            shutil.copyfile(Path(captions).resolve(strict=True),root/"captions.srt")
            # Fixed generated filename; avoid interpolation of arbitrary paths in filter syntax.
            args+=["-vf","subtitles=captions.srt","-c:v","libx264"]
        else:
            args+=["-c:v","copy"]
        staged=root/"final.mp4"
        run(args+["-movflags","+faststart",str(staged)],cwd=root)
        import shutil
        with output.open("xb") as f, staged.open("rb") as src:
            shutil.copyfileobj(src,f)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--manifest",required=True)
    a=p.parse_args()
    data=json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    assemble(data["clips"],data["output"],data.get("voice"),data.get("captions"))
if __name__=="__main__": main()
