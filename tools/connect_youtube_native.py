"""Authorize the saved YouTube channel identities one by one, without uploads."""
import os,re,subprocess,sys
from pathlib import Path
import psycopg
from youtube_channel import SCOPES
ROOT=Path(__file__).resolve().parents[1]
def main():
    cfg={}
    for line in (ROOT/".env").read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k,v=line.split("=",1);cfg[k.strip()]=v.strip()
    if cfg.get("PGHOST")!="127.0.0.1":raise SystemExit("Native localhost configuration required")
    secret_dir=ROOT/"secrets"/"youtube"
    client=ROOT/"secrets"/"youtube-client.json"
    if not client.is_file():raise SystemExit("Save Desktop OAuth JSON as secrets/youtube-client.json")
    with psycopg.connect(host=cfg["PGHOST"],port=cfg.get("PGPORT","5432"),dbname=cfg["PGDATABASE"],user=cfg["PGUSER"],password=cfg["PGPASSWORD"]) as c:
        rows=c.execute("SELECT name,external_channel_id FROM channels WHERE platform='YouTube' ORDER BY name").fetchall()
    if not rows:raise SystemExit("No YouTube channel records")
    for name,cid in rows:
        if not cid or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",cid):
            print("Missing channel identity:",name);continue
        print("\nNext channel:",name,"—",cid,flush=True)
        if input("Press ENTER to authorize, or type SKIP: ").strip().upper()=="SKIP":continue
        p=subprocess.run([sys.executable,str(ROOT/"tools"/"youtube_channel.py"),"authorize","--channel-id",cid,"--client",str(client),"--secret-dir",str(secret_dir)])
        if p.returncode:print("Not authorized:",name,"; select the exact channel and rerun.")
    print("\nAuthorization complete for successful channels only. Uploads remain disabled. Do not share OAuth JSON or token files.")
    print("Token folder:",secret_dir)
if __name__=="__main__":main()
