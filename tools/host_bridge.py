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
    params=["seedance_2_5","--prompt",j["prompt"],"--duration",str(j["duration"]),"--aspect_ratio","9:16"]
    try:
        if action=="quoting":
            data.update(result="quoted",cost=str(cost(cli("generate","cost",*params))))
        elif action=="submitting":
            # Requote, then submit once; any transport failure is unknown, never retried.
            if cost(cli("generate","cost",*params))>Decimal(j["cost"]):data.update(result="price_changed")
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

def main():
    if os.name=="nt":
        import msvcrt
        lock=(ROOT/"bridge.lock").open("a+b");lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
    while True:
        try:
            if config().get("HIGGSFIELD_BRIDGE_ENABLED","false").lower()=="true":
                j=call("/bridge/claim",{},True)["job"]
                if j:process(j)
        except Exception as exc:print("Bridge:",type(exc).__name__,flush=True)
        time.sleep(10)
if __name__=="__main__":main()
