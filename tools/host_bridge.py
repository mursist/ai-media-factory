"""Windows host bridge, using the owner's already-authorized CLI. No shell execution."""
import os,sys,json,time,base64,hashlib,hmac,subprocess,shutil,uuid
from pathlib import Path
from decimal import Decimal
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.parse import urlencode,urlsplit

ROOT=Path(__file__).resolve().parents[1]
BASE="http://127.0.0.1:8000"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError("Redirect blocked")
HTTP=build_opener(ProxyHandler({}),NoRedirect())

def config():
    d={}
    for line in (ROOT/".env").read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k,v=line.split("=",1);d[k.strip()]=v.strip()
    if d.get("AF_FLOW_HANDOFF")=="true" or os.getenv("AF_FLOW_HANDOFF")=="true":
        d["HIGGSFIELD_BRIDGE_ENABLED"]="false"
        d["YOUTUBE_PUBLIC_ENABLED"]="false"
    return d

def call(path,data,form=False):
    c=config();pw=c["ADMIN_PASSWORD"]
    data={**data,"token":hmac.new(pw.encode(),b"media-factory-csrf",hashlib.sha256).hexdigest()}
    headers={"Authorization":"Basic "+base64.b64encode((c["ADMIN_USER"]+":"+pw).encode()).decode(),"Content-Type":"application/x-www-form-urlencoded" if form else "application/json"}
    req=Request(BASE+path,data=urlencode(data).encode() if form else json.dumps(data).encode(),headers=headers)
    with HTTP.open(req,timeout=25) as r:return json.load(r)

def cli_prefix():
    exe=shutil.which("higgsfield.exe")
    if exe:return [exe]
    if os.name!="nt":
        exe=shutil.which("higgsfield")
        if exe:return [exe]
    node=shutil.which("node.exe") or shutil.which("node")
    # Resolve npm's installed package directly, not a cmd shim with untrusted prompt arguments.
    package=Path(os.environ.get("APPDATA",""))/"npm"/"node_modules"/"@higgsfield"/"cli"
    meta=json.loads((package/"package.json").read_text(encoding="utf-8"))
    entry=meta["bin"];entry=entry["higgsfield"] if isinstance(entry,dict) else entry
    script=(package/entry).resolve(strict=True)
    if not script.is_relative_to(package.resolve()):raise RuntimeError("Invalid CLI entrypoint")
    if script.suffix.lower()==".exe":return [str(script)]
    if not node or script.suffix.lower() not in (".js",".cjs",".mjs",""):raise RuntimeError("CLI entrypoint unsupported")
    return [node,str(script)]

def cli(*args):
    p=subprocess.run([*cli_prefix(),*args,"--json"],stdin=subprocess.DEVNULL,capture_output=True,encoding="utf-8",timeout=120,check=True)
    return json.loads(p.stdout)

def cost(value):
    if not isinstance(value,dict) or type(value.get("credits")) not in (int,float):raise ValueError("Unknown cost schema")
    x=Decimal(str(value["credits"]))
    if not x.is_finite() or x<=0:raise ValueError("Invalid cost")
    return x

def job_id(result):
    if isinstance(result,list):
        if len(result)!=1:raise ValueError("Unexpected job count")
        result=result[0]
    if isinstance(result,dict):result=result.get("id") or result.get("job_id")
    return str(uuid.UUID(result))

def download(url,rid):
    u=urlsplit(url)
    allowed={"d8j0ntlcm91z4.cloudfront.net"}
    # Only explicitly trusted provider CDN hosts, no redirects.
    if u.scheme!="https" or u.hostname not in allowed or u.username or u.password or u.port not in (None,443):raise ValueError("Unrecognized media CDN")
    rid=uuid.UUID(rid).hex
    root=ROOT/"media"/"generated";root.mkdir(parents=True,exist_ok=True)
    dest=root/(rid+".mp4")
    if dest.exists():return
    tmp=root/(rid+".part")
    try:
        with HTTP.open(Request(url,headers={"Accept":"video/mp4,application/octet-stream"}),timeout=60) as r,tmp.open("wb") as f:
            count=0
            while True:
                b=r.read(1024*1024)
                if not b:break
                count+=len(b)
                if count>200*1024*1024:raise ValueError("Media too large")
                f.write(b)
        if count<1024:raise ValueError("Empty media")
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)

