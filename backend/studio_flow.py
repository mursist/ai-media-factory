"""Owner-controlled one-click production runs. No automatic paid approval or public publication."""
import os,json,uuid,re,hashlib,statistics,math,ssl,socket,urllib.error
from html import escape
from decimal import Decimal
from fastapi import Depends,Form,HTTPException
from fastapi.responses import RedirectResponse
import psycopg
import planner,generation_center,local_engine
from research import research
from render_center import inside

def cloud_mode():
    return os.getenv("AF_LOCAL_BACKEND")=="cloud"

def migrate(c):
    c.execute("""CREATE TABLE IF NOT EXISTS studio_runs (
      id TEXT PRIMARY KEY, content_id BIGINT NOT NULL REFERENCES contents(id),
      status TEXT NOT NULL DEFAULT 'research_queued', pipeline_id TEXT, plan JSONB,
      potential JSONB, render_id TEXT REFERENCES renders(id), publication_id TEXT,
      error TEXT, created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now())""")
    c.execute("ALTER TABLE studio_runs ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ")
    c.execute("ALTER TABLE studio_runs ADD COLUMN IF NOT EXISTS scheduled_day DATE")
    c.execute("""CREATE TABLE IF NOT EXISTS studio_idea_attempts(channel_id BIGINT REFERENCES channels(id),run_day DATE,status TEXT NOT NULL,reason TEXT,PRIMARY KEY(channel_id,run_day))""")
    c.execute("ALTER TABLE factory_settings ADD COLUMN IF NOT EXISTS studio_auto BOOLEAN NOT NULL DEFAULT false")
    c.execute("ALTER TABLE factory_settings ADD COLUMN IF NOT EXISTS studio_daily INTEGER NOT NULL DEFAULT 1 CHECK(studio_daily BETWEEN 1 AND 2)")
    c.execute("ALTER TABLE factory_settings ADD COLUMN IF NOT EXISTS studio_auto_montage BOOLEAN NOT NULL DEFAULT false")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS studio_run_active ON studio_runs(content_id) WHERE status NOT IN ('failed','rejected','uploaded')")
    c.execute("ALTER TABLE generations ADD COLUMN IF NOT EXISTS studio_run_id TEXT REFERENCES studio_runs(id)")
    c.execute("ALTER TABLE generations ADD COLUMN IF NOT EXISTS scene_no INTEGER")
    c.execute("ALTER TABLE generations ADD COLUMN IF NOT EXISTS engine TEXT NOT NULL DEFAULT 'higgsfield'")
    c.execute("DROP INDEX IF EXISTS generation_active")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS generation_manual_active ON generations(content_id) WHERE studio_run_id IS NULL AND status IN ('quote_queued','quoting','quoted','approved','submitting','submitted','polling','unknown')")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS generation_scene_unique ON generations(studio_run_id,scene_no) WHERE studio_run_id IS NOT NULL")

def plan_from_text(raw):
    """Treat model output as untrusted; accept only bounded, explicitly typed fields."""
    raw=raw.strip()
    if raw.startswith('```'):
        raw=re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$","",raw,flags=re.I).strip()
    data=json.loads(raw)
    if not isinstance(data,dict):raise ValueError("Object required")
    def string(key,maxlen,allow_empty=False):
        v=data.get(key)
        if not isinstance(v,str) or len(v.encode("utf-8"))>maxlen or (not allow_empty and not v.strip()):raise ValueError(key)
        return v.strip()
    title=string("title",100);description=string("description",4000);narration=string("narration",200,True)
    rationale=string("potential",1500)
    scenes=data.get("scenes")
    if not isinstance(scenes,list) or len(scenes)!=4:raise ValueError("Four scenes required")
    clean=[]
    for v in scenes:
        if not isinstance(v,dict) or type(v.get("duration")) is not int or v["duration"]!=5:raise ValueError("Five-second clips required")
        p=v.get("prompt")
        if not isinstance(p,str) or not 30<=len(p.strip())<=3500 or p.lstrip().startswith("-"):raise ValueError("Invalid prompt")
        clean.append({"duration":5,"prompt":p.strip()})
    if len(narration.split())>36:raise ValueError("Narration too long")
    bible=data.get("visual_bible","")
    if not isinstance(bible,str) or len(bible)>650:raise ValueError("Visual bible")
    bible=bible.strip()
    if bible:
        for i,scene in enumerate(clean):
            scene["prompt"]=("Shared visual identity: "+bible+". "+("Continue exactly from the provided previous frame. " if i else "")+scene["prompt"])[:3500]
    return {"title":title,"description":description,"potential":rationale,"narration":narration,"scenes":clean,"visual_bible":bible}

NICHE_QUERIES={
    "@WildHavenBuilds":["forest cabin build shorts","off grid cabin transformation shorts"],
    "@TinyForgeWorlds":["tiny workers giant objects shorts","miniature factory satisfying transformation shorts"],
    "@LittleTaleCinema":["emotional short film twist ending","heartwarming animated short story"],
    "@PebbleAndPipKids":["animal cartoon learn colors short","preschool educational animal animation"]
}
def potential(snapshot):
    videos=snapshot.get("videos",[])
    vals=[v["average_views_per_day"] for v in videos if isinstance(v.get("average_views_per_day"),(int,float))]
    return {"sample":len(videos),"median_views_per_day":round(statistics.median(vals)) if vals else None,"peak_views":max((v.get("views") or 0 for v in videos),default=0),"high_view_examples":sum((v.get("views") or 0)>=100000 for v in videos),"retrieved_at":snapshot.get("retrieved_at"),"method":"Recent YouTube search sample; not a prediction or a probability of virality."}

def fail(c,rid,message):
    c.execute("UPDATE studio_runs SET status='failed',error=%s,updated_at=now() WHERE id=%s",(message,rid))
    # Stop only submissions that have not started; keep any uncertain reservation.
    c.execute("UPDATE generations SET status='cancelled',reserved_at=NULL,updated_at=now() WHERE studio_run_id=%s AND status IN ('quote_queued','quoted','approved','local_planned','local_queued')",(rid,))

