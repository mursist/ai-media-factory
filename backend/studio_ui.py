"""Local, dependency-free studio shell and navigation."""
CSS = """
:root{color-scheme:dark;--bg:#0b1120;--surface:#121c2e;--line:#26354b;--muted:#98a9c1;--accent:#71e0c0}
body{background:radial-gradient(ellipse at 70% 0%,#162942 0%,#0b1120 55%);font:14px 'Segoe UI',system-ui,sans-serif;color:#e6edf8}
.factory-shell{display:grid;grid-template-columns:238px minmax(0,1fr);min-height:100vh}
.factory-side{position:sticky;top:0;height:100vh;overflow:auto;padding:24px 14px;background:#0d1626;border-right:1px solid var(--line)}
.factory-brand{font-weight:800;letter-spacing:.06em;font-size:16px;color:var(--accent);padding:0 10px 26px}.factory-brand small{display:block;letter-spacing:.03em;font-size:11px;font-weight:500;margin-top:8px;color:var(--muted)}
.factory-nav{display:grid;gap:5px}.factory-nav a{display:flex;gap:12px;align-items:center;padding:12px 13px;border-radius:9px;text-decoration:none;color:#b8c7da;font-weight:600}.factory-nav a:hover,.factory-nav a.active{background:#203349;color:#a4f2dc}.factory-nav span{width:20px;text-align:center}
.factory-main{min-width:0;width:100%;max-width:1600px;margin:0 auto;padding:24px 32px 64px;align-self:start}.factory-top{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:28px}.factory-top h1{font-size:25px;color:#f0f5ff;letter-spacing:-.025em}.factory-top p{color:var(--muted);margin:6px 0 0}.local-status{border:1px solid #275648;border-radius:99px;padding:8px 14px;color:var(--accent);font-size:12px;white-space:nowrap}
.factory-page{min-width:0}.factory-page[hidden]{display:none!important}.factory-page h2{font-size:22px;margin:20px 0 12px;letter-spacing:-.02em}.factory-page h3{font-size:15px}.factory-page>p{color:var(--muted);line-height:1.6}
.grid{grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}
article,.column{background:linear-gradient(145deg,#17243a,#131e30);border:1px solid var(--line);border-radius:13px;padding:16px;min-width:0}article p{line-height:1.55}article small{color:var(--muted)}
.factory-page>form{display:flex;align-items:end;flex-wrap:wrap;gap:10px;padding:16px;margin:12px 0;background:var(--surface);border:1px solid var(--line);border-radius:12px}
input,textarea,select,button{font:inherit;margin:0;border:1px solid #334660;border-radius:8px;padding:10px 12px;color:#e8edf7;background:#0b1423;max-width:100%}
input:not([type=checkbox]):not([type=hidden]),select{min-width:110px}textarea{min-height:90px;flex:1 1 260px;resize:vertical}input[type=checkbox]{accent-color:var(--accent);margin-right:6px}label{display:inline-flex;align-items:center;flex-wrap:wrap;gap:5px;color:#c0cede}
button{background:#72ddbc;color:#0a251e;font-weight:650;border:0;cursor:pointer}button:hover{background:#a1f6d9}a{color:#85e6c9}input:focus,select:focus,textarea:focus,button:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.board{align-items:flex-start;max-width:100%;overflow:auto;gap:12px;scrollbar-color:#506782 #0e1828}.column{flex:0 0 235px;max-height:510px;overflow:auto;scrollbar-color:#506782 #0e1828;padding:12px}.column h3{position:sticky;top:0;background:#17243a;margin:0 0 10px;padding:9px 0;z-index:1}.column article{padding:12px;background:#101b2c}.column article p{margin:8px 0}.column form{display:flex;flex-wrap:wrap;gap:6px}
.hero{padding:24px;border:1px solid #314961;background:linear-gradient(120deg,#19374a,#1e2546);border-radius:16px;margin:8px 0 20px}.hero h2{margin:0 0 10px}.hero p{color:#c3d4e8;line-height:1.6}
.channel-state{display:inline-block;border:1px solid #5b4d2e;color:#f0cc85;padding:5px 8px;border-radius:6px;font-size:12px;margin:7px 0}.channel-state.created{border-color:#315b59;color:#8fe3cc}.channel-card .handle{color:#9aaec8;font-size:12px}.channel-card h3{font-size:17px;margin:5px 0}.channel-card form{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.channel-card input{width:100%;min-width:0}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:12px 0}.kpi-grid article{margin:0}.kpi-grid strong{font-size:27px;display:block;margin-top:8px}.job-result{white-space:pre-wrap;max-height:280px;overflow:auto}.office{max-width:100%}
@media(max-width:900px){.factory-shell{grid-template-columns:1fr}.factory-side{position:relative;height:auto;padding:12px}.factory-nav{display:flex;overflow-x:auto}.factory-nav a{white-space:nowrap}.factory-brand{padding:6px 10px 12px}.factory-main{padding:18px}.factory-top{flex-wrap:wrap}}

.studio-run{margin:14px 0;max-width:100%;padding:22px}.studio-run h3{font-size:20px;margin:0 0 10px}.studio-run video{max-width:100%;max-height:430px;border-radius:10px;background:#05070c;margin:8px}.studio-run progress{width:100%;height:12px;accent-color:var(--accent)}.studio-run form{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-top:12px}.studio-run details{background:#101827;border:1px solid var(--line);padding:12px;border-radius:9px;margin:12px 0}

/* Unified workspace: all sections remain on the same page. */
.factory-main{margin:0 auto;align-self:start;box-sizing:border-box}
.factory-top{position:sticky;top:0;z-index:20;background:#0b1120ed;backdrop-filter:blur(14px);padding:12px 0;margin:0 0 20px}
.factory-page{scroll-margin-top:105px;margin:0 0 18px;padding:20px;border:1px solid var(--line);border-radius:16px;background:#101a2abf}
.factory-page h2{margin-top:0}.factory-page>details>summary{cursor:pointer;font-weight:650;font-size:15px;color:#c9d8e9;padding:8px 0}
#automation{border-color:#365c61;background:linear-gradient(145deg,#182b3b,#111b2c)}
#automation>form{border-color:#355b60}.studio-run{background:#101c2e}
#jobs .grid{grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}#jobs details{margin:10px 0}#jobs pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:400px;overflow:auto;font:inherit;line-height:1.65}
.flow-steps{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6px;margin:16px 0}.flow-step{padding:10px 4px;border:1px solid #30435b;border-radius:9px;text-align:center;color:var(--muted);font-size:11px}.flow-step b{display:block;font-size:15px;margin-bottom:4px}.flow-step.done{background:#163b35;color:#a4ebcc;border-color:#31665a}.flow-step.current{background:#233c57;color:#e4f4ff;border-color:#69a6d0}.flow-step.problem{border-color:#a56a55;color:#f2b7a1}
@media(max-width:700px){.flow-steps{grid-template-columns:repeat(4,minmax(0,1fr))}.factory-top{position:static}.factory-page{padding:14px;scroll-margin-top:12px}}

.engine-status{display:flex;align-items:center;gap:12px;padding:14px 16px;border-radius:12px;border:1px solid #33465c;background:#111f30;margin:14px 0}.engine-status small{display:block;margin-top:4px;color:var(--muted)}.engine-dot{width:11px;height:11px;border-radius:50%;background:#e4b96d;box-shadow:0 0 0 5px #e4b96d1c}.engine-dot.online{background:#71e0c0;box-shadow:0 0 0 5px #71e0c01c}.engine-tag{margin-left:auto;font-size:11px;color:var(--muted);letter-spacing:.06em}.scene-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:15px 0}.scene-tile{display:grid;gap:8px;padding:14px;border-radius:12px;border:1px solid #2f435a;background:#16243a}.scene-tile small{font-size:10px;letter-spacing:.05em;color:var(--muted)}.scene-tile b{color:#e4eff9}.scene-tile span{font-size:12px;color:#88d9c5}.quality-review{display:grid;gap:10px;padding:16px;background:#17243a;border:1px solid #344860;border-radius:12px;flex:1 1 100%}.quality-review label{justify-content:flex-start}.studio-run h3{overflow-wrap:anywhere}.section-body{padding-top:16px}

.evidence-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px}.evidence-item{display:grid;gap:7px;text-decoration:none;border:1px solid #34485c;border-radius:10px;padding:12px;background:#152339}.evidence-item b{color:#e3edf7}.evidence-item small{color:var(--muted)}.evidence-item span{font-size:12px}.evidence-item:hover{border-color:var(--accent)}

/* Operator view: a single production surface, optional technical drawer. */
.factory-shell{display:block}.factory-main{max-width:1320px;padding:20px 28px 55px}.factory-top{position:static;margin-bottom:18px;padding:10px 0}.factory-top h1{margin:0}.factory-page#automation{padding:24px;background:linear-gradient(145deg,#172638,#101a2a);border-color:#31465b}.studio-intro h2{font-size:27px;letter-spacing:-.04em;margin:0 0 8px}.studio-intro p{color:var(--muted);margin:0 0 16px}.quick-start{align-items:center!important;gap:16px!important}.quick-start label{flex:1;display:flex;gap:12px;font-weight:600}.quick-start select{flex:1;min-width:180px}.quick-start button{padding:13px 20px}.studio-tabs{display:flex;gap:8px;flex-wrap:wrap;margin:20px 0 12px}.studio-tabs button{background:#101b2c;color:#acbdd1;border:1px solid #30445a;font-size:13px;padding:9px 12px}.studio-tabs button[aria-pressed=true]{color:#a4f2dc;background:#183a39;border-color:#426c66}.studio-tabs button span{font-size:11px;margin-left:4px;color:inherit}.run-channel{font-size:11px;font-weight:700;color:#8edbc7;margin-bottom:7px;letter-spacing:.04em}.studio-run[hidden],#studio-empty[hidden]{display:none!important}.advanced-settings{margin-top:18px;border:1px solid var(--line);border-radius:12px;background:#111b2b;padding:14px 18px}.advanced-settings>summary{cursor:pointer;color:var(--muted);font-size:13px}.advanced-settings .factory-side{position:static;height:auto;padding:10px 0;overflow:visible;border:0;background:transparent}.advanced-settings .factory-brand{display:none}.advanced-settings .factory-nav{display:flex;flex-wrap:wrap;gap:4px}.advanced-settings .factory-nav a{font-size:12px;padding:8px}.advanced-settings .factory-page{scroll-margin-top:16px}
@media(max-width:700px){.factory-main{padding:12px}.factory-page#automation{padding:14px}.quick-start label{flex-basis:100%}.quick-start button{width:100%}}
.scene-progress{display:grid;gap:8px;margin:16px 0 8px;padding:14px;background:#101a29;border:1px solid #34465c;border-radius:10px}.scene-progress small{display:block;color:var(--muted);margin-top:4px}.scene-progress progress{height:8px}.scene-grid{grid-template-columns:repeat(auto-fit,minmax(175px,1fr));align-items:start}.scene-tile video{display:block;width:100%;aspect-ratio:9/16;object-fit:contain;max-height:320px;margin:0;background:#070d17}.scene-placeholder{display:grid;place-items:center;aspect-ratio:9/16;max-height:320px;background:#101a29;border:1px dashed #34465c;border-radius:8px;text-align:center;padding:8px;color:var(--muted);font-size:12px}.scene-tile details{margin:4px 0;padding:8px;overflow-wrap:anywhere;font-size:12px}.scene-download{font-size:12px;text-align:center;padding:7px;border:1px solid #34465c;border-radius:7px;text-decoration:none}.scene-tile .flow-error{color:#efb29c}.scene-tile small[data-elapsed-from]{font-variant-numeric:tabular-nums}
@media(max-width:700px){.scene-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""
NAV = [("home","⌂","Genel bakış"),("automation","▶","Tek tuşlu üretim"),("office","▦","AI Office"),("channels","▣","Kanallar"),("production","▤","Üretim hattı"),("jobs","✦","Ajan görevleri"),("research","⌕","Trend araştırması"),("generation","◈","Higgsfield"),("render","▸","Montaj ve onay"),("publish","↑","YouTube yayın"),("calendar","▧","Yayın takvimi"),("finance","₺","Gelir ve kredi")]
def navigation():
    return '<aside class="factory-side"><div class="factory-brand">MEDIA / FACTORY<small>STUDIO OS · WINDOWS</small></div><nav class="factory-nav">'+''.join(f'<a href="#{key}" data-page="{key}"><span>{icon}</span>{label}</a>' for key,icon,label in NAV)+'</nav></aside>'
JS = """
<script>
(()=>{
const links=[...document.querySelectorAll('[data-page]')];
const sections=links.map(a=>document.getElementById(a.dataset.page)).filter(Boolean);
function reveal(id){const el=document.getElementById(id);if(!el)return;const parent=el.closest('#advanced-settings');if(parent)parent.open=true;const d=el.querySelector(':scope > details');if(d)d.open=true;el.scrollIntoView({block:'start'});}
function active(){let current=sections[0];for(const el of sections)if(el.getBoundingClientRect().top<=145)current=el;for(const a of links){a.classList.toggle('active',a.dataset.page===current?.id);if(a.dataset.page===current?.id)a.setAttribute('aria-current','location');else a.removeAttribute('aria-current');}}
for(const a of links)a.addEventListener('click',e=>{e.preventDefault();history.replaceState(null,'','#'+a.dataset.page);reveal(a.dataset.page);active();});
document.addEventListener('submit',e=>{if(e.target.matches('form[method="post"]'))try{sessionStorage.setItem('factory-return',e.target.closest('.factory-page')?.id||'automation')}catch(err){}});
let target=location.hash.slice(1);try{if(!target)target=sessionStorage.getItem('factory-return')||'';sessionStorage.removeItem('factory-return')}catch(e){}if(target&&document.getElementById(target))requestAnimationFrame(()=>reveal(target));window.addEventListener('scroll',active,{passive:true});window.addEventListener('hashchange',()=>reveal(location.hash.slice(1)));active();
const channel=document.getElementById('studio-channel');
const tabs=[...document.querySelectorAll('[data-run-filter]')];
let filter='all';
try{const saved=sessionStorage.getItem('factory-channel');if(channel&&saved!==null&&[...channel.options].some(o=>o.value===saved))channel.value=saved;const f=sessionStorage.getItem('factory-filter');if(tabs.some(t=>t.dataset.runFilter===f))filter=f;}catch(e){}
function filterRuns(){
 const cards=[...document.querySelectorAll('#studio-runs .studio-run')];
 const scoped=cards.filter(c=>!channel||channel.value==='0'||c.dataset.channel===channel.value);
 const matches=(c,cat)=>cat==='all'?c.dataset.category!=='archive':cat==='videos'?c.dataset.hasVideo==='true':c.dataset.category===cat;
 let visible=0;
 for(const card of cards){const show=scoped.includes(card)&&matches(card,filter);card.hidden=!show;if(show)visible++;}
 for(const t of tabs){const cat=t.dataset.runFilter;t.setAttribute('aria-pressed',String(cat===filter));t.querySelector('span').textContent=String(scoped.filter(c=>matches(c,cat)).length);}
 const empty=document.getElementById('studio-empty');if(empty)empty.hidden=visible!==0;
}
channel?.addEventListener('change',()=>{try{sessionStorage.setItem('factory-channel',channel.value)}catch(e){}filterRuns()});
for(const t of tabs)t.addEventListener('click',()=>{filter=t.dataset.runFilter;try{sessionStorage.setItem('factory-filter',filter)}catch(e){}filterRuns()});
document.querySelector('.quick-start')?.addEventListener('submit',()=>{try{sessionStorage.setItem('factory-filter','all')}catch(e){}});
filterRuns();
function updateTimers(){for(const e of document.querySelectorAll('[data-elapsed-from]')){const start=Date.parse(e.dataset.elapsedFrom);if(Number.isFinite(start)){const seconds=Math.max(0,Math.floor((Date.now()-start)/1000));e.textContent=Math.floor(seconds/60)+' dk '+String(seconds%60).padStart(2,'0')+' sn';}}}
updateTimers();setInterval(updateTimers,1000);
let busy=false;
function safe(el){return el&&!el.contains(document.activeElement)&&!el.querySelector('details[open],input:checked')&&![...el.querySelectorAll('video')].some(v=>!v.paused||v.currentTime>0)}
function stableMarkup(el){const copy=el.cloneNode(true);copy.removeAttribute('hidden');for(const e of copy.querySelectorAll('[data-elapsed-from]'))e.textContent='—';return copy.outerHTML;}
function updateCard(old,fresh){
 if(safe(old)){if(stableMarkup(old)!==stableMarkup(fresh))old.replaceWith(fresh);return;}
 // Leave the playing video, checked approvals and expanded details intact.
 const progress=old.querySelector('.scene-progress'),nextProgress=fresh.querySelector('.scene-progress');
 if(progress&&nextProgress&&stableMarkup(progress)!==stableMarkup(nextProgress))progress.replaceWith(nextProgress);
 for(const tile of fresh.querySelectorAll('[data-scene-id]')){
   const current=[...old.querySelectorAll('[data-scene-id]')].find(e=>e.dataset.sceneId===tile.dataset.sceneId);
   if(current&&safe(current)&&stableMarkup(current)!==stableMarkup(tile))current.replaceWith(tile);
 }
 old.dataset.hasVideo=fresh.dataset.hasVideo;
}
async function refresh(){if(busy||document.hidden)return;const old=document.getElementById('studio-runs');if(!old)return;busy=true;try{const r=await fetch('/',{cache:'no-store'});if(!r.ok)return;const doc=new DOMParser().parseFromString(await r.text(),'text/html');const engine=document.getElementById('engine-status'),newEngine=doc.getElementById('engine-status');if(engine&&newEngine&&engine.innerHTML!==newEngine.innerHTML)engine.replaceWith(newEngine);const next=doc.getElementById('studio-runs');if(next){const existing=new Map([...old.querySelectorAll('.studio-run')].map(c=>[c.dataset.runId,c]));for(const fresh of [...next.querySelectorAll('.studio-run')]){const current=existing.get(fresh.dataset.runId);if(current){updateCard(current,fresh);existing.delete(fresh.dataset.runId);}else old.prepend(fresh);}for(const card of existing.values())if(safe(card))card.remove();filterRuns();updateTimers();}const office=document.querySelector('#office .office'),freshOffice=doc.querySelector('#office .office');if(office&&freshOffice&&!office.contains(document.activeElement)&&office.innerHTML!==freshOffice.innerHTML)office.replaceWith(freshOffice);}catch(e){}finally{busy=false}}
setInterval(refresh,10000);
})();
</script>
"""
