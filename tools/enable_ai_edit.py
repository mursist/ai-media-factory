"""Set optional OpenAI vision key without printing it."""
import getpass,os,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
p=ROOT/".env"
if not p.is_file():raise SystemExit("Factory setup required")
if input("OpenAI API requests may cost money separately from ChatGPT. Type ENABLE: ").strip()!="ENABLE":raise SystemExit("Cancelled")
key=getpass.getpass("OpenAI API key (hidden): ").strip()
if not key.startswith("sk-") or not all(x.isalnum() or x in "-_" for x in key):raise SystemExit("Unexpected key format")
lines=[l for l in p.read_text(encoding="utf-8-sig").splitlines() if l.split("=",1)[0] not in ("OPENAI_EDIT_API_KEY","OPENAI_EDIT_MODEL")]
lines.extend(("OPENAI_EDIT_API_KEY="+key,"OPENAI_EDIT_MODEL=gpt-4.1-mini"))
fd,tmp=tempfile.mkstemp(prefix=".env.",dir=ROOT)
try:
    with os.fdopen(fd,"w",encoding="utf-8") as f:f.write("\n".join(lines)+"\n")
    os.replace(tmp,p)
finally:Path(tmp).unlink(missing_ok=True)
print("AI montage configured. Restart the factory; select AI analysis on montage approval. No API call was made.")
