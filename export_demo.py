"""将演示样例与界面打包为独立 HTML，不打开真实配置或连接网络。"""
import base64
import hashlib
import json
from pathlib import Path
import re

import demo

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "static"


def directories(name):
    queue = ["/"]
    result = {}
    for path in queue:
        listing = demo.listing(name, path)
        result[path] = listing
        for item in listing["entries"]:
            if item["type"] == "dir":
                queue.append(path.rstrip("/") + "/" + item["name"])
    return result


OFFLINE_API = r"""
function offlineSession(fixture) {
  const rows = new Map(fixture.users.map(u => [u.name, {
    ...u, email:"", enabled:true, files_locked:false, expires_at:null, digest:"demo"
  }]));
  let current = rows.get("admin");
  const now = () => Math.floor(Date.now()/1000);
  const hex = bytes => Array.from(bytes, b=>b.toString(16).padStart(2,"0")).join("");
  const token = () => hex(crypto.getRandomValues(new Uint8Array(12)));
  const salt = token();
  function check(valid, message) {
    if (!valid) throw Error(message);
  }
  // Only a disposable in-memory verifier is kept for new demo passwords.
  async function digest(name, password) {
    check(crypto.subtle, "请用现代浏览器在本地打开演示文件");
    const bytes = new TextEncoder().encode(salt+":"+name+":"+password);
    return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)));
  }
  async function matches(row, password) {
    if (typeof password!=="string" || !row?.enabled || !row.digest) return false;
    return row.digest==="demo" ? password==="demo" : row.digest===await digest(row.name,password);
  }
  function view(row) {
    const {name,label,email,role,enabled,files_locked,expires_at,connected} = row;
    const state = !enabled ? "disabled" : row.digest ? "active" : !row.code ? "uninitialized"
      : expires_at>now() ? "pending" : "expired";
    return {name,label,email,role,enabled,state,files_locked,expires_at,connected:[...connected]};
  }
  function issue(row, lifetime) {
    row.digest = null;
    row.code = token();
    row.expires_at = now()+lifetime;
    if (row.connected.length) {
      row.files_locked = true;
      row.connected = [];
    }
    return {user:view(row), code:row.code, expires_at:row.expires_at};
  }
  return async function offlineApi(route, data={}) {
    const target = rows.get(data.name);
    const only = (...fields) => check(Object.keys(data).every(k=>fields.includes(k)), "请求字段不正确");
    if (route==="session") return {demo:true, user:current && view(current)};
    if (route==="login") {
      check(await matches(target,data.password), "账号或密码错误，或账号未启用");
      current = target;
      return {user:view(current)};
    }
    if (route==="logout") { current=null; return {ok:true}; }
    if (route==="password/setup" || route==="password/change") {
      const setup = route==="password/setup", row = setup ? target : current;
      if (setup) only("name","code","password"); else only("current","password");
      const n = typeof data.password==="string" ? [...data.password].length : 0;
      check(n>=12 && n<=256 && data.password.trim(), "密码须为 12 至 256 个字符，不能全为空格");
      check(data.password!==(setup ? data.code : data.current), "新密码不能与原密码或设置码相同");
      const next = await digest(row?.name,data.password);
      if (setup) {
        check(row?.enabled && row.code && row.code===data.code && row.expires_at>now(),
              "设置码无效或已过期");
      } else {
        check(await matches(row,data.current), "当前密码错误");
        current = null;
      }
      row.digest = next;
      row.code = row.expires_at = null;
      return {ok:true};
    }
    check(current, "请先登录");
    for (const h of fixture.hosts) {
      if(h.maintenance_until && h.maintenance_until<=now()){
        h.maintenance=false; h.maintenance_until=null; h.maintenance_reason="";
      }
      for(const point of Object.values(h.baselines)) point[0]+=now()-h.sampled_at;
      h.sampled_at=now();
    }
    if (route==="hosts") return {hosts:fixture.hosts.map(({baselines,...h})=>
      current.role==="admin"?{...h,baselines}:h),interval:60,now:now()};
    if (route==="files") {
      check(!current.files_locked, "密码重置后需重新核验身份以恢复文件访问");
      check(current.connected.includes(data.id), "尚未关联这台主机的个人账号");
      const tree = fixture.files[current.name], path = data.path || "/home/"+current.name;
      check(Object.hasOwn(tree,path), "此目录不在演示范围内");
      return tree[path];
    }
    check(current.role==="admin", "仅管理员可执行此操作");
    if (route==="storage/history"){
      const series=fixture.history[data.id]?.[data.path];
      check(Array.isArray(series), "挂载点未配置");
      const stamp=now();
      return {now:stamp,samples:series.map(([t,f,total])=>[stamp+t,f,total])};
    }
    if (route==="maintenance") {
      const host = fixture.hosts.find(h=>h.id===data.id);
      check(host && typeof data.enabled==="boolean", "维护设置无效");
      host.maintenance = data.enabled;
      host.maintenance_reason = data.enabled ? (data.reason || "") : "";
      host.maintenance_until = data.enabled && data.minutes ? now()+data.minutes*60 : null;
      return {ok:true};
    }
    if (route==="users") return {users:[...rows.keys()].sort().map(k=>view(rows.get(k))),
      targets:fixture.hosts.map(({id,name,maintenance})=>({id,name,maintenance}))};
    if (route==="users/create" || route==="users/edit") {
      only("name","label","email","role");
      const {name,role=target?.role ?? "member",email:address=""} = data;
      check(typeof name==="string" && /^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/.test(name), "账号格式无效");
      check(typeof data.label==="string" && typeof address==="string", "显示名或邮箱格式无效");
      const label = data.label.trim(), email = address.trim();
      check(label && [...label].length<=40 && !/[\p{C}\p{Zl}\p{Zp}]/u.test(label), "显示名格式无效");
      check(address.length<=120 && (!email || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)), "邮箱格式无效");
      check(role==="admin" || role==="member", "角色无效");
      if (route==="users/create") {
        check(![...rows.keys()].some(k=>k.toLowerCase()===name.toLowerCase()), "账号已存在");
        const row = {name,label,email,role,enabled:true,files_locked:false,connected:[]};
        rows.set(name,row);
        return issue(row,86400);
      }
      check(target, "账号不存在");
      check(target!==current || role==="admin", "不能降低自己的权限");
      Object.assign(target,{label,email,role});
      return {ok:true};
    }
    check(target, "账号不存在");
    check(target!==current, "不能对自己的账号执行此操作");
    if (route==="users/status") only("name","enabled"); else only("name");
    if (route==="users/status") {
      check(typeof data.enabled==="boolean", "账号状态无效");
      target.enabled = data.enabled;
      if (!target.enabled) target.code = target.expires_at = null;
    } else if (route==="users/reset") {
      check(target.enabled, "请先启用此账号");
      return issue(target,1800);
    } else if (route!=="users/logout") {
      throw Error("此操作不在演示范围内");
    }
    // This file has only one active session, so other users are already signed out.
    return {ok:true};
  };
}
"""