def process(j):
    rid=j["id"];action=j["action"];data={"id":rid,"action":action}
    model=j.get("model","seedance_2_5")
    if model=="seedance_2_5":params=[model,"--mode","t2v","--resolution","720p"]
    elif model=="wan3_0":params=[model,"--resolution","720p","--generate_audio","true"]
    else:
        call("/bridge/report",{**data,"result":"failed"})
        return
    params+=["--prompt",j["prompt"],"--duration",str(j["duration"]),"--aspect_ratio","9:16"]
    try:
        if action=="quoting":
            data.update(result="quoted",cost=str(cost(cli("generate","cost",*params))))
        elif action=="submitting":
            # Continuity: extract a frame from the preceding completed original clip.
            # A reference is uploaded by the official CLI only after owner approval.
            import tempfile
            with tempfile.TemporaryDirectory(prefix="factory-frame-") as td:
                try:
                    if j.get("previous_scene"):
                        if model!="wan3_0":raise ValueError("Continuity model mismatch")
                        previous=ROOT/"media"/"generated"/(uuid.UUID(j["previous_scene"]).hex+".mp4")
                        if not previous.is_file():raise FileNotFoundError("Previous scene")
                        image=Path(td)/"start.png"
                        subprocess.run(["ffmpeg","-nostdin","-v","error","-sseof","-0.15","-i",str(previous),"-frames:v","1",str(image)],check=True,timeout=45,capture_output=True)
                        if not image.is_file() or image.stat().st_size<1024:raise ValueError("Missing continuation frame")
                        params+=["--start-image",str(image)]
                    actual=cost(cli("generate","cost",*params))
                except Exception as exc:
                    print("Pre-submit reference/quote:",type(exc).__name__,flush=True)
                    data.update(result="price_changed")
                else:
                    # A changed price or unsupported reference stops; never silently fall back.
                    if actual>Decimal(j["cost"]):data.update(result="price_changed")
                    else:data.update(result="submitted",job_id=job_id(cli("generate","create",*params)))
        elif action=="polling":
            v=cli("generate","get",j["job_id"])
            if isinstance(v,list):
                if len(v)!=1:raise ValueError("Unexpected status response")
                v=v[0]
            st=v.get("status")
            if st=="completed":
                url=v.get("result_url") or (v.get("results") or {}).get("rawUrl")
                download(url,rid);data.update(result="ready")
            elif st in ("failed","canceled","cancelled","nsfw","ip_detected"):data.update(result="failed")
            else:data.update(result="pending")
    except Exception as exc:
        print("Bridge",action,type(exc).__name__,flush=True)
        data.update(result="unknown" if action=="submitting" else "failed")
    # If reporting fails, the API lease expires safely. Never replay a paid action.
    call("/bridge/report",data)

