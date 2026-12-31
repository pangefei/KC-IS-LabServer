"use strict";
const $ = selector => document.querySelector(selector);
const root = $("#root");
const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
const icons = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><rect x="14" y="14" width="7" height="7" rx="1.4"/>',
  folder: '<path d="M3 18V5a1 1 0 0 1 1-1h5l2 3h9a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18"/>',
  server: '<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h.5M7 17.5h.5M12 6.5h5M12 17.5h5"/>',
  gpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9zM9 2v3m6-3v3m4 4h3m-3 6h3M2 9h3m-3 6h3m4 4v3m6-3v3"/>',
  memory: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M2 14h20M6 10h1m4 0h2m4 0h1M7 15v3m5-3v3m5-3v3"/>',
  pulse: '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
  logOut: '<path d="M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5"/>',
  refresh: '<path d="M3 11a9 9 0 0 1 15-6l3 3m0-6v6h-6m6 5a9 9 0 0 1-15 6l-3-3m0 6v-6h6"/>',
  table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M10 9v11"/>',
  file: '<path d="M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4"/>',
  link: '<path d="M9 14l6-6M7 10l-3 3a5 5 0 0 0 7 7l3-3m-4-10 3-3a5 5 0 0 1 7 7l-3 3"/>',
  disk: '<path d="M3 13l3-9h12l3 9M3 13h18v7H3zM6 16.5h1m3 0h1"/>',
  up: '<path d="M12 20V4m-7 7 7-7 7 7"/>',
  home: '<path d="M3 10l9-7 9 7v11h-7v-7h-4v7H3z"/>',
  right: '<path d="M3 12h18m-7-7 7 7-7 7"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 1 1 8 0v3m-4 4v3"/>',
  person: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 7 0 0 1 16 0"/>',
  search: '<circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.4"/>',
  warn: '<path d="M12 3 2 20h20zM12 9v4m0 3v.4"/>',
  tune: '<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="17" r="2"/>',
  sort: '<path d="M4 6h16M4 12h11M4 18h6"/>'
};
const icon = (name, size=18) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
const brand = '<div class="brand"><img src="/mark.svg" width="34" height="34" alt="">LabServer</div>';
icons.people='<circle cx="9" cy="7" r="3.5"/><path d="M2 20v-1a7 6 0 0 1 14 0v1M16 4a3.5 3.5 0 0 1 0 7m2 3q4 1 4 6"/>';
icons.key='<circle cx="8" cy="15" r="5"/><path d="m12 12 9-9m-5 5 3 3m-1-5 3 3"/>';
icons.add='<path d="M12 5v14M5 12h14"/>';
icons.close='<path d="m6 6 12 12M6 18 18 6"/>';
icons.copy='<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5V3H3v12h2"/>';
const pages = {overview:["资源总览","grid"], files:["我的文件","folder"], manage:["主机管理","tune"], users:["用户管理","people"]};
const canVisit = key => ["overview","files"].includes(key) || user.role==="admin";
const fmt = (n,d=1) => Number.isFinite(n) ? Number(n.toFixed(d)).toString() : "—";
const pct = n => Number.isFinite(n) ? fmt(n,0)+"%" : "—";
const gib = n => Number.isFinite(n) ? (n/1024).toFixed(2) : "—";
const clock = t => t ? new Date(t*1000).toLocaleTimeString("zh-CN",{hour12:false}) : "暂无采样";
const current = h => h.status==="online" && !h.maintenance;
const model = s => s.replace(/^NVIDIA (GeForce )?/,"");
const active = (h,g,limit) => current(h) && Number.isFinite(g.free) && g.free >= limit*1024;
const bar = (amount, color="") => `<div class="bar ${color}"><i style="width:${Math.max(0,Math.min(100,Number(amount)||0))}%"></i></div>`;
let user, demo, hosts=[], page="overview", minimum=0, layout="grid", timer, expiryTimer, notifyTimer, generation=0;
let selected=2, listing=null, fileSeq=0, showHidden=false, interval=60, fetchSeq=0;
function toast(message) {
  const t=$("#toast"); t.textContent=message; t.hidden=false;
  clearTimeout(notifyTimer); notifyTimer=setTimeout(()=>t.hidden=true,3500);
}
async function api(route,data) {
  const requestGeneration=generation;
  const response=await fetch("/api/"+route,data===undefined ? {signal:AbortSignal.timeout(12000)} : {
    method:"POST", headers:{"Content-Type":"application/json","X-LabServer":"1"},body:JSON.stringify(data)
  });
  const result=await response.json();
  if (!response.ok) {
    if (response.status===401 && user && requestGeneration===generation) loginScreen();
    throw Error(result.error || "请求失败");
  }
  return result;
}
function loginScreen() {
  clearTimeout(timer); clearTimeout(expiryTimer); generation++; fetchSeq++; fileSeq++;
  ops.clear();
  userUI.clear();
  user=null; listing=null; hosts=[]; page="overview"; selected=2; minimum=0; showHidden=false; layout="grid";
  root.innerHTML=`<main class="login">
    <section class="welcome">${brand}<div><p class="kicker">LABSERVER / GPU CLUSTER</p>
    <h1>实验室计算资源</h1><p>查看每张显卡的可用显存，找到适合本次实验的主机。</p></div>
    <img class="drawing" alt="" src="/cluster.svg"><span class="network"><i></i>${demo?"离线演示 · 全部为模拟数据":"校园网直连 · 个人身份访问"}</span></section>
    <section class="entry"><form id="login">
      <div class="mobile-logo">${brand}</div>
      <h2>登录 LabServer</h2><p>${demo?"当前为模拟环境，不会连接实验室服务器。":"请使用平台账号登录，勿输入 Linux 密码。"}</p>
      <label>平台账号<span class="field">${icon("person")}<input name="name" required autocomplete="username" placeholder="输入平台账号"></span></label>
      <label>登录密码<span class="field">${icon("lock")}<input name="password" type="password" required autocomplete="current-password" placeholder="输入平台密码"></span></label>
      <div id="login-error" role="alert"></div><button class="primary" type="submit">登录 ${icon("right")}</button>
      <button type="button" class="setup-link" data-setup>首次登录或重置密码？使用设置码</button>
      ${demo?'<div class="demo-login"><button type="button" data-demo="member">体验成员视图</button><button type="button" data-demo="admin">体验管理视图</button></div>':""}
    </form></section></main>`;
  $("#login").onsubmit=async e=>{
    e.preventDefault(); const form=e.currentTarget; const button=form.querySelector(".primary");
    button.disabled=true;
    try { user=(await api("login",Object.fromEntries(new FormData(form)))).user; shell(); }
    catch(err) { if ($("#login-error")) $("#login-error").textContent=err.message; }
    finally { button.disabled=false; }
  };
}
function shell(){
  const nav=Object.entries(pages).filter(([k])=>canVisit(k));
  root.innerHTML=`<aside>${brand}<div class="side-label">工作空间</div><nav>${nav.map(([k,[label,i]])=>
    `<button data-nav="${k}">${icon(i,20)}${label}</button>`).join("")}</nav>
    <div class="side-bottom">
      <img class="side-art" src="/cluster.svg" alt="">
      <div class="network ${demo?"mock":""}"><i></i>${demo?"演示 · 模拟数据":"校园网直连"}</div>
    </div>
    <div class="profile"><span class="avatar">${esc([...user.label][0])}</span>
      <div><strong>${esc(user.label)}</strong><small>${user.role==="admin"?"管理员":"普通成员"}</small></div>
      <button class="exit" data-password title="修改我的密码" aria-label="修改我的密码">${icon("key",18)}</button>
      <button class="exit" data-logout title="退出登录" aria-label="退出登录">${icon("logOut",19)}</button></div>
    </aside><main class="workspace"><div class="frame">
      ${demo?`<div class="demo-banner">模拟数据 · 不连接真实服务器<button data-switch>切换为${user.role==="admin"?"成员":"管理员"}视图 ${icon("right",15)}</button></div>`:""}
      <header><h1 id="heading"></h1><div class="sync"><span id="sync-text"></span>
      <button data-refresh class="outline">${icon("refresh",16)} 刷新</button></div></header>
      <div id="alert" role="alert"></div><section id="content"></section>
    </div></main>`;
  navigate("overview"); refresh();
}
function navigate(next){
  if (!canVisit(next)) return;
  const previous=page;
  if(previous==="manage") ops.clear();
  page=next; fileSeq++; listing=null;
  document.querySelectorAll("[data-nav]").forEach(b=>b.classList.toggle("selected",b.dataset.nav===page));
  $("#heading").textContent=pages[page][0]; document.title=pages[page][0]+" · LabServer";
  window.scrollTo(0,0); render();
  if(page==="users" || previous==="users") refresh();
}
function render(){
  if(page==="users") return userUI.page();
  if (!hosts.length) { $("#content").innerHTML='<div class="panel empty">正在读取服务器状态…</div>'; return; }
  if(page==="files") return filesPage();
  if(page==="manage") return ops.render();
  overview();
}
async function refresh(manual=false){
  clearTimeout(timer); timer=null;
  if (!user) return;
  const seq=++fetchSeq;
  if (document.hidden && !manual) return;
  const btn=$("[data-refresh]");
  btn.disabled=true;
  let delay=interval*1000;
  try{
    if(page==="users"){
      $("#sync-text").textContent="平台账号与服务器开通";
      $("#alert").textContent="";
      await userUI.load(manual);
      return;
    }
    const requestedAt=Date.now();
    const result=await api("hosts");
    if(seq!==fetchSeq || !user) return;
    const empty=!hosts.length;
    hosts=result.hosts; interval=result.interval;
    const pending=hosts.some(h=>h.refresh_in===null);
    const remaining=Math.min(...hosts.map(h=>h.refresh_in ?? interval));
    const maintenanceLeft=hosts.filter(h=>h.maintenance_until).map(h=>h.maintenance_until-result.now);
    delay=pending?1500:Math.max(1,Math.min(remaining,...maintenanceLeft))*1000+150;
    for(const h of hosts){
      const seconds=Math.min(h.refresh_in ?? interval,interval-Math.max(0,result.now-h.sampled_at));
      h.expires=requestedAt+Math.max(0,seconds)*1000;
    }
    expireSamples(false);
    $("#alert").textContent="";
    $("#sync-text").innerHTML=`<i class="live"></i>${pending?"正在采样…":("每 "+interval+" 秒更新")}`;
    if(empty || page!=="files"){
      if(page==="overview" && $("#cards")) updateCards(); else render();
    }
    if(manual && !pending) toast("已读取最新快照，同一采样周期内复用结果");
  } catch(e) {
    if(seq!==fetchSeq || !user) return;
    $("#alert").textContent=page==="users"?"无法更新用户列表，请稍后刷新。":"暂时无法更新，已停止推荐显卡。请检查连接后刷新。";
    $("#sync-text").textContent="更新中断";
    hosts=hosts.map(h=>({...h,status:"stale",error:"连接中断"}));
    if(page!=="files" && page!=="users") render();
    delay=15000;
  } finally{
    if(seq===fetchSeq) btn.disabled=false;
    if(user && seq===fetchSeq) timer=setTimeout(refresh,delay);
  }
}
// 即使请求挂起或从后台恢复，按各主机剩余采样时间逐台停止推荐。
function expireSamples(redraw=true){
  clearTimeout(expiryTimer);
  const now=Date.now();
  let next=Infinity, changed=false;
  for(const h of hosts){
    if(!["online","partial"].includes(h.status)) continue;
    if(h.expires<=now){h.status="stale"; changed=true;}
    else next=Math.min(next,h.expires-now);
  }
  if(Number.isFinite(next)) expiryTimer=setTimeout(expireSamples,next);
  if(!changed || !redraw) return;
  if(page==="overview" && $("#cards")) updateCards();
  if(page==="manage") ops.render();
}
document.addEventListener("visibilitychange",()=>{if(!document.hidden && user){expireSamples();refresh();}});
function status(h){
  const state=h.maintenance?"maintenance":h.status;
  const names={online:"在线",offline:"离线",loading:"采集中",partial:"部分缺失",stale:"已过期",maintenance:"维护中"};
  return `<span class="badge ${state}"><i></i>${names[state]}</span>`;
}
function hostHeader(h,files=true){
  return `<div class="host-head"><div class="host-icon">${icon("server",21)}</div>
    <h3>${esc(h.name)}</h3>${status(h)}
    ${files?`<button class="folder-btn" data-files="${h.id}" title="查看${esc(h.name)}的个人目录" aria-label="查看${esc(h.name)}的个人目录">${icon("folder",19)}</button>`:""}
    </div>`;
}
function hostNote(h){
  const reason=[h.maintenance && ops.maintenanceNote(h),h.error || (h.status==="stale"?"上次数据已过期":"")].filter(Boolean).join(" · ");
  return reason?`<div class="host-note">${icon("info",15)}${esc(reason)}</div>`:"";
}
function overview(){
  $("#content").innerHTML=`<section class="panel summary" id="summary"></section><div id="storage-hint"></div>
  <section class="tools">
    <div><h2>GPU 资源</h2><span id="matches"></span></div>
    <div class="filters"><span>单卡可用显存</span>
    <div class="segments">${[0,8,16,20].map(n=>`<button data-min="${n}">${n?"≥ "+n+" GiB":"全部"}</button>`).join("")}</div>
    <label class="number"><input id="min" aria-label="自定义最低可用显存 GiB" type="number" min="0" max="999" step="0.5" placeholder="自定" value="${minimum || ""}"><span>GiB</span></label>
    <div class="segments view">${[["grid","按主机查看"],["table","按剩余显存排序"]].map(([key,title])=>
      `<button title="${title}" aria-label="${title}" data-view="${key}">${icon(key,17)}</button>`).join("")}</div>
    </div>
  </section>
  <div id="cards"></div>
  <div class="note">${icon("info",15)}<span>显存余量和负载为采样时的瞬时值。筛选不锁定显卡，运行实验前请再次确认占用情况。</span></div>`;
  $("#min").oninput=e=>{minimum=Math.max(0,Math.min(999,Number(e.target.value)||0)); updateCards();};
  $("#min").onchange=e=>{e.target.value=minimum || "";};
  updateCards();
}
function metric(iconName,tone,title,value,unit,sub=""){
  return `<div class="metric"><div class="stat-icon ${tone}">${icon(iconName,22)}</div>
    <div><span class="stat-label">${title}</span><div class="stat-value">${value}<span>${unit}</span></div>${sub}</div></div>`;
}
function updateCards(){
  $("#storage-hint").innerHTML=user.role==="admin"?ops.overviewHint():"";
  const all=hosts.flatMap(h=>h.gpus.map(g=>({h,g})));
  const valid=all.filter(({h,g})=>active(h,g,0));
  const matches=valid.filter(({g})=>g.free>=minimum*1024);
  const free=valid.reduce((sum,{g})=>sum+g.free,0);
  const total=valid.reduce((sum,{g})=>sum+g.total,0);
  const online=hosts.filter(h=>["partial","online"].includes(h.status)).length;
  const high=valid.filter(({g})=>g.usage>=80).length;
  $("#summary").innerHTML=[
    metric("server","teal","在线主机",online,"/ "+hosts.length),
    metric("gpu","blue","参与筛选的 GPU",valid.length,"张"),
    metric("memory","purple","可用显存",valid.length?fmt(free/1024):"—",valid.length?"/ "+fmt(total/1024)+" GiB":"GiB"),
    metric("pulse","orange","高负载 GPU · ≥ 80%",valid.length?high:"—","张")
  ].join("");
  $("#matches").textContent=minimum?`${matches.length} 张达标`:`${all.length} 张显卡`;
  document.querySelectorAll("[data-min]").forEach(b=>b.setAttribute("aria-pressed",Number(b.dataset.min)===minimum));
  document.querySelectorAll("[data-view]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.view===layout));
  const cards=$("#cards");
  cards.className=layout==="grid"?"hosts":"panel comparison";
  cards.innerHTML=layout==="grid"?hosts.map(machine).join(""):compare(minimum?matches:all);
}
function machine(h){
  const good=current(h);
  const filtered=minimum?h.gpus.filter(g=>active(h,g,minimum)):h.gpus;
  const cpu=h.cpu, mem=h.memory;
  const msg=h.status==="loading"?"正在读取显卡数据…":!good?"暂无可参与筛选的显卡":"没有达到显存要求的显卡";
  return `<article class="panel machine ${good?"":"muted"}">
    ${hostHeader(h)}${hostNote(h)}
    <div class="gpu-area">${filtered.length?filtered.map(gpuCard).join(""):`<div class="no-gpu">${msg}</div>`}</div>
    ${cpu && mem?`<section class="system">
      <div class="cpu-label" title="${esc(cpu.name)}">${icon("gpu",15)}
        <span>${esc(cpu.name.replace("13th Gen Intel(R) Core(TM) ","Intel ").replace("Intel(R) Xeon(R) ","Xeon ").replace(" 32-Core Processor",""))}</span>
        <small>${cpu.cores} 线程</small></div>
      <div class="duo">
        <div><div class="line"><span>CPU</span><strong>${pct(cpu.usage)}</strong></div>${bar(cpu.usage,"cool")}</div>
        <div><div class="line" title="已用 / 总量，单位 GiB"><span>内存</span><strong>${fmt(mem.used,0)} / ${fmt(mem.total,0)} GiB</strong></div>${bar(mem.used/mem.total*100,"cool")}</div>
      </div>
      <div class="drive-title">存储空间<span>可用 / 总量　已用率</span></div>
      ${h.disks.map(d=>`<div class="disk ${!["stale","offline"].includes(h.status)&&ops.pressure(d)>=90?"warning":""}" title="已用 ${pct(d.usage)} · inode ${pct(d.inode_usage)}">
        ${icon("disk",15)}<span>${esc(d.path)}</span><div>${fmt(d.free,d.free<10?2:0)} / ${fmt(d.total,0)} GiB</div><strong>${pct(d.usage)}</strong>
      </div>${!["stale","offline"].includes(h.status)&&ops.inodeWarning(d)?`<div class="inode-note">${ops.inodeWarning(d)}，可能影响新建文件</div>`:""}`).join("")}</section>`:""}
    <div class="sample">${icon("clock",14)}${clock(h.sampled_at)}${h.sampled_at?" 采样":""}<span>${h.gpus.length?"驱动 "+esc(h.gpus[0].driver):""}</span></div>
  </article>`;
}
function gpuCard(g){
  return `<section class="gpu-card">
    <div class="line"><span class="gpu-id">GPU ${g.index}</span><b>${esc(model(g.name))}</b>
      <span class="load ${g.usage>=80?"busy":""}">${icon("pulse",14)}负载 ${pct(g.usage)}</span>
    </div>
    <div class="vram"><span>可用显存</span><strong>${gib(g.free)}</strong><small>/ ${gib(g.total)} GiB</small></div>
    ${bar(g.total?g.free/g.total*100:0)}
  </section>`;
}
function compare(rows){
  rows.sort((a,b)=>Number(current(b.h))-Number(current(a.h)) || b.g.free-a.g.free);
  if (!rows.length) return '<div class="empty">没有符合要求的显卡，请降低显存门槛或检查主机状态。</div>';
  return `<table><thead><tr><th>主机</th><th>状态</th><th>卡号</th><th>型号</th><th>可用显存 ↓</th><th>总显存</th><th>GPU 负载</th><th>采样时间</th></tr></thead>
  <tbody>${rows.map(({h,g})=>`<tr class="${current(h)?"":"ineligible"}"><td><b>${esc(h.name)}</b></td><td>${status(h)}</td>
  <td><span class="gpu-id">GPU ${g.index}</span></td><td>${esc(model(g.name))}</td><td><strong>${gib(g.free)} GiB</strong></td>
  <td>${gib(g.total)} GiB</td><td class="${g.usage>=80?"busy":""}">${pct(g.usage)}</td>
  <td>${clock(h.sampled_at)}</td></tr>`).join("")}</tbody></table>`;
}
function filesPage(){
  $("#content").innerHTML=`<div class="file-tabs">${hosts.map(h=>`<button data-files="${h.id}" aria-pressed="${h.id===selected}">
    ${icon("server",17)}${esc(h.name)}${!user.connected.includes(h.id)?icon("lock",14):""}</button>`).join("")}</div>
    <div class="panel explorer"><div id="directory"></div></div>
    <div class="note">${icon("lock",15)}仅列出个人 Linux 账号可访问的目录和文件元数据。当前为只读模式。</div>`;
  if(!user.connected.includes(selected)){
    $("#directory").innerHTML=`<div class="empty">${icon("lock",32)}${user.files_locked?
      "<h3>文件访问待核验</h3>管理员重置密码后，需在可信终端重新核验本人身份。请联系实验室运维人员。":
      "<h3>这台主机尚未连接个人账号</h3>仍可查看资源总览。需要浏览文件时，请联系管理员绑定你的 Linux 账号。"}</div>`;
    return;
  }
  loadDir("");
}
async function loadDir(path){
  const seq=++fileSeq;
  const panel=$("#directory");
  panel.innerHTML='<div class="empty">正在读取个人目录…</div>';
  try{
    const result=await api("files",{id:selected,path});
    if(seq!==fileSeq) return;
    listing=result; drawDirectory();
  }catch(e){
    if(seq!==fileSeq) return;
    if(listing){ drawDirectory(); toast(e.message); }
    else panel.innerHTML=`<div class="empty"><h3>${esc(e.message)}</h3><button class="outline" data-home>重试</button></div>`;
  }
}
function drawDirectory(){
  const parts=listing.path.split("/").filter(Boolean);
  const crumbs=["",...parts].map((p,i)=>`<button data-crumb="${i}">${esc(p||"根目录")}</button>`).join('<span>/</span>');
  $("#directory").innerHTML=`<div class="location">
    <button class="outline" data-home title="家目录" aria-label="家目录">${icon("home")}</button>
    <button class="outline" data-up title="上一级" aria-label="上一级" ${parts.length?"":"disabled"}>${icon("up")}</button>
    <form id="go"><input id="path" aria-label="绝对路径" required placeholder="输入绝对路径" autocomplete="off"><button title="前往目录" aria-label="前往目录">${icon("right")}</button></form>
  </div><div class="crumbs">${crumbs}</div>
  <div class="file-options"><label class="field">${icon("search",16)}<input id="search" type="search" placeholder="搜索当前目录" aria-label="搜索当前目录"></label>
    <label class="hidden-toggle"><input id="hidden" type="checkbox" ${showHidden?"checked":""}> 显示隐藏文件</label></div>
  <div id="entries"></div>`;
  $("#path").value=listing.path;
  $("#go").onsubmit=e=>{e.preventDefault();loadDir($("#path").value);};
  $("#hidden").onchange=e=>{showHidden=e.target.checked; entries();};
  $("#search").oninput=entries; entries();
}
function size(bytes){
  const unit=bytes>0?Math.min(4,Math.floor(Math.log(bytes)/Math.log(1024))):0;
  return fmt(bytes/1024**unit)+" "+["B","KiB","MiB","GiB","TiB"][unit];
}
function entries(){
  const term=$("#search").value.toLowerCase();
  const kinds={dir:["目录","folder"],file:["文件","file"],link:["链接","link"],other:["其他","file"]};
  const rows=listing.entries.map((f,i)=>{
    if((!showHidden && f.name.startsWith(".")) || !f.name.toLowerCase().includes(term)) return "";
    const [label,key]=kinds[f.type];
    const text=`${icon(key,18)}<bdi>${esc(f.name)}</bdi>`;
    const target=["dir","link"].includes(f.type)?`<button data-entry="${i}">${text}</button>`:`<span class="filename">${text}</span>`;
    return `<tr><td>${target}</td><td>${label}</td><td>${f.type==="file"?size(f.size):"—"}</td>
      <td>${f.mtime?new Date(f.mtime*1000).toLocaleString("zh-CN",{hour12:false}):"—"}</td></tr>`;
  }).filter(Boolean);
  $("#entries").innerHTML=(rows.length?`<div class="file-scroll"><table><thead><tr><th>名称</th><th>类型</th><th>大小</th><th>修改时间</th></tr></thead>
    <tbody>${rows.join("")}</tbody></table></div>`:'<div class="empty">没有可显示的项目</div>')+
    `<div class="file-total">显示 ${rows.length} 项${listing.truncated?" · 大目录仅加载前 1,000 项，搜索限于已加载内容。":""}</div>`;
}
root.addEventListener("click",async e=>{
  const button=e.target.closest("button");
  if(!button || button.disabled) return;
  const d=button.dataset;
  try{
    if("setup" in d) return userUI.password(true);
    if(d.demo){
      const form=$("#login");
      form.elements.name.value=d.demo; form.elements.password.value="demo"; form.requestSubmit(); return;
    }
    if(!user) return;
    if("password" in d) return userUI.password(false);
    if("switch" in d && demo){
      const name=user.name==="admin"?"member":"admin";
      const result=await api("login",{name,password:"demo"});
      loginScreen(); user=result.user; shell(); return;
    }
    if("logout" in d){ await api("logout",{}); loginScreen(); document.title="登录 · LabServer"; return; }
    if(d.nav) return navigate(d.nav);
    if(d.files){selected=Number(d.files);navigate("files");return;}
    if("refresh" in d){
      if(page==="files" && listing) loadDir(listing.path);
      return refresh(true);
    }
    if("min" in d){ minimum=Number(d.min); $("#min").value=minimum||""; updateCards(); }
    if(d.view){ layout=d.view; updateCards(); }
    if("home" in d) loadDir("");
    if("up" in d) loadDir(listing.path.slice(0,listing.path.lastIndexOf("/"))||"/");
    if("crumb" in d) loadDir(listing.path.split("/").slice(0,Number(d.crumb)+1).join("/")||"/");
    if("entry" in d) loadDir((listing.path==="/"?"":listing.path)+"/"+listing.entries[Number(d.entry)].name);
    if(page==="manage") ops.click(button);
  }catch(err){button.disabled=false;toast(err.message);}
});
async function start(){
  try{
    const session=await api("session");
    demo=session.demo; user=session.user;
    if(user) shell(); else loginScreen();
  }catch(e){
    root.innerHTML='<div class="splash">连接失败，请确认服务已启动。<button class="outline" id="retry">重新连接</button></div>';
    $("#retry").onclick=start;
  }
}
start();
