"""Budget-capped, owner-approved Higgsfield scene batch. Never auto-resubmits."""
import argparse,hashlib,json,os,re
from decimal import Decimal
from pathlib import Path
from higgsfield_bridge import cli

def estimate(value):
    if not isinstance(value,dict) or type(value.get("credits")) not in (int,float):
        raise ValueError("Unknown provider quote schema; inspect CLI and stop")
    cost=Decimal(str(value["credits"]))
    if not cost.is_finite() or cost<=0: raise ValueError("Invalid cost")
    return cost

def parameters(scene):
    if not isinstance(scene["prompt"],str) or not 1<=len(scene["prompt"])<=4000: raise ValueError("Invalid prompt")
    model=scene["model"]
    if model not in {"seedance_2_5","seedance_2_0","kling3_0"}: raise ValueError("Model not allowlisted")
    if type(scene["duration"]) is not int or not 5<=scene["duration"]<=10: raise ValueError("Duration 5–10 seconds")
    return [model,"--prompt",scene["prompt"],"--duration",str(scene["duration"]),"--aspect_ratio","9:16"]

def write_new(p,record):
    with p.open("x",encoding="utf-8") as f:
        json.dump(record,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())

def replace(p,record):
    tmp=p.with_suffix(".tmp")
    write_new(tmp,record);tmp.replace(p)

def main():
    p=argparse.ArgumentParser();p.add_argument("action",choices=["quote","submit","status"]);p.add_argument("--plan",required=True);p.add_argument("--journal",required=True)
    a=p.parse_args();root=Path(a.journal)
    raw=Path(a.plan).read_bytes();plan=json.loads(raw)
    if plan.get("reviewed") is not True: raise ValueError("Review all scenes first")
    scenes=plan["scenes"]
    if not 1<=len(scenes)<=5: raise ValueError("1–5 scenes allowed")
    args=[parameters(s) for s in scenes]
    if a.action=="status":
        record=json.loads((root/"batch.json").read_text(encoding="utf-8"))
        if record["plan_sha256"]!=hashlib.sha256(raw).hexdigest(): raise ValueError("Plan changed")
        for f in sorted(root.glob("scene-*.json")):
            row=json.loads(f.read_text(encoding="utf-8"))
            if row["state"]!="submitted": print(f.name,"unknown; reconcile manually");continue
            result=row["result"]
            ids=result if isinstance(result,list) else [result]
            for job in ids:
                jid=job if isinstance(job,str) else job.get("id") or job.get("job_id")
                if not isinstance(jid,str) or not re.fullmatch(r"[0-9a-fA-F-]{36}",jid): print(f.name,"unrecognized job ID");continue
                print(f.name,json.dumps(cli(["generate","get",jid]),ensure_ascii=False))
        return
    quotes=[estimate(cli(["generate","cost",*params])) for params in args]
    total=sum(quotes,Decimal(0))
    ceiling=Decimal(str(plan["max_credits"]))
    if not ceiling.is_finite() or ceiling<=0: raise ValueError("Invalid budget")
    print("Per scene:",[str(c) for c in quotes],"total:",total,"limit:",ceiling)
    if a.action=="quote":return
    if total>ceiling or os.getenv("HIGGSFIELD_ALLOW_SUBMIT")!="true":raise SystemExit("Budget exceeded or submission disabled")
    if input(f"Submit all {len(args)} reviewed scenes with quoted total {total} credits? Type APPROVE: ")!="APPROVE":return
    root.mkdir(parents=True,exist_ok=False)
    write_new(root/"batch.json",{"plan_sha256":hashlib.sha256(raw).hexdigest(),"quoted_total":str(total),"max_credits":str(ceiling)})
    spent=Decimal(0)
    for i,params in enumerate(args,1):
        cost=estimate(cli(["generate","cost",*params]))
        if cost>quotes[i-1] or spent+cost>ceiling:raise RuntimeError("Price changed; stop batch and reconcile")
        f=root/f"scene-{i:02}.json"
        write_new(f,{"state":"submission_unknown","quote":str(cost)})
        result=cli(["generate","create",*params])
        replace(f,{"state":"submitted","quote":str(cost),"result":result})
        spent+=cost
    print("Batch submitted. Use status with the same plan and journal. No automatic retries.")
if __name__=="__main__":main()
