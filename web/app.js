const OS = {
  ubuntu:{name:"Ubuntu 24.04",color:"#e95420"}, debian:{name:"Debian 12",color:"#d70a53"},
  alma:{name:"AlmaLinux 9",color:"#4cc2e1"}, arch:{name:"Arch Linux",color:"#1793d1"}, fedora:{name:"Fedora 40",color:"#3c6eb4"}, rocky:{name:"Rocky 9",color:"#10b981"}
};

/* ============================================================ helpers */
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const ic=(n,c="")=>`<svg class="i ${c}"><use href="#i-${n}"/></svg>`;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
function toast(msg,kind="ok"){const t=document.createElement("div");t.className="toast "+kind;t.innerHTML=ic(kind==="ok"?"check":"alert")+`<span>${msg}</span>`;$("#toasts").appendChild(t);setTimeout(()=>{t.style.transition="opacity .3s, transform .3s";t.style.opacity=0;t.style.transform="translateX(30px)";setTimeout(()=>t.remove(),300)},2800)}
function modal(html){const s=document.createElement("div");s.className="scrim";s.innerHTML=`<div class="modal" role="dialog" aria-modal="true">${html}</div>`;s.addEventListener("click",e=>{if(e.target===s)s.remove()});document.body.appendChild(s);return s}
const osIcon=k=>`<svg width="22" height="22" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="${OS[k].color}"/><circle cx="12" cy="12" r="3.4" fill="#fff" opacity=".92"/></svg>`;


/* ===== v2 helpers ===== */
const ACC={orange:["#ffa12b","#ff7a00","rgba(255,161,43,.16)"],violet:["#9b8cff","#6d5cff","rgba(155,140,255,.16)"],cyan:["#38d6ff","#0ea5e9","rgba(56,214,255,.16)"],green:["#35e0a1","#10b981","rgba(53,224,161,.16)"],pink:["#ff6fae","#ec4899","rgba(255,111,174,.16)"]};
let ACCENT="#ffa12b";
function setAccent(k){const a=ACC[k]||ACC.orange,r=document.documentElement.style;r.setProperty("--o",a[0]);r.setProperty("--o2",a[1]);r.setProperty("--oglow",a[2]);ACCENT=a[0];try{localStorage.setItem("lc_accent",k)}catch(e){}$$(".acc i").forEach(i=>i.classList.toggle("sel",i.dataset.accent===k))}
try{const k=localStorage.getItem("lc_accent");if(k&&ACC[k])setAccent(k)}catch(e){}
const REDUCE=matchMedia("(prefers-reduced-motion: reduce)").matches;
function confetti(x=innerWidth/2,y=innerHeight/2,n=120){if(REDUCE)return;const c=document.createElement("canvas");c.style.cssText="position:fixed;inset:0;width:100%;height:100%;z-index:200;pointer-events:none";document.body.appendChild(c);const r=devicePixelRatio||1;c.width=innerWidth*r;c.height=innerHeight*r;const g=c.getContext("2d");g.scale(r,r);const cols=[ACCENT,"#ffffff","#ffd157","#35e0a1","#6aa8ff"];
 const P=Array.from({length:n},()=>{const a=Math.random()*Math.PI*2,sp=4+Math.random()*9;return{x,y,vx:Math.cos(a)*sp,vy:Math.sin(a)*sp-6,w:5+Math.random()*6,h:3+Math.random()*5,rot:Math.random()*6,vr:(Math.random()-.5)*.4,col:cols[Math.random()*cols.length|0]}});
 let t=0;(function f(){t++;g.clearRect(0,0,innerWidth,innerHeight);P.forEach(p=>{p.vy+=.28;p.vx*=.99;p.x+=p.vx;p.y+=p.vy;p.rot+=p.vr;g.save();g.translate(p.x,p.y);g.rotate(p.rot);g.fillStyle=p.col;g.globalAlpha=Math.max(0,1-t/120);g.fillRect(-p.w/2,-p.h/2,p.w,p.h);g.restore()});if(t<130)requestAnimationFrame(f);else c.remove()})()}
function tower(on=true){const cx=150,w=84,h=15,gap=4,n=7,yb=170;let o="";
 const pw=w+22,py=yb+8;
 o+=`<path d="M${cx} ${py} L${cx+pw} ${py+pw/2} L${cx} ${py+pw} L${cx-pw} ${py+pw/2}Z" fill="var(--o)"/><path d="M${cx-pw} ${py+pw/2} L${cx} ${py+pw} L${cx} ${py+pw+10} L${cx-pw} ${py+pw/2+10}Z" fill="var(--o2)" opacity=".75"/><path d="M${cx+pw} ${py+pw/2} L${cx} ${py+pw} L${cx} ${py+pw+10} L${cx+pw} ${py+pw/2+10}Z" fill="var(--o2)"/>`;
 for(let i=0;i<n;i++){const t=yb-i*(h+gap);
  o+=`<path d="M${cx-w} ${t+w/2} L${cx} ${t+w} L${cx} ${t+w+h} L${cx-w} ${t+w/2+h}Z" fill="#17181c"/><path d="M${cx+w} ${t+w/2} L${cx} ${t+w} L${cx} ${t+w+h} L${cx+w} ${t+w/2+h}Z" fill="#24262c"/><path d="M${cx} ${t} L${cx+w} ${t+w/2} L${cx} ${t+w} L${cx-w} ${t+w/2}Z" fill="#30333b"/>`;
  for(let k=0;k<3;k++){const f=.12+k*.1,x=cx-w+w*f,y=t+w/2+(w/2)*f+h/2;const col=(i+k)%3?"var(--o)":"#35e0a1";o+=`<circle class="led" style="--d:${((i*3+k)*.31).toFixed(2)}s" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2" fill="${on?col:"#4a4a52"}"/>`}
  o+=`<path d="M${cx-w} ${t+w/2} L${cx} ${t+w} L${cx+w} ${t+w/2}" fill="none" stroke="var(--o)" stroke-opacity="${i===n-1?.9:.22}" stroke-width="1.4"/>`}
 return `<svg viewBox="0 0 300 310" class="tower ${on?"":"dim"}" role="img" aria-label="Server rack">${o}</svg>`}
