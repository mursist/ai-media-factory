"""Read-only YouTube niche research, one search and one statistics request."""
import argparse, datetime, json, os, re, urllib.request, urllib.parse
from pathlib import Path

def request(endpoint, params, key):
    # Use header rather than putting credentials into URL.
    req=urllib.request.Request("https://www.googleapis.com/youtube/v3/"+endpoint+"?"+urllib.parse.urlencode(params),headers={"X-Goog-Api-Key":key,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=30) as r: return json.load(r)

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
        rows.append({"id":v["id"],"url":"https://www.youtube.com/watch?v="+v["id"],"title":s["title"],"channel":s["channelTitle"],"published":s["publishedAt"],"views":views,"average_views_per_day":round(views/age) if views is not None else None,"duration":v.get("contentDetails",{}).get("duration")})
    rows.sort(key=lambda v:v["average_views_per_day"] or 0,reverse=True)
    return {"query":query,"queries":queries,"region":region,"retrieved_at":now.isoformat(),"method":"Recent search ordered by views; videos up to 60 seconds, not verified Shorts. Average since publication, not current velocity or market-wide ranking.","videos":rows}

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("query"); p.add_argument("output"); p.add_argument("--region",default="US")
    a=p.parse_args()
    with Path(a.output).open("x",encoding="utf-8") as f: json.dump(research(a.query,a.region),f,ensure_ascii=False,indent=2)