def upload_private(j):
    # OAuth files are local to this Windows user. Validate channel and video hash again.
    status="failed";remote=None
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request as GoogleRequest
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        from youtube_channel import SCOPES,store
        cid=j["channel_id"]
        secret_dir=config().get("YOUTUBE_TOKEN_DIR","")
        if not secret_dir:raise ValueError("YouTube token directory not configured")
        p=Path(secret_dir)/(cid+".json")
        c=Credentials.from_authorized_user_file(str(p))
        if c.expired and c.refresh_token:c.refresh(GoogleRequest())
        if not c.valid:raise ValueError("OAuth expired")
        yt=build("youtube","v3",credentials=c,cache_discovery=False)
        items=yt.channels().list(part="id",mine=True,maxResults=50).execute().get("items",[])
        if len(items)!=1 or items[0]["id"]!=cid:raise ValueError("Wrong channel")
        store(p,c.to_json())
        rid=uuid.UUID(j["render_id"]).hex
        file=ROOT/"media"/"renders"/rid/"final.mp4"
        with file.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
        if digest!=j["digest"]:raise ValueError("Approved video changed")
        body={"snippet":{"title":j["title"],"description":j["description"],"categoryId":"22"},"status":{"privacyStatus":"private","selfDeclaredMadeForKids":j["made_for_kids"],"containsSyntheticMedia":j["synthetic_media"]}}
        status="unknown"
        req=yt.videos().insert(part="snippet,status",body=body,media_body=MediaFileUpload(str(file),mimetype="video/mp4",resumable=True,chunksize=8*1024*1024))
        response=None
        while response is None:_,response=req.next_chunk(num_retries=0)
        remote=response["id"];status="private_uploaded"
    except Exception as exc:print("YouTube:",type(exc).__name__,flush=True)
    call("/publication-bridge/report",{"id":j["id"],"status":status,"remote_id":remote})

def release_video(j):
    """Update only the explicitly approved existing private video. Never retry uncertain writes."""
    state="failed";error=None
    try:
        from datetime import datetime,timezone,timedelta
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request as GoogleRequest
        from googleapiclient.discovery import build
        from youtube_channel import store
        import re
        cid=j["channel_id"];vid=j["remote_id"]
        if config().get("YOUTUBE_PUBLIC_ENABLED")!="true" or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",cid) or not re.fullmatch(r"[A-Za-z0-9_-]{11}",vid):raise ValueError("Release disabled or invalid identity")
        p=Path(config()["YOUTUBE_TOKEN_DIR"])/(cid+".json")
        c=Credentials.from_authorized_user_file(str(p))
        if not c.has_scopes(["https://www.googleapis.com/auth/youtube.force-ssl"]):raise ValueError("Additional OAuth permission missing")
        if c.expired and c.refresh_token:c.refresh(GoogleRequest())
        if not c.valid:raise ValueError("OAuth expired")
        yt=build("youtube","v3",credentials=c,cache_discovery=False)
        items=yt.channels().list(part="id",mine=True,maxResults=50).execute().get("items",[])
        if len(items)!=1 or items[0]["id"]!=cid:raise ValueError("Wrong channel")
        store(p,c.to_json())
        rows=yt.videos().list(part="snippet,status",id=vid).execute().get("items",[])
        if len(rows)!=1 or rows[0]["snippet"]["channelId"]!=cid:raise ValueError("Wrong video")
        old=rows[0]["status"]
        if old.get("privacyStatus")!="private" or old.get("publishAt") or old.get("uploadStatus")!="processed":raise ValueError("Video not processed, already scheduled or no longer private")
        status={k:old[k] for k in ("license","embeddable","publicStatsViewable") if k in old}
        status.update(selfDeclaredMadeForKids=j["made_for_kids"],containsSyntheticMedia=j["synthetic_media"],privacyStatus="public")
        if j.get("release_at"):
            at=datetime.fromisoformat(j["release_at"])
            if at<datetime.now(timezone.utc)+timedelta(minutes=5):raise ValueError("Schedule expired")
            status.update(privacyStatus="private",publishAt=at.astimezone(timezone.utc).isoformat().replace("+00:00","Z"))
        state="unknown"
        result=yt.videos().update(part="status",body={"id":vid,"status":status}).execute(num_retries=0)
        returned=result.get("status",{})
        if returned.get("privacyStatus")=="public" and not j.get("release_at"):state="public"
        elif returned.get("privacyStatus")=="private" and j.get("release_at") and returned.get("publishAt"):
            if abs((datetime.fromisoformat(returned["publishAt"].replace("Z","+00:00"))-at).total_seconds())<2:state="scheduled"
        if state=="unknown":error="Provider response requires Studio verification"
    except Exception as exc:
        error=type(exc).__name__
        print("YouTube release:",error,flush=True)
    call("/release-bridge/report",{"id":j["id"],"status":state,"error":error})

