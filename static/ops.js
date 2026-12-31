"use strict";
const ops=(()=>{
  const pressure=d=>d.inodes_free===0?100:Math.max(d.usage,d.inode_usage ?? 0);
  const inodeWarning=d=>d.inodes_free===0?"普通用户可用 inode 为 0":d.inode_usage>=90?"inode 已用 "+pct(d.inode_usage):"";
  const date=t=>t?new Date(t*1000).toLocaleString("zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}):"—";
  const maintenanceNote=h=>[h.maintenance_reason || "维护期间暂停显卡推荐和账号开通",
      h.maintenance_until?"预计 "+date(h.maintenance_until)+" 结束":"由管理员手动结束"].join(" · ");
  const levels={critical:"紧张",warning:"关注",unknown:"待核实",normal:"正常"};
  let filter="all", rows=[];
  function clear(){
    rows=[]; filter="all";
    $("#ops-dialog")?.remove();
  }
  function volumes(){
    const list=[];
    for(const h of hosts){
      const live=["online","partial"].includes(h.status);
      for(const d of h.disks){
        const p=pressure(d);
        const level=!live?"unknown":p>=95?"critical":p>=90?"warning":d.inode_usage==null?"unknown":"normal";
        list.push({h,d,level,issue:live?(d.inode_usage==null?"inode 未知":""):h.error||"上次数据已过期"});
      }
      for(const d of h.disk_issues||[]) list.push({h,d,level:"unknown",issue:d.reason});
      if(!h.disks.length && !h.disk_issues?.length){
        list.push({h,d:{path:""},level:"unknown",issue:h.error || (h.status==="loading"?"正在采样":"暂无分区读数")});
      }
    }
    const order={critical:0,warning:1,unknown:2,normal:3};
    return list.sort((a,b)=>order[a.level]-order[b.level] || pressure(b.d)-pressure(a.d) || a.d.free-b.d.free);
  }
  const urgent=r=>r.level==="critical"||r.level==="warning";
  function overviewHint(){
    const count=volumes().filter(urgent).length;
    return count?`<button class="storage-link" data-nav="manage">${icon("disk",17)}${count} 个分区的空间或 inode 余量紧张<b>查看巡检 ${icon("right",14)}</b></button>`:"";
  }
  function hostCard(h){
    const good=["online","partial"].includes(h.status);
    const count=good && h.gpus.length?h.gpus.length+" 张 GPU":"GPU 数量未知";
    return `<article class="panel ops-host">
      <div class="line"><div class="host-head"><span class="host-icon">${icon("server",18)}</span><h3>${esc(h.name)}</h3></div>
      ${status({...h,maintenance:false})}</div>
      <div class="ops-stamp">${count} · ${h.sampled_at?"采样于 "+date(h.sampled_at):"暂无采样"}</div>
      ${h.error?`<p class="ops-error">${esc(h.error)}</p>`:""}
      ${h.history_error?'<p class="ops-error">上次容量历史写入失败，请检查本地存储。</p>':""}
      ${h.maintenance?`<p class="ops-reason">${esc(maintenanceNote(h))}</p>`:""}
      <div class="line host-actions"><span>${h.maintenance?"维护中":"未设维护"}</span>
      <button data-maint="${h.id}" class="outline">${h.maintenance?"结束维护":"标记维护"}</button></div>
    </article>`;
  }
  function meter(value){
    return Number.isFinite(value)?`<div class="usage-meter"><span>${pct(value)}</span>${bar(value,value>=95?"hot":value>=90?"warm":"")}</div>`:"—";
  }
  function volumeRow({h,d,level,issue},i){
    const reason=issue || inodeWarning(d);
    const known=Number.isFinite(d.free);
    const start=known && level!=="unknown" && h.baselines?.[d.path];
    const change=start && Math.round((d.free-start[1])*100)/100;
    return `<tr class="storage-${level}">
      <td><div class="volume-id"><b>${esc(h.name)}</b><code>${esc(d.path||"—")}</code></div>
        ${reason?`<small>${esc(reason)}</small>`:""}</td>
      <td><span class="severity">${levels[level]}</span></td>
      <td data-col="可用 / 总量">${known?`<b>${fmt(d.free,2)}</b> / ${fmt(d.total,0)} GiB`:"—"}</td>
      <td data-col="可用变化">${start?`<span class="delta">${change>0?"+":""}${fmt(change,2)} GiB<small>自 ${date(start[0])}</small></span>`:"—"}</td>
      <td data-col="空间已用">${meter(d.usage)}</td>
      <td data-col="inode 已用">${meter(d.inode_usage)}</td>
      <td>${d.path?`<button class="history-link" data-history="${i}">容量趋势 ${icon("right",14)}</button>`:""}</td>
    </tr>`;
  }
  function render(){
    rows=volumes();
    const issues=rows.filter(urgent);
    const counts={all:rows.length,urgent:issues.length,unknown:rows.filter(r=>r.level==="unknown").length};
    const html=rows.map((r,i)=>filter==="all" || (filter==="urgent"?urgent(r):r.level==="unknown") ? volumeRow(r,i):"").join("");
    $("#content").innerHTML=`<div class="ops-hosts">${hosts.map(hostCard).join("")}</div>
      <section class="panel storage">
        <div class="storage-top"><div><h2>存储巡检</h2><p>按风险排序 · 空间或 inode 已用率达到 90% 需关注，95% 起标为紧张。</p></div>
          <button class="outline" data-remind ${issues.length?"":"disabled"}>${icon("copy",16)}生成提醒</button></div>
        <div class="segments ops-tabs">${Object.entries({all:"全部",urgent:"需处理",unknown:"待核实"}).map(([k,t])=>
          `<button data-storage="${k}" aria-pressed="${filter===k}">${t} ${counts[k]}</button>`).join("")}</div>
        ${html?`<table><thead><tr><th>主机 / 挂载点</th><th>状态</th><th>可用 / 总量</th><th title="相对近 24 小时首条实测记录，样本不足或总容量有变时不比较">可用变化</th><th>空间已用</th><th title="文件和目录占用的索引节点">inode 已用</th><th>历史</th></tr></thead><tbody>${html}</tbody></table>`:
        '<p class="empty">当前筛选下没有记录</p>'}
      </section>
      <div class="note">${icon("info",15)}<span>inode 是文件系统记录文件和目录的索引节点。即使空间充足，inode 耗尽也会导致无法新建文件。待核实项不计入提醒。</span></div>`;
  }
  function modal(title,body){
    const el=document.createElement("dialog");
    el.id="ops-dialog";
    el.setAttribute("aria-labelledby","ops-title");
    el.innerHTML=`<div class="line"><h2 id="ops-title">${title}</h2>
      <button data-close aria-label="关闭">${icon("close",20)}</button></div>${body}`;
    el.querySelector("[data-close]").onclick=()=>el.close();
    el.onclose=()=>el.remove();
    root.append(el);
    el.showModal();
    return el;
  }
  function maintenance(h){
    const stop=h.maintenance;
    const el=modal(esc(h.name)+" · "+(stop?"结束维护":"标记维护"),`<form class="user-form">
      <p class="soft">${stop?"恢复平台显卡筛选和账号开通。请先确认主机已可用。":"暂停该机的显卡推荐和新账号开通。已有任务、SSH 登录和文件查询不受影响。"}</p>
      ${stop?`<p class="ops-reason">${esc(maintenanceNote(h))}</p>`:`<label>维护说明（所有成员可见）<input name="reason" maxlength="80" placeholder="例如 数据盘维护，请暂缓写入" autocomplete="off"></label>
        <label>结束时间<select name="minutes"><option value="60">1 小时后</option><option value="240">4 小时后</option><option value="1440">24 小时后</option><option value="0">手动结束</option></select></label>`}
      <div class="dialog-error" role="alert"></div><div class="dialog-actions">
        <button type="button" class="outline">取消</button><button class="primary" type="submit">${stop?"确认结束":"确认维护"}</button></div></form>`);
    el.querySelector("form .outline").onclick=()=>el.close();
    el.querySelector("form").onsubmit=async e=>{
      e.preventDefault();
      const form=e.currentTarget, button=form.querySelector(".primary");
      if(button.disabled) return;
      button.disabled=true;
      const data={id:h.id,enabled:!stop};
      if(!stop) Object.assign(data,{reason:form.elements.reason.value.trim(),minutes:Number(form.elements.minutes.value)});
      try{
        await api("maintenance",data);
        el.close();
        if(user){toast(stop?"已结束维护":"已标记维护"); await refresh();}
      }catch(error){
        el.querySelector(".dialog-error").textContent=error.message;
        button.disabled=false;
      }
    };
  }
  function reminder(){
    const lines=rows.filter(urgent).map(({h,d})=>[`${h.name} ${d.path}`,`可用 ${fmt(d.free,2)} GiB（已用 ${d.usage}%）`,inodeWarning(d),date(h.sampled_at)].filter(Boolean).join(" · "));
    const el=modal("存储空间提醒",`<p class="ops-help">请核对全部需处理的分区和采样时间。只生成文字，不会自动发送。</p>
      <textarea readonly aria-label="提醒内容"></textarea><div class="dialog-actions"><button class="primary" data-copy>${icon("copy",15)}复制提醒</button></div>`);
    const text=el.querySelector("textarea"), copy=el.querySelector("[data-copy]");
    text.value=[(demo?"【模拟数据】":"")+"实验室存储提醒",...lines,"请暂停在以上分区写入大文件或大量小文件，及时归档自己的实验结果。如需帮助请联系管理员。"].join("\n");
    copy.onclick=async()=>{
      try{await navigator.clipboard.writeText(text.value);copy.textContent="已复制";}
      catch{text.focus();text.select();copy.textContent="已选中，请手动复制";}
    };
  }
  function chart(el,samples){
    const area=el.querySelector(".trend");
    if(!samples.length){
      area.innerHTML='<div class="empty">这段时间没有采样记录。浏览资源总览或主机管理时才会采样。</div>';
      return;
    }
    const first=samples[0], last=samples.at(-1);
    const values=samples.map(s=>s[1]), low=Math.min(...values), high=Math.max(...values);
    const delta=last[1]-first[1], comparable=samples.length>1 && samples.every(s=>s[2]===first[2]);
    const change=comparable?(delta>0?"+":"")+fmt(delta,2)+" GiB":"—";
    const points=samples.map(([time,free],i)=>{
      const x=first===last?300:14+(time-first[0])/(last[0]-first[0])*572;
      const y=low===high?80:143-(free-low)/(high-low)*124;
      const start=!i || time-samples[i-1][0]>600 || samples[i-1][2]!==samples[i][2];
      return {x:x.toFixed(1),y:y.toFixed(1),start};
    });
    const path=points.map(p=>(p.start?"M":"L")+p.x+" "+p.y).join("");
    const islands=points.filter((p,i)=>p.start && (points[i+1]?.start ?? true));
    area.innerHTML=`<div class="trend-values">
        <span>最近可用<b>${fmt(last[1],2)} GiB</b></span><span>最低可用<b>${fmt(low,2)} GiB</b></span><span>首末变化<b>${change}</b></span></div>
      <div class="plot"><div class="y-axis">${(low===high?[low]:[high,(low+high)/2,low]).map(v=>`<span>${fmt(v,2)}</span>`).join("")}</div><svg viewBox="0 0 600 160" preserveAspectRatio="none" aria-label="可用空间走势，单位 GiB" role="img">
        <path d="M0 19H600 M0 81H600 M0 143H600" stroke="#d3e3e5" stroke-dasharray="4 5" fill="none"/>
        <path d="${path}" stroke="#008575" stroke-width="2.4" fill="none" vector-effect="non-scaling-stroke"/>
        ${islands.map(p=>`<circle cx="${p.x}" cy="${p.y}" r="3" fill="#008575"/>`).join("")}
        <line y1="0" y2="160" stroke="#00695f" stroke-dasharray="3 4"/>
        <circle class="cursor" r="5" stroke="#fff" stroke-width="2" fill="#087d6d"/>
      </svg></div>
      <div class="line date-axis"><span>${date(first[0])}</span><span>${date(last[0])}</span></div>
      <output></output>
      <input type="range" min="0" max="${samples.length-1}" value="${samples.length-1}" aria-label="逐条查看容量记录" ${samples.length===1?"disabled":""}>
      <p class="ops-help">${samples.length} 条记录 · 每 5 分钟最多保留一条。${samples.length===1?"只有一次采样，暂时无法比较。":"间隔超过 10 分钟或容量变化处断开。"+(comparable?"":"总容量有变，暂不比较首末读数。")}</p>`;
    const range=area.querySelector("input"), plot=area.querySelector(".plot");
    function focusPoint(i){
      const p=points[i], [time,free]=samples[i];
      const label=date(time)+" · 可用 "+fmt(free,2)+" GiB";
      range.value=i;
      range.setAttribute("aria-valuetext",label);
      area.querySelector("output").textContent=label;
      const marker=plot.querySelector(".cursor");
      marker.setAttribute("cx",p.x); marker.setAttribute("cy",p.y);
      for(const k of ["x1","x2"]) plot.querySelector("line").setAttribute(k,p.x);
    }
    range.oninput=()=>focusPoint(Number(range.value));
    plot.onpointermove=plot.onpointerdown=e=>{
      const rect=plot.querySelector("svg").getBoundingClientRect(), x=(e.clientX-rect.left)*600/rect.width;
      focusPoint(points.reduce((best,p,i)=>Math.abs(p.x-x)<Math.abs(points[best].x-x)?i:best,0));
    };
    focusPoint(samples.length-1);
  }
  async function history({h,d,issue}){
    const el=modal("容量趋势",`<div class="line trend-title"><b>${esc(h.name)} · ${esc(d.path)}</b>
      <div class="segments"><button data-days="1" aria-pressed="true">24 小时</button><button data-days="7" aria-pressed="false">7 天</button></div></div>
      <p class="ops-help">${issue?esc(issue)+"，下方仅显示历史记录。":
        `分区总量 ${fmt(d.total,2)} GiB · 剩余 inode ${Number.isFinite(d.inodes_free)?d.inodes_free.toLocaleString("zh-CN"):"未知"}`}</p>
      <div class="trend"><p class="empty">正在读取容量记录…</p></div>`);
    let days=1, result;
    function draw(){
      if(result) chart(el,result.samples.filter(s=>s[0]>=result.now-days*86400));
    }
    const tabs=el.querySelectorAll("[data-days]");
    for(const tab of tabs) tab.onclick=()=>{
      days=Number(tab.dataset.days);
      tabs.forEach(b=>b.setAttribute("aria-pressed",b===tab));draw();
    };
    try{
      result=await api("storage/history",{id:h.id,path:d.path});
      if(el.isConnected) draw();
    }catch(error){el.querySelector(".trend").textContent=error.message;}
  }
  function click(button){
    const d=button.dataset;
    if(d.storage){filter=d.storage;render();$("#content [aria-pressed=true]")?.focus({preventScroll:true});}
    if(d.history) history(rows[Number(d.history)]);
    if(d.maint) maintenance(hosts.find(h=>h.id===Number(d.maint)));
    if("remind" in d) reminder();
  }
  return {render,click,clear,overviewHint,maintenanceNote,pressure,inodeWarning};
})();
