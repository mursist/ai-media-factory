"""Opt-in provider adapters. No public posting without an explicit owner confirmation."""
import argparse,json,os,re,urllib.request,urllib.parse
from pathlib import Path

def api(url,token,payload=None,form=False):
    data=None if payload is None else (urllib.parse.urlencode(payload).encode() if form else json.dumps(payload).encode())
    req=urllib.request.Request(url,data=data,headers={"Authorization":"Bearer "+token,"Content-Type":"application/x-www-form-urlencoded" if form else "application/json"})
    with urllib.request.urlopen(req,timeout=60) as r: result=json.load(r)
    if result.get("error") and result["error"].get("code")!="ok": raise RuntimeError("Provider rejected request")
    return result

def reserve(path,record):
    with Path(path).open("x",encoding="utf-8") as f:
        json.dump(record,f);f.flush();os.fsync(f.fileno())

def save(path,record):
    p=Path(path); tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(record,indent=2),encoding="utf-8");tmp.replace(p)

def confirm(msg):
    if input(msg+" Type APPROVE: ")!="APPROVE": raise SystemExit("Cancelled")

def tiktok(a,m):
    token=os.environ["TIKTOK_ACCESS_TOKEN"]
    root="https://open.tiktokapis.com"
    user=api(root+"/v2/user/info/?fields=open_id,display_name",token)["data"]["user"]
    if user["open_id"]!=m["account_id"]: raise ValueError("Wrong TikTok account")
    if a.action=="status":
        record=json.loads(Path(a.journal).read_text())
        if record["account_id"]!=m["account_id"]: raise ValueError("Journal account mismatch")
        print(api(root+"/v2/post/publish/status/fetch/",token,{"publish_id":record["publish_id"]}));return
    path=Path(m["video"]).resolve(strict=True); n=path.stat().st_size
    if path.suffix.lower()!=".mp4" or not 0<n<=64_000_000: raise ValueError("Only MP4 up to 64 MB for this one-chunk adapter")
    confirm("Upload reviewed video to TikTok inbox of "+user["display_name"]+"? This is NOT direct posting.")
    reserve(a.journal,{"state":"init_unknown","account_id":m["account_id"]})
    d=api(root+"/v2/post/publish/inbox/video/init/",token,{"source_info":{"source":"FILE_UPLOAD","video_size":n,"chunk_size":n,"total_chunk_count":1}})["data"]
    save(a.journal,{"state":"upload_unknown","publish_id":d["publish_id"],"account_id":m["account_id"]})
    u=urllib.parse.urlsplit(d["upload_url"])
    if u.scheme!="https" or not (u.hostname=="tiktokapis.com" or (u.hostname or "").endswith(".tiktokapis.com")): raise RuntimeError("Unexpected upload host")
    req=urllib.request.Request(d["upload_url"],data=path.read_bytes(),method="PUT",headers={"Content-Type":"video/mp4","Content-Range":f"bytes 0-{n-1}/{n}"})
    with urllib.request.urlopen(req,timeout=180) as r:
        if r.status!=201: raise RuntimeError("Upload not confirmed")
    save(a.journal,{"state":"uploaded_to_inbox","publish_id":d["publish_id"],"account_id":m["account_id"]})
    print("Upload accepted; finish in TikTok app.")

def instagram(a,m):
    token=os.environ["INSTAGRAM_ACCESS_TOKEN"]
    version=os.environ["INSTAGRAM_GRAPH_VERSION"]
    if not re.fullmatch(r"v[0-9]+\.[0-9]+",version): raise ValueError("Invalid version")
    root="https://graph.instagram.com/"+version
    user=api(root+"/me?fields=user_id,username",token)
    account=str(user["user_id"])
    if account!=str(m["account_id"]) or not account.isdecimal(): raise ValueError("Wrong Instagram account")
    if a.action=="prepare":
        url=urllib.parse.urlsplit(m["video_url"])
        if url.scheme!="https" or not url.hostname or url.username or url.password: raise ValueError("HTTPS media URL required")
        confirm("Create unpublished Reel container for "+user["username"]+"?")
        reserve(a.journal,{"state":"create_unknown","account_id":account})
        d=api(root+"/"+account+"/media",token,{"media_type":"REELS","video_url":m["video_url"],"caption":m["caption"]},True)
        save(a.journal,{"state":"container_created","account_id":account,"container_id":d["id"]})
        print("Container created; not published.");return
    record=json.loads(Path(a.journal).read_text())
    if record["account_id"]!=account: raise ValueError("Journal account mismatch")
    cid=str(record["container_id"])
    if not cid.isdecimal(): raise ValueError("Invalid container")
    status=api(root+"/"+cid+"?fields=status_code",token)
    if a.action=="status": print(status);return
    if record["state"]!="container_created" or status.get("status_code")!="FINISHED": raise ValueError("Container not ready or submission already attempted")
    if os.getenv("INSTAGRAM_ALLOW_PUBLISH")!="true": raise SystemExit("Publishing disabled")
    confirm("PUBLICLY publish the prepared Reel on "+user["username"]+"?")
    save(a.journal,{**record,"state":"publish_unknown"})
    d=api(root+"/"+account+"/media_publish",token,{"creation_id":cid},True)
    save(a.journal,{**record,"state":"published","media_id":d["id"]})
    print("Published media ID:",d["id"])

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("platform",choices=["tiktok","instagram"]);p.add_argument("action",choices=["prepare","status","publish"]);p.add_argument("--manifest",required=True);p.add_argument("--journal",required=True)
    a=p.parse_args();m=json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    if m.get("reviewed") is not True: raise ValueError("Owner review required")
    if a.platform=="tiktok":
        if a.action=="publish": raise ValueError("Direct TikTok publishing not implemented")
        tiktok(a,m)
    else: instagram(a,m)