def refresh_metrics(j):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request as GoogleRequest
    from googleapiclient.discovery import build
    from youtube_channel import SCOPES,store
    cid=j["channel_id"]
    secret_dir=config().get("YOUTUBE_TOKEN_DIR","")
    if not secret_dir:raise ValueError("Token directory missing")
    p=Path(secret_dir)/(cid+".json")
    c=Credentials.from_authorized_user_file(str(p))
    if c.expired and c.refresh_token:c.refresh(GoogleRequest())
    if not c.valid:raise ValueError("OAuth expired")
    yt=build("youtube","v3",credentials=c,cache_discovery=False)
    items=yt.channels().list(part="id",mine=True,maxResults=50).execute().get("items",[])
    if len(items)!=1 or items[0]["id"]!=cid:raise ValueError("Wrong channel")
    store(p,c.to_json())
    videos=yt.videos().list(part="snippet,statistics,status",id=j["remote_id"]).execute().get("items",[])
    if len(videos)!=1 or videos[0]["snippet"]["channelId"]!=cid:raise ValueError("Wrong video")
    v=videos[0];stats=v.get("statistics",{})
    metrics={"privacy":v["status"]["privacyStatus"]}
    for source,target in (("viewCount","views"),("likeCount","likes"),("commentCount","comments")):
        if source in stats:metrics[target]=int(stats[source])
    # Read only owner-authorized per-video Analytics, without guessing absent data.
    if metrics["privacy"]=="public":
        try:
            from datetime import date,timedelta
            end=date.today()-timedelta(days=2)
            start=end-timedelta(days=27)
            names=("estimatedMinutesWatched","averageViewDuration","averageViewPercentage","subscribersGained","subscribersLost")
            analytics=build("youtubeAnalytics","v2",credentials=c,cache_discovery=False)
            report=analytics.reports().query(ids="channel==MINE",startDate=str(start),endDate=str(end),metrics=",".join(names),filters="video=="+j["remote_id"]).execute()
            rows=report.get("rows",[])
            cols=[v["name"] for v in report.get("columnHeaders",[])]
            if len(rows)==1 and len(cols)==len(rows[0]):
                values={k:v for k,v in zip(cols,rows[0]) if k in names and type(v) in (int,float)}
                if values:metrics["analytics"]={"start":str(start),"end":str(end),"values":values}
        except Exception as exc:print("YouTube Analytics:",type(exc).__name__,flush=True)
    call("/metrics-bridge/report",{"id":j["id"],"metrics":metrics})

def main():
    if os.name=="nt":
        import msvcrt
        lock=(ROOT/"bridge.lock").open("a+b");lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
    else:
        import fcntl
        lock=(ROOT/"bridge.lock").open("a+b")
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
    while True:
        try:
            if config().get("HIGGSFIELD_BRIDGE_ENABLED","false").lower()=="true":
                j=call("/bridge/claim",{},True)["job"]
                if j:process(j)
            if config().get("YOUTUBE_BRIDGE_ENABLED","false").lower()=="true":
                j=call("/publication-bridge/claim",{},True)["job"]
                if j:upload_private(j)
                if config().get("YOUTUBE_PUBLIC_ENABLED","false")=="true":
                    j=call("/release-bridge/claim",{},True)["job"]
                    if j:release_video(j)
                j=call("/metrics-bridge/claim",{},True)["job"]
                if j:refresh_metrics(j)
        except Exception as exc:print("Bridge:",type(exc).__name__,flush=True)
        time.sleep(10)
if __name__=="__main__":main()
