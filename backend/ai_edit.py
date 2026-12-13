"""Optional OpenAI vision edit planner. Samples actual clips, validates a bounded EDL.
The model cannot execute commands, reorder scenes, buy credits or publish.
"""
import base64,json,math,os,subprocess,urllib.request,tempfile
from pathlib import Path
from urllib.request import ProxyHandler,HTTPRedirectHandler,build_opener,Request

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise RuntimeError("Redirect blocked")

def command(args):
    return subprocess.run(args,capture_output=True,check=True,timeout=90).stdout

def plan_and_trim(clips,root):
    key=os.getenv("OPENAI_EDIT_API_KEY","")
    model=os.getenv("OPENAI_EDIT_MODEL","gpt-4.1-mini")
    if not key:raise RuntimeError("AI edit key missing")
    if not 1<=len(clips)<=8:raise ValueError("Scene count")
    durations=[]
    content=[{"type":"text","text":"Review sampled frames of an original AI-generated vertical Short. Scenes are in narrative order. Identify obvious distortions, blur, and weak action. Samples do not establish motion or audio quality. Keep scene order. Return JSON only: {\"scenes\":[{\"scene\":1,\"trim_start\":0.0,\"trim_end\":0.0,\"note\":\"short observation\"}],\"review_required\":true,\"summary\":\"short Turkish observation\"}. Each trim is seconds removed from that edge, 0 to 0.75; keep at least 3.5 seconds of each clip. Do not invent unseen details, guarantees, rights or metrics. If unsure, trim zero and flag manual review."}]
    with tempfile.TemporaryDirectory() as td:
        for i,path in enumerate(clips,1):
            raw=command(["ffprobe","-v","error","-show_entries","format=duration","-of","json",str(path)])
            d=float(json.loads(raw)["format"]["duration"])
            if not math.isfinite(d) or not 3.5<=d<=10.5:raise ValueError("Unexpected clip duration")
            durations.append(d)
            for j,at in enumerate((0.1,d*0.5,max(0.1,d-0.2))):
                frame=Path(td)/f"{i}-{j}.jpg"
                command(["ffmpeg","-nostdin","-v","error","-ss",str(at),"-i",str(path),"-frames:v","1","-vf","scale=360:-2","-q:v","4",str(frame)])
                content.append({"type":"text","text":f"Scene {i}, timestamp {at:.2f}s, duration {d:.2f}s"})
                content.append({"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+base64.b64encode(frame.read_bytes()).decode(),"detail":"low"}})
    payload={"model":model,"messages":[{"role":"user","content":content}],"response_format":{"type":"json_object"},"max_completion_tokens":1500}
    req=Request("https://api.openai.com/v1/chat/completions",data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=120) as r:
        raw=r.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("Oversize edit response")
    answer=json.loads(json.loads(raw)["choices"][0]["message"]["content"])
    decisions=answer["scenes"]
    if not isinstance(decisions,list) or len(decisions)!=len(clips):raise ValueError("EDL count")
    cleaned=[]
    for i,(v,d) in enumerate(zip(decisions,durations),1):
        if type(v.get("scene")) is not int or v["scene"]!=i:raise ValueError("EDL order")
        a,b=v["trim_start"],v["trim_end"]
        if any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=0.75 for x in (a,b)) or d-a-b<3.5:raise ValueError("EDL trim")
        cleaned.append({"scene":i,"trim_start":a,"trim_end":b,"note":str(v.get("note",""))[:300]})
    (root/"ai-edit.json").write_text(json.dumps({"scenes":cleaned,"summary":str(answer.get("summary",""))[:800],"review_required":True,"model":model},ensure_ascii=False,indent=2),encoding="utf-8")
    out=[]
    for path,d,v in zip(clips,durations,cleaned):
        a,b=v["trim_start"],v["trim_end"]
        if a==b==0:out.append(path);continue
        target=root/f"edit-{v['scene']}.mp4"
        command(["ffmpeg","-nostdin","-v","error","-ss",str(a),"-i",str(path),"-t",str(d-a-b),"-map","0:v:0","-map","0:a:0?","-c:v","libx264","-crf","18","-c:a","aac",str(target)])
        out.append(str(target))
    return out
