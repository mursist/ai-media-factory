"""Owner-authorized YouTube helper. Uploads private only; no unattended public publishing."""
import argparse,json,os,re
from pathlib import Path
from datetime import date,timedelta
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES=["https://www.googleapis.com/auth/youtube.readonly","https://www.googleapis.com/auth/youtube.upload","https://www.googleapis.com/auth/yt-analytics.readonly","https://www.googleapis.com/auth/yt-analytics-monetary.readonly"]
def store(path,content):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f: f.write(content)
    tmp.replace(path)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["authorize","stats","private-upload"])
    p.add_argument("--channel-id",required=True)
    p.add_argument("--client",required=True)
    p.add_argument("--secret-dir",required=True)
    p.add_argument("--manifest")
    p.add_argument("--journal")
    a=p.parse_args()
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",a.channel_id): raise ValueError("Expected YouTube UC channel ID")
    path=Path(a.secret_dir)/ (a.channel_id+".json")
    if a.action=="authorize":
        c=InstalledAppFlow.from_client_secrets_file(a.client,SCOPES).run_local_server(port=0)
    else:
        c=Credentials.from_authorized_user_file(str(path),SCOPES)
        if c.expired and c.refresh_token: c.refresh(Request())
        if not c.valid: raise RuntimeError("Reauthorize channel")
    yt=build("youtube","v3",credentials=c,cache_discovery=False)
    items=yt.channels().list(part="id,snippet,statistics",mine=True,maxResults=50).execute().get("items",[])
    if len(items)!=1 or items[0]["id"]!=a.channel_id: raise RuntimeError("Wrong channel selected; no upload performed")
    store(path,c.to_json())
    if a.action=="authorize": print("Verified channel:",items[0]["snippet"]["title"]); return
    if a.action=="stats":
        print(json.dumps({"channel":items[0]["snippet"]["title"],"statistics":items[0]["statistics"]},ensure_ascii=False))
        ya=build("youtubeAnalytics","v2",credentials=c,cache_discovery=False)
        end=date.today()-timedelta(days=2)
        for metrics in ("views,estimatedMinutesWatched,subscribersGained","estimatedRevenue"):
            try:
                report=ya.reports().query(ids="channel==MINE",startDate=str(end-timedelta(days=29)),endDate=str(end),metrics=metrics,currency="USD").execute()
                print(json.dumps({"metrics":metrics,"report":report},ensure_ascii=False))
            except Exception as exc:
                print(metrics,"unavailable:",type(exc).__name__)
        return
    m=json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    if type(m.get("made_for_kids")) is not bool or type(m.get("synthetic_media")) is not bool: raise ValueError("Explicit audience and synthetic flags required")
    if m.get("channel_id")!=a.channel_id: raise ValueError("Manifest channel mismatch")
    video=Path(m["video"]).resolve(strict=True)
    body={"snippet":{"title":m["title"],"description":m["description"],"categoryId":"22"},"status":{"privacyStatus":"private","selfDeclaredMadeForKids":m["made_for_kids"],"containsSyntheticMedia":m["synthetic_media"]}}
    print(json.dumps(body,ensure_ascii=False))
    if input("Upload PRIVATE to verified channel "+a.channel_id+"? Type APPROVE: ")!="APPROVE": return
    j=Path(a.journal)
    j.parent.mkdir(parents=True,exist_ok=True)
    with j.open("x",encoding="utf-8") as f:
        json.dump({"state":"submission_unknown","channel_id":a.channel_id},f)
        f.flush()
        os.fsync(f.fileno())
    request=yt.videos().insert(part="snippet,status",body=body,media_body=MediaFileUpload(str(video),mimetype="video/mp4",resumable=True,chunksize=8*1024*1024))
    response=None
    while response is None:
        _,response=request.next_chunk(num_retries=0)
    store(j,json.dumps({"state":"private_uploaded","video_id":response["id"],"channel_id":a.channel_id}))
    print("Private video ID:",response["id"])
if __name__=="__main__": main()
