"""Higgsfield CLI preflight and explicit, one-shot submission. Run on host."""
import argparse,json,subprocess,hashlib,os
from pathlib import Path
from decimal import Decimal

def cli(args):
    p=subprocess.run(["higgsfield",*args,"--json"],capture_output=True,text=True,encoding="utf-8",timeout=120)
    if p.returncode: raise RuntimeError("Higgsfield CLI failed; verify authentication, do not retry unknown submissions")
    return json.loads(p.stdout)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["quote","submit","status"])
    p.add_argument("--prompt-file")
    p.add_argument("--journal",required=True)
    p.add_argument("--max-credits",type=Decimal)
    p.add_argument("--job-id")
    a=p.parse_args()
    journal=Path(a.journal)
    if a.action=="status":
        if not a.job_id: raise ValueError("Job ID required")
        import uuid
        print(json.dumps(cli(["generate","get",str(uuid.UUID(a.job_id))]),ensure_ascii=False))
        return
    prompt=Path(a.prompt_file).read_text(encoding="utf-8").strip()
    if not 1<=len(prompt)<=5000: raise ValueError("Invalid prompt length")
    params=["seedance_2_5","--prompt",prompt,"--duration","5","--aspect_ratio","9:16"]
    quote=cli(["generate","cost",*params])
    print("Exact parameters quote:",json.dumps(quote,ensure_ascii=False))
    if a.action=="quote": return
    if os.getenv("HIGGSFIELD_ALLOW_SUBMIT")!="true": raise SystemExit("Submission disabled")
    # Fail closed unless exact numerical quote has a recognized schema.
    if not isinstance(quote,dict) or type(quote.get("credits")) not in (int,float):
        raise SystemExit("Unrecognized cost schema; submission blocked")
    cost=Decimal(str(quote["credits"]))
    if a.max_credits is None or not cost.is_finite() or not a.max_credits.is_finite() or not 0<cost<=a.max_credits:
        raise SystemExit("Cost exceeds approval or is invalid")
    if input(f"Spend up to {a.max_credits} credits? Type APPROVE: ")!="APPROVE": return
    # Reserve a unique local record before calling provider. Never auto-resubmit.
    journal.parent.mkdir(parents=True,exist_ok=True)
    with journal.open("x",encoding="utf-8") as f:
        json.dump({"state":"submission_unknown","quote":quote,"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest()},f)
        f.flush()
        os.fsync(f.fileno())
    result=cli(["generate","create",*params])
    tmp=journal.with_suffix(journal.suffix+".tmp")
    tmp.write_text(json.dumps({"state":"submitted","result":result},ensure_ascii=False),encoding="utf-8")
    tmp.replace(journal)
    print("Submission recorded. Poll existing job IDs; do not resubmit.")
if __name__=="__main__": main()