const rg=(k,v,label,col,sz=60)=>{const r=sz/2-5,c=+(2*Math.PI*r).toFixed(1);return `<div class="rg"><div class="ring" data-k="${k}" data-v="${v}" data-c="${c}" style="width:${sz}px;height:${sz}px;--col:${col};--sw:${sz>80?7:5}"><svg width="${sz}" height="${sz}" viewBox="0 0 ${sz} ${sz}"><circle class="trk" cx="${sz/2}" cy="${sz/2}" r="${r}"/><circle class="val" cx="${sz/2}" cy="${sz/2}" r="${r}" stroke-dasharray="${c}" stroke-dashoffset="${c}"/></svg><b style="font-size:${sz>80?18:13}px">0%</b></div><small>${label}</small></div>`};
function setRing(el,v){v=clamp(v,0,100);const c=+el.dataset.c;$(".val",el).style.strokeDashoffset=c*(1-v/100);$("b",el).textContent=Math.round(v)+"%"}
function countUp(el,to){if(REDUCE){el.textContent=to;return}const t0=performance.now();(function f(t){const k=clamp((t-t0)/800,0,1),e=1-Math.pow(1-k,3);el.textContent=Math.round(to*e);if(k<1)requestAnimationFrame(f)})(t0)}
const MARKS=[["Mumbai",19.07,72.88],["Singapore",1.35,103.8],["Frankfurt",50.11,8.68]];
function Globe(cv,marks){
 const POLY=[
 [[-168,66],[-140,70],[-95,72],[-80,65],[-62,58],[-55,48],[-70,42],[-76,35],[-81,25],[-97,26],[-105,22],[-95,16],[-85,10],[-79,8],[-92,15],[-110,24],[-117,32],[-124,40],[-125,49],[-135,58],[-150,60],[-165,62]],
 [[-55,60],[-20,70],[-30,83],[-60,80]],
 [[-78,8],[-62,11],[-50,0],[-35,-6],[-40,-22],[-48,-28],[-58,-38],[-65,-55],[-72,-50],[-72,-30],[-71,-18],[-81,-5],[-78,2]],
 [[-10,36],[-9,43],[-2,48],[5,52],[8,57],[12,66],[25,71],[40,68],[40,55],[30,45],[28,41],[20,40],[15,38],[8,44],[-2,37]],
 [[-6,50],[1,51],[-2,58],[-6,57]],
 [[-17,21],[-10,32],[10,37],[32,31],[43,12],[51,11],[40,-3],[40,-15],[33,-27],[20,-35],[12,-18],[9,-1],[-8,4],[-17,14]],
 [[28,41],[40,55],[60,70],[100,77],[140,72],[180,67],[160,55],[142,46],[130,35],[122,30],[120,22],[108,10],[104,1],[98,8],[92,22],[80,8],[73,18],[67,25],[57,25],[48,30],[36,36]],
 [[130,31],[141,36],[142,45],[137,36]],
 [[95,5],[106,-6],[120,-9],[140,-8],[130,-2],[110,2]],
 [[114,-22],[130,-12],[142,-11],[153,-26],[147,-39],[135,-35],[115,-34]]];

 const inP=(x,y,p)=>{let c=false;for(let i=0,j=p.length-1;i<p.length;j=i++){const a=p[i],b=p[j];if((a[1]>y)!=(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])c=!c}return c};
 const R=Math.PI/180,dots=[];
 if(!Globe.cache){Globe.cache=[];for(let la=-80;la<=84;la+=2.4){const stp=2.4/Math.max(.25,Math.cos(la*R));for(let lo=-180;lo<180;lo+=stp){if(POLY.some(p=>inP(lo,la,p)))Globe.cache.push([lo*R,la*R])}}}
 const D=Globe.cache;const ctx=cv.getContext("2d");let rot=-1.1,drag=false,lx=0,W=0;
 function size(){const d=Math.min(cv.clientWidth,600),r=devicePixelRatio||1;cv.width=d*r;cv.height=d*r;W=d;ctx.setTransform(r,0,0,r,0,0)}
 size();new ResizeObserver(size).observe(cv);
 const proj=(lo,la)=>[Math.cos(la)*Math.sin(lo+rot),Math.sin(la),Math.cos(la)*Math.cos(lo+rot)];
 function draw(t){const r=W*.43,cx=W/2,cy=W/2;ctx.clearRect(0,0,W,W);
  const halo=ctx.createRadialGradient(cx,cy,r*.9,cx,cy,r*1.25);halo.addColorStop(0,ACCENT+"2a");halo.addColorStop(1,ACCENT+"00");ctx.fillStyle=halo;ctx.fillRect(0,0,W,W);
  const g=ctx.createRadialGradient(cx-r*.3,cy-r*.3,r*.1,cx,cy,r);g.addColorStop(0,"#16130c");g.addColorStop(1,"#050505");ctx.beginPath();ctx.arc(cx,cy,r,0,7);ctx.fillStyle=g;ctx.fill();ctx.lineWidth=1.5;ctx.strokeStyle="rgba(255,255,255,.22)";ctx.stroke();
  for(const d of D){const [x,y,z]=proj(d[0],d[1]);if(z<0)continue;ctx.fillStyle="rgba(255,255,255,"+(.16+z*.6)+")";ctx.fillRect(cx+x*r-1,cy-y*r-1,2,2)}
  const pts=marks.map(m=>proj(m[2]*R,m[1]*R));
  for(let i=0;i<marks.length;i++)for(let j=i+1;j<marks.length;j++){const a=pts[i],b=pts[j];if(a[2]<.1||b[2]<.1)continue;ctx.beginPath();ctx.moveTo(cx+a[0]*r,cy-a[1]*r);const mx=(a[0]+b[0])/2*1.18,my=(a[1]+b[1])/2*1.18;ctx.quadraticCurveTo(cx+mx*r,cy-my*r,cx+b[0]*r,cy-b[1]*r);ctx.strokeStyle=ACCENT+"88";ctx.lineWidth=1;ctx.stroke()}
  marks.forEach((m,i)=>{const [x,y,z]=pts[i];if(z<.05)return;const px=cx+x*r,py=cy-y*r,k=(Math.sin(t/500+i)+1)/2;
   ctx.beginPath();ctx.arc(px,py,5+k*10,0,7);ctx.fillStyle=ACCENT+Math.round(60-k*45).toString(16).padStart(2,"0");ctx.fill();
   ctx.beginPath();ctx.arc(px,py,4.2,0,7);ctx.fillStyle=ACCENT;ctx.fill();
   ctx.font="700 11px system-ui,sans-serif";const w=ctx.measureText(m[0].toUpperCase()).width+16;let bx=px+10;const by=py-26;if(bx+w>W-4)bx=px-10-w;ctx.fillStyle="rgba(16,16,19,.95)";ctx.fillRect(bx,by,w,20);ctx.strokeStyle=ACCENT+"99";ctx.strokeRect(bx+.5,by+.5,w-1,19);ctx.fillStyle="#fff";ctx.fillText(m[0].toUpperCase(),bx+8,by+14);ctx.beginPath();ctx.moveTo(px,py);ctx.lineTo(bx<px?bx+w:bx,by+10);ctx.strokeStyle=ACCENT;ctx.stroke()})}
 function loop(t){if(!cv.isConnected)return;if(!drag&&!REDUCE)rot+=.0035;draw(t);requestAnimationFrame(loop)}
 cv.addEventListener("pointerdown",e=>{drag=true;lx=e.clientX;cv.setPointerCapture(e.pointerId)});cv.addEventListener("pointermove",e=>{if(!drag)return;rot+=(e.clientX-lx)*.008;lx=e.clientX});
 const up=()=>{drag=false};cv.addEventListener("pointerup",up);cv.addEventListener("pointercancel",up);requestAnimationFrame(loop)}
function after(quiet){
 const pg=$(".page");if(quiet&&pg)pg.classList.add("quiet");
 requestAnimationFrame(()=>requestAnimationFrame(()=>$$(".ring[data-v]").forEach(r=>setRing(r,+r.dataset.v))));
 $$("[data-count]").forEach(el=>countUp(el,+el.dataset.count));
 $$("canvas[data-globe]").forEach(c=>Globe(c,MARKS));
 $$(".acc i").forEach(i=>i.classList.toggle("sel",ACC[i.dataset.accent][0]===ACCENT))}

/* smooth live chart */
function Chart(canvas,{color="#ffa12b",max=100,fmt=v=>v.toFixed(0),fill=true,grid=true,n=60}={}){
  const ctx=canvas.getContext("2d");let data=Array.from({length:n},()=>0);let W=0,H=0;
  const fit=()=>{const r=devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;canvas.width=w*r;canvas.height=h*r;ctx.setTransform(r,0,0,r,0,0);W=w;H=h;draw()};
  function draw(){ctx.clearRect(0,0,W,H);if(!W)return;
    if(grid){ctx.strokeStyle="rgba(255,255,255,.06)";ctx.lineWidth=1;for(let i=1;i<4;i++){const y=Math.round(H*i/4)+.5;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(W,y);ctx.stroke()}}
    const pad=4,px=i=>i*(W/(n-1)),py=v=>H-pad-(clamp(v,0,max)/max)*(H-pad*2);
    ctx.beginPath();ctx.moveTo(px(0),py(data[0]));
    for(let i=1;i<n;i++){const x0=px(i-1),y0=py(data[i-1]),x1=px(i),y1=py(data[i]),cx=(x0+x1)/2;ctx.bezierCurveTo(cx,y0,cx,y1,x1,y1)}
    ctx.lineWidth=2;ctx.strokeStyle=color;ctx.lineJoin="round";ctx.stroke();
    if(fill){ctx.lineTo(W,H);ctx.lineTo(0,H);ctx.closePath();const g=ctx.createLinearGradient(0,0,0,H);g.addColorStop(0,color+"44");g.addColorStop(1,color+"00");ctx.fillStyle=g;ctx.fill()}
    const lx=px(n-1),ly=py(data[n-1]);ctx.beginPath();ctx.arc(lx-1,ly,3.5,0,7);ctx.fillStyle=color;ctx.fill();ctx.beginPath();ctx.arc(lx-1,ly,7,0,7);ctx.fillStyle=color+"30";ctx.fill()}
  fit();new ResizeObserver(fit).observe(canvas);
  return {push(v){data.shift();data.push(v);draw()},seed(f){data=data.map((_,i)=>f(i));draw()},last:()=>data[n-1]};
}
let timers=[];const every=(ms,f)=>{const t=setInterval(f,ms);timers.push(t)};const clearTimers=()=>{timers.forEach(clearInterval);timers=[]};
const noise=(base,amp,t)=>clamp(base+Math.sin(t/7)*amp*.6+Math.sin(t/2.3)*amp*.3+(Math.random()-.5)*amp*.5,0,1e9);

/* ============================================================ real panel: API, state, views */
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pill=(s,sus)=>sus?'<span class="pill off"><i class="dot"></i>Suspended</span>':s==="running"?'<span class="pill on"><i class="dot"></i>Running</span>':s==="stopped"?'<span class="pill off"><i class="dot"></i>Stopped</span>':'<span class="pill busy"><i class="dot"></i>'+(s==="starting"?"Starting":"Stopping")+'</span>';
let ME=null,CFG={brand:"AxionHost",oauth:false,password_login:true},S=[],TD={},WZ={mode:"default",wings:true},BUSY={};
const HIST={},CON={};
const st={view:"overview",sid:null,tab:"overview",menu:false,sub:"general",adm:"overview"};

async function api(method,path,body){
  const r=await fetch(path,{method,credentials:"same-origin",headers:Object.assign({"X-LC":"1"},body?{"Content-Type":"application/json"}:{}),body:body?JSON.stringify(body):undefined});
  let j={};try{j=await r.json()}catch(e){}
  if(r.status===401&&path!=="/api/login"){if(ME){ME=null;render()}throw new Error("Signed out. Sign in again.")}
  if(!r.ok)throw new Error(j.error||("Request failed ("+r.status+")"));
  return j}
const fail=e=>toast(esc(e.message||e),"err");
const ago=iso=>{if(!iso)return"";const d=(Date.now()-new Date(iso).getTime())/1000;if(isNaN(d))return esc(iso);if(d<60)return"just now";if(d<3600)return Math.floor(d/60)+" min ago";if(d<86400)return Math.floor(d/3600)+" h ago";return Math.floor(d/86400)+" d ago"};
const srv=id=>S.find(x=>x.id===id);
const pct=(a,b)=>b?clamp(Math.round(a/b*100),0,100):0;
const sshCmd=s=>s.port?`ssh root@${s.ip} -p ${s.port}`:"SSH port is not set up yet";

async function loadServers(){const j=await api("GET","/api/servers");S=j.servers;S.forEach(s=>pushHist(s))}
function pushHist(s){const h=HIST[s.id]||(HIST[s.id]={cpu:[],ram:[]});h.cpu.push(s.status==="running"?s.cpuNow||0:0);h.ram.push(s.status==="running"?s.ramNow||0:0);if(h.cpu.length>60){h.cpu.shift();h.ram.shift()}}
async function ensureServer(id){if(srv(id))return true;try{const j=await api("GET","/api/servers/"+encodeURIComponent(id));j.server.extra=true;S.push(j.server);return true}catch(e){return false}}

