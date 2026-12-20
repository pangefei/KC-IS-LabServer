"""将演示样例与界面打包为独立 HTML，不打开真实配置或连接网络。"""
import base64
import json
from pathlib import Path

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


def export():
    fixtures = {
        "users": {name: dict(name=name, role=u["role"], label=u["label"],
                             connected=list(map(int, u["bindings"])))
                  for name, u in demo.USERS.items()},
        "hosts": demo.DemoMonitor().snapshot(),
        "files": {name: directories(name) for name in demo.USERS},
    }
    script = "const fixture=" + json.dumps(fixtures).replace("<", "\\u003c") + ";\n" + """
function offlineApi(route, data) {
  if (route==="session") return {demo:true, user:fixture.users.admin};
  if (route==="login") {
    if (!Object.hasOwn(fixture.users, data.name) || data.password!=="demo")
      throw Error("请使用演示入口选择体验角色");
    return {user:fixture.users[data.name]};
  }
  if (route==="logout") return {};
  if (route==="hosts") return {hosts:fixture.hosts,interval:60};
  if (route==="maintenance" && user.role==="admin") {
    fixture.hosts.find(h=>h.id===data.id).maintenance=data.enabled;
    return {};
  }
  if (route==="files" && user.connected.includes(data.id)) {
    const listing=fixture.files[user.name][data.path || "/home/"+user.name];
    if (listing?.entries) return listing;
  }
  throw Error("此目录或操作不在演示范围内");
}
"""
    html = (WEB / "index.html").read_text()
    html = html.replace('<link rel="stylesheet" href="/app.css">',
                        "<style>" + (WEB / "app.css").read_text() + "</style>")
    html = html.replace('<script defer src="/app.js"></script>', "")
    html = html.replace("</body>", "<script>\n" + script + (WEB / "app.js").read_text()
                        + "</script></body>")
    for image in ("mark.svg", "cluster.svg"):
        url = "data:image/svg+xml;base64," + base64.b64encode((WEB / image).read_bytes()).decode()
        html = html.replace("/" + image, url)
    dest = ROOT.parent / "LabServer-demo.html"
    dest.write_text(html)
    print(dest)


if __name__ == "__main__":
    export()