def build_html():
    fixtures = {
        "users": [dict(name=name, role=u["role"], label=u["label"],
                       connected=list(map(int, u["bindings"])))
                  for name, u in demo.USERS.items()],
        "hosts": demo.DemoMonitor().snapshot(),
        "history": {num: {d[0]: demo.storage_series(num, d[0], 0) for d in disks}
                    for num, disks in demo.VOLUMES.items()},
        "files": {name: directories(name) for name in demo.USERS},
    }
    data = json.dumps(fixtures).replace("<", "\\u003c")
    script = '"use strict";\n' + OFFLINE_API + f"const offlineApi=offlineSession({data});\n"
    html = (WEB / "index.html").read_text()
    for module in ("ops", "users", "app"):
        html = html.replace(f'<link rel="stylesheet" href="/{module}.css">',
                            "<style>" + (WEB / f"{module}.css").read_text() + "</style>")
        html = html.replace(f'<script defer src="/{module}.js"></script>', "")
        source = (WEB / f"{module}.js").read_text()
        if module == "app":
            # Omit the network client even when this HTML is previewed over HTTP.
            source = re.sub(r"^async function api\(.*?^\}", "const api = offlineApi;",
                            source, count=1, flags=re.MULTILINE | re.DOTALL)
            source = source.replace("模拟数据 · 不连接真实服务器", "离线模拟 · 刷新即重置 · 勿用真实密码")
            source = source.replace("当前为模拟环境，不会连接实验室服务器。", "离线演示，请勿输入真实密码。刷新后重置。")
        script += source + "\n"
    script = re.sub(r'autocomplete="[^"]+"', 'autocomplete="off"', script)
    html = html.replace("</body>", "<script>" + script + "</script></body>")
    for image in ("mark.svg", "cluster.svg"):
        url = "data:image/svg+xml;base64," + base64.b64encode((WEB / image).read_bytes()).decode()
        html = html.replace("/" + image, url)
    source = html.split("<script>", 1)[1].split("</script>", 1)[0]
    checksum = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
    policy = (f"default-src 'none'; script-src 'sha256-{checksum}'; img-src data:; "
              "style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'")
    return html.replace("<head>", f'<head>\n  <meta http-equiv="Content-Security-Policy" content="{policy}">')


def export():
    dest = ROOT.parent / "LabServer-demo.html"
    dest.write_text(build_html())
    print(dest)


if __name__ == "__main__":
    export()