/* ---------- routing */
function go(view,opts){Object.assign(st,{view},opts||{});location.hash=view==="server"?`server/${st.sid}/${st.tab}`:view;enter()}
async function enter(quiet){
  clearTimers();
  if(!ME){render();return}
  try{
    if(st.view==="server"){if(!await ensureServer(st.sid)){st.view="servers";toast("That server was not found","err")}else await loadTab()}
    else if(st.view==="admin")await loadAdm();
    else if(st.view==="overview"||st.view==="servers")await loadServers();
  }catch(e){fail(e)}
  render(quiet);
}
async function loadTab(){
  const s=srv(st.sid);if(!s)return;
  try{
    if(st.tab==="network"){TD.fw=await api("GET",`/api/servers/${s.id}/forwards`);try{TD.tn=await api("GET",`/api/servers/${s.id}/tunnels`)}catch(e){TD.tn={tunnels:[],err:e.message}}}
    else if(st.tab==="snapshots")TD.sn=await api("GET",`/api/servers/${s.id}/snapshots`);
    else if(st.tab==="apps"&&s.mine&&ME.ptero)TD.app=(await api("GET",`/api/servers/${s.id}/app?check=1`)).app;
  }catch(e){TD.err=e.message;if(st.tab==="snapshots")TD.sn={snapshots:[],max:ME.max_snaps,err:e.message};if(st.tab==="apps")TD.app={state:"none",err:e.message}}
}
async function loadAdm(){
  const t=st.adm;
  try{
    if(t==="overview")TD.ao=await api("GET","/api/admin/overview");
    else if(t==="servers")TD.as=await api("GET","/api/admin/servers"+(TD.aq?"?q="+encodeURIComponent(TD.aq):""));
    else if(t==="users")TD.au=await api("GET","/api/admin/users");
    else if(t==="mining")TD.am=await api("GET","/api/admin/mining");
    else if(t==="audit")TD.aa=await api("GET","/api/admin/audit");
  }catch(e){fail(e)}
}
function parseHash(){const [v,id,tab]=location.hash.slice(1).split("/");
  if(v==="server"&&id){st.view="server";st.sid=decodeURIComponent(id);st.tab=tab||"overview"}
  else if(["overview","servers","account","admin"].includes(v)&&!(v==="admin"&&ME&&!ME.admin))st.view=v;else st.view="overview"}
addEventListener("hashchange",()=>{if(!ME)return;parseHash();enter()});

/* ---------- shell */
function shell(inner,crumb){
  const nav=(v,i,l,b)=>`<a class="${st.view===v||(v==="servers"&&st.view==="server")?"act":""}" data-go="${v}">${ic(i)}<span>${l}</span>${b?`<span class="badge">${b}</span>`:""}</a>`;
  const logo='<span class="logo"><svg viewBox="0 0 24 24"><path d="M7 18a4 4 0 0 1-.6-7.96A6 6 0 0 1 18 9.5 4 4 0 0 1 17 18z"/></svg></span>';
  return `<div class="app"><aside class="side ${st.menu?"open":""}" id="side"><div class="brand">${logo}${esc(CFG.brand)}</div>
  <nav class="nav">${nav("overview","grid","Overview")}${nav("servers","server","My servers",S.length||"")}${nav("account","user","Account")}
  <div class="grp">Help</div><a data-toast="Open a ticket in the Discord server">${ic("help")}<span>Support</span></a>
  ${ME.admin?`<div class="grp">Staff</div>${nav("admin","shield","Admin")}`:""}</nav><div class="spacer"></div>
  <div class="me" data-go="account"><div class="av">${esc((ME.name||"?")[0].toUpperCase())}</div><div><b>${esc(ME.name)}</b><small>${ME.admin?"Admin":"Customer"}</small></div></div></aside>
  <div class="main"><header class="top"><button class="btn iconbtn ghost burger" data-menu aria-label="Menu">${ic("menu")}</button><div class="crumb">${crumb}</div>
  <button class="search" data-pal aria-label="Search">${ic("search")}<span>Search or jump to</span><kbd>Ctrl K</kbd></button>
  <div class="acc" aria-label="Accent colour">${Object.entries(ACC).map(([k,v])=>`<i data-accent="${k}" style="--c:${v[0]}" title="${k}"></i>`).join("")}</div></header>
  <main class="page">${inner}</main></div>
  <nav class="mbar"><a class="${st.view==="overview"?"act":""}" data-go="overview">${ic("grid")}Home</a><a class="${st.view==="servers"||st.view==="server"?"act":""}" data-go="servers">${ic("server")}Servers</a>${ME.admin?`<a class="${st.view==="admin"?"act":""}" data-go="admin">${ic("shield")}Admin</a>`:""}<a class="${st.view==="account"?"act":""}" data-go="account">${ic("user")}Account</a></nav></div>`}

function vLogin(){return `<div class="login"><div class="form"><div class="brand" style="padding:0"><span class="logo"><svg viewBox="0 0 24 24"><path d="M7 18a4 4 0 0 1-.6-7.96A6 6 0 0 1 18 9.5 4 4 0 0 1 17 18z"/></svg></span>${esc(CFG.brand)}</div>
  <h1>Your servers, one click away.</h1><p class="lead">Sign in to start, stop and manage your VPS.</p>
  ${CFG.password_login?`<form id="lform" autocomplete="on"><div class="field"><label for="le">Email</label><input class="input" id="le" type="email" autocomplete="username" required placeholder="you@gmail.com"></div>
  <div class="field"><label for="lp">Password</label><input class="input" id="lp" type="password" autocomplete="current-password" required></div><div id="lerr" class="muted" style="color:var(--bad);min-height:20px;margin:-6px 0 8px"></div>
  <button class="btn pri" style="width:100%;height:46px" type="submit">Sign in</button></form>`:""}
  ${CFG.oauth?`<a class="dbtn" href="/auth/discord" style="margin-top:12px;text-decoration:none">${ic("disc")}Continue with Discord</a>`:""}
  <small class="fine" style="margin-top:14px;display:block">Customer? Send <b>.weblogin</b> to the bot in Discord. It sends you a private sign-in link.</small></div>
  <div class="showcase"><canvas class="globe" data-globe></canvas><div class="cap"><h2>Start, stop and rebuild in seconds</h2><p>Console, backups, ports and one-click apps in one place.</p></div></div></div>`}

/* ---------- cards and pages */
function srvCard(s){
  const run=s.status==="running"&&!s.suspended;
  return `<article class="card srv spot ${run?"run":""}" data-open="${esc(s.id)}" tabindex="0" aria-label="Open ${esc(s.name)}">
  <div class="hd"><div class="os">${osIcon(s.os)}</div><div><h4>${esc(s.name)}</h4><div class="ip">${s.port?esc(s.ip)+":"+s.port:esc(s.plan)}</div></div>${pill(s.status,s.suspended)}</div>
  <div class="rings">${rg("cpu",run?s.cpuNow:0,"CPU","var(--o)",62)}${rg("ram",pct(s.ramNow,s.ram),"RAM","#6aa8ff",62)}${rg("disk",pct(s.diskNow,s.disk),"Disk","#35e0a1",62)}</div>
  <canvas data-spark="${esc(s.id)}" aria-hidden="true"></canvas>
  <div class="ft">${s.suspended?`<span class="muted" style="font-size:12.5px">${esc(s.suspended_reason||"Suspended by staff")}</span>`:run?`<button class="btn sm" data-act="restart:${esc(s.id)}">${ic("restart")}Restart</button><button class="btn sm bad" data-act="stop:${esc(s.id)}">${ic("stop")}Stop</button>`:`<button class="btn sm ok" data-act="start:${esc(s.id)}">${ic("play")}Start</button>`}
  <button class="btn sm" data-open="${esc(s.id)}:console">${ic("term")}Console</button></div></article>`}
const emptyServers=()=>`<div class="card pad" style="text-align:center;padding:42px 20px"><div class="plus" style="margin:0 auto 12px">${ic("server")}</div><h3 style="margin:0 0 6px">No servers yet</h3><p class="muted" style="margin:0">Claim a free VPS in the Discord server with the bot. It shows up here by itself.</p></div>`;

function vOverview(){
  const run=S.filter(s=>s.status==="running"&&!s.suspended).length;
  return `<section class="card ov spot"><div class="ovt"><span class="pill org">${ic("bolt")}${esc(CFG.brand)}</span><h1>Welcome back, ${esc(ME.name)}</h1><p class="muted">${S.length?`${run} of ${S.length} servers are running right now.`:"You have no servers yet."}</p>
  <div class="kpis"><div><b data-count="${S.length}">0</b><small>Servers</small></div><div><b data-count="${run}">0</b><small>Running</small></div><div><b data-count="${S.reduce((a,s)=>a+s.ram,0)}">0</b><small>GB RAM</small></div><div><b data-count="${S.reduce((a,s)=>a+s.cpu,0)}">0</b><small>vCPU</small></div></div>
  ${S.length?`<div class="row"><button class="btn pri" data-open="${esc(S[0].id)}:console">${ic("term")}Open console</button><button class="btn" data-go="servers">All servers</button></div>`:""}</div><canvas class="globe" data-globe aria-label="Globe"></canvas></section>
  <div class="hello" style="margin:18px 0 12px"><h2 style="margin:0;font-size:18px;letter-spacing:-.02em">Your servers</h2></div>
  ${S.length?`<div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(310px,1fr))">${S.map(srvCard).join("")}</div>`:emptyServers()}`}
function vServers(){return `<div class="hello"><div><h1>My servers</h1><p>Start, stop and manage every VPS you own or share.</p></div></div>${S.length?`<div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(320px,1fr))">${S.map(srvCard).join("")}</div>`:emptyServers()}`}

