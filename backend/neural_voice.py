"""Optional English neural narration through Groq. Explicit opt-in; no auto retry."""
import os,json,urllib.request
from pathlib import Path
VOICES={"autumn","diana","hannah","austin","daniel","troy"}
def synthesize(text,output,voice):
    if voice not in VOICES or not 1<=len(text)<=200:raise ValueError("English narration max 200 characters")
    key=os.environ.get("LLM_API_KEY")
    if not key:raise RuntimeError("Groq key missing")
    output=Path(output)
    if output.exists():raise FileExistsError(output)
    req=urllib.request.Request("https://api.groq.com/openai/v1/audio/speech",data=json.dumps({"model":"canopylabs/orpheus-v1-english","input":text,"voice":voice,"response_format":"wav"}).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as r: data=r.read(25*1024*1024+1)
    if len(data)>25*1024*1024 or data[:4]!=b"RIFF" or data[8:12]!=b"WAVE":raise ValueError("Invalid WAV response")
    with output.open("xb") as f:f.write(data)
