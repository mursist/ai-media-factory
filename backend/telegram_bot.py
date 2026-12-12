"""Private Telegram bot: status and text queue pause only. No spend or publication."""
import os,time,json,urllib.request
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
        if text=="/status":
            paused=conn.execute("SELECT paused FROM factory_settings WHERE id=1").fetchone()[0]
            counts=dict(conn.execute("SELECT status,count(*) FROM jobs GROUP BY status").fetchall())
            return f"Kuyruk: {'duraklatıldı' if paused else 'açık'}\nBekleyen: {counts.get('queued',0)}\nÇalışan: {counts.get('running',0)}\nTamamlanan: {counts.get('completed',0)}\nHata: {counts.get('failed',0)}"
        return "/status: durum\n/pause: yeni metin görevlerini durdur\nBaşlatma, harcama ve yayın için yönetim panelini kullanın."

def main():
    token=os.getenv("TELEGRAM_BOT_TOKEN","")
    owner=os.getenv("TELEGRAM_OWNER_ID","")
    if not token or not owner.isdecimal(): raise SystemExit("Telegram owner/token not configured")
    offset=0
    while True:
        try:
            for u in api(token,"getUpdates",{"offset":offset,"timeout":25,"allowed_updates":["message"]}):
                offset=u["update_id"]+1
                m=u.get("message",{})
                if m.get("chat",{}).get("type")!="private" or str(m.get("from",{}).get("id"))!=owner: continue
                api(token,"sendMessage",{"chat_id":m["chat"]["id"],"text":command(m.get("text","").strip())})
        except Exception as exc:
            print("Telegram:",type(exc).__name__,flush=True)
            time.sleep(10)
if __name__=="__main__": main()