function sPower(s){const run=s.status==="running",busy=s.status==="starting"||s.status==="stopping";
  if(s.suspended&&!ME.admin)return `<span class="muted">Suspended: ${esc(s.suspended_reason||"")}</span>`;
  return `<button class="pwr ${busy?"busy":run?"on":"off"}" data-act="${run?"stop":"start"}:${esc(s.id)}" aria-label="${run?"Power off":"Power on"}">${ic("power")}</button>`+(run?`<button class="btn" data-act="restart:${esc(s.id)}">${ic("restart")}Restart</button><button class="btn bad" data-act="kill:${esc(s.id)}" title="Force stop">${ic("x")}Kill</button>`:"")}

function vServer(){
  const s=srv(st.sid),run=s.status==="running";
  const tabs=[["overview","Overview"],["console","Console"],["network","Network"],["snapshots","Snapshots"]];
  if(s.mine||ME.admin){tabs.push(["apps","Apps"],["settings","Settings"])}
  if(!tabs.some(t=>t[0]===st.tab))st.tab="overview";
  const body={overview:tOverview,console:tConsole,network:tNetwork,snapshots:tSnaps,apps:tApps,settings:tSettings}[st.tab](s);
  return `<section class="card sh spot"><div><div class="l1"><div class="os">${osIcon(s.os)}</div><div><h1>${esc(s.name)} <span id="spill">${pill(s.status,s.suspended)}</span></h1>
  <div class="meta"><span>${ic("pin")}${esc(s.node)}</span><span>${ic("server")}${esc((OS[s.os]||OS.ubuntu).name)}</span><span>${ic("cpu")}${s.cpu} vCPU · ${s.ram} GB · ${s.disk} GB</span>${s.owner?`<span class="mono">owner ${esc(s.owner)}</span>`:""}</div></div></div>
  <div class="rings">${rg("cpu",run?s.cpuNow:0,"CPU","var(--o)",92)}${rg("ram",pct(s.ramNow,s.ram),"Memory","#6aa8ff",92)}${rg("disk",pct(s.diskNow,s.disk),"Disk","#35e0a1",92)}</div>
  <div class="power" id="power">${sPower(s)}</div></div><div class="tw3" id="tw3">${tower(run)}</div></section>
  ${s.suspended?`<div class="banner"><div class="bi">${ic("alert")}</div><div class="tx"><b>This server is suspended</b><small>${esc(s.suspended_reason||"Contact staff in Discord.")}</small></div></div>`:""}
  <div class="tabs" role="tablist">${tabs.map(t=>`<button role="tab" class="${st.tab===t[0]?"act":""}" data-tab="${t[0]}">${t[1]}</button>`).join("")}</div>${body}`}

function tOverview(s){return `<div class="live">
  <div class="card chart"><div class="top2"><small>CPU usage</small><b id="vCpu">${(s.cpuNow||0).toFixed(0)}%</b><em>last 3 minutes</em></div><canvas id="cCpu"></canvas></div>
  <div class="card chart"><div class="top2"><small>Memory</small><b id="vRam">${(s.ramNow||0).toFixed(2)} GB</b><em>of ${s.ram} GB</em></div><canvas id="cRam"></canvas></div>
  <div class="card chart"><div class="top2"><small>Disk</small><b id="vDisk">${s.diskNow||0} GB</b><em>of ${s.disk} GB</em></div><div class="bar" style="height:10px;margin:22px 0 10px"><i style="--w:${pct(s.diskNow,s.disk)}%"></i></div><small class="muted">${pct(s.diskNow,s.disk)}% used.</small></div>
  <div class="card pad"><h3>Connect with SSH</h3><div class="copy"><code id="ssh">${esc(sshCmd(s))}</code><button data-copy="ssh">Copy</button></div></div></div>
  <div class="card pad" style="margin-top:16px"><h3>Details</h3><dl class="kv"><dt>Plan</dt><dd>${esc(s.plan)}</dd><dt>Uptime</dt><dd id="vUp">${esc(s.up||"-")}</dd><dt>Operating system</dt><dd>${esc(s.os_version||"")}</dd><dt>Node</dt><dd>${esc(s.node)}</dd><dt>Created</dt><dd>${esc((s.created||"").slice(0,10))}</dd></dl></div>`}

function tConsole(s){const ok=s.status==="running"&&!s.suspended;const h=CON[s.id]||(CON[s.id]=[]);
  return `<div class="term"><div class="tb"><i></i><i></i><i></i><span class="mono">root@${esc(s.name)}</span></div><div class="out" id="tout" aria-live="polite">${h.length?h.map(l=>`<div class="${l.c||""}">${l.p?`<span class="p">${esc(l.p)}</span> `:""}${esc(l.t)}</div>`).join(""):`<div class="d">${ok?"Type a command below. Each command runs on its own, so use cd dir && command.":"Start the server to use the console."}</div>`}</div>
  <form id="tform"><span>root@${esc(s.name)}:~#</span><input id="tin" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Command" placeholder="${ok?"Type a command":"Server is not running"}" ${ok?"":"disabled"}></form></div>`}

function tNetwork(s){const f=TD.fw||{forwards:[],ip:s.ip,max:8};
  return tAccess(s)+tTunnels(s)+`<div class="card pad" style="margin-top:16px"><h3>Port forwards <span class="sub">${f.forwards.length} of ${f.max} used</span></h3>
  <div class="tw"><table class="t"><thead><tr><th>Public address</th><th>Server port</th><th></th></tr></thead><tbody>
  ${f.forwards.length?f.forwards.map(r=>`<tr><td class="mono">${esc(r.address||(f.ip+":"+r.host_port))}</td><td class="mono">${r.vps_port}${r.vps_port===22?' <span class="tag">SSH</span>':""}</td><td style="text-align:right">${r.vps_port===22||!s.mine&&!ME.admin?"":`<button class="btn sm bad" data-fwdel="${r.id}">${ic("trash")}Remove</button>`}</td></tr>`).join(""):'<tr><td colspan="3" class="muted">No ports are forwarded yet.</td></tr>'}</tbody></table></div>
  ${s.mine||ME.admin?`<form id="fwform" class="row" style="margin-top:18px;padding-top:18px;border-top:1px solid var(--line)"><div class="field" style="margin:0;flex:1;min-width:160px"><label>Server port</label><input class="input mono" id="fwp" inputmode="numeric" placeholder="e.g. 25565" required></div><button class="btn pri" style="align-self:flex-end" type="submit">${ic("plus")}Add port</button></form>`:""}</div>`}

function tAccess(s){const ok=s.status==="running"&&!s.suspended,b=k=>BUSY["acc"+k]?"disabled":"";
  return `<div class="card pad"><h3>Remote access</h3><p class="muted" style="margin:0 0 14px">No public IP needed. SSH goes through Pinggy. SSHX opens a terminal in your browser.</p>
  ${ok?"":'<p class="muted">Start the server first.</p>'}<div class="row"><button class="btn pri" data-acc="ssh" ${ok&&!BUSY.accssh?"":"disabled"}>${ic("term")}${BUSY.accssh?"Connecting...":"SSH (Pinggy)"}</button><button class="btn" data-acc="sshx" ${ok&&!BUSY.accsshx?"":"disabled"}>${ic("net")}${BUSY.accsshx?"Connecting...":"SSHX web terminal"}</button></div>
  ${BUSY.accssh||BUSY.accsshx?'<p class="muted" style="margin:12px 0 0">This can take up to a minute the first time.</p>':""}</div>`}
function tTunnels(s){const d=TD.tn||{tunnels:[]},can=s.mine||ME.admin;
  return `<div class="card pad" style="margin-top:16px"><h3>Pinggy tunnels <span class="sub">public address for any port</span></h3>
  <p class="muted" style="margin:0 0 12px">Game servers, panels, anything: players join with the address below. ${d.token?"":"Free tunnels get a new port about every hour, so check this list before sharing it."}</p>
  ${d.err?`<p class="muted">${esc(d.err)}</p>`:""}<div class="tw"><table class="t"><thead><tr><th>Public address</th><th>Server port</th><th></th></tr></thead><tbody>
  ${(d.tunnels||[]).length?d.tunnels.map(r=>`<tr><td class="mono">${r.host?`${esc(r.host)}:${r.public_port} <button class="btn sm" data-cp="${esc(r.host+":"+r.public_port)}">${ic("copy")}</button>`:`<span class="muted">${r.alive?"Connecting...":"Not connected"}${r.error?" - "+esc(r.error):""}</span>`}</td><td class="mono">${r.port}</td><td style="text-align:right">${can?`<button class="btn sm bad" data-tndel="${r.port}">${ic("trash")}Remove</button>`:""}</td></tr>`).join(""):'<tr><td colspan="3" class="muted">No tunnels yet.</td></tr>'}</tbody></table></div>
  ${can&&!s.suspended?`<form id="tnform" class="row" style="margin-top:18px;padding-top:18px;border-top:1px solid var(--line)"><div class="field" style="margin:0;flex:1;min-width:160px"><label>Server port</label><input class="input mono" id="tnp" inputmode="numeric" placeholder="e.g. 25565" required></div><button class="btn pri" style="align-self:flex-end" type="submit">${ic("plus")}Add tunnel</button></form>`:""}</div>`}
async function runAccess(kind){const sid=st.sid;BUSY["acc"+kind]=1;render(true);
  try{let j=await api("POST",`/api/servers/${sid}/access/${kind}`,{});
    for(let i=0;i<70&&j.state==="running";i++){await new Promise(r=>setTimeout(r,2500));j=await api("GET",`/api/servers/${sid}/access/${kind}`)}
    delete BUSY["acc"+kind];if(st.sid===sid)render(true);
    if(j.state==="done")showAccess(kind,j.result,sid);else toast(esc(j.error||"That took too long. Try again."),"bad")}
  catch(e){delete BUSY["acc"+kind];if(st.sid===sid)render(true);toast(esc(e.message),"bad")}}
