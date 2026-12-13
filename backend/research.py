"""Read-only YouTube niche research, one search and one statistics request."""
import argparse, datetime, json, os, re, statistics, urllib.request, urllib.parse
from pathlib import Path

def request(endpoint, params, key):
    # Use header rather than putting credentials into URL.
    req=urllib.request.Request("https://www.googleapis.com/youtube/v3/"+endpoint+"?"+urllib.parse.urlencode(params),headers={"X-Goog-Api-Key":key,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=30) as r: return json.load(r)

def channel_baselines(rows,key,now):
    """Independent recent uploads baseline, inspired by YouTube Agent Skill yt-viral.
    Compare age-normalized short-video views, not channel size; descriptive only.
    """
    channels=list(dict.fromkeys(v["channel_id"] for v in sorted(rows,key=lambda v:v.get("views") or 0,reverse=True) if v.get("channel_id")))[:6]
    if not channels:return
    try:
        data=request("channels",{"part":"contentDetails","id":",".join(channels)},key).get("items",[])
        for ch in data:
            try:
                uploads=ch["contentDetails"]["relatedPlaylists"]["uploads"]
                items=request("playlistItems",{"part":"contentDetails","playlistId":uploads,"maxResults":30},key).get("items",[])
                ids=[i["contentDetails"]["videoId"] for i in items if i.get("contentDetails",{}).get("videoId")]
                if not ids:continue
                videos=request("videos",{"part":"snippet,statistics,contentDetails","id":",".join(ids)},key).get("items",[])
                refs=[]
                for v in videos:
                    m=re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?",v["contentDetails"]["duration"])
                    if not m or not 1<=int(m.group(1) or 0)*60+int(m.group(2) or 0)<=60:continue
                    age=(now-datetime.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z","+00:00"))).total_seconds()/86400
                    if 1<=age<=90 and "viewCount" in v["statistics"]:
                        refs.append((v["id"],int(v["statistics"]["viewCount"])/age))
                for row in rows:
                    if row.get("channel_id")!=ch["id"] or row.get("average_views_per_day") is None:continue
                    vals=[value for vid,value in refs if vid!=row["id"]]
                    if len(vals)>=4:
                        baseline=statistics.median(vals)
                        if baseline>0:
                            row.update(channel_baseline_n=len(vals),channel_median_daily_views=round(baseline,1),relative_daily_views=round(row["average_views_per_day"]/baseline,2))
            except Exception:continue
    except Exception:return

def research(query,region="US",related=None):
    key=os.getenv("YOUTUBE_DATA_API_KEY","")
    if not key: raise RuntimeError("YouTube Data API key missing")
    now=datetime.datetime.now(datetime.timezone.utc)
    since=(now-datetime.timedelta(days=30)).isoformat().replace("+00:00","Z")
    queries=list(dict.fromkeys([query]+list(related or [])))[:3]
    ids=[]
    for phrase in queries:
        result=request("search",{"part":"snippet","q":phrase,"type":"video","order":"viewCount","publishedAfter":since,"maxResults":15,"regionCode":region,"videoDuration":"short"},key)
        ids.extend(i["id"]["videoId"] for i in result.get("items",[]) if i.get("id",{}).get("videoId"))
    ids=list(dict.fromkeys(ids))[:45]
    videos=request("videos",{"part":"snippet,statistics,contentDetails","id":",".join(ids)},key).get("items",[]) if ids else []
    rows=[]
    for v in videos:
        duration=v.get("contentDetails",{}).get("duration","")
        m=re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?",duration)
        if not m or not 1<=int(m.group(1) or 0)*60+int(m.group(2) or 0)<=60:continue
        s=v["snippet"]; stats=v.get("statistics",{})
        views=int(stats["viewCount"]) if "viewCount" in stats else None
        age=max(1/24,(now-datetime.datetime.fromisoformat(s["publishedAt"].replace("Z","+00:00"))).total_seconds()/86400)
        rows.append({"id":v["id"],"url":"https://www.youtube.com/watch?v="+v["id"],"title":s["title"],"channel":s["channelTitle"],"channel_id":s.get("channelId"),"published":s["publishedAt"],"views":views,"average_views_per_day":round(views/age) if views is not None else None,"duration":v.get("contentDetails",{}).get("duration")})
    if os.getenv("AF_LOCAL_BACKEND")=="cloud":channel_baselines(rows,key,now)
    rows.sort(key=lambda v:v["average_views_per_day"] or 0,reverse=True)
    return {"query":query,"queries":queries,"region":region,"retrieved_at":now.isoformat(),"method":"Recent search ordered by views; videos up to 60 seconds, not verified Shorts. Average since publication, not current velocity or market-wide ranking.","videos":rows}

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("query"); p.add_argument("output"); p.add_argument("--region",default="US")
    a=p.parse_args()
    with Path(a.output).open("x",encoding="utf-8") as f: json.dump(research(a.query,a.region),f,ensure_ascii=False,indent=2)
