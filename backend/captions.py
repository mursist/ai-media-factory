"""Generate SRT from actual speech timestamps using the configured Groq account."""
import argparse, json, math, os, urllib.request, uuid
from pathlib import Path

def timestamp(seconds):
    n=round(float(seconds)*1000)
    if n<0: raise ValueError("Negative timestamp")
    h,n=divmod(n,3600000); m,n=divmod(n,60000); s,ms=divmod(n,1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def to_srt(segments):
    rows=[]
    for item in segments:
        start,end=float(item["start"]),float(item["end"])
        if not math.isfinite(start) or not math.isfinite(end) or start<0 or end<=start: continue
        text=" ".join(str(item.get("text","")).split())
        if text: rows.append((start,end,text))
    rows.sort()
    return "\n".join(f"{i}\n{timestamp(s)} --> {timestamp(e)}\n{t}\n" for i,(s,e,t) in enumerate(rows,1))

def transcribe(audio,output,language="en"):
    key=os.environ.get("LLM_API_KEY","")
    if not key: raise RuntimeError("Groq key missing")
    audio=Path(audio).resolve(strict=True); output=Path(output)
    if output.exists(): raise FileExistsError(output)
    if audio.stat().st_size>24*1024*1024: raise ValueError("Audio exceeds 24 MiB")
    boundary=uuid.uuid4().hex
    data=[]
    for k,v in {"model":"whisper-large-v3-turbo","response_format":"verbose_json","timestamp_granularities[]":"segment","language":language}.items():
        data.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    data.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio{audio.suffix}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),audio.read_bytes(),f"\r\n--{boundary}--\r\n".encode()])
    req=urllib.request.Request("https://api.groq.com/openai/v1/audio/transcriptions",data=b"".join(data),headers={"Authorization":"Bearer "+key,"Content-Type":"multipart/form-data; boundary="+boundary})
    with urllib.request.urlopen(req,timeout=120) as r: result=json.load(r)
    srt=to_srt(result.get("segments",[]))
    if not srt: raise RuntimeError("No speech timestamps returned")
    with output.open("x",encoding="utf-8") as f: f.write(srt)

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("audio"); p.add_argument("output"); p.add_argument("--language",choices=["en","tr"],default="en")
    a=p.parse_args(); transcribe(a.audio,a.output,a.language)