function showAccess(kind,r,sid){const row=(l,v,sec)=>`<div class="cred" style="margin-bottom:8px"><div><small>${l}</small><code>${sec?`<span class="blur" data-pw>${esc(v)}</span>`:esc(v)}</code></div><button data-cp="${esc(v)}" aria-label="Copy">${ic("copy")}</button></div>`;
  if(kind==="ssh")modal(`<h3>SSH is ready</h3><p>Run this in any terminal. Pinggy gives the address, so no public IP is needed.</p>${row("Command",`ssh root@${r.host} -p ${r.port}`)}${row("Password",r.password,1)}<p class="muted" style="font-size:12.5px">Free Pinggy links last about 60 minutes. Press SSH again for a fresh address.</p><div class="acts"><button class="btn pri" onclick="this.closest('.scrim').remove()">Done</button></div>`);
  else modal(`<h3>Web terminal is ready</h3><p>Open the link to get a terminal in your browser. Anyone with the link can use it, so keep it private.</p>${row("SSHX link",r.url)}<div class="acts"><a class="btn pri" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Open terminal</a><button class="btn" onclick="this.closest('.scrim').remove()">Close</button></div>`)}

function tSnaps(s){const d=TD.sn||{snapshots:[],max:3};
  return `<div class="card pad"><h3>Snapshots <span class="sub">${d.snapshots.length} of ${d.max} used</span>${s.mine||ME.admin?`<button class="btn pri sm" style="margin-left:12px" data-snap>${ic("cam")}Create snapshot</button>`:""}</h3>
  ${d.err?`<p class="muted">${esc(d.err)}</p>`:""}<div class="tw"><table class="t"><thead><tr><th>Name</th><th>Created</th><th></th></tr></thead><tbody>
  ${d.snapshots.length?d.snapshots.map(r=>`<tr><td><b>${esc(r.name)}</b></td><td class="muted">${ago(r.created)}</td><td style="text-align:right">${s.mine||ME.admin?`<button class="btn sm" data-restore="${esc(r.name)}">${ic("restart")}Restore</button> <button class="btn sm bad" data-sndel="${esc(r.name)}">${ic("trash")}</button>`:""}</td></tr>`).join(""):'<tr><td colspan="3" class="muted">No snapshots yet. Take one before you change something big.</td></tr>'}</tbody></table></div></div>`}

/* ---------- Pterodactyl (Apps tab) */
function readWZ(){const g=id=>{const e=$("#"+id);return e?e.value:undefined};
  ["email","user","password","tz","cf_token","panel_fqdn","wings_fqdn"].forEach(k=>{const v=g("wz_"+k);if(v!==undefined)WZ[k]=v});const w=$("#wz_wings");if(w)WZ.wings=w.checked}
function tApps(s){
  if(!ME.ptero)return `<div class="card pad"><p class="muted">The panel installer is not loaded on this bot.</p></div>`;
  const a=TD.app||{state:"none"};
  if(a.state==="installing"||a.state==="failed"||a.state==="unreachable"){
    const steps=a.steps||ME.steps,skip=new Set();if(a.wings===false){skip.add(7);skip.add(8)}if(a.mode!=="cloudflare")skip.add(6);
    const failed=a.state==="failed";
    return `<div class="card pad"><h3>${failed?"Install stopped":"Installing Pterodactyl"} <span class="sub">${a.state==="unreachable"?"server not answering":`step ${Math.min(a.step||0,steps.length)}/${steps.length}`}</span></h3>
    <div class="bar" style="height:8px"><i style="--w:${Math.round(Math.max(0,(a.step||1)-1)/steps.length*100)}%"></i></div>
    <div class="prog">${steps.map((n,k)=>{const i=k+1;const sk=skip.has(i);return `<div class="stp ${sk?"":i<a.step?"done":i===a.step?"now":""}"><i>${i<a.step&&!sk?ic("check"):""}</i>${esc(n)}${sk?' <span class="muted">(skipped)</span>':""}</div>`}).join("")}</div>
    ${failed?`<p style="color:var(--bad);margin:0 0 8px"><b>${esc(a.error||"")}</b></p><pre class="mono" style="white-space:pre-wrap;background:var(--bg);padding:12px;border-radius:10px;border:1px solid var(--line);font-size:12px;overflow:auto;max-height:200px">${esc(a.log||"")}</pre><div class="row" style="margin-top:12px"><button class="btn pri" data-retry>${ic("restart")}Retry from this step</button></div>`:`<p class="muted" style="margin:0">This takes 10 to 20 minutes. You can leave this page, the install keeps running.</p>`}</div>`}
  if(a.state==="active"){return `<div class="banner ok"><div class="bi">${ic("server")}</div><div class="tx"><b>Pterodactyl panel <span class="tag g">Active</span> <span class="tag">${a.mode==="cloudflare"?"Cloudflare":a.mode==="pinggy"?"Pinggy":"Default IP"}</span></b><small>${esc(a.url||"")}</small></div>
    <a class="btn pri" href="${esc(a.url||"#")}" target="_blank" rel="noopener">Open panel</a></div>
    <div class="card pad"><h3>Panel login</h3><p class="muted" style="margin:0 0 14px">Your admin email and password for the panel. Change the password after you sign in.</p><button class="btn pri" data-creds>${ic("key")}Show login</button></div>`}
  /* wizard */
  const cf=WZ.mode==="cloudflare",pg=WZ.mode==="pinggy";
  const w=(k,d)=>esc(WZ[k]!==undefined?WZ[k]:d);
  return `<div class="hello" style="margin-top:0"><div><h1 style="font-size:20px">Install Pterodactyl panel and Wings</h1><p>Game server panel with Docker, MariaDB and PHP on this server.</p></div></div>
  ${a.ready===false?`<div class="banner"><div class="bi">${ic("alert")}</div><div class="tx"><b>Not ready yet</b><small>${esc(a.ready_msg||"")}</small></div></div>`:""}${a.err?`<p class="muted">${esc(a.err)}</p>`:""}
  <form id="wzform" class="card pad"><h3>1. How should people reach the panel?</h3>
  <div class="grid g2e" style="margin-bottom:6px"><div class="opt ${cf||pg?"":"sel"}" data-wzmode="default"><div class="ic">${ic("net")}</div><div><b>Default IP</b><p>Use this node's IP and a forwarded port. No domain needed.</p></div><div class="chk">${cf||pg?"":ic("check")}</div></div>
  <div class="opt ${pg?"sel":""}" data-wzmode="pinggy"><div class="ic">${ic("net")}</div><div><b>Pinggy (no public IP)</b><p>Free public address for the panel and game ports through Pinggy tunnels.</p></div><div class="chk">${pg?ic("check"):""}</div></div>
  <div class="opt ${cf?"sel":""}" data-wzmode="cloudflare"><div class="ic">${ic("cloud")}</div><div><b>Cloudflare Tunnel</b><p>Your own domain with HTTPS, through a tunnel token.</p></div><div class="chk">${cf?ic("check"):""}</div></div></div>
  ${pg?`<div class="sub2"><p class="muted" style="margin:0;font-size:12.5px">The panel gets an address like name.a.pinggy.link:12345. Free Pinggy changes the port about every hour, so the Pinggy tunnels list on the Network tab always shows the current one. A Pinggy token on the host removes that limit.</p></div>`:""}
  ${cf?`<div class="sub2"><div class="field"><label>Tunnel token</label><textarea class="input mono" id="wz_cf_token" rows="3" style="height:auto;padding:10px" placeholder="eyJ... (Zero Trust > Networks > Tunnels)">${w("cf_token","")}</textarea></div>
  <div class="grid g2e"><div class="field"><label>Panel domain</label><input class="input mono" id="wz_panel_fqdn" placeholder="panel.yourdomain.com" value="${w("panel_fqdn","")}"></div><div class="field"><label>Wings domain (different name)</label><input class="input mono" id="wz_wings_fqdn" placeholder="node.yourdomain.com" value="${w("wings_fqdn","")}"></div></div>
  <p class="muted" style="margin:0;font-size:12.5px">In your tunnel add two Public Hostnames (HTTP only): panel domain to localhost:80, Wings domain to localhost:8080.</p></div>`:""}
  <h3 style="margin-top:22px">2. Admin account for the panel</h3>
  <div class="grid g2e"><div class="field"><label>Admin email</label><input class="input" id="wz_email" type="email" required placeholder="you@gmail.com" value="${w("email","")}"></div><div class="field"><label>Username</label><input class="input mono" id="wz_user" value="${w("user","admin")}"></div>
  <div class="field"><label>Password (empty = we generate one)</label><div class="pwrow"><input class="input mono" id="wz_password" value="${w("password","")}" placeholder="10+ characters"><button class="btn" type="button" data-wzgen>Generate</button></div></div>
  <div class="field"><label>Timezone</label><input class="input mono" id="wz_tz" value="${w("tz","Asia/Kolkata")}"></div></div>
  <label style="display:flex;gap:10px;align-items:center;margin:4px 0 18px;cursor:pointer"><input type="checkbox" id="wz_wings" ${WZ.wings?"checked":""}> Install Wings too (needs Docker inside this server)</label>
  <div class="wfoot"><span class="muted" style="font-size:12.5px">About 10 to 20 minutes. Progress shows here.</span><button class="btn pri" type="submit" ${a.ready===false?"disabled":""}>${ic("play")}Start install</button></div></form>`}

