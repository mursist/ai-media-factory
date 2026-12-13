"""Offline draft narration using eSpeak NG, no cloned voices."""
import argparse,subprocess,os,sys,tempfile
from pathlib import Path
def main():
    p=argparse.ArgumentParser()
    p.add_argument("text_file")
    p.add_argument("output")
    p.add_argument("--language",choices=["en-us","en-gb","tr"],default="en-us")
    a=p.parse_args()
    text=Path(a.text_file).read_text(encoding="utf-8")
    if not 1<=len(text)<=12000: raise ValueError("Narration size invalid")
    output=Path(a.output)
    if output.exists(): raise FileExistsError(output)
    if os.name=="nt":
        subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command","& {  $inputFile=$env:AF_VOICE_INPUT; $outputFile=$env:AF_VOICE_OUTPUT; $culture=$env:AF_VOICE_CULTURE; Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; try { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet,[System.Speech.Synthesis.VoiceAge]::NotSet,0,[Globalization.CultureInfo]::GetCultureInfo($culture)); $s.SetOutputToWaveFile($outputFile); $s.Speak([IO.File]::ReadAllText($inputFile)) } finally { $s.Dispose() } }"],env={**os.environ,"AF_VOICE_INPUT":str(Path(a.text_file).resolve()),"AF_VOICE_OUTPUT":str(output.resolve()),"AF_VOICE_CULTURE":"tr-TR" if a.language=="tr" else "en-US"},check=True,timeout=120)
        return
    if sys.platform=="darwin":
        with tempfile.TemporaryDirectory() as tmp:
            aiff=Path(tmp)/"voice.aiff"
            voices=subprocess.run(["say","-v","?"],capture_output=True,text=True,check=True,timeout=15).stdout
            preferred={"en-us":"Samantha","en-gb":"Daniel","tr":"Yelda"}[a.language]
            args=["say","-r","150","-o",str(aiff),"-f",str(Path(a.text_file).resolve())]
            if any(line.startswith(preferred+" ") for line in voices.splitlines()):args+=["-v",preferred]
            subprocess.run(args,check=True,timeout=90)
            subprocess.run(["ffmpeg","-nostdin","-v","error","-i",str(aiff),"-c:a","pcm_s16le",str(output.resolve())],check=True,timeout=30)
        return
    subprocess.run(["espeak-ng","-v",a.language,"-s","150","-w",str(output),"--stdin"],input=text.encode("utf-8"),check=True,timeout=90)
if __name__=="__main__": main()
