"""Offline draft narration using eSpeak NG, no cloned voices."""
import argparse,subprocess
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
    subprocess.run(["espeak-ng","-v",a.language,"-s","150","-w",str(output),"--stdin"],input=text.encode("utf-8"),check=True,timeout=90)
if __name__=="__main__": main()