function tSettings(s){const sub=st.sub||"general",own=s.mine||ME.admin;
  const nav=[["general","General"],["hardware","Hardware"],["security","Security"]];
  const body={general:`<div class="card pad"><h3>Server</h3><div class="kvl"><div><small>Name</small><b class="mono">${esc(s.name)}</b></div><div><small>Plan</small><b>${esc(s.plan)}</b></div><div><small>Node</small><b>${esc(s.node)}</b></div></div><p class="muted" style="margin:0">To reinstall or change the plan, use the bot in Discord.</p></div>`,
  hardware:`<div class="card pad"><h3>Hardware</h3><div class="kvl"><div><small>CPU</small><b>${s.cpu} vCPU</b></div><div><small>Memory</small><b>${s.ram} GB</b></div><div><small>Disk</small><b>${s.disk} GB</b></div></div><div class="sub2" style="margin-top:0"><small class="muted">SSH address</small><div class="mono" style="margin-top:4px">${s.port?esc(s.ip)+":"+s.port:"not set up yet"}</div></div></div>`,
  security:`<div class="card pad"><h3>Root password</h3>${own?`<form id="rpform"><div class="field"><label>New password</label><div class="pwrow"><input class="input mono" id="npw" placeholder="Choose or generate" required><button class="btn" type="button" data-genpw>Generate</button></div></div><button class="btn pri" type="submit">Change password</button></form>`:'<p class="muted" style="margin:0">Only the owner can change this.</p>'}</div>
  <div class="card pad"><h3>Mining guard <span class="sub"><span class="pill on"><i class="dot"></i>On</span></span></h3><p class="muted" style="margin:0">Servers that run crypto miners are stopped automatically. Cleared servers can be started again from Discord.</p></div>`}[sub];
  return `<div class="sgrid"><div class="snav">${nav.map(n=>`<a class="${sub===n[0]?"act":""}" data-sub="${n[0]}">${n[1]}</a>`).join("")}</div><div class="stack">${body}</div></div>`}

function vAccount(){return `<div class="hello"><div><h1>Account</h1><p>Your sign-in on this panel.</p></div></div><div class="stack">
  <div class="card pad spot"><div class="prof"><div class="bigav">${esc((ME.name||"?")[0].toUpperCase())}</div><div><h2 style="margin:0">${esc(ME.name)}</h2><p class="muted" style="margin:4px 0 0">${ME.admin?"Admin":"Customer"} · signed in by ${ME.via==="password"?"email and password":"Discord"}</p><p class="muted mono" style="margin:4px 0 0;font-size:12px">ID ${esc(ME.id)}</p></div></div></div>
  <div class="card pad"><h3>Session</h3><p class="muted" style="margin:0 0 14px">Sign-ins last 14 days. Sign out on shared devices.</p><button class="btn bad" data-logout>Sign out</button></div></div>`}

/* ---------- admin */
function vAdmin(){
  const tabs=[["overview","Overview"],["servers","Servers"],["users","Users"],["mining","Mining guard"],["audit","Activity"],["settings","Settings"]];
  const t=st.adm;let body="";
  if(t==="overview"){const o=TD.ao||{nodes:[]};
    body=`<div class="grid g4" style="margin-bottom:16px"><div class="card stat"><small>${ic("users")}Users</small><b>${o.users||0}</b></div><div class="card stat"><small>${ic("server")}Servers</small><b>${o.servers||0} <span class="muted" style="font-size:13px">${o.running||0} running</span></b></div><div class="card stat"><small>${ic("alert")}Mining alerts (24h)</small><b>${o.mining24||0}</b></div><div class="card stat"><small>${ic("clock")}Suspended</small><b>${o.suspended||0}</b></div></div>
    <div class="nodebar" style="--n:${Math.max(1,o.nodes.length)}">${o.nodes.map(n=>`<div class="card node"><div class="hd">${ic("server")}<b>${esc(n.name)}</b><span class="mono muted" style="font-size:12px">${esc(n.type.toUpperCase())}${n.local?" · this machine":""}</span>${n.up?'<span class="pill on"><i class="dot"></i>Online</span>':'<span class="pill off"><i class="dot"></i>Offline</span>'}</div>
    <div class="meters">${[["CPU",n.cpu],["RAM",n.ram],["Disk",n.disk]].map(m=>`<div class="meter"><small>${m[0]}<b>${m[1]}%</b></small><div class="bar"><i style="--w:${m[1]}%${m[1]>85?";background:linear-gradient(90deg,#ff7a00,#ff5d6c)":""}"></i></div></div>`).join("")}</div>
    <div class="muted" style="margin-top:12px;font-size:12.5px">${n.vps} servers on this node${n.error?" · "+esc(n.error):""}</div></div>`).join("")||'<div class="card pad muted">No nodes reported yet.</div>'}</div>`}
  else if(t==="servers"){const l=(TD.as||{servers:[]}).servers;
    body=`<div class="card pad"><div class="row" style="margin-bottom:14px"><input class="input" id="aq" placeholder="Search by server name or owner ID" value="${esc(TD.aq||"")}" style="max-width:360px"></div><div class="tw"><table class="t"><thead><tr><th>Server</th><th>Owner</th><th>Plan</th><th>Status</th><th></th></tr></thead><tbody>
    ${l.map(x=>`<tr><td><b>${esc(x.name)}</b><div class="muted mono" style="font-size:11.5px">${esc(x.node)}</div></td><td class="mono">${esc(x.owner)}</td><td>${esc(x.plan)} <span class="muted">${x.ram} GB</span></td><td>${pill(x.status,x.suspended)}</td>
    <td style="text-align:right;white-space:nowrap"><button class="btn sm" data-open="${esc(x.id)}">Open</button> ${x.suspended?`<button class="btn sm ok" data-unsus="${esc(x.id)}">Unsuspend</button>`:`<button class="btn sm bad" data-sus="${esc(x.id)}">Suspend</button>`}</td></tr>`).join("")||'<tr><td colspan="5" class="muted">No servers match.</td></tr>'}</tbody></table></div></div>`}
  else if(t==="users"){const l=(TD.au||{users:[]}).users;
    body=`<div class="card pad"><div class="tw"><table class="t"><thead><tr><th>Discord ID</th><th>Servers</th><th>Invites</th><th>Boosts</th><th>Coins</th><th>Strikes</th></tr></thead><tbody>${l.map(u=>`<tr><td class="mono">${esc(u.id)}${u.banned?` <span class="pill off">Banned</span>`:""}</td><td>${u.servers} <span class="muted">${u.running} running</span></td><td>${u.invites}</td><td>${u.boosts}</td><td>${u.credits}</td><td>${u.strikes}</td></tr>`).join("")||'<tr><td colspan="6" class="muted">No users yet.</td></tr>'}</tbody></table></div></div>`}
  else if(t==="mining"){const l=(TD.am||{events:[]}).events;
    body=`<div class="card pad"><h3>Mining guard <span class="sub">Latest events</span></h3><div class="tw"><table class="t"><thead><tr><th>Server</th><th>User</th><th>Severity</th><th>Evidence</th><th>Action</th><th>When</th></tr></thead><tbody>${l.map(e=>`<tr><td class="mono">${esc(e.server)}</td><td class="mono">${esc(e.user)}</td><td><span class="pill ${e.severity==="high"?"off":"busy"}">${esc(e.severity)}</span></td><td class="muted">${esc(e.evidence)}</td><td>${esc(e.action)}</td><td class="muted">${ago(e.at)}</td></tr>`).join("")||'<tr><td colspan="6" class="muted">Nothing flagged. All clear.</td></tr>'}</tbody></table></div></div>`}
  else if(t==="audit"){const l=(TD.aa||{audit:[]}).audit;
    body=`<div class="card pad"><h3>Panel activity <span class="sub">Latest 100</span></h3><div class="tw"><table class="t"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th><th>Detail</th></tr></thead><tbody>${l.map(e=>`<tr><td class="muted">${ago(e.at)}</td><td class="mono">${esc(e.who)}</td><td>${esc(e.action)}</td><td class="mono">${esc(e.target)}</td><td class="muted">${esc(e.detail)}</td></tr>`).join("")||'<tr><td colspan="5" class="muted">No activity yet.</td></tr>'}</tbody></table></div></div>`}
  else{body=`<div class="stack"><div class="card pad"><h3>Limits per user</h3><form id="limform" class="row"><div class="field" style="margin:0"><label>Snapshots per server</label><input class="input" id="lim_s" type="number" min="1" max="20" value="${ME.max_snaps}" style="width:140px"></div><div class="field" style="margin:0"><label>Port forwards per server</label><input class="input" id="lim_f" type="number" min="1" max="50" value="${ME.max_forwards}" style="width:140px"></div><button class="btn pri" style="align-self:flex-end" type="submit">Save</button></form></div>
  ${ME.via==="password"?`<div class="card pad"><h3>Admin password</h3><form id="apform"><div class="grid g2e"><div class="field"><label>Current password</label><input class="input" id="ap_c" type="password" autocomplete="current-password" required></div><div class="field"><label>New password</label><input class="input" id="ap_n" type="password" autocomplete="new-password" required placeholder="10+ chars, upper, lower, digit"></div></div><button class="btn pri" type="submit">Change password</button></form><p class="muted" style="margin:12px 0 0;font-size:12.5px">Changing it signs everyone out. The email and first password are set in ./install.sh admin.</p></div>`:""}
  <div class="card pad"><h3>Sign out everywhere</h3><p class="muted" style="margin:0 0 14px">Ends every panel session, including yours.</p><button class="btn bad" data-signall>Sign out everyone</button></div></div>`}
  return `<div class="hello"><div><h1>Admin</h1><p>Nodes, servers, users and abuse checks.</p></div></div><div class="tabs" role="tablist">${tabs.map(x=>`<button role="tab" class="${t===x[0]?"act":""}" data-adm="${x[0]}">${x[1]}</button>`).join("")}</div>${body}`}

