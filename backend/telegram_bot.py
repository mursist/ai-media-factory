"""Private Telegram bot: status and text queue pause only. No spend or publication."""
import os,time,json,urllib.request,hashlib,re,uuid
from pathlib import Path
from render_center import inside
import psycopg

def api(token,method,data):
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/"+method,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=35) as r:
        result=json.load(r)
    if not result.get("ok"): raise RuntimeError("Telegram request failed")
    return result["result"]

def command(text):
    with psycopg.connect() as conn:
        if text=="/pause":
            conn.execute("UPDATE factory_settings SET paused=true WHERE id=1")
            return "Yeni metin görevleri duraklatıldı. Devam eden çağrılar tamamlanabilir."
        if text=="/reviews":
            rows=conn.execute("SELECT r.id,c.title,r.sha256 FROM renders r JOIN contents c ON c.id=r.content_id WHERE r.status='ready' ORDER BY r.created_at DESC LIMIT 8").fetchall()
            return "\\n".join(f"{title[:100]}: /video {rid}" for rid,title,digest in rows) or "Onay bekleyen video yok."
        if text.startswith("/approve "):
            parts=text.split()
            if len(parts)!=3 or not re.fullmatch(r"[a-f0-9]{32}",parts[1]) or not re.fullmatch(r"[a-f0-9]{12}",parts[2]):return "Geçersiz onay."
            rid,code=parts[1:]
            row=conn.execute("SELECT sha256 FROM renders WHERE id=%s AND status='ready' FOR UPDATE",(rid,)).fetchone()
            if not row or not row[0].startswith(code):return "Onay kodu veya durum geçersiz."
            p=inside("renders/"+rid+"/final.mp4",{".mp4"})
            with p.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
            if digest!=row[0]:return "Dosya değişti; onaylanmadı."
            conn.execute("UPDATE renders SET status='approved' WHERE id=%s",(rid,))
            return "Yerel video onaylandı. Yayın yapılmadı."
        if text=="/status":
            paused=conn.execute("SELECT paused FROM factory_settings WHERE id=1").fetchone()[0]
            counts=dict(conn.execute("SELECT status,count(*) FROM jobs GROUP BY status").fetchall())
            return f"Kuyruk: {'duraklatıldı' if paused else 'açık'}\nBekleyen: {counts.get('queued',0)}\nÇalışan: {counts.get('running',0)}\nTamamlanan: {counts.get('completed',0)}\nHata: {counts.get('failed',0)}"
        return "/status: durum\n/pause: yeni metin görevlerini durdur\nBaşlatma, harcama ve yayın için yönetim panelini kullanın."

def send_preview(token,chat,rid):
    if not re.fullmatch(r"[a-f0-9]{32}",rid):return "Geçersiz video ID."
    with psycopg.connect() as c:
        row=c.execute("SELECT sha256 FROM renders WHERE id=%s AND status='ready'",(rid,)).fetchone()
    if not row:return "Video onay beklemiyor."
    p=inside("renders/"+rid+"/final.mp4",{".mp4"})
    if p.stat().st_size>45*1024*1024:return "Video Telegram önizlemesi için büyük; panelden izleyin."
    raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=row[0]:return "Dosya değişti."
    boundary=uuid.uuid4().hex
    data=(f'--{boundary}\\r\\nContent-Disposition: form-data; name="chat_id"\\r\\n\\r\\n{chat}\\r\\n--{boundary}\\r\\nContent-Disposition: form-data; name="video"; filename="review.mp4"\\r\\nContent-Type: video/mp4\\r\\n\\r\\n'.encode()+raw+f'\\r\\n--{boundary}--\\r\\n'.encode())
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/sendVideo",data=data,headers={"Content-Type":"multipart/form-data; boundary="+boundary})
    with urllib.request.urlopen(req,timeout=90) as r:
        if not json.load(r).get("ok"):raise RuntimeError("Preview failed")
    return f"Videoyu izledikten sonra yerel onay: /approve {rid} {row[0][:12]} (yayın değildir)."

def notify(token,owner):
    # Durable event key: notification does not expose raw errors, prompts or credentials.
    with psycopg.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS telegram_notified (event_key TEXT PRIMARY KEY, sent_at TIMESTAMPTZ DEFAULT now())")
        rows=c.execute("""SELECT 'job:'||id::text, 'Metin görevi başarısız: #'||id::text FROM jobs WHERE status='failed' AND finished_at>now()-interval '24 hours'
          UNION ALL SELECT 'render:'||id, 'Montaj hatası: '||id FROM renders WHERE status='failed' AND finished_at>now()-interval '24 hours'
          UNION ALL SELECT 'review:'||id, 'Video onay bekliyor. /video '||id FROM renders WHERE status='ready' AND finished_at>now()-interval '24 hours'
          UNION ALL SELECT 'generation:'||id, 'Higgsfield işlemi kontrol edilmeli: '||id FROM generations WHERE status IN ('failed','unknown') AND updated_at>now()-interval '24 hours'
          UNION ALL SELECT 'upload:'||id, 'YouTube yüklemesi kontrol edilmeli: '||id FROM publication_outbox WHERE status IN ('failed','unknown') AND updated_at>now()-interval '24 hours'""").fetchall()
        for key,message in rows[:50]:
            if c.execute("SELECT 1 FROM telegram_notified WHERE event_key=%s",(key,)).fetchone():continue
            api(token,"sendMessage",{"chat_id":owner,"text":message})
            c.execute("INSERT INTO telegram_notified(event_key) VALUES (%s) ON CONFLICT DO NOTHING",(key,))
            c.commit()

def main():
    token=os.getenv("TELEGRAM_BOT_TOKEN","")
    owner=os.getenv("TELEGRAM_OWNER_ID","")
    if not token or not owner.isdecimal(): raise SystemExit("Telegram owner/token not configured")
    offset=0
    last_notify=0
    while True:
        try:
            if time.monotonic()-last_notify>120:
                last_notify=time.monotonic()
                try:notify(token,owner)
                except Exception as exc:print("Telegram notify:",type(exc).__name__,flush=True)
            for u in api(token,"getUpdates",{"offset":offset,"timeout":25,"allowed_updates":["message"]}):
                offset=u["update_id"]+1
                m=u.get("message",{})
                if m.get("chat",{}).get("type")!="private" or str(m.get("from",{}).get("id"))!=owner: continue
                text=m.get("text","").strip()
                reply=send_preview(token,m["chat"]["id"],text.split()[1]) if text.startswith("/video ") and len(text.split())==2 else command(text)
                api(token,"sendMessage",{"chat_id":m["chat"]["id"],"text":reply})
        except Exception as exc:
            print("Telegram:",type(exc).__name__,flush=True)
            time.sleep(10)
if __name__=="__main__": main()
