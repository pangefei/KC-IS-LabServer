"use strict";
const userUI=(()=>{
  const states={active:"已启用",pending:"待设置",expired:"设置码过期",uninitialized:"未设密码",disabled:"已停用"};
  const roles={admin:"管理员",member:"普通成员"};
  let accounts=[], filter="all", search="", seq=0;
  function clear(){
    accounts=[]; filter="all"; search=""; seq++;
    $("#user-dialog")?.remove();
  }
  function pageView(){
    clear();
    $("#content").innerHTML=`<section class="panel accounts">
      <div class="accounts-head">
        <div><h2>平台账号 <span id="user-count"></span></h2>
        <p>管理登录和角色。个人文件权限沿用原有 Linux 身份。</p></div>
        <button class="primary" id="new-user">${icon("add",18)}新建用户</button>
      </div>
      <div class="user-tools"><div class="segments" id="user-tabs"></div>
        <label class="field">${icon("search",16)}<input type="search" id="user-search" placeholder="搜索账号、显示名或邮箱" aria-label="搜索用户"></label>
      </div>
      <div id="user-rows" aria-live="polite"><div class="empty">正在读取用户列表…</div></div>
    </section>
    <p class="note">${icon("lock",15)}平台账号与 Linux 账号独立。开通服务器不会自动绑定个人文件，停用平台账号也不会撤销 SSH 登录。</p>`;
    $("#new-user").onclick=()=>edit();
    $("#user-search").oninput=e=>{search=e.target.value.trim().toLowerCase(); draw();};
    $("#user-tabs").onclick=e=>{
      const item=e.target.closest("[data-filter]");
      if(item){filter=item.dataset.filter;draw();}
    };
    $("#user-rows").onclick=e=>{
      const button=e.target.closest("[data-op]");
      if(!button) return;
      const item=accounts.find(a=>a.name===button.dataset.name);
      if(!item) return;
      const op=button.dataset.op;
      if(op==="edit") return edit(item);
      if(op==="provision") return provision(item);
      if(op==="change") return password(false);
      confirmOp(item,op);
    };
  }
  async function load(manual=false){
    const id=++seq;
    const result=await api("users");
    if(id!==seq || page!=="users" || !$("#user-rows")) return;
    accounts=result.users;
    draw();
    if(manual) toast("用户列表已更新");
  }
  function group(a){
    return ["pending","expired","uninitialized"].includes(a.state)?"pending":a.state;
  }
  function draw(){
    $("#user-count").textContent=accounts.length;
    $("#user-tabs").innerHTML=Object.entries({all:"全部",active:"已启用",pending:"待设置",disabled:"已停用"})
      .map(([k,t])=>`<button data-filter="${k}" aria-pressed="${filter===k}">${t} ${accounts.filter(a=>k==="all"||group(a)===k).length}</button>`).join("");
    const rows=accounts.filter(a=>(filter==="all"||group(a)===filter) &&
      [a.label,a.name,a.email].some(s=>s.toLowerCase().includes(search)));
    $("#user-rows").innerHTML=rows.length?`<table><thead><tr><th>用户</th><th>角色</th><th>账号状态</th><th>个人文件</th><th>操作</th></tr></thead>
      <tbody>${rows.map(row).join("")}</tbody></table>`:'<div class="empty">没有符合条件的用户</div>';
  }
  function eligible(a){
    return a.role==="member" && !a.files_locked && ["active","pending"].includes(a.state);
  }
  function row(a){
    const self=a.name===user.name;
    const button=(op,text,tone="")=>`<button data-op="${op}" class="${tone}" data-name="${esc(a.name)}">${text}</button>`;
    const link=a.files_locked?"待核验":a.connected.length?`${a.connected.length} 台主机`:"未绑定";
    const expired=a.expires_at?new Date(a.expires_at*1000).toLocaleString("zh-CN",{hour12:false}):"";
    return `<tr>
      <td><div class="account-person"><span class="user-initial">${esc([...a.label][0])}</span>
       <div><b>${esc(a.label)}</b>${self?'<span class="you">我</span>':""}
       <small>${esc(a.name)}${a.email?" · "+esc(a.email):""}</small></div></div></td>
      <td data-title="角色"><span class="role-${a.role}">${roles[a.role]}</span></td>
      <td data-title="账号状态"><span class="badge user-${group(a)}" title="${expired?"设置码有效期至 "+expired:""}"><i></i>${states[a.state]}</span></td>
      <td data-title="个人文件"><span class="binding ${a.files_locked?"locked":""}">${icon(a.files_locked?"lock":"folder",15)}${link}</span></td>
      <td><div class="row-ops">${button("edit","编辑")}
        ${eligible(a)?button("provision","开通服务器"):""}
        ${self?button("change","修改密码"):`
          ${a.enabled?button("reset",a.state==="active"?"重置密码":a.state==="uninitialized"?"生成设置码":"重发设置码"):""}
          ${a.state==="active"?button("logout","强制退出"):""}
          ${button("status",a.enabled?"停用":"启用",a.enabled?"danger":"")}`}
      </div></td></tr>`;
  }
  function dialog(title,body,submit,onSubmit,danger=false){
    $("#user-dialog")?.remove();
    const el=document.createElement("dialog");
    el.id="user-dialog";
    el.setAttribute("aria-labelledby","dialog-title");
    el.innerHTML=`<form class="user-form"><div class="line"><h2 id="dialog-title">${title}</h2>
      <button type="button" data-dismiss aria-label="关闭">${icon("close",20)}</button></div>
      ${body}<div class="dialog-error" role="alert"></div>
      <div class="dialog-actions">${onSubmit?'<button class="outline" type="button" data-dismiss>取消</button>':""}
        <button type="submit" class="primary ${danger?"destructive":""}">${submit}</button></div></form>`;
    root.append(el);
    const form=el.querySelector("form");
    const button=form.querySelector("[type=submit]");
    el.oncancel=e=>{if(button.disabled)e.preventDefault();};
    el.onclose=()=>el.remove();
    el.querySelectorAll("[data-dismiss]").forEach(b=>b.onclick=()=>{if(!button.disabled) el.close();});
    form.onsubmit=async e=>{
      e.preventDefault();
      if(button.disabled) return;
      if(!onSubmit){el.close();return;}
      button.disabled=true;
      const error=el.querySelector(".dialog-error");
      error.textContent="";
      const version=generation;
      try{
        const finish=await onSubmit(Object.fromEntries(new FormData(form)));
        if(!el.isConnected || version!==generation) return;
        el.close();
        finish?.();
      }catch(err){error.textContent=err.message;}
      finally{button.disabled=false;}
    };
    el.showModal();
    return el;
  }
  const demoTip=()=>demo?'<p class="caution">模拟环境，请勿输入真实密码或个人信息。</p>':"";
  function field(title,name,value="",attrs=""){
    return `<label>${title}<input name="${name}" value="${esc(value)}" ${attrs}></label>`;
  }
  function reload(message){
    if(message) toast(message);
    load().catch(e=>toast(e.message));
  }
  function edit(item){
    const self=item?.name===user.name;
    dialog(item?"编辑用户":"新建用户",demoTip()+
      field("平台账号","name",item?.name,'required maxlength="32" autocomplete="off" placeholder="例如 student01" '+(item?"readonly":""))+
      `<p class="hint">${item?"账号是固定标识，不能修改。":"以字母或数字开头，支持下划线和短横线，最多 32 位。"}</p>`+
      field("显示名","label",item?.label,'required maxlength="40" placeholder="成员姓名或昵称"')+
      field("联系邮箱（可选）","email",item?.email,'type="email" maxlength="120" placeholder="只用于联系，不自动发送邮件"')+
      `<label>平台角色<select name="role" ${self?"disabled":""}>
        <option value="member">普通成员</option>
        <option value="admin" ${item?.role==="admin"?"selected":""}>管理员</option>
      </select></label>
      <p class="hint">${self?"你不能修改自己的角色。":"管理员可以管理账号和主机维护状态，无法代替成员访问文件。"}</p>
      ${item?"":'<p class="soft">创建后先领取平台设置码。若还要开通服务器，请使用小写字母开头的同名账号，下一步选择主机。</p>'}`,
      item?"保存修改":"创建并生成设置码",async data=>{
        if(self) data.role=user.role;
        const result=await api(item?"users/edit":"users/create",data);
        return ()=>{
          if(!item){
            search="";filter="all";$("#user-search").value="";
            showCode(result,true);
          }
          if(self){
            user.label=data.label.trim(); user.email=data.email.trim();
            $(".profile strong").textContent=user.label; $(".profile .avatar").textContent=[...user.label][0];
          }
          reload(item?"用户信息已更新":"");
        };
      });
  }
  function confirmOp(item,op){
    const stop=op==="status" && item.enabled;
    const [title,text]={
      reset:[item.state==="active"?"重置密码":"生成设置码","旧密码和旧设置码将立即作废，所有会话会退出。新设置码有效期为 30 分钟。"],
      status:stop?["停用账号","立即退出所有平台会话并作废未使用的设置码。保留本人文件绑定。Linux 账号及 SSH 登录仍然有效。"]:["启用账号","已设密的用户可以使用原密码重新登录。未设密的账号需要重新领取设置码。"],
      logout:["强制退出","此账号的所有登录会话将立即失效。用户可以使用原密码重新登录。"]
    }[op];
    const warn=op==="reset" && (item.files_locked || item.connected.length)?
      '<p class="caution">该账号的个人文件访问将暂停。完成密码设置后，还需在可信终端单独核验本人身份。</p>':"";
    dialog(title,`<p class="confirm-user">${esc(item.label)} · ${esc(item.name)}</p><p>${text}</p>${warn}`,
      op==="reset"?"生成设置码":"确认"+title,async()=>{
        const data={name:item.name};
        if(op==="status") data.enabled=!item.enabled;
        const result=await api("users/"+op,data);
        return ()=>{ if(result.code) showCode(result,false); reload(result.code?"":title+"成功"); };
      },stop);
  }
  function showCode(result,created){
    const until=new Date(result.expires_at*1000).toLocaleString("zh-CN",{hour12:false});
    const el=dialog(created?"用户已创建":"设置码已生成",`
      <p>平台账号 <b>${esc(result.user.name)}</b></p>
      <label>一次性设置码<input class="setup-code" readonly value="${esc(result.code)}" autocomplete="off"></label>
      <div class="line code-footer"><small>有效期至 ${until}</small><button type="button" id="copy-code">${icon("copy",15)}复制设置码</button></div>
      <p class="soft">请通过私密渠道交给本人。成员在登录页选择「使用设置码」，输入账号和设置码后自行设密。</p>
      <p class="hint">此码只显示一次。若丢失，请重新生成。</p>
      ${created && eligible(result.user)?'<button type="button" class="outline next-host">已保存设置码，继续开通服务器</button>':""}`,"完成");
    const next=el.querySelector(".next-host");
    if(next) next.onclick=()=>provision(result.user);
    const copy=el.querySelector("#copy-code"), input=el.querySelector(".setup-code");
    input.onclick=()=>input.select();
    copy.onclick=async()=>{
      try{await navigator.clipboard.writeText(input.value);copy.textContent="已复制";}
      catch{input.select(); copy.textContent="已选中，请手动复制";}
    };
  }
  async function provision(item){
    if(!/^[a-z][a-z0-9_-]{0,31}$/.test(item.name)){
      dialog("无法开通服务器","<p>Linux 账号需与平台账号同名，以小写字母开头，只能包含小写字母、数字、下划线或短横线。</p>","知道了");
      return;
    }
    const currentDialog=$("#user-dialog"), version=generation;
    let info;
    try{info=await api("users");}
    catch(error){toast(error.message);return;}
    if(page!=="users" || version!==generation || currentDialog!==$("#user-dialog")) return;
    item=info.users.find(account=>account.name===item.name);
    if(!item || !eligible(item)){toast("账号状态已变化，请刷新后核实");return;}
    const options=info.targets.map(({id,name,maintenance})=>{
      const reason=maintenance?"维护中":item.connected.includes(id)?"已有文件身份":"";
      return `<option value="${id}" ${reason?"disabled":""}>${esc(name)}${reason?" · "+reason:""}</option>`;
    });
    const el=dialog("开通服务器",`
      <p class="confirm-user">${esc(item.label)} · ${esc(item.name)}</p>
      <p class="hint">只新建同名 Linux 账号。每台主机独立生成 Ed25519 密钥，仅允许公钥登录。</p>
      <label>目标主机<select name="id" ${demo?"":"required"}><option value="">请选择一台服务器</option>${options.join("")}</select></label>
      ${demo?'<p class="soft">演示环境仅预览流程，不创建账号或生成密钥。</p>':`
        <div class="soft" id="approve-help" hidden>在目标机管理员终端执行以下命令，将最后一项替换为平台在该机的连接账号。授权有效期 3 分钟。
          <code class="host-command"></code></div>
        ${field("目标机一次性授权码","approval","","required minlength=22 maxlength=22 autocomplete=off spellcheck=false")}
        ${field("管理员平台密码","current","","type=password required maxlength=256 autocomplete=current-password")}`}
      <p class="caution">将加入 docker 和 conda 组。Docker 组成员可获得主机 root 级权限。私钥无口令，持有文件即可登录。</p>
      ${demo?"":'<label class="grant"><input type="checkbox" name="confirm" required>确认在所选主机创建账号并授予上述权限</label>'}`,
      demo?"关闭预览":"确认开通",demo?null:async data=>{
        const id=Number(data.id);
        const button=el.querySelector("[type=submit]");
        button.textContent="正在开通…";
        try{
          select.disabled=true;
          const result=await api("provision",{id,name:item.name,current:data.current,approval:data.approval,confirm:data.confirm==="on"});
          return ()=>deliver(item.name,id,result);
        }catch(error){
          if(error instanceof TypeError || error instanceof SyntaxError) throw Error("连接中断，开通结果未知。请先在目标机核实账号。");
          throw error;
        }finally{
          el.querySelector("[name=current]").value="";
          select.disabled=false;
          button.textContent="确认开通";
        }
      });
    if(demo) return;
    const select=el.querySelector("select"), help=el.querySelector("#approve-help");
    select.onchange=()=>{
      el.querySelector("[name=approval]").value="";
      el.querySelector("[name=confirm]").checked=false;
      help.hidden=!select.value;
      help.querySelector("code").textContent=`sudo /usr/bin/python3 -I -B -S /usr/local/libexec/labserver/issue.py approve ${select.value} ${item.name} 平台连接账号`;
    };
  }
  function deliver(name,id,result){
    const el=dialog("服务器账号已开通",`
      <p class="confirm-user">${id} 号机 · ${esc(name)}</p>
      <p class="hint">公钥和用户组检查通过，首次登录待验证。请与目标机终端核对指纹。</p>
      <code class="host-command">${esc(result.fingerprint)}</code>
      <button type="button" class="primary next-host" id="download-key">${icon("key",17)}下载 ${esc(result.filename)}</button>
      <p class="soft">无口令 OpenSSH 私钥。请只通过安全渠道交给本人，确认接收后删除中转副本。</p>
      <p class="caution">关闭后无法重新下载。请先确认文件已保存。</p>`,"完成");
    const download=el.querySelector("#download-key");
    const beforeClose=event=>{
      if(!download.disabled && !confirm("尚未下载私钥。关闭后无法补领，确认放弃下载？")){
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    };
    el.addEventListener("cancel",beforeClose,true);
    el.addEventListener("submit",beforeClose,true);
    el.querySelector("[data-dismiss]").addEventListener("click",beforeClose,true);
    download.onclick=()=>{
      const link=document.createElement("a");
      link.href=URL.createObjectURL(new Blob([result.private_key],{type:"application/octet-stream"}));
      link.download=result.filename;
      link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),1000);
      download.disabled=true;
      download.textContent="已请求下载，请检查下载目录";
      result.private_key="";
    };
  }
  function password(setup){
    const account=setup?$("#login").elements.namedItem("name").value:user.name;
    const secret='type="password" required maxlength="256" ';
    dialog(setup?"使用设置码":"修改我的密码",demoTip()+(setup?
      field("平台账号","name",account,'required autocomplete="username"')+
      field("一次性设置码","code","",'required autocomplete="one-time-code" placeholder="由管理员单独提供"'):
      field("当前密码","current","",secret+'autocomplete="current-password"'))+
      field("新密码","password","",secret+'minlength="12" autocomplete="new-password" placeholder="至少 12 位，请勿复用 Linux 密码"')+
      field("确认新密码","confirm","",secret+'minlength="12" autocomplete="new-password"')+
      '<p class="hint">保存后请使用新密码重新登录。</p>',"保存新密码",async data=>{
        if(data.password!==data.confirm) throw Error("两次输入的新密码不一致");
        delete data.confirm;
        if(setup) data.code=data.code.trim();
        await api(setup?"password/setup":"password/change",data);
        return ()=>{
          loginScreen();const form=$("#login");
          form.elements.namedItem("name").value=account;
          form.elements.namedItem("password").focus();
          toast("密码已更新，请使用新密码登录");
        };
      });
  }
  return {clear, page:pageView, load, password};
})();