/* ---------- command palette */
function palette(){
  const items=[...S.map(x=>({t:x.name,h:"Open server",i:"server",run:()=>go("server",{sid:x.id,tab:"overview"})})),...S.map(x=>({t:x.name+" console",h:"Console",i:"term",run:()=>go("server",{sid:x.id,tab:"console"})})),
    {t:"Overview",h:"Page",i:"grid",run:()=>go("overview")},{t:"My servers",h:"Page",i:"server",run:()=>go("servers")},{t:"Account",h:"Page",i:"user",run:()=>go("account")}].concat(ME.admin?[{t:"Admin",h:"Page",i:"shield",run:()=>go("admin")}]:[]);
  const m=modal(`<input id="pin" placeholder="Search servers and pages" autocomplete="off" aria-label="Search"><ul id="plist"></ul><div class="ftr"><span>Up and down to move</span><span>Enter to open</span><span>Esc to close</span></div>`);
  m.classList.add("pal");let idx=0,list=items;
  const paint=()=>{$("#plist",m).innerHTML=list.length?list.map((x,i)=>`<li class="${i===idx?"sel":""}" data-i="${i}">${ic(x.i)}<span>${esc(x.t)}</span><small>${x.h}</small></li>`).join(""):'<li class="muted">Nothing found</li>'};
  const run=i=>{const it=list[i];if(!it)return;m.remove();it.run()};
  paint();const inp=$("#pin",m);inp.focus();
  inp.addEventListener("input",()=>{const q=inp.value.toLowerCase();list=items.filter(x=>x.t.toLowerCase().includes(q));idx=0;paint()});
  inp.addEventListener("keydown",e=>{if(e.key==="ArrowDown"){idx=Math.min(list.length-1,idx+1);paint();e.preventDefault()}else if(e.key==="ArrowUp"){idx=Math.max(0,idx-1);paint();e.preventDefault()}else if(e.key==="Enter")run(idx)});
  m.addEventListener("click",e=>{const li=e.target.closest("li[data-i]");if(li)run(+li.dataset.i)})}

/* ---------- render + live updates */
const CRUMB={overview:"Overview",servers:"My servers",account:"Account",admin:"Admin"};
function render(quiet){
  clearTimers();const root=$("#root");
  if(!ME){root.innerHTML=vLogin();after();return}
  let inner,crumb;
  if(st.view==="server"){const s=srv(st.sid);inner=vServer();crumb=`<a data-go="servers" class="muted">My servers</a><span class="sep">/</span>${esc(s.name)}`}
  else{inner={overview:vOverview,servers:vServers,account:vAccount,admin:vAdmin}[st.view]();crumb=CRUMB[st.view]}
  root.innerHTML=shell(inner,crumb);mount();after(quiet);
}
function mount(){
  if(st.view==="overview"||st.view==="servers"){
    $$("canvas[data-spark]").forEach(c=>{const h=HIST[c.dataset.spark];const ch=Chart(c,{max:100,fill:true,grid:false,n:40});const d=h?h.cpu.slice(-40):[];ch.seed(i=>d[i-(40-d.length)]||0)});
    every(6000,async()=>{if($(".scrim"))return;try{await loadServers();render(true)}catch(e){}})}
  if(st.view==="admin"&&st.adm==="overview")every(10000,async()=>{try{await loadAdm();render(true)}catch(e){}});
  if(st.view==="admin"&&st.adm==="servers"){const q=$("#aq");if(q){let t;q.addEventListener("input",()=>{clearTimeout(t);t=setTimeout(async()=>{TD.aq=q.value.trim();await loadAdm();const p=q.selectionStart;render(true);const n=$("#aq");if(n){n.focus();n.setSelectionRange(p,p)}},350)})}}
  if(st.view==="server"){
    const s=srv(st.sid);let charts={};
    if(st.tab==="overview"){const h=HIST[s.id]||{cpu:[],ram:[]};charts.cpu=Chart($("#cCpu"),{max:100});charts.ram=Chart($("#cRam"),{max:s.ram,color:"#6aa8ff"});
      const seed=(ch,a)=>ch.seed(i=>a[i-(60-a.length)]||0);seed(charts.cpu,h.cpu);seed(charts.ram,h.ram)}
    every(3000,async()=>{
      if(BUSY[s.id])return;
      try{const j=await api("GET","/api/servers/"+encodeURIComponent(s.id));Object.assign(s,j.server);pushHist(s);
        const run=s.status==="running";
        $$(".sh .ring").forEach(r=>{const v={cpu:run?s.cpuNow:0,ram:pct(s.ramNow,s.ram),disk:pct(s.diskNow,s.disk)}[r.dataset.k];if(v!==undefined)setRing(r,clamp(v,0,100))});
        const sp=$("#spill");if(sp)sp.innerHTML=pill(s.status,s.suspended);const pw=$("#power");if(pw)pw.innerHTML=sPower(s);const tw=$(".tower");if(tw)tw.classList.toggle("dim",!run);
        if(charts.cpu){charts.cpu.push(run?s.cpuNow:0);charts.ram.push(run?s.ramNow:0);$("#vCpu").textContent=(run?s.cpuNow:0).toFixed(0)+"%";$("#vRam").textContent=(run?s.ramNow:0).toFixed(2)+" GB";$("#vDisk").textContent=(s.diskNow||0)+" GB";const u=$("#vUp");if(u)u.textContent=s.up||"-"}
      }catch(e){}});
    if(st.tab==="apps"&&TD.app&&(TD.app.state==="installing"||TD.app.state==="unreachable"))every(5000,async()=>{try{const a=(await api("GET",`/api/servers/${s.id}/app`)).app;if(!(st.view==="server"&&st.sid===s.id&&st.tab==="apps"))return;TD.app=a;if(a.state==="active"){confetti();toast("Pterodactyl is ready")}if(!$("input:focus,textarea:focus"))render(true)}catch(e){}});
    if(st.tab==="console"){const out=$("#tout");if(out)out.scrollTop=out.scrollHeight;const i=$("#tin");if(i&&!i.disabled)i.focus({preventScroll:true})}
  }
}

/* ---------- actions */
async function power(kind,id){
  const s=srv(id);if(!s||BUSY[id])return;BUSY[id]=1;
  s.status=kind==="stop"||kind==="kill"?"stopping":"starting";
  if(st.view==="server"&&st.sid===id){$("#spill").innerHTML=pill(s.status);$("#power").innerHTML=sPower(s)}else render(true);
  try{await api("POST",`/api/servers/${id}/power`,{action:kind});toast(`${s.name} ${kind==="stop"||kind==="kill"?"stopped":kind==="restart"?"restarted":"started"}`);if(kind!=="stop"&&kind!=="kill")confetti(innerWidth/2,innerHeight*.35,70)}
  catch(e){fail(e)}
  BUSY[id]=0;
  try{const j=await api("GET","/api/servers/"+encodeURIComponent(id));Object.assign(s,j.server)}catch(e){}
  render(true)}
function genPw(){const a="abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";const r=new Uint32Array(14);crypto.getRandomValues(r);return Array.from(r,x=>a[x%a.length]).join("")+"7"}
const confirmBox=(title,text,okLabel,fn)=>{const m=modal(`<h3>${esc(title)}</h3><p>${esc(text)}</p><div class="acts"><button class="btn" data-x>Cancel</button><button class="btn bad" data-ok>${esc(okLabel)}</button></div>`);m.querySelector("[data-x]").onclick=()=>m.remove();m.querySelector("[data-ok]").onclick=async()=>{m.remove();try{await fn()}catch(e){fail(e)}}};
const askBox=(title,text,ph,okLabel,fn)=>{const m=modal(`<h3>${esc(title)}</h3><p>${esc(text)}</p><div class="field"><input class="input" id="askv" placeholder="${esc(ph)}" maxlength="200"></div><div class="acts"><button class="btn" data-x>Cancel</button><button class="btn pri" data-ok>${esc(okLabel)}</button></div>`);const i=m.querySelector("#askv");i.focus();m.querySelector("[data-x]").onclick=()=>m.remove();const go_=async()=>{const v=i.value.trim();m.remove();try{await fn(v)}catch(e){fail(e)}};m.querySelector("[data-ok]").onclick=go_;i.addEventListener("keydown",e=>{if(e.key==="Enter")go_()})};
const refresh=async()=>{await loadTab();render(true)};

