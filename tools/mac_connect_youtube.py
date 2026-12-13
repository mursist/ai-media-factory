"""Connect the four actual channels on macOS, with explicit browser consent.
No upload is made. Existing unrelated databases and credentials are untouched.
"""
import argparse,fcntl,os,re,sys,tempfile
from pathlib import Path
import psycopg
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from youtube_channel import SCOPES,store
from host_bridge import config,ROOT

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--client",required=True)
    p.add_argument("--channel",help="Connect only this exact channel name; omit for all four")
    p.add_argument("--publish",action="store_true",help="Request additional video-update permission for separately approved public release")
    a=p.parse_args()
    if sys.platform!="darwin":raise SystemExit("macOS only")
    client=Path(a.client).expanduser().resolve(strict=True)
    os.umask(0o077)
    lock=(ROOT/"native.lock").open("a+b")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit("Stop the factory before connecting channels")
    cfg=config()
    if (cfg.get("PGHOST"),cfg.get("PGDATABASE"),cfg.get("PGUSER"))!=("127.0.0.1","ai_media_factory_mac","ai_media_factory_mac"):raise SystemExit("Expected Mac database")
    args=dict(host=cfg["PGHOST"],port=cfg.get("PGPORT","5432"),dbname=cfg["PGDATABASE"],user=cfg["PGUSER"],password=cfg["PGPASSWORD"])
    with psycopg.connect(**args) as c:
        rows=c.execute("SELECT id,name,external_channel_id FROM channels WHERE platform='YouTube' ORDER BY name").fetchall()
    if len(rows)!=4:raise SystemExit("Expected exactly four YouTube channels")
    if a.channel:
        rows=[row for row in rows if row[1].casefold()==a.channel.casefold()]
        if len(rows)!=1:raise SystemExit("Unknown channel name")
    folder=ROOT/"secrets"/"youtube";folder.mkdir(parents=True,exist_ok=True)
    scopes=SCOPES+["https://www.googleapis.com/auth/youtube.force-ssl"] if a.publish else SCOPES
    if a.publish:print("Additional video-update permission requested. No video will be published by this tool.")
    for pk,name,old_id in rows:
        print("Select this channel in the Google browser window:",name)
        creds=InstalledAppFlow.from_client_secrets_file(str(client),scopes).run_local_server(port=0,access_type="offline",prompt="consent")
        if not creds.refresh_token:raise SystemExit("Refresh token missing")
        if a.publish and creds.granted_scopes is not None and "https://www.googleapis.com/auth/youtube.force-ssl" not in creds.granted_scopes:raise SystemExit("Public update permission was not granted")
        yt=build("youtube","v3",credentials=creds,cache_discovery=False)
        items=yt.channels().list(part="id,snippet",mine=True,maxResults=50).execute().get("items",[])
        if len(items)!=1:raise SystemExit("Expected a single authorized channel")
        ch=items[0];cid=ch["id"]
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",cid) or ch["snippet"]["title"].strip().casefold()!=name.strip().casefold() or (old_id and old_id!=cid):
            raise SystemExit("Wrong channel selected; no token saved for that channel")
        with psycopg.connect(**args) as c:
            if c.execute("SELECT 1 FROM channels WHERE id<>%s AND external_channel_id=%s",(pk,cid)).fetchone():raise SystemExit("Channel already mapped")
            store(folder/(cid+".json"),creds.to_json())
            c.execute("UPDATE channels SET external_channel_id=%s WHERE id=%s",(cid,pk))
        print("Verified:",name)
    updates={"YOUTUBE_BRIDGE_ENABLED":"true","YOUTUBE_TOKEN_DIR":folder.as_posix()}
    if a.publish:updates["YOUTUBE_PUBLIC_ENABLED"]="true"
    env=ROOT/".env"
    lines=[l for l in env.read_text(encoding="utf-8-sig").splitlines() if l.split("=",1)[0] not in updates]
    lines.extend(k+"="+v for k,v in updates.items())
    fd,tmp=tempfile.mkstemp(prefix=".env.",dir=ROOT)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:f.write("\n".join(lines)+"\n")
        os.replace(tmp,env)
    finally:Path(tmp).unlink(missing_ok=True)
    print(f"{len(rows)} channel(s) verified. Private upload bridge enabled; no video uploaded.")
if __name__=="__main__":main()
