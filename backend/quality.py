"""Local media QC. No model call, no external transfer, no automatic publication."""
import json,math,re,subprocess
from pathlib import Path

def run(args,timeout=120):
    return subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,text=True,check=True,timeout=timeout)

def assess(path,studio=False):
    data=json.loads(run(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)]).stdout)
    video=next((s for s in data["streams"] if s["codec_type"]=="video"),{})
    audio=next((s for s in data["streams"] if s["codec_type"]=="audio"),{})
    duration=float(data["format"]["duration"])
    w,h=video.get("width",0),video.get("height",0)
    errors=[];warnings=[]
    if not math.isfinite(duration) or duration<=0:errors.append("Video süresi geçersiz")
    if studio and not 13.5<=duration<=22:errors.append("20 saniyelik planın çıktı süresi beklenen aralıkta değil")
    if studio and (w!=720 or h!=1280):errors.append("720 × 1280 dikey çıktı gerekli")
    if video.get("codec_name")!="h264":errors.append("H.264 video gerekli")
    if not audio:warnings.append("Ses kanalı yok; sessizlik amaçlı mı kontrol edin")
    result=run(["ffmpeg","-nostdin","-hide_banner","-v","info","-i",str(path),"-map","0:v:0","-vf","blackdetect=d=0.35:pix_th=0.10,freezedetect=n=-50dB:d=0.8","-an","-f","null","-"])
    blacks=[float(x) for x in re.findall(r"black_duration:([0-9.]+)",result.stderr)]
    freezes=[float(x) for x in re.findall(r"freeze_duration: ([0-9.]+)",result.stderr)]
    if blacks and sum(blacks)>duration*.25:errors.append("Videonun önemli bölümü siyah")
    elif blacks:warnings.append("Siyah kare bölümleri bulundu")
    if freezes or "freeze_start:" in result.stderr:warnings.append("Olası donuk görüntü; sahneleri izleyin")
    mean=None;peak=None
    if audio:
        log=run(["ffmpeg","-nostdin","-hide_banner","-i",str(path),"-map","0:a:0","-af","volumedetect","-vn","-f","null","-"]).stderr
        for k in ("mean_volume","max_volume"):
            v=re.search(k+r": (-?[0-9.]+) dB",log)
            if v:
                if k=="mean_volume":mean=float(v.group(1))
                else:peak=float(v.group(1))
        if mean is not None and mean<-48:warnings.append("Ses çok düşük veya sessiz")
        if peak is not None and peak>=-0.1:warnings.append("Ses tepeleri yüksek; dinleyerek kontrol edin")
    return {"version":1,"duration":round(duration,3),"width":w,"height":h,"audio":bool(audio),"mean_db":mean,"peak_db":peak,"errors":errors,"warnings":warnings,"scope":"Teknik kontrol; karakter, hikâye, telif ve ses içeriği insan incelemesi gerektirir."}

def save(path,report):
    Path(path).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