document.addEventListener("click",e=>{
  const t=e.target;let el;
  if(el=t.closest("[data-act]")){e.stopPropagation();const [k,id]=el.dataset.act.split(":");if(k==="kill")confirmBox("Force stop?","This cuts the power. Unsaved data may be lost.","Force stop",()=>power("kill",id));else power(k,id);return}
  if(el=t.closest("[data-open]")){const [id,tab]=el.dataset.open.split(":");go("server",{sid:id,tab:tab||"overview"});return}
  if(el=t.closest("[data-go]")){st.menu=false;go(el.dataset.go);return}
  if(el=t.closest("[data-tab]")){readWZ();st.tab=el.dataset.tab;go("server");return}
  if(el=t.closest("[data-adm]")){st.adm=el.dataset.adm;enter();return}
  if(el=t.closest("[data-sub]")){st.sub=el.dataset.sub;render(true);return}
  if(el=t.closest("[data-wzmode]")){readWZ();WZ.mode=el.dataset.wzmode;render(true);return}
  if(t.closest("[data-wzgen]")){const i=$("#wz_password");if(i)i.value=genPw();return}
  if(t.closest("[data-genpw]")){const i=$("#npw");if(i)i.value=genPw();return}
  if(t.closest("[data-pal]")){palette();return}
  if(el=t.closest("[data-accent]")){setAccent(el.dataset.accent);return}
  if(t.closest("[data-menu]")){st.menu=!st.menu;$("#side").classList.toggle("open",st.menu);return}
  if(el=t.closest("[data-copy]")){navigator.clipboard&&navigator.clipboard.writeText($("#"+el.dataset.copy).textContent).catch(()=>{});el.textContent="Copied";setTimeout(()=>el.textContent="Copy",1400);return}
  if(el=t.closest("[data-cp]")){navigator.clipboard&&navigator.clipboard.writeText(el.dataset.cp).catch(()=>{});toast("Copied");return}
  if(el=t.closest("[data-toast]")){toast(el.dataset.toast);return}
  if(el=t.closest("[data-reveal]")){const c=$("#"+el.dataset.reveal);c.textContent=c.textContent.startsWith("•")?c.dataset.v:"•".repeat(12);return}
  if(t.closest("[data-logout]")){api("POST","/api/logout",{}).finally(()=>{ME=null;S=[];location.hash="";render()});return}
  if(el=t.closest("[data-acc]")){if(!BUSY["acc"+el.dataset.acc])runAccess(el.dataset.acc);return}
  if(el=t.closest("[data-tndel]")){const p=el.dataset.tndel;confirmBox("Remove this tunnel?","The public address stops working.","Remove",async()=>{await api("DELETE",`/api/servers/${st.sid}/tunnels/${p}`);toast("Tunnel removed");await refresh()});return}
  if(el=t.closest("[data-fwdel]")){const id=el.dataset.fwdel;confirmBox("Remove this port?","The public port stops forwarding to your server.","Remove",async()=>{await api("DELETE",`/api/servers/${st.sid}/forwards/${id}`);toast("Port removed");await refresh()});return}
  if(t.closest("[data-snap]")){askBox("Create snapshot","Name it, or leave empty for an automatic name.","before-update","Create",async v=>{toast("Creating snapshot, this can take a minute");await api("POST",`/api/servers/${st.sid}/snapshots`,{name:v});toast("Snapshot created");confetti(innerWidth/2,innerHeight/3,60);await refresh()});return}
  if(el=t.closest("[data-restore]")){const n=el.dataset.restore;confirmBox("Restore "+n+"?","The server goes back to that point. Changes since then are lost.","Restore",async()=>{toast("Restoring, please wait");await api("POST",`/api/servers/${st.sid}/snapshots/${n}/restore`,{});toast("Restored");await refresh()});return}
  if(el=t.closest("[data-sndel]")){const n=el.dataset.sndel;confirmBox("Delete "+n+"?","This snapshot is removed for good.","Delete",async()=>{await api("DELETE",`/api/servers/${st.sid}/snapshots/${n}`);toast("Snapshot deleted");await refresh()});return}
  if(t.closest("[data-retry]")){api("POST",`/api/servers/${st.sid}/app/retry`,{}).then(j=>{TD.app=j.app;toast("Resuming the install");render(true);enter(true)}).catch(fail);return}
  if(t.closest("[data-creds]")){api("GET",`/api/servers/${st.sid}/app/creds`).then(j=>{const c=j.creds;const row=(l,v,sec)=>`<div class="cred" style="margin-bottom:8px"><div><small>${l}</small><code>${sec?"":esc(v)}${sec?`<span class="blur" data-pw>${esc(v)}</span>`:""}</code></div><button data-cp="${esc(v)}" aria-label="Copy">${ic("copy")}</button></div>`;
    modal(`<h3>Panel login</h3><p>Change the password after you sign in.</p>${row("Panel URL",c.url)}${row("Email",c.email)}${row("Username",c.username)}${row("Password",c.password,1)}${c.mode==="cloudflare"?row("Wings domain",c.wings_domain||""):""}<div class="acts"><button class="btn pri" onclick="this.closest('.scrim').remove()">Done</button></div>`)}).catch(fail);return}
  if(el=t.closest("[data-sus]")){const id=el.dataset.sus;askBox("Suspend "+id,"The server stops and the owner cannot start it.","Reason (shown to the owner)","Suspend",async r=>{await api("POST",`/api/admin/servers/${id}/suspend`,{reason:r});toast("Suspended");await enter(true)});return}
  if(el=t.closest("[data-unsus]")){const id=el.dataset.unsus;api("POST",`/api/admin/servers/${id}/unsuspend`,{}).then(()=>{toast("Unsuspended, starting it");return enter(true)}).catch(fail);return}
  if(t.closest("[data-signall]")){confirmBox("Sign out everyone?","Every session ends, including yours.","Sign out all",async()=>{await api("POST","/api/admin/signout-all",{});ME=null;render()});return}
});
document.addEventListener("submit",async e=>{
  const f=e.target;if(!f.id)return;e.preventDefault();
  try{
    if(f.id==="lform"){const b=f.querySelector("button");b.disabled=true;try{await api("POST","/api/login",{email:$("#le").value,password:$("#lp").value});await boot()}catch(x){$("#lerr").textContent=x.message;b.disabled=false}}
    else if(f.id==="tform"){const i=$("#tin"),cmd=i.value.trim();if(!cmd)return;const s=srv(st.sid),h=CON[s.id]||(CON[s.id]=[]);h.push({p:`root@${s.name}:~#`,t:cmd});i.value="";i.disabled=true;
      const out=$("#tout");out.insertAdjacentHTML("beforeend",`<div><span class="p">root@${esc(s.name)}:~#</span> ${esc(cmd)}</div>`);out.scrollTop=out.scrollHeight;
      try{const j=await api("POST",`/api/servers/${s.id}/exec`,{cmd});const txt=(j.out||"").replace(/\s+$/,"");(txt?txt.split("\n"):[j.rc===0?"":"(no output)"]).forEach(l=>{h.push({t:l,c:j.rc?"e":""})});if(j.rc)h.push({t:"exit code "+j.rc,c:"d"})}catch(x){h.push({t:x.message,c:"e"})}
      if(h.length>400)h.splice(0,h.length-400);const o2=$("#tout");if(o2){o2.innerHTML=h.map(l=>`<div class="${l.c||""}">${l.p?`<span class="p">${esc(l.p)}</span> `:""}${esc(l.t)}</div>`).join("");o2.scrollTop=o2.scrollHeight}const i2=$("#tin");if(i2){i2.disabled=false;i2.focus()}}
    else if(f.id==="tnform"){const b=f.querySelector("[type=submit]");b.disabled=true;try{const j=await api("POST",`/api/servers/${st.sid}/tunnels`,{port:$("#tnp").value});toast(j.pending?"Tunnel started. The address shows up in a few seconds.":"Tunnel created");await refresh()}finally{b.disabled=false}}
    else if(f.id==="fwform"){await api("POST",`/api/servers/${st.sid}/forwards`,{port:$("#fwp").value});toast("Port forward created");await refresh()}
    else if(f.id==="rpform"){await api("POST",`/api/servers/${st.sid}/password`,{password:$("#npw").value});toast("Root password changed");$("#npw").value=""}
    else if(f.id==="wzform"){readWZ();const b=f.querySelector("[type=submit]");b.disabled=true;
      try{const j=await api("POST",`/api/servers/${st.sid}/app/install`,{mode:WZ.mode,email:WZ.email,user:WZ.user||"admin",password:WZ.password||"",tz:WZ.tz||"Asia/Kolkata",wings:WZ.wings,cf_token:WZ.cf_token||"",panel_fqdn:WZ.panel_fqdn||"",wings_fqdn:WZ.wings_fqdn||""});
        TD.app=j.app;const pw=j.generated_password;WZ.password="";WZ.cf_token="";render(true);enter(true);
        if(pw)modal(`<h3>Save your panel password</h3><p>We generated it for you. You can also see it later under Show login.</p><div class="cred"><div><small>Admin password</small><code>${esc(pw)}</code></div><button data-cp="${esc(pw)}" aria-label="Copy">${ic("copy")}</button></div><div class="acts"><button class="btn pri" onclick="this.closest('.scrim').remove()">I saved it</button></div>`);
        else toast("Install started")}catch(x){b.disabled=false;throw x}}
    else if(f.id==="limform"){const j=await api("POST","/api/admin/limits",{web_max_snaps:$("#lim_s").value,web_max_forwards:$("#lim_f").value});ME.max_snaps=j.max_snaps;ME.max_forwards=j.max_forwards;toast("Limits saved")}
    else if(f.id==="apform"){await api("POST","/api/admin/password",{current:$("#ap_c").value,new:$("#ap_n").value});toast("Password changed. Sign in again.");ME=null;render()}
  }catch(x){fail(x)}
});
document.addEventListener("keydown",e=>{if(!ME)return;if(((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k")||(e.key==="/"&&!/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName))){e.preventDefault();if(!$(".scrim"))palette()}
  if(e.key==="Enter"&&document.activeElement.classList.contains("srv"))document.activeElement.click();
  if(e.key==="Escape")$$(".scrim").forEach(x=>x.remove())});
document.addEventListener("pointermove",e=>{const c=e.target.closest&&e.target.closest(".spot");if(!c)return;const r=c.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;c.style.setProperty("--mx",x+"px");c.style.setProperty("--my",y+"px");
  if(c.classList.contains("srv")&&e.pointerType==="mouse"&&!REDUCE){const rx=((y/r.height)-.5)*-7,ry=((x/r.width)-.5)*7;c.style.transform=`perspective(900px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg) translateY(-3px)`}});
document.addEventListener("pointerout",e=>{const c=e.target.closest&&e.target.closest(".srv");if(c&&!c.contains(e.relatedTarget))c.style.transform=""});

/* ---------- boot */
async function boot(){
  try{CFG=Object.assign(CFG,await (await fetch("/api/config")).json())}catch(e){}
  document.title=CFG.brand+" panel";
  ME=null;if(CFG.authed){try{ME=await api("GET","/api/me");ME.max_forwards=ME.max_forwards||8}catch(e){ME=null}}
  if(ME){parseHash();await enter()}else render();
}
boot();