def schedule_studio(c):
    """Create only no-video-spend draft runs, one active run per channel; lock shared controls."""
    paused,enabled,limit=c.execute("SELECT paused,studio_auto,studio_daily FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()
    if paused or not enabled or not cloud_mode():return 0
    day=c.execute("SELECT (now() AT TIME ZONE 'Europe/Istanbul')::date").fetchone()[0]
    count=0
    for (chid,) in c.execute("SELECT id FROM channels WHERE platform='YouTube' ORDER BY id LIMIT 4").fetchall():
        if c.execute("SELECT count(*) FROM studio_runs s JOIN contents x ON x.id=s.content_id WHERE x.channel_id=%s AND (s.created_at AT TIME ZONE 'Europe/Istanbul')::date=%s",(chid,day)).fetchone()[0]>=limit:continue
        if c.execute("SELECT 1 FROM studio_runs s JOIN contents x ON x.id=s.content_id WHERE x.channel_id=%s AND s.status NOT IN ('failed','rejected','uploaded')",(chid,)).fetchone():continue
        selected=c.execute("""SELECT x.id FROM contents x WHERE x.channel_id=%s AND x.platform='YouTube' AND x.stage='Fikir'
          AND NOT EXISTS(SELECT 1 FROM studio_runs s WHERE s.content_id=x.id)
          AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.content_id=x.id)
          AND NOT EXISTS(SELECT 1 FROM generations g WHERE g.content_id=x.id)
          ORDER BY x.id LIMIT 1 FOR UPDATE OF x SKIP LOCKED""",(chid,)).fetchone()
        if selected and c.execute("INSERT INTO studio_runs(id,content_id,scheduled_day) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",(uuid.uuid4().hex,selected[0],day)).fetchone():count+=1
    return count

def replenish_studio(run_task):
    """When the opted-in daily planner exhausts ideas, research and propose one new original title per channel/day."""
    if not cloud_mode():return
    with psycopg.connect() as c:
        paused,enabled,limit=c.execute("SELECT paused,studio_auto,studio_daily FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()
        if paused or not enabled:return
        day=c.execute("SELECT (now() AT TIME ZONE 'Europe/Istanbul')::date").fetchone()[0]
        row=c.execute("""SELECT ch.id,ch.name,ch.language,ch.profile FROM channels ch WHERE ch.platform='YouTube' AND ch.profile<>'{}'::jsonb
            AND NOT EXISTS(SELECT 1 FROM studio_idea_attempts a WHERE a.channel_id=ch.id AND a.run_day=%s)
            AND NOT EXISTS(SELECT 1 FROM studio_runs s JOIN contents x ON x.id=s.content_id WHERE x.channel_id=ch.id AND s.status NOT IN ('failed','rejected','uploaded'))
            AND (SELECT count(*) FROM studio_runs s JOIN contents x ON x.id=s.content_id WHERE x.channel_id=ch.id AND (s.created_at AT TIME ZONE 'Europe/Istanbul')::date=%s)<%s
            AND NOT EXISTS(SELECT 1 FROM contents x WHERE x.channel_id=ch.id AND x.stage='Fikir' AND NOT EXISTS(SELECT 1 FROM studio_runs s WHERE s.content_id=x.id) AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.content_id=x.id) AND NOT EXISTS(SELECT 1 FROM generations g WHERE g.content_id=x.id))
            ORDER BY ch.id LIMIT 1""",(day,day,limit)).fetchone()
        if not row:return
        chid,name,language,profile=row
        if not c.execute("INSERT INTO studio_idea_attempts(channel_id,run_day,status) VALUES (%s,%s,'running') ON CONFLICT DO NOTHING RETURNING channel_id",(chid,day)).fetchone():return
        previous=[x[0] for x in c.execute("SELECT title FROM contents WHERE channel_id=%s ORDER BY id DESC LIMIT 30",(chid,)).fetchall()]
    status="failed";reason="No new verified idea"
    try:
        queries=NICHE_QUERIES.get(profile.get("handle"),[])
        if not queries:raise ValueError("Missing channel niche")
        snap=research(queries[0],related=queries[1:])
        if not potential(snap)["high_view_examples"]:raise ValueError("Limited research evidence")
        examples=[{"title":str(v.get("title",""))[:120],"views":v.get("views"),"daily":v.get("average_views_per_day")} for v in snap["videos"][:8]]
        raw=run_task("IDEA",name,"YouTube",language,context={"evidence":examples,"previous_titles":previous},profile=profile)
        result=json.loads(raw.strip())
        title=result.get("title") if isinstance(result,dict) else None
        if not isinstance(title,str) or not 12<=len(title.strip())<=100 or not title.isascii() or any(ord(x)<32 for x in title):raise ValueError("Invalid idea title")
        title=title.strip()
        norm=lambda x:re.sub(r"[^a-z0-9]+","",x.casefold())
        if norm(title) in {norm(x) for x in previous+[v["title"] for v in examples]}:raise ValueError("Repeated title")
        snap["factory_idea_research"]=True
        with psycopg.connect() as c:
            c.execute("SELECT id FROM channels WHERE id=%s FOR UPDATE",(chid,))
            if c.execute("SELECT 1 FROM contents WHERE channel_id=%s AND lower(title)=lower(%s)",(chid,title)).fetchone():raise ValueError("Repeated title")
            c.execute("INSERT INTO contents(title,platform,channel_id,research_snapshot) VALUES (%s,'YouTube',%s,%s::jsonb)",(title,chid,json.dumps(snap,ensure_ascii=False)))
        status="ready";reason=None
    except Exception as exc:
        reason=type(exc).__name__
    with psycopg.connect() as c:
        c.execute("UPDATE studio_idea_attempts SET status=%s,reason=%s WHERE channel_id=%s AND run_day=%s",(status,reason,chid,day))

def tick(run_task):
    replenish_studio(run_task)
    # External requests outside database transaction; interrupted read-only work can be restarted.
    with psycopg.connect() as c:
        c.execute("UPDATE studio_runs SET status='research_queued' WHERE status='researching' AND updated_at<now()-interval '10 minutes'")
        c.execute("UPDATE studio_runs SET status='drafts' WHERE status='planning' AND updated_at<now()-interval '10 minutes'")
        if c.execute("SELECT paused FROM factory_settings WHERE id=1").fetchone()[0]:return
        if os.getenv("AF_N8N_ENABLED")!="true":schedule_studio(c)
        row=c.execute("""SELECT s.id,s.content_id,s.status,s.pipeline_id,x.title,x.platform,coalesce(ch.language,'English'),coalesce(ch.profile,'{}'::jsonb),x.research_snapshot
          FROM studio_runs s JOIN contents x ON x.id=s.content_id LEFT JOIN channels ch ON ch.id=x.channel_id
          WHERE s.status='research_queued' OR (s.status='drafts' AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.pipeline_id=s.pipeline_id AND j.status IN ('queued','running')))
          ORDER BY s.created_at FOR UPDATE OF s SKIP LOCKED LIMIT 1""").fetchone()
        if row:c.execute("UPDATE studio_runs SET status=%s,updated_at=now() WHERE id=%s",("researching" if row[2]=="research_queued" else "planning",row[0]))
    if row:
        rid,cid,state,pid,title,platform,language,profile,snapshot=row
        try:
            if state=="research_queued":
                # Real search evidence; stop rather than fabricate on API failure.
                snap=None
                if isinstance(snapshot,dict) and snapshot.get("factory_idea_research"):
                    from datetime import datetime,timezone,timedelta
                    try:
                        if datetime.now(timezone.utc)-datetime.fromisoformat(snapshot["retrieved_at"])<timedelta(hours=24):snap=snapshot
                    except (KeyError,ValueError,TypeError):pass
                if snap is None:snap=research(title,related=NICHE_QUERIES.get(profile.get("handle"),[]))
                stats=potential(snap)
                with psycopg.connect() as c:
                    c.execute("SELECT id FROM contents WHERE id=%s FOR UPDATE",(cid,))
                    if c.execute("SELECT 1 FROM jobs WHERE content_id=%s AND status IN ('queued','running')",(cid,)).fetchone():raise RuntimeError("Active drafts exist")
                    c.execute("UPDATE contents SET research_snapshot=%s::jsonb,stage='Araştırma' WHERE id=%s",(json.dumps(snap),cid))
                    pid=planner.enqueue(c,cid)
                    c.execute("UPDATE studio_runs SET status='drafts',pipeline_id=%s,potential=%s::jsonb,updated_at=now() WHERE id=%s",(pid,json.dumps(stats),rid))
            else:
                with psycopg.connect() as c:
                    drafts=c.execute("SELECT agent,status,result FROM jobs WHERE pipeline_id=%s ORDER BY id",(pid,)).fetchall()
                if len(drafts)!=8 or any(x[1]!="completed" for x in drafts):raise RuntimeError("Draft chain incomplete")
                context={a:(text or "")[:2400] for a,st,text in drafts}
                context["youtube_research_snapshot"]=json.dumps(snapshot or {},ensure_ascii=False)[:4000]
                plan=plan_from_text(run_task("DIRECTOR",title,platform,language,context=context,profile=profile))
                with psycopg.connect() as c:
                    flow=os.getenv("AF_FLOW_HANDOFF")=="true"
                    local=not flow and os.getenv("LOCAL_ENGINE_ENABLED","false")=="true"
                    continuity=cloud_mode() and not local
                    if continuity and not plan.get("visual_bible"):raise ValueError("Shared visual identity missing")
                    for n,scene in enumerate(plan["scenes"],1):
                        c.execute("INSERT INTO generations(id,content_id,studio_run_id,scene_no,prompt,duration,engine,status,cost,provider_model,continuity) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",(uuid.uuid4().hex,cid,rid,n,scene["prompt"],scene["duration"],"flow_import" if flow else local_engine.engine_name() if local else "higgsfield","flow_waiting" if flow else "local_planned" if local else "quote_queued",0 if local else None,"flow" if flow else "wan3_0" if cloud_mode() else "seedance_2_5",continuity and not flow))
                    c.execute("UPDATE studio_runs SET status=%s,plan=%s::jsonb,updated_at=now() WHERE id=%s",("flow_waiting" if flow else "local_review" if local else "quotes",json.dumps(plan,ensure_ascii=False),rid))
        except Exception as exc:
            reason=type(exc).__name__
            if isinstance(exc,urllib.error.HTTPError):reason="HTTP "+str(exc.code)
            elif isinstance(exc,urllib.error.URLError):
                if isinstance(exc.reason,ssl.SSLCertVerificationError):reason="TLS sertifika doğrulaması başarısız"
                elif isinstance(exc.reason,socket.gaierror):reason="DNS çözümleme hatası"
                elif isinstance(exc.reason,TimeoutError):reason="Bağlantı zaman aşımı"
                else:reason="Bağlantı hatası ("+type(exc.reason).__name__+")"
            step="YouTube araştırması" if state=="research_queued" else "Üretim planı"
            with psycopg.connect() as c:fail(c,rid,step+" tamamlanamadı: "+reason)
    with psycopg.connect() as c:
        for rid,state,render,pub in c.execute("SELECT id,status,render_id,publication_id FROM studio_runs WHERE status IN ('quotes','generating','rendering','uploading') FOR UPDATE SKIP LOCKED").fetchall():
            if state in ("quotes","generating"):
                gs=c.execute("SELECT status,updated_at>now()-interval '30 minutes' FROM generations WHERE studio_run_id=%s ORDER BY scene_no",(rid,)).fetchall()
                if any(st in ("failed","unknown","cancelled") for st,fresh in gs):fail(c,rid,"Sahne işlemi başarısız veya belirsiz; sağlayıcıyı kontrol edin. Otomatik tekrar yok.")
                elif state=="generating" and any(st=="approved" and not fresh for st,fresh in gs):fail(c,rid,"Üretim onayı zaman aşımı; başlanmamış sahneler durduruldu.")
                elif state=="generating" and len(gs)==4 and all(st=="downloaded" for st,fresh in gs):
                    auto=c.execute("SELECT studio_auto_montage FROM factory_settings WHERE id=1").fetchone()[0]
                    if auto:
                        row=c.execute("SELECT content_id,plan FROM studio_runs WHERE id=%s",(rid,)).fetchone()
                        clips=["generated/"+g[0]+".mp4" for g in c.execute("SELECT id FROM generations WHERE studio_run_id=%s ORDER BY scene_no",(rid,)).fetchall()]
                        manifest={"clips":clips,"narration":row[1]["narration"],"voice":"local","language":"en","transcribe":False,"preserve_audio":True,"ai_edit":False,"studio":True}
                        r=uuid.uuid4().hex
                        if c.execute("INSERT INTO renders(id,content_id,manifest) VALUES (%s,%s,%s::jsonb) ON CONFLICT DO NOTHING RETURNING id",(r,row[0],json.dumps(manifest))).fetchone():
                            c.execute("UPDATE studio_runs SET render_id=%s,status='rendering',updated_at=now() WHERE id=%s",(r,rid))
                        else:c.execute("UPDATE studio_runs SET status='montage_review',updated_at=now() WHERE id=%s",(rid,))
                    else:c.execute("UPDATE studio_runs SET status='montage_review',updated_at=now() WHERE id=%s",(rid,))
            elif state=="rendering":
                st=c.execute("SELECT status FROM renders WHERE id=%s",(render,)).fetchone()
                if st and st[0] in ("ready","approved"):c.execute("UPDATE studio_runs SET status='preview',updated_at=now() WHERE id=%s",(rid,))
                elif st and st[0]=="failed":fail(c,rid,"Montaj başarısız; dosyalar korundu.")
            elif state=="uploading":
                st=c.execute("SELECT status FROM publication_outbox WHERE id=%s",(pub,)).fetchone()
                if st and st[0]=="private_uploaded":c.execute("UPDATE studio_runs SET status='uploaded',updated_at=now() WHERE id=%s",(rid,))
                elif st and st[0] in ("failed","unknown"):fail(c,rid,"YouTube yüklemesi başarısız veya belirsiz; Studio'da kontrol edin.")

LABELS={"flow_waiting":"Google Flow sahneleri bekleniyor","local_review":"Yerel demo onayı","research_queued":"Araştırma sırada","researching":"Araştırılıyor","drafts":"8 ajan çalışıyor","planning":"Yönetmen sahneleri hazırlıyor","quotes":"Fiyatlar / üretim onayı","generating":"Sahneler üretiliyor","montage_review":"Montaj onayı bekliyor","rendering":"Montaj yapılıyor","preview":"Demo hazır · izleyin","uploading":"Gizli yükleniyor","uploaded":"Gizli yüklendi","failed":"Kontrol gerekiyor","rejected":"Reddedildi"}
def flow_steps(state):
    stages=[("Araştırma",("research_queued","researching")),("AI ajanları",("drafts",)),("Plan ve fiyat",("planning","quotes","local_review")),("Video",("flow_waiting","generating")),("Montaj",("montage_review","rendering")),("Demo",("preview",)),("YouTube",("uploading","uploaded"))]
    current=next((i for i,(_,states) in enumerate(stages) if state in states),-1)
    return '<div class="flow-steps">'+''.join(f'<div class="flow-step {"done" if (current>=0 and i<current) or state=="uploaded" else "current" if i==current else ""}"><b>{"✓" if (current>=0 and i<current) or state=="uploaded" else str(i+1)}</b>{label}</div>' for i,(label,_) in enumerate(stages))+'</div>'

def credit_text(value):
    return format(value.normalize(),"f") if value is not None else "—"

def scene_gallery(scenes,metadata):
    if not scenes:return ""
    labels={"flow_waiting":"Flow MP4 bekliyor","quoted":"Fiyat hazır","quote_queued":"Fiyat sırada","quoting":"Fiyat alınıyor","local_planned":"Yerel taslak","local_queued":"Sırada","local_running":"GPU çalışıyor","downloaded":"Hazır","approved":"Onaylandı · sırada","submitting":"Sağlayıcıya gönderiliyor","submitted":"Üretiliyor","polling":"Kontrol ediliyor","failed":"Hata","unknown":"Kontrol gerekli","cancelled":"İptal"}
    done=sum(st=="downloaded" for _,_,st,_,_ in scenes)
    active=sum(st in ("submitting","submitted","polling","local_running") for _,_,st,_,_ in scenes)
    reserved=sum(cost for gid,_,_,cost,_ in scenes if cost is not None and metadata[gid][0] is not None)
    html=f'<div class="scene-progress"><div><b>Video sahneleri · {done}/{len(scenes)} hazır</b><small>{active} aktif · {credit_text(Decimal(reserved))} kredi rezerve (kesin sağlayıcı harcaması değil)</small></div><progress max="{len(scenes)}" value="{done}"></progress><small>%{round(100*done/len(scenes))} sahne tamamlandı; sağlayıcı iç ilerlemesi değil.</small></div>'
    html+='<div class="scene-grid">'
    for gid,n,st,cost,_ in scenes:
        reserved_at,started,finished,model,error,prompt=metadata[gid]
        media=''
        if st=="downloaded":
            media=f'<video controls playsinline preload="none" poster="/studio/clip/{gid}/poster" src="/studio/clip/{gid}"></video><a class="scene-download" href="/studio/clip/{gid}?download=true">MP4 indir</a>'
        else:
            media='<div class="scene-placeholder">'+("Video oluşturuluyor" if st in ("submitting","submitted","polling","local_running") else "Henüz video yok")+'</div>'
        timer=''
        begin=started or reserved_at
        if begin and st in ("approved","submitting","submitted","polling","local_running","downloaded","failed","unknown","cancelled"):
            if finished:timer=f'<small>Süre: {max(0,int((finished-begin).total_seconds()))//60} dk {max(0,int((finished-begin).total_seconds()))%60:02d} sn</small>'
            elif st in ("approved","submitting","submitted","polling","local_running"):timer=f'<small>{ "Üretim" if started else "Onaydan beri" }: <span data-elapsed-from="{begin.isoformat()}">—</span></small>'
        html+=f'<div class="scene-tile" data-scene-id="{gid}"><small>SAHNE {n:02d} · 5 sn</small><b>{escape(labels.get(st,st))}</b><span>{credit_text(cost)} kredi</span>{timer}{media}<small>{escape(model or "")}</small>'
        if error:html+=f'<small class="flow-error">{escape(error)}</small>'
        html+=f'<details><summary>Sahne promptu</summary><p>{escape(prompt or "")}</p></details></div>'
    return html+"</div>"

def release_permission(cid):
    from pathlib import Path
    if os.getenv("YOUTUBE_PUBLIC_ENABLED")!="true" or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",cid or ""):return False
    folder=os.getenv("YOUTUBE_TOKEN_DIR")
    if not folder:return False
    try:
        data=json.loads((Path(folder)/(cid+".json")).read_text(encoding="utf-8"))
        return "https://www.googleapis.com/auth/youtube.force-ssl" in (data.get("scopes") or [])
    except (OSError,ValueError,TypeError):return False

def panel(c,token,options):
    day,month=c.execute("SELECT credit_day,credit_month FROM factory_settings WHERE id=1").fetchone()
    ud,um=generation_center.usage(c)
    cards=[]
    channel_rows=c.execute("SELECT id,name FROM channels WHERE platform='YouTube' ORDER BY name").fetchall()
    channel_choices='<option value="0">Tüm kanallar · otomatik seçim</option>'+''.join(f'<option value="{cid}">{escape(name)}</option>' for cid,name in channel_rows)
    configured=os.getenv("LOCAL_ENGINE_ENABLED","false")=="true"
    local_ready=configured and local_engine.ready()
    mac_motion=local_engine.engine_name()=="mac_wan"
    engine_tag="Wan 2.2 / MLX" if mac_motion else "SDXL / GPU"
    engine_label="Hazır · 0 Higgsfield kredisi" if local_ready else "Başlatılıyor veya model henüz erişilemiyor" if configured else "Kurulum bekleniyor"
    if cloud_mode():
        local_ready=False
        engine_tag="Higgsfield / Wan 3.0 · 720p"
        engine_label="Fiyat onayı gerekli · Yerel GPU kapalı" if os.getenv("HIGGSFIELD_BRIDGE_ENABLED")=="true" else "Higgsfield bağlantısı bekleniyor · Yerel GPU kapalı"
    if os.getenv("AF_FLOW_HANDOFF")=="true":
        engine_tag="Google Flow · MP4 teslimi"
        engine_label="Mevcut üyelik · elle sahne teslimi · ücretli API kapalı"
    engine_title="Bulut video motoru" if cloud_mode() else "Yerel üretim motoru"
    engine_status=f'<div class="engine-status" id="engine-status" role="status"><span class="engine-dot {"online" if local_ready else ""}"></span><div><b>{engine_title}</b><small>{engine_label}</small></div><span class="engine-tag">{engine_tag}</span></div>'
    for rid,title,state,pid,plan,stats,render,pub,error,channel_id,channel_name,archived in c.execute("SELECT s.id,x.title,s.status,s.pipeline_id,s.plan,s.potential,s.render_id,s.publication_id,s.error,x.channel_id,coalesce(ch.name,\'Kanal yok\'),s.archived_at FROM studio_runs s JOIN contents x ON x.id=s.content_id LEFT JOIN channels ch ON ch.id=x.channel_id ORDER BY CASE WHEN s.status IN (\'uploaded\',\'rejected\') THEN 1 ELSE 0 END,s.created_at DESC LIMIT 100").fetchall():
        category="archive" if archived or state=="rejected" else "approval" if state in ("quotes","local_review","flow_waiting","montage_review","preview") else "finished" if state=="uploaded" else "attention" if state=="failed" else "active"
        html=f'<article class="studio-run" data-channel="{channel_id or 0}" data-category="{category}" data-run-id="{rid}"><div class="run-channel">{escape(channel_name)}</div><h3>{escape(title)}</h3><p><strong>{LABELS.get(state,state)}</strong> · {escape(error or "")}</p>{flow_steps(state)}'
        if stats:
            html+=f'<p>Araştırma: {stats["sample"]} örnek · günlük izlenme medyanı: {stats["median_views_per_day"] if stats["median_views_per_day"] is not None else "veri yok"} (tahmin değil)</p>'
        if stats and "peak_views" in stats:
            html+=f'<p>En yüksek örnek izlenmesi: {stats["peak_views"]:,} · 100 bin ve üzeri örnek: {stats["high_view_examples"]} · Bu sonuçlar kendi videomuzun izlenme tahmini değildir.</p>'
            if not stats["high_view_examples"]:html+='<p><b>Talep kanıtı sınırlı:</b> Bu örneklemde 100 bin izlenmeye ulaşan video yok; ücretli üretim yerine yerel demo önerilir.</p>'
        snapshot=c.execute("SELECT research_snapshot FROM contents WHERE id=(SELECT content_id FROM studio_runs WHERE id=%s)",(rid,)).fetchone()
        if snapshot and isinstance(snapshot[0],dict):
            examples=[v for v in snapshot[0].get("videos",[]) if isinstance(v,dict) and re.fullmatch(r"[A-Za-z0-9_-]{11}",str(v.get("id","")))]
            examples.sort(key=lambda v:v.get("views") or 0,reverse=True)
            if examples:
                html+='<details><summary>İzlenme kanıtları · YouTube örnekleri</summary><p>Örnekleri açıp gerçekten aynı formatta olduklarını kontrol edin. Başlık veya senaryo kopyalanmaz.</p><div class="evidence-grid">'+''.join(f'<a class="evidence-item" target="_blank" rel="noopener noreferrer" href="https://www.youtube.com/watch?v={escape(v["id"])}"><b>{escape(str(v.get("title","Başlık yok")))}</b><small>{escape(str(v.get("channel","")))}</small><span>{(v.get("views") or 0):,} izlenme · günlük ort. {(v.get("average_views_per_day") or 0):,}</span></a>' for v in examples[:6])+'</div></details>'
        if pid:
            done=c.execute("SELECT count(*) FROM jobs WHERE pipeline_id=%s AND status='completed'",(pid,)).fetchone()[0]
            html+=f'<p>AI ajanları: {done}/8</p><progress max="8" value="{done}"></progress>'
            failures=c.execute("SELECT agent,result FROM jobs WHERE pipeline_id=%s AND status=\'failed\'",(pid,)).fetchall()
            for agent,result in failures:html+=f'<p class="flow-error">{escape(agent)}: {escape(result or "Hata")}</p>'
        scenes=c.execute("SELECT id,scene_no,status,cost,updated_at>now()-interval '30 minutes' FROM generations WHERE studio_run_id=%s ORDER BY scene_no",(rid,)).fetchall()
        if plan:
            html+=f'<details><summary>İçerik potansiyeli ve senaryo</summary><p>{escape(plan["potential"])}</p><p>{escape(plan["title"])}</p><p>{escape(plan["description"])}</p><p>{escape(plan["narration"])}</p>'+''.join(f'<p><b>Sahne {n} · 5 sn</b> {escape(v["prompt"])}</p>' for n,v in enumerate(plan["scenes"],1))+'</details>'
        if plan and plan.get("visual_bible"):
            html+=f'<details><summary>Karakter ve mekân referansı</summary><p>{escape(plan["visual_bible"])}</p></details>'
        if scenes and c.execute("SELECT EXISTS(SELECT 1 FROM generations WHERE studio_run_id=%s AND continuity)",(rid,)).fetchone()[0]:
            html+='<p><b>Sahne devamlılığı:</b> 2–4. sahneler önceki klibin sonuna yakın kareyi başlangıç görseli olarak kullanır. Bu nedenle aynı video içinde sırayla üretilir; farklı videolar paralel olabilir. Görsel tutarlılık garanti değildir.</p>'
        if scenes:
            metadata={row[0]:row[1:] for row in c.execute("SELECT id,reserved_at,production_started_at,production_finished_at,CASE WHEN engine='higgsfield' THEN provider_model ELSE engine END,error,prompt FROM generations WHERE studio_run_id=%s",(rid,)).fetchall()}
            html+=scene_gallery(scenes,metadata)
        def form(action,label,extra=""):
            return f'<form method="post" action="/studio/{rid}/{action}"><input type="hidden" name="token" value="{token}">{extra}<button>{label}</button></form>'
        if state=="flow_waiting":html+='<p><a href="/flow-inbox">Google Flow sahne teslimi</a></p>'
        if state in ("quotes","local_review") and len(scenes)==4 and cloud_mode():
            html+=form("refresh_research","Talebi daha geniş araştır")
            html+='<p>Bulut üretimi: teklif ve açık onay olmadan kredi harcanmaz.</p>'
            if state=="local_review":html+=form("paid_quote","Wan 3.0 fiyatını sorgula")
        if state in ("quotes","local_review") and len(scenes)==4 and not cloud_mode():
            html+=form("refresh_research","Talebi daha geniş araştır")
            html+='<p><b>Yerel Wan 2.2 · 0 kredi:</b> Dört gerçek hareketli sahne, önceki sahnenin son karesiyle devamlılık. 432 × 768 taslak; kaliteyi izleyerek doğrulayın.</p>' if mac_motion else '<p><b>Yerel demo · 0 Higgsfield kredisi:</b> SDXL görselleri ve sinematik kamera hareketleri. Nesne animasyonu değildir; yayın kalitesi ayrıca incelenmeli.</p>'
            if local_ready:
                html+=form("local","Hareketli video üret · 0 kredi" if mac_motion else "Yerel demoyu üret · 0 kredi",'<label><input type="checkbox" name="reviewed" value="yes" required> Yerel önizleme üretimini onaylıyorum</label>')
            else:
                html+='<p>Yerel motor hazırlanıyor. Hazır olduğunda üretim onayı bu ekranda açılacak. Kurulum sürerken taslağı durdurmayın.</p>'
            if state=="local_review" and not mac_motion:html+=form("paid_quote","Premium fiyatı sorgula")
        evidence=bool(stats and stats.get("high_view_examples",0)>0)
        if state=="quotes" and not evidence:
            html+='<p><b>Premium beklemede:</b> En az bir 100 bin izlenmeli araştırma örneği gerekli. İlgili örneklerin gerçekten aynı formatta olduğunu siz de kontrol edin. Yerel önizleme serbest.</p>'
        if state=="quotes" and not mac_motion and (not cloud_mode() or os.getenv("HIGGSFIELD_BRIDGE_ENABLED")=="true") and evidence and len(scenes)==4 and all(st=="quoted" and cost is not None for _,n,st,cost,fresh in scenes):
            total=sum(x[3] for x in scenes)
            html+=f'<p><b>4 sahne · 20 saniye · toplam {credit_text(total)} kredi</b></p>'
            if all(x[4] for x in scenes):
                extra=f'<input type="hidden" name="quoted_total" value="{total}"><label><input type="checkbox" name="reviewed" value="yes" required> Bu dört sahneyi ve toplam {credit_text(total)} kredi üst sınırını onaylıyorum; devamlılık için üretilen kareler Higgsfield’a gönderilebilir</label>'
                if ud+total>day or um+total>month:
                    nd=max(day,math.ceil(ud+total));nm=max(month,nd,math.ceil(um+total))
                    extra+=f'<input type="hidden" name="approved_day" value="{nd}"><input type="hidden" name="approved_month" value="{nm}"><label><input type="checkbox" name="raise_budget" value="yes" required> Bu üretim için günlük limiti {nd}, aylık limiti {nm} krediye yükseltmeyi onaylıyorum</label>'
                html+=form("approve","Video üretimini onayla",extra)
            else:html+=form("requote","Fiyatları yenile")
        if state=="montage_review":
            extra='<label><input type="checkbox" name="reviewed" value="yes" required> Sahneleri kontrol ettim; montajı onaylıyorum</label>'
            if os.getenv("OPENAI_EDIT_API_KEY"):extra+='<label><input type="checkbox" name="ai_edit" value="yes"> AI kare analizi ve akıllı kesme (OpenAI API ayrıca ücretlenebilir; örnek kareler gönderilir)</label>'
            if plan and plan.get("narration"):
                extra+='<label>Seslendirme <select name="voice"><option value="local">Mac yerel ses</option><option value="hannah">Groq Hannah · API</option><option value="troy">Groq Troy · API</option></select></label><label><input type="checkbox" name="transcribe" value="yes"> Groq zaman damgalı altyazı · API</label>'
            html+=form("montage","Montajı başlat",extra)
        if render and state in ("preview","uploaded","failed","rejected"):
            report=c.execute("SELECT quality_report FROM renders WHERE id=%s",(render,)).fetchone()
            quality=report[0] if report else None
            if quality:
                problems=quality.get("errors",[])
                warnings=quality.get("warnings",[])
                html+=f'<div class="quality-review"><b>Teknik kalite kontrolü · {"Yükleme engelli" if problems else "Teknik kontroller tamamlandı"}</b><p>{quality["width"]} × {quality["height"]} · {quality["duration"]} sn · Ses: {"var" if quality["audio"] else "yok"}</p>'
                for v in problems+warnings:html+=f'<p class="flow-error">{escape(str(v))}</p>'
                edit=quality.get("ai_edit")
                if edit:
                    html+=f'<p><b>AI görüntü analizi:</b> {escape(str(edit.get("summary","")))}</p>'
                    for item in edit.get("scenes",[]):html+=f'<p>Sahne {item["scene"]}: {escape(str(item.get("note","")))}</p>'
                else:html+='<p>AI kare analizi yapılmadı.</p>'
                html+=f'<p>{escape(quality["scope"])}</p><a href="/renders/{render}/quality">Teknik rapor</a></div>'
            elif state=="preview":html+='<p>Eski montaj: otomatik teknik rapor yok. Yeniden montaj yaparak rapor oluşturabilirsiniz.</p>'
            if state in ("preview","uploaded"):
                html+=f'<p><a href="/renders/{render}/cover">Kapak görseli</a> · <a href="/studio/{rid}/export">Sosyal medya paketi (MP4 + açıklama)</a></p>'
        if state=="preview" and render:
            local_count=c.execute("SELECT count(*) FROM generations WHERE studio_run_id=%s AND engine='local'",(rid,)).fetchone()[0]
            if local_count:html+='<p><b>Yerel demo:</b> Hareketli görsellerden oluşur. Gerçek video animasyonu değildir. Yayınlamadan önce sahne kalitesini ve özgünlüğünü kontrol edin.</p>'
            html+=f'<video controls preload="metadata" width="300" src="/renders/{render}/video?inline=true"></video><p><a href="/renders/{render}/video">MP4 indir</a></p>'
            channel=c.execute("SELECT external_channel_id,profile->>'audience' FROM channels WHERE id=%s",(channel_id,)).fetchone()
            cid,audience=channel or (None,None)
            from pathlib import Path
            token_dir=os.getenv("YOUTUBE_TOKEN_DIR","")
            connected=bool(token_dir and re.fullmatch(r"UC[A-Za-z0-9_-]{22}",cid or "") and (Path(token_dir)/(cid+".json")).is_file())
            if plan:
                html+=f'<div class="quality-review"><b>7 · YouTube yayın paketi</b><p>Kanal: {escape(channel_name)} · {"Çocuklara özel" if audience=="made_for_kids" else "Genel izleyici" if audience=="general" else "Hedef kitle doğrulanmalı"} · Gizli (Private) · AI içerik beyanı: Evet</p><p><b>Başlık:</b> {escape(plan["title"])}</p><details><summary>Video açıklaması</summary><p>{escape(plan["description"])}</p></details></div>'
            if (os.getenv("YOUTUBE_BRIDGE_ENABLED","false")!="true" or not connected) and (mac_motion or cloud_mode()):html+='<p>YouTube bağlantısı bekleniyor. Önce bu kanalı OAuth ile yetkilendirin. Demo dosyası korunur.</p>'
            elif quality and quality.get("errors"):html+='<p>Teknik sorunlar giderilmeden yükleme yapılamaz.</p>'
            else:html+=form("upload","YouTube’a gizli yükle",'<div class="quality-review"><b>Yayın öncesi kalite kontrolü</b><label><input type="checkbox" name="hook_ok" value="yes" required> İlk saniyede dikkat çekiyor; sonu tatmin edici</label><label><input type="checkbox" name="visual_ok" value="yes" required> Görseller, karakterler ve hareketler tutarlı</label><label><input type="checkbox" name="audio_ok" value="yes" required> Ses, anlatım ve süre uyumlu</label><label><input type="checkbox" name="reviewed" value="yes" required> Son videoyu izledim; özgünlüğü, hakları ve hedef kitleyi kontrol ettim</label></div>')
        archived_video=False
        if render and state in ("rejected","failed"):
            ready=c.execute("SELECT 1 FROM renders WHERE id=%s AND status IN ('ready','approved')",(render,)).fetchone()
            archived_video=bool(ready)
            if ready:html+=f'<p><b>Arşivdeki montaj</b></p><video controls playsinline preload="none" width="220" src="/renders/{render}/video?inline=true"></video><p><a href="/renders/{render}/video">MP4 indir</a></p>'
        if state=="uploaded" and render:
            html+=f'<video controls preload="none" width="220" src="/renders/{render}/video?inline=true"></video><p><a href="/renders/{render}/video">MP4 indir</a></p>'
        if state=="uploaded" and pub:
            remote=c.execute("SELECT remote_id FROM publication_outbox WHERE id=%s",(pub,)).fetchone()
            if remote and remote[0]:
                metrics=c.execute("SELECT performance FROM publication_outbox WHERE id=%s",(pub,)).fetchone()[0] or {}
                privacy=metrics.get("privacy")
                html+=f'<p><b>{"YouTube’da herkese açık" if privacy=="public" else "YouTube’da liste dışı" if privacy=="unlisted" else "Gizli yükleme tamamlandı"}</b> · {escape(channel_name)}</p><p><a target="_blank" rel="noopener noreferrer" href="https://studio.youtube.com/video/{escape(remote[0])}/edit">YouTube Studio’da aç ve yayınla</a></p>'
                if metrics:html+=f'<p>İzlenme: {escape(str(metrics.get("views","—")))} · Beğeni: {escape(str(metrics.get("likes","—")))} · Yorum: {escape(str(metrics.get("comments","—")))}</p><small>Son ölçüm: {escape(str(metrics.get("retrieved_at","")))}</small>'
                analytics=metrics.get("analytics",{})
                if analytics:
                    values=analytics.get("values",{})
                    html+=f'<p><b>YouTube Analytics · {escape(analytics["start"])} – {escape(analytics["end"])}</b></p>'
                    for key,label in (("estimatedMinutesWatched","İzlenme süresi (dk)"),("averageViewDuration","Ort. izlenme (sn)"),("averageViewPercentage","Ort. izlenme yüzdesi"),("subscribersGained","Kazanılan abone"),("subscribersLost","Kaybedilen abone")):
                        if key in values:html+=f'<p>{label}: {escape(str(values[key]))}</p>'
                history=c.execute("SELECT observed_day,metrics FROM publication_metrics_daily WHERE publication_id=%s ORDER BY observed_day DESC LIMIT 14",(pub,)).fetchall()
                if history:html+='<details><summary>Son 14 günlük ölçüm geçmişi</summary>'+''.join(f'<p>{day.isoformat()} · {escape(str(m.get("views","—")))} izlenme · {escape(str(m.get("privacy","—")))}</p>' for day,m in history)+'</details>'
                release=c.execute("SELECT channel_id,release_status,release_at,release_error FROM publication_outbox WHERE id=%s",(pub,)).fetchone()
                release_cid,release_state,release_at,release_error=release
                if release_state:
                    release_labels={"queued":"Yayın isteği sırada","sending":"YouTube'a iletiliyor","public":"Herkese açık yayın onaylandı","scheduled":"YouTube yayın zamanı onaylandı","failed":"Yayın isteği başarısız","unknown":"Sonuç belirsiz; Studio kontrolü gerekli","expired":"Yayın onayı zaman aşımına uğradı"}
                    html+=f'<p><b>{escape(release_labels.get(release_state,release_state))}</b> {escape(str(release_error or ""))}</p>'
                    if release_at:html+=f'<p>Planlanan saat: {escape(release_at.isoformat())}</p>'
                if privacy=="private" and release_state in (None,"expired") and release_permission(release_cid):
                    extra='<label>Yayın türü <select name="mode"><option value="now">Şimdi herkese açık</option><option value="schedule">Tarih ve saatte herkese açık</option></select></label><label>Planlama zamanı (Türkiye) <input type="datetime-local" name="when"></label><label><input type="checkbox" name="reviewed" value="yes" required> Bu videonun herkese açık yayınını, başlığını, hedef kitlesini ve AI beyanını onaylıyorum.</label>'
                    html+=form("release","Herkese açık yayını onayla",extra)
                elif privacy=="private" and not release_permission(release_cid):html+='<p>Panelden yayın için ek OAuth izni gerekir; mevcut Studio bağlantısıyla manuel yayın yapabilirsiniz.</p>'
                html+=form("refresh_metrics","Yayın durumunu ve istatistikleri yenile")
        if state in ("preview","failed") and render and not pub and len(scenes)==4 and all(st=="downloaded" for _,_,st,_,_ in scenes):html+=form("remontage","Sahneleri yeniden montajla",'<small>Yeni video üretimi yapılmaz; mevcut sahneler korunur.</small>')
        if state=="failed" and not archived and not scenes and not render and not pub:
            html+=form("resume","Başarısız adımdan devam et" if pid else "Araştırmayı yeniden dene")
        if state=="failed":
            html+=form("archive","Arşivden çıkar" if archived else "Arşive al")
        if state=="rejected" and cloud_mode() and os.getenv("HIGGSFIELD_BRIDGE_ENABLED")=="true" and not pub:
            eligible=c.execute("SELECT EXISTS(SELECT 1 FROM generations WHERE studio_run_id=%s AND engine='mac_wan') AND NOT EXISTS(SELECT 1 FROM generations WHERE studio_run_id=%s AND (engine<>'mac_wan' OR reserved_at IS NOT NULL OR job_id IS NOT NULL))",(rid,rid)).fetchone()[0]
            if eligible:
                html+=form("remake_cloud","Higgsfield ile yeniden hazırla",'<small>Yeni araştırma ve fiyat teklifi; onay olmadan kredi harcanmaz. Eski dosyalar korunur.</small>')
        if state in ("quotes","local_review","flow_waiting","montage_review","preview"):html+=form("reject","Bu taslağı durdur")
        has_video=any(st=="downloaded" for _,_,st,_,_ in scenes) or bool(render and state in ("preview","uploaded")) or archived_video
        html=html.replace("data-run-id=",f'data-has-video="{str(has_video).lower()}" data-run-id=',1)
        cards.append(html+"</article>")
    bridge=os.getenv("HIGGSFIELD_BRIDGE_ENABLED","false").lower()=="true"
    auto,daily,auto_montage=c.execute("SELECT studio_auto,studio_daily,studio_auto_montage FROM factory_settings WHERE id=1").fetchone()
    unused=c.execute("SELECT count(*) FROM contents x WHERE x.stage='Fikir' AND NOT EXISTS(SELECT 1 FROM studio_runs s WHERE s.content_id=x.id)").fetchone()[0]
    return f"""<div class="studio-intro"><h2>İçerik stüdyosu</h2><p>Kanalı seçin, üretimi başlatın. Araştırma ve ajanlar otomatik çalışır; kararlar size aittir.</p></div>
<form class="quick-start" method="post" action="/studio/start"><input type="hidden" name="token" value="{token}"><input type="hidden" name="content_id" value="0"><label>Kanal <select name="channel_id" id="studio-channel">{channel_choices}</select></label><button>Otomatik üretimi başlat</button></form>
<form class="batch-start" method="post" action="/studio/batch"><input type="hidden" name="token" value="{token}"><button>Her kanaldan 1 taslak hazırla</button><small>Boş kanallar için araştırma ve fiyat kuyruğu; ücretli üretim başlatılmaz.</small></form>
{engine_status}
<details><summary>Günlük otomasyon ve montaj</summary><form method="post" action="/studio/settings"><input type="hidden" name="token" value="{token}"><label><input type="checkbox" name="auto" value="yes" {'checked' if auto else ''}> Her gün kullanılmamış fikirlerden otomatik taslak hazırla (Groq ve YouTube kota tüketir)</label><label>Kanal başına günlük taslak üst sınırı <select name="daily"><option value="1" {'selected' if daily==1 else ''}>1</option><option value="2" {'selected' if daily==2 else ''}>2</option></select></label><label><input type="checkbox" name="auto_montage" value="yes" {'checked' if auto_montage else ''}> Sahneler hazır olunca ücretsiz teknik montajı otomatik başlat</label><button>Otomasyon ayarlarını kaydet</button></form><p>Kalan fikir havuzu: {unused}. Otomatik mod havuz bittiğinde kanal başına günde bir yeni fikir araştırır. Ücretli video ve yayın her zaman ayrı onay ister. Bilgisayar ve fabrika çalışırken geçerlidir.</p></details>
<div class="studio-tabs" id="studio-tabs" role="group" aria-label="Üretim durum filtresi"><button type="button" data-run-filter="all" aria-pressed="true">Tümü <span></span></button><button type="button" data-run-filter="active" aria-pressed="false">Üretiliyor <span></span></button><button type="button" data-run-filter="approval" aria-pressed="false">Onay bekleyenler <span></span></button><button type="button" data-run-filter="finished" aria-pressed="false">Tamamlananlar <span></span></button><button type="button" data-run-filter="attention" aria-pressed="false">Hata / kontrol <span></span></button><button type="button" data-run-filter="videos" aria-pressed="false">Videolar <span></span></button><button type="button" data-run-filter="archive" aria-pressed="false">Arşiv <span></span></button></div>
<div id="studio-runs">{''.join(cards)}</div><p id="studio-empty" hidden>Bu filtrede içerik yok.</p><small>En fazla 100 son kayıt; devam edenler öncelikli. Yerel kredi rezervi: bugün {ud}/{day}, ay {um}/{month}. Tüm kanallar seçeneği sıradaki tek fikri dengeli seçer.</small>"""

def register(app,auth,check):
    def get(c,rid,status):
        row=c.execute("SELECT content_id,status,plan,render_id FROM studio_runs WHERE id=%s FOR UPDATE",(rid,)).fetchone()
        if not row or row[1]!=status:raise HTTPException(409,"İşlem bu aşamada yapılamaz")
        return row
    def redirect():return RedirectResponse("/#automation",303)
    @app.post("/studio/start")
    def start(content_id:int=Form(0),channel_id:int=Form(0),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if not os.getenv("YOUTUBE_DATA_API_KEY") or not os.getenv("LLM_API_KEY") or os.getenv("WORKER_ENABLED")!="true":raise HTTPException(409,"Araştırma ve Groq bağlantıları gerekli")
        with psycopg.connect() as c:
            c.execute("SELECT id FROM factory_settings WHERE id=1 FOR UPDATE")
            if channel_id<0 or (channel_id and not c.execute("SELECT 1 FROM channels WHERE id=%s AND platform='YouTube'",(channel_id,)).fetchone()):raise HTTPException(422,"Geçerli YouTube kanalı seçin")
            if content_id==0:
                selected=c.execute("""SELECT x.id FROM contents x JOIN channels ch ON ch.id=x.channel_id WHERE x.platform=\'YouTube\' AND x.stage=\'Fikir\' AND (%s=0 OR x.channel_id=%s) AND NOT EXISTS(SELECT 1 FROM studio_runs s WHERE s.content_id=x.id) AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.content_id=x.id AND j.status IN (\'queued\',\'running\')) AND NOT EXISTS(SELECT 1 FROM generations g WHERE g.content_id=x.id AND g.status IN (\'quote_queued\',\'quoting\',\'quoted\',\'approved\',\'submitting\',\'submitted\',\'polling\',\'unknown\')) ORDER BY (SELECT count(*) FROM studio_runs s JOIN contents old ON old.id=s.content_id WHERE old.channel_id=x.channel_id),x.id LIMIT 1 FOR UPDATE OF x SKIP LOCKED""",(channel_id,channel_id)).fetchone()
                if not selected:raise HTTPException(409,"Yeni kullanılmamış fikir yok; mevcut bir fikri seçin")
                content_id=selected[0]
            if not c.execute("SELECT id FROM contents WHERE id=%s AND platform='YouTube' AND channel_id IS NOT NULL FOR UPDATE",(content_id,)).fetchone():raise HTTPException(404,"Kanal atanmış içerik seçin")
            if channel_id and not c.execute("SELECT 1 FROM contents WHERE id=%s AND channel_id=%s",(content_id,channel_id)).fetchone():raise HTTPException(422,"İçerik seçilen kanala ait değil")
            if c.execute("SELECT 1 FROM jobs WHERE content_id=%s AND status IN ('queued','running')",(content_id,)).fetchone():raise HTTPException(409,"Mevcut görev zinciri sürüyor")
            if c.execute("SELECT 1 FROM generations WHERE content_id=%s AND status IN ('quote_queued','quoting','quoted','approved','submitting','submitted','polling','unknown')",(content_id,)).fetchone():raise HTTPException(409,"Mevcut sahne işlemi var")
            if not c.execute("INSERT INTO studio_runs(id,content_id) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING id",(uuid.uuid4().hex,content_id)).fetchone():raise HTTPException(409,"Bu içerik zaten otomatik üretimde")
            c.execute("UPDATE factory_settings SET paused=false WHERE id=1")
        return redirect()
    @app.post("/studio/settings")
    def settings(auto:str=Form(""),daily:int=Form(1),auto_montage:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if daily not in (1,2) or auto not in ("","yes") or auto_montage not in ("","yes"):raise HTTPException(422)
        with psycopg.connect() as c:
            c.execute("UPDATE factory_settings SET studio_auto=%s,studio_daily=%s,studio_auto_montage=%s WHERE id=1",(auto=="yes",daily,auto_montage=="yes"))
        return redirect()

    @app.post("/studio/batch")
    def batch(token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if not os.getenv("YOUTUBE_DATA_API_KEY") or not os.getenv("LLM_API_KEY") or os.getenv("WORKER_ENABLED")!="true":raise HTTPException(409,"Araştırma ve ajan bağlantıları gerekli")
        with psycopg.connect() as c:
            c.execute("SELECT id FROM factory_settings WHERE id=1 FOR UPDATE")
            count=0
            for (chid,) in c.execute("SELECT id FROM channels WHERE platform='YouTube' ORDER BY id LIMIT 4").fetchall():
                if c.execute("SELECT 1 FROM studio_runs s JOIN contents x ON x.id=s.content_id WHERE x.channel_id=%s AND s.status NOT IN ('failed','rejected','uploaded')",(chid,)).fetchone():continue
                selected=c.execute("""SELECT x.id FROM contents x WHERE x.channel_id=%s AND x.platform='YouTube' AND x.stage='Fikir'
                  AND NOT EXISTS(SELECT 1 FROM studio_runs s WHERE s.content_id=x.id)
                  AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.content_id=x.id AND j.status IN ('queued','running'))
                  AND NOT EXISTS(SELECT 1 FROM generations g WHERE g.content_id=x.id AND g.status IN ('quote_queued','quoting','quoted','approved','submitting','submitted','polling','unknown','local_running','local_queued'))
                  ORDER BY x.id LIMIT 1 FOR UPDATE OF x SKIP LOCKED""",(chid,)).fetchone()
                if selected and c.execute("INSERT INTO studio_runs(id,content_id) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING id",(uuid.uuid4().hex,selected[0])).fetchone():count+=1
            if not count:raise HTTPException(409,"Uygun yeni fikir yok veya kanalların zaten aktif üretimi var")
            # Same explicit queue-start semantics as the single-content button.
            c.execute("UPDATE factory_settings SET paused=false WHERE id=1")
        return redirect()

    @app.post("/studio/{rid}/approve")
    def approve(rid:str,quoted_total:str=Form(...),reviewed:str=Form(""),raise_budget:str=Form(""),approved_day:int=Form(0),approved_month:int=Form(0),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if reviewed!="yes":raise HTTPException(422)
        if cloud_mode() and os.getenv("HIGGSFIELD_BRIDGE_ENABLED")!="true":raise HTTPException(409,"Higgsfield bağlantısı kapalı")
        with psycopg.connect() as c:
            paused,day,month=c.execute("SELECT paused,credit_day,credit_month FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()
            get(c,rid,"quotes")
            evidence=c.execute("SELECT potential FROM studio_runs WHERE id=%s",(rid,)).fetchone()[0] or {}
            if not evidence.get("high_view_examples",0):raise HTTPException(409,"Premium üretim için yüksek izlenmeli örnek kanıtı gerekli")
            rows=c.execute("SELECT status,cost,updated_at>now()-interval '30 minutes' FROM generations WHERE studio_run_id=%s FOR UPDATE",(rid,)).fetchall()
            if len(rows)!=4 or not all(st=="quoted" and cost is not None and fresh for st,cost,fresh in rows):raise HTTPException(409,"Tüm fiyatlar hazır ve güncel olmalı")
            total=sum(x[1] for x in rows);ud,um=generation_center.usage(c)
            if cloud_mode() and (total>32 or any(cost>8 for _,cost,_ in rows)):raise HTTPException(409,"Ekonomik üretim sınırı: sahne 8, video 32 kredi")
            if generation_center.money(quoted_total)!=total:raise HTTPException(409,"Fiyat değişti; sayfayı yenileyip tekrar onaylayın")
            if paused:raise HTTPException(409,"Kuyruk duraklatılmış")
            if ud+total>day or um+total>month:
                if raise_budget!="yes":raise HTTPException(409,"Kredi bütçesi yetersiz")
                nd=max(day,math.ceil(ud+total));nm=max(month,nd,math.ceil(um+total))
                if nm>100000 or approved_day!=nd or approved_month!=nm:raise HTTPException(409,"Bütçe değişti; güncel değerleri tekrar onaylayın")
                c.execute("UPDATE factory_settings SET credit_day=%s,credit_month=%s WHERE id=1",(nd,nm))
            c.execute("UPDATE generations SET status='approved',reserved_at=now(),updated_at=now() WHERE studio_run_id=%s",(rid,))
            c.execute("UPDATE studio_runs SET status='generating',updated_at=now() WHERE id=%s",(rid,))
        return redirect()
    @app.post("/studio/{rid}/requote")
    def requote(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            get(c,rid,"quotes")
            rows=c.execute("SELECT status,reserved_at FROM generations WHERE studio_run_id=%s FOR UPDATE",(rid,)).fetchall()
            if len(rows)!=4 or any(st!="quoted" or reserved for st,reserved in rows):raise HTTPException(409)
            c.execute("UPDATE generations SET status='quote_queued',cost=NULL,updated_at=now() WHERE studio_run_id=%s",(rid,))
        return redirect()
    @app.post("/studio/{rid}/montage")
    def montage(rid:str,reviewed:str=Form(""),ai_edit:str=Form(""),voice:str=Form("local"),transcribe:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if reviewed!="yes":raise HTTPException(422)
        with psycopg.connect() as c:
            cid,_,plan,_=get(c,rid,"montage_review")
            rows=c.execute("SELECT id,status FROM generations WHERE studio_run_id=%s ORDER BY scene_no FOR UPDATE",(rid,)).fetchall()
            if len(rows)!=4 or any(st!="downloaded" for _,st in rows):raise HTTPException(409)
            clips=["generated/"+gid+".mp4" for gid,st in rows]
            for path in clips:inside(path,{".mp4"})
            render=uuid.uuid4().hex
            if ai_edit=="yes" and not os.getenv("OPENAI_EDIT_API_KEY"):raise HTTPException(409,"AI montaj API bağlantısı eksik")
            if voice not in ("local","hannah","troy") or transcribe not in ("","yes"):raise HTTPException(422,"Ses ayarı geçersiz")
            if (voice!="local" or transcribe=="yes") and (not plan["narration"].strip() or not os.getenv("LLM_API_KEY")):raise HTTPException(409,"Groq ses bağlantısı ve anlatım gerekli")
            manifest={"clips":clips,"narration":plan["narration"],"voice":voice,"language":"en","transcribe":transcribe=="yes","preserve_audio":True,"ai_edit":ai_edit=="yes","studio":True}
            if not c.execute("INSERT INTO renders(id,content_id,manifest) VALUES (%s,%s,%s::jsonb) ON CONFLICT DO NOTHING RETURNING id",(render,cid,json.dumps(manifest))).fetchone():raise HTTPException(409,"Montaj zaten sırada")
            c.execute("UPDATE studio_runs SET render_id=%s,status='rendering',updated_at=now() WHERE id=%s",(render,rid))
        return redirect()
    @app.get("/studio/clip/{gid}")
    def clip(gid:str,download:bool=False,expected:str=Depends(auth)):
        from fastapi.responses import FileResponse
        if not re.fullmatch(r"[a-f0-9]{32}",gid):raise HTTPException(404)
        with psycopg.connect() as c:
            if not c.execute("SELECT 1 FROM generations WHERE id=%s AND status='downloaded' AND studio_run_id IS NOT NULL",(gid,)).fetchone():raise HTTPException(404)
        return FileResponse(inside("generated/"+gid+".mp4",{".mp4"}),media_type="video/mp4",filename=gid+".mp4" if download else None)
    @app.get("/studio/clip/{gid}/poster")
    def poster(gid:str,expected:str=Depends(auth)):
        import subprocess,tempfile
        from pathlib import Path
        from fastapi.responses import FileResponse
        if not re.fullmatch(r"[a-f0-9]{32}",gid):raise HTTPException(404)
        with psycopg.connect() as c:
            if not c.execute("SELECT 1 FROM generations WHERE id=%s AND status='downloaded' AND studio_run_id IS NOT NULL",(gid,)).fetchone():raise HTTPException(404)
        source=inside("generated/"+gid+".mp4",{".mp4"})
        target=source.with_suffix(".jpg")
        if not target.is_file():
            fd,tmp=tempfile.mkstemp(suffix=".jpg",dir=source.parent);os.close(fd)
            try:
                subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-ss","0.2","-i",str(source),"-frames:v","1","-vf","scale=360:-2","-q:v","4",tmp],check=True,timeout=30,capture_output=True)
                if Path(tmp).stat().st_size<100:raise ValueError("Empty poster")
                Path(tmp).replace(target)
            except (OSError,ValueError,subprocess.SubprocessError):raise HTTPException(404,"Önizleme karesi bulunamadı")
            finally:Path(tmp).unlink(missing_ok=True)
        return FileResponse(target,media_type="image/jpeg",headers={"Cache-Control":"private, max-age=86400"})

    @app.post("/studio/{rid}/remontage")
    def remontage(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            row=c.execute("SELECT status,render_id,publication_id,archived_at FROM studio_runs WHERE id=%s FOR UPDATE",(rid,)).fetchone()
            if not row or row[0] not in ("preview","failed") or not row[1] or row[2] or row[3]:raise HTTPException(409,"Yeniden montaj uygun değil")
            if not c.execute("SELECT 1 FROM renders WHERE id=%s AND status IN ('ready','failed')",(row[1],)).fetchone():raise HTTPException(409,"Montaj zaten sürüyor veya onaylanmış")
            if c.execute("SELECT count(*) FROM generations WHERE studio_run_id=%s AND status='downloaded'",(rid,)).fetchone()[0]!=4:raise HTTPException(409,"Dört sahne hazır değil")
            c.execute("UPDATE studio_runs SET status='montage_review',updated_at=now() WHERE id=%s",(rid,))
        return redirect()

    @app.get("/studio/{rid}/export")
    def export(rid:str,expected:str=Depends(auth)):
        import tempfile,zipfile
        from pathlib import Path
        from starlette.background import BackgroundTask
        from fastapi.responses import FileResponse
        if not re.fullmatch(r"[a-f0-9]{32}",rid):raise HTTPException(404)
        with psycopg.connect() as c:
            row=c.execute("SELECT s.render_id,s.plan,ch.name,ch.profile->>'audience',r.sha256 FROM studio_runs s JOIN contents x ON x.id=s.content_id JOIN channels ch ON ch.id=x.channel_id JOIN renders r ON r.id=s.render_id WHERE s.id=%s AND s.status IN ('preview','uploaded') AND r.status IN ('ready','approved')",(rid,)).fetchone()
        if not row or not row[1]:raise HTTPException(404)
        render,plan,channel,audience,digest=row
        video=inside("renders/"+render+"/final.mp4",{".mp4"})
        if video.stat().st_size>200*1024*1024:raise HTTPException(413,"Paket boyutu çok büyük")
        with video.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=digest:raise HTTPException(409,"Video değişmiş")
        manifest={"title":plan["title"],"description":plan["description"],"channel":channel,"made_for_kids":audience=="made_for_kids","synthetic_media":True,"platforms":["YouTube Shorts","Instagram Reels","TikTok"],"review_required":True,"note":"Manual platform-specific review and publication required. No platform upload is performed."}
        import os as _os
        fd,name=tempfile.mkstemp(suffix=".zip");_os.close(fd)
        try:
            with zipfile.ZipFile(name,"w",compression=zipfile.ZIP_STORED) as z:
                z.write(video,"video.mp4")
                try:z.write(inside("renders/"+render+"/cover.jpg",{".jpg"}),"cover.jpg")
                except (OSError,ValueError):pass
                z.writestr("publication.json",json.dumps(manifest,ensure_ascii=False,indent=2))
                z.writestr("caption.txt",plan["title"]+"\n\n"+plan["description"])
        except Exception:
            Path(name).unlink(missing_ok=True)
            raise
        return FileResponse(name,media_type="application/zip",filename="social-video-"+rid+".zip",background=BackgroundTask(Path(name).unlink,missing_ok=True))

    @app.post("/studio/{rid}/upload")
    def upload(rid:str,reviewed:str=Form(""),hook_ok:str=Form(""),visual_ok:str=Form(""),audio_ok:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if any(v!="yes" for v in (reviewed,hook_ok,visual_ok,audio_ok)):raise HTTPException(422,"Kalite kontrolü ve yükleme onayı gerekli")
        if os.getenv("YOUTUBE_BRIDGE_ENABLED","false").lower()!="true":raise HTTPException(409,"YouTube köprüsü kapalı")
        with psycopg.connect() as c:
            cid,_,plan,render=get(c,rid,"preview")
            ch=c.execute("SELECT ch.external_channel_id,ch.profile->>'audience' FROM contents x JOIN channels ch ON ch.id=x.channel_id WHERE x.id=%s",(cid,)).fetchone()
            if not ch or ch[1] not in ("general","made_for_kids") or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",ch[0] or ""):raise HTTPException(409,"Kanal kimliği eksik")
            if cloud_mode():
                from pathlib import Path
                token_dir=os.getenv("YOUTUBE_TOKEN_DIR","")
                if not token_dir or not (Path(token_dir)/(ch[0]+".json")).is_file():raise HTTPException(409,"Bu kanalın OAuth bağlantısı eksik")
            rr=c.execute("SELECT status,sha256,quality_report FROM renders WHERE id=%s FOR UPDATE",(render,)).fetchone()
            if not rr or rr[0] not in ("ready","approved"):raise HTTPException(409)
            if rr[2] and rr[2].get("errors"):raise HTTPException(409,"Teknik kalite kontrolü başarısız")
            with inside("renders/"+render+"/final.mp4",{".mp4"}).open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
            if digest!=rr[1]:raise HTTPException(409,"Demo değişmiş")
            pub=uuid.uuid4().hex
            if not c.execute("INSERT INTO publication_outbox(id,render_id,channel_id,title,description,made_for_kids,synthetic_media,digest) VALUES (%s,%s,%s,%s,%s,%s,true,%s) ON CONFLICT DO NOTHING RETURNING id",(pub,render,ch[0],plan["title"],plan["description"],ch[1]=="made_for_kids",digest)).fetchone():raise HTTPException(409,"Yükleme zaten kayıtlı")
            c.execute("UPDATE renders SET status='approved' WHERE id=%s",(render,))
            c.execute("UPDATE studio_runs SET status='uploading',publication_id=%s,updated_at=now() WHERE id=%s",(pub,rid))
        return redirect()
    @app.post("/studio/{rid}/release")
    def release(rid:str,mode:str=Form(...),when:str=Form(""),reviewed:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        from datetime import datetime,timezone,timedelta
        from zoneinfo import ZoneInfo
        if reviewed!="yes" or mode not in ("now","schedule"):raise HTTPException(422,"Herkese açık yayın için ayrı onay gerekli")
        at=None
        if mode=="schedule":
            try:
                at=datetime.strptime(when,"%Y-%m-%dT%H:%M").replace(tzinfo=ZoneInfo("Europe/Istanbul"))
                now=datetime.now(timezone.utc)
                if not now+timedelta(minutes=15)<=at<=now+timedelta(days=30):raise ValueError()
            except ValueError:raise HTTPException(422,"Yayın zamanı 15 dakika–30 gün ileride olmalı (Türkiye)")
        elif when:raise HTTPException(422,"Şimdi yayın için zaman alanını boş bırakın")
        with psycopg.connect() as c:
            row=c.execute("SELECT p.id,p.channel_id,p.performance,p.release_status,p.remote_id FROM studio_runs s JOIN publication_outbox p ON p.id=s.publication_id WHERE s.id=%s AND s.status='uploaded' AND p.status='private_uploaded' FOR UPDATE OF p",(rid,)).fetchone()
            if not row or not row[4] or (row[2] or {}).get("privacy")!="private" or row[3] not in (None,"expired"):raise HTTPException(409,"Gizli video doğrulanmalı; tekrarlı/belirsiz yayın isteği kabul edilmez")
            if not release_permission(row[1]):raise HTTPException(409,"Ek yayın OAuth izni eksik")
            c.execute("UPDATE publication_outbox SET release_status='queued',release_at=%s,release_requested_at=now(),release_error=NULL,updated_at=now() WHERE id=%s",(at,row[0]))
        return redirect()

    @app.post("/studio/{rid}/refresh_metrics")
    def refresh_metrics(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            row=c.execute("SELECT publication_id FROM studio_runs WHERE id=%s AND status='uploaded'",(rid,)).fetchone()
            if not row or not row[0]:raise HTTPException(409,"Önce gizli yükleme tamamlanmalı")
            c.execute("UPDATE publication_outbox SET metrics_checked_at=NULL WHERE id=%s AND status='private_uploaded' AND (metrics_checked_at IS NULL OR metrics_checked_at<now()-interval '60 seconds')",(row[0],))
        return redirect()

    @app.post("/studio/{rid}/reject")
    def reject(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            row=c.execute("SELECT status FROM studio_runs WHERE id=%s FOR UPDATE",(rid,)).fetchone()
            if not row or row[0] not in ("quotes","local_review","flow_waiting","montage_review","preview"):raise HTTPException(409)
            c.execute("UPDATE studio_runs SET status='rejected',updated_at=now() WHERE id=%s",(rid,))
            c.execute("UPDATE generations SET status='cancelled',reserved_at=NULL WHERE studio_run_id=%s AND status IN ('quote_queued','quoted','local_planned','flow_waiting')",(rid,))
        return redirect()

    @app.post("/studio/{rid}/archive")
    def archive(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            if not c.execute("UPDATE studio_runs SET archived_at=CASE WHEN archived_at IS NULL THEN now() ELSE NULL END WHERE id=%s AND status='failed'",(rid,)).rowcount:raise HTTPException(409,"Yalnızca başarısız kayıt arşivlenebilir")
        return redirect()

    @app.post("/studio/{rid}/remake_cloud")
    def remake_cloud(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if not cloud_mode() or os.getenv("HIGGSFIELD_BRIDGE_ENABLED")!="true" or not os.getenv("YOUTUBE_DATA_API_KEY") or not os.getenv("LLM_API_KEY") or os.getenv("WORKER_ENABLED")!="true":raise HTTPException(409,"Bulut ve araştırma bağlantıları gerekli")
        with psycopg.connect() as c:
            c.execute("SELECT id FROM factory_settings WHERE id=1 FOR UPDATE")
            row=c.execute("SELECT content_id,status,publication_id FROM studio_runs WHERE id=%s FOR UPDATE",(rid,)).fetchone()
            if not row or row[1]!="rejected" or row[2]:raise HTTPException(409,"Yalnızca durdurulmuş yerel deneme yeniden hazırlanabilir")
            cid=row[0]
            c.execute("SELECT id FROM contents WHERE id=%s FOR UPDATE",(cid,))
            rows=c.execute("SELECT engine,status,reserved_at,job_id FROM generations WHERE studio_run_id=%s FOR UPDATE",(rid,)).fetchall()
            if not rows or any(engine!="mac_wan" or st not in ("downloaded","cancelled","failed") or reserved or job for engine,st,reserved,job in rows):raise HTTPException(409,"Önce eski sağlayıcı işlemini kontrol edin")
            if c.execute("SELECT 1 FROM jobs WHERE content_id=%s AND status IN ('queued','running')",(cid,)).fetchone() or c.execute("SELECT 1 FROM generations WHERE content_id=%s AND status IN ('quote_queued','quoting','quoted','approved','submitting','submitted','polling','unknown','local_running','local_queued')",(cid,)).fetchone():raise HTTPException(409,"Mevcut üretim sürüyor")
            if not c.execute("INSERT INTO studio_runs(id,content_id) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING id",(uuid.uuid4().hex,cid)).fetchone():raise HTTPException(409,"Bu fikir zaten aktif")
            c.execute("UPDATE factory_settings SET paused=false WHERE id=1")
        return redirect()

    @app.post("/studio/{rid}/resume")
    def resume(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            c.execute("SELECT id FROM factory_settings WHERE id=1 FOR UPDATE")
            row=c.execute("SELECT content_id,status,pipeline_id,render_id,publication_id FROM studio_runs WHERE id=%s FOR UPDATE",(rid,)).fetchone()
            if not row or row[1]!="failed" or row[3] or row[4]:raise HTTPException(409,"Yalnızca başarısız metin aşaması tekrar başlatılabilir")
            cid,_,pid,_,_=row
            c.execute("SELECT id FROM contents WHERE id=%s FOR UPDATE",(cid,))
            if c.execute("SELECT 1 FROM generations WHERE studio_run_id=%s",(rid,)).fetchone():raise HTTPException(409,"Sahne işlemi mevcut; otomatik tekrar yapılamaz")
            if c.execute("SELECT 1 FROM studio_runs WHERE content_id=%s AND id<>%s AND status NOT IN ('failed','rejected','uploaded')",(cid,rid)).fetchone():raise HTTPException(409,"Başka üretim mevcut")
            if c.execute("SELECT 1 FROM jobs WHERE content_id=%s AND status IN ('queued','running')",(cid,)).fetchone():raise HTTPException(409,"Mevcut görevler sürüyor")
            if not pid:
                c.execute("UPDATE studio_runs SET status='research_queued',error=NULL,updated_at=now() WHERE id=%s",(rid,))
                c.execute("UPDATE factory_settings SET paused=false WHERE id=1")
                return redirect()
            jobs=c.execute("SELECT id,status,result FROM jobs WHERE pipeline_id=%s ORDER BY id FOR UPDATE",(pid,)).fetchall()
            if len(jobs)!=8:raise HTTPException(409,"Eksik görev zinciri")
            for jid,status,result in jobs:
                if status=="failed" or (status=="cancelled" and result=="Upstream task did not complete"):
                    c.execute("UPDATE jobs SET status='queued',result=NULL,started_at=NULL,finished_at=NULL WHERE id=%s",(jid,))
                elif status!="completed":raise HTTPException(409,"Manuel iptal edilen görevler yeniden başlatılmaz")
            c.execute("UPDATE studio_runs SET status='drafts',error=NULL,updated_at=now() WHERE id=%s",(rid,))
            c.execute("UPDATE factory_settings SET paused=false WHERE id=1")
        return redirect()

    @app.post("/studio/{rid}/local")
    def local(rid:str,reviewed:str=Form(""),token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if reviewed!="yes":raise HTTPException(422,"Yerel demo onayı gerekli")
        if os.getenv("LOCAL_ENGINE_ENABLED","false")!="true" or not local_engine.ready():raise HTTPException(409,"Yerel üretim motoru hazır değil")
        with psycopg.connect() as c:
            c.execute("SELECT id FROM factory_settings WHERE id=1 FOR UPDATE")
            run=c.execute("SELECT status FROM studio_runs WHERE id=%s FOR UPDATE",(rid,)).fetchone()
            if not run or run[0] not in ("quotes","local_review"):raise HTTPException(409,"Üretim zaten başlamış")
            rows=c.execute("SELECT status,reserved_at,job_id FROM generations WHERE studio_run_id=%s FOR UPDATE",(rid,)).fetchall()
            if len(rows)!=4 or any(st not in ("local_planned","quoted","quote_queued") or reserved or job for st,reserved,job in rows):raise HTTPException(409,"Önce mevcut sağlayıcı işlemini kontrol edin")
            c.execute("UPDATE generations SET engine=%s,status='local_queued',cost=0,updated_at=now() WHERE studio_run_id=%s",(local_engine.engine_name(),rid))
            c.execute("UPDATE studio_runs SET status='generating',updated_at=now() WHERE id=%s",(rid,))
            c.execute("UPDATE factory_settings SET paused=false WHERE id=1")
        return redirect()

    @app.post("/studio/{rid}/paid_quote")
    def paid_quote(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        if local_engine.engine_name()=="mac_wan":raise HTTPException(409,"Premium üretim Mac modunda kapalı")
        with psycopg.connect() as c:
            get(c,rid,"local_review")
            rows=c.execute("SELECT status,reserved_at,job_id FROM generations WHERE studio_run_id=%s FOR UPDATE",(rid,)).fetchall()
            if len(rows)!=4 or any(st!="local_planned" or reserved or job for st,reserved,job in rows):raise HTTPException(409,"Sahne durumu değişti")
            c.execute("UPDATE generations SET engine='higgsfield',provider_model=%s,status='quote_queued',cost=NULL,updated_at=now() WHERE studio_run_id=%s",("wan3_0" if cloud_mode() else "seedance_2_5",rid))
            c.execute("UPDATE studio_runs SET status='quotes',updated_at=now() WHERE id=%s",(rid,))
        return redirect()

    @app.post("/studio/{rid}/refresh_research")
    def refresh_research(rid:str,token:str=Form(...),expected:str=Depends(auth)):
        check(token,expected)
        with psycopg.connect() as c:
            row=c.execute("SELECT s.status,x.title,ch.profile,s.potential FROM studio_runs s JOIN contents x ON x.id=s.content_id LEFT JOIN channels ch ON ch.id=x.channel_id WHERE s.id=%s FOR UPDATE OF s",(rid,)).fetchone()
            if not row or row[0] not in ("quotes","local_review"):raise HTTPException(409,"Üretim başlamadan araştırılabilir")
            from datetime import datetime,timezone,timedelta
            stats=row[3] or {}
            if stats.get("peak_views") is not None and stats.get("retrieved_at") and datetime.fromisoformat(stats["retrieved_at"])>datetime.now(timezone.utc)-timedelta(hours=24):raise HTTPException(409,"Geniş araştırma son 24 saat içinde yapıldı")
            snap=research(row[1],related=NICHE_QUERIES.get((row[2] or {}).get("handle"),[]))
            c.execute("UPDATE studio_runs SET potential=%s::jsonb,updated_at=now() WHERE id=%s",(json.dumps(potential(snap)),rid))
            c.execute("UPDATE contents SET research_snapshot=%s::jsonb WHERE id=(SELECT content_id FROM studio_runs WHERE id=%s)",(json.dumps(snap),rid))
        return redirect()
