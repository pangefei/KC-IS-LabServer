# LabServer

实验室成员在同一页面比较各主机的 GPU 负载和可用显存，按需查看自己有权列举的目录。管理员可在平台上标记维护。页面不提供文件写入、终端、任务提交、预约、抢占或停机操作。

当前版本是本机联调 Demo。只绑定 `127.0.0.1`，无需改动实验主机的系统配置。多人正式上线前还需处理受控入口、HTTPS、独立成员凭据和真实多账号验收。实现取舍见 [架构与上游项目](ARCHITECTURE.md)。

## 直接体验模拟数据

在本目录使用 Python 3.10+ 运行下列命令，标准库即可。

```sh
python3 -B server.py --demo --port 8766
```

打开 [本机模拟版](http://127.0.0.1:8766)，点击「体验管理视图」或「体验成员视图」。模拟版只使用内置样例，不读真实主机清单，不发起 SSH。成员视图的三号机故意未绑定，便于检查权限提示。模拟模式下的维护标记重启后清空。

也可执行 `python3 -B export_demo.py`，在上一级生成 `LabServer-demo.html`，复制到个人电脑直接打开。文件包含内联样式、图标和模拟数据，无外部资源。初始展示管理员视图，顶部可切换角色。离线版用于体验界面，真实权限由服务端执行。

## 接入已配置的校园网主机

开发机需要 Linux、Python 3.10+、OpenSSH 客户端。本机目录查询还需要现有的 `/usr/lib/openssh/sftp-server`。采集对象需要 Linux、Python 3 和可用的 `nvidia-smi`。未使用前端构建工具、Python 第三方包或远程采集服务。

目录采用下列相对位置。仓库只包含源码和示例，同级 `private/` 仅供运行账号访问。

```text
workspace/
  labserver/
    server.py
    account.py
    metrics.py
    probe.py
    files.py
    static/
    tests/
  private/
    labserver.local.json
    ssh_config
    campus_known_hosts
    login-<平台账号>.local.json
    maintenance.local.json
```

**已有现场配置时跳过初始化。** 新工作区从源码目录执行下列命令，然后编辑副本。请保留已有配置。

```sh
umask 077
mkdir -p ../private
cp -n config.example.json ../private/labserver.local.json
```

- `hosts` 中的 `alias` 仅用于按主机采集。保留 `local` 表示本机，其他值对应 `../private/ssh_config` 中的直连别名。`mounts` 填实际挂载点。缺失或重复挂载会显示部分指标缺失。
- `users` 的键为平台账号，使用简单的英文字母、数字、连字符或下划线。角色为 `admin` 或 `member`。`bindings` 按主机编号单独绑定远端 Linux 身份，默认没有文件访问权。管理员同样需要绑定。
- 例如某成员的 `bindings` 可为 `{"3":{"alias":"member-node3","user":"linux_member"}}`。别名必须指向该成员自己的已授权身份，禁止复用管理员的采集身份给其他人。本机 `local` 只适用于 Linux 身份与服务运行用户一致的本人。账号绑定和主机清单更改后重启本程序。
- SSH 配置仅使用已授权的校园网直连目标、已核实的主机公钥和个人密钥。私钥放在个人 SSH 目录，切勿放入项目或发布物。浏览器不接收 SSH 密钥或主机地址。

以下是单台主机的 OpenSSH 配置示意。示例使用文档保留地址，部署前替换路径、账号和地址，按各自的采集或个人用途分别配置。通过可信渠道核对并预先登记主机指纹。

```sshconfig
Host lab3
    HostName 192.0.2.3
    User example_user
    Port 22
    IdentityFile ~/.ssh/example_key
    IdentitiesOnly yes
    BatchMode yes
    StrictHostKeyChecking yes
    UserKnownHostsFile /absolute/path/to/private/campus_known_hosts
    UpdateHostKeys no
    ForwardAgent no
    ConnectTimeout 7
```

## 登录本机真实版

每个账号在启用前均无法登录。先在开发机普通终端设置专用平台密码，至少 12 个字符。不要复用 Linux 登录密码。下列操作仅写入仓库外的加盐密码摘要。重设密码会使该账号的旧会话失效，无需重启服务。

```sh
python3 -B account.py admin
# 需要启用成员账号时再设置
python3 -B account.py member
```

若服务尚未启动，在项目目录运行以下命令。前台运行时可用 Ctrl+C 停止。

```sh
python3 -B server.py --port 8765
```

在开发机本机访问 [真实版](http://127.0.0.1:8765)。从个人电脑访问时，可使用已获准的 SSH 本地端口转发。Windows PowerShell 示例使用当前直连地址和原有登录方式。输入提示出现后填写实际的 `用户名@开发机校园网IP`，保留会话并打开上述链接。

```powershell
$target = Read-Host 'LinuxUser@ServerIP'
ssh -F none -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 $target
```

不要通过其他人的转发会话登录。若目标已有策略禁止转发，请保留原策略。关闭 PowerShell 的转发会话可断开个人电脑访问。

## 开机自启和健康检查

以下操作只在承载网页的 Linux 开发机上执行。先完成真实版账号和主机配置，确认 `/usr/bin/python3` 可用，并停止占用 8765 端口的手动 LabServer 实例。从源码目录执行以下命令，将 [用户服务模板](deploy/labserver.service.in) 中的路径替换为当前仓库路径。

```sh
loginctl enable-linger "$(id -un)"
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
unit="$HOME/.config/systemd/user/labserver.service"
mkdir -p "$(dirname "$unit")"
sed "s|@PROJECT_DIR@|$PWD|" deploy/labserver.service.in > "$unit"
systemd-analyze --user verify "$unit"
systemctl --user daemon-reload
systemctl --user enable --now labserver.service
```

[用户驻留](https://man7.org/linux/man-pages/man1/loginctl.1.html)让该用户的服务管理器在开机时启动，注销后继续运行。若本机策略要求管理员授权，请由管理员为指定账号开启驻留。无需在采集目标上配置服务。

- 服务成功响应 `GET /healthz` 后才报告就绪。每 15 秒检查一次，超过 45 秒没有成功心跳时由 [systemd 看门狗](https://man7.org/linux/man-pages/man5/systemd.service.5.html)终止无响应实例。首次启动 30 秒内未就绪也会重试。
- 进程退出或被看门狗终止后，等待 5 秒再启动。使用 `systemctl --user stop` 主动停止时不会自动拉起。重启会清空登录会话，保留账号、绑定与维护标记。
- 健康检查不触发 SSH 或采样。检查结果仅表示应用 HTTP 服务可用，真实主机状态通过登录后的资源总览查看。

检查状态和近期日志时，在同一普通用户下运行以下命令。若 SSH 会话没有设置 `XDG_RUNTIME_DIR`，先执行上面的 `export`。

```sh
loginctl show-user "$(id -u)" -p Linger
systemctl --user is-enabled labserver.service
systemctl --user status labserver.service --no-pager
curl --noproxy '*' -fsS http://127.0.0.1:8765/healthz
journalctl --user -u labserver.service -n 30 --no-pager
```

更新后端后执行 `systemctl --user restart labserver.service`。移动仓库或修改模板后重新生成单元并执行 `daemon-reload` 和 `restart`。取消开机自启并立即停止可执行 `systemctl --user disable --now labserver.service`。驻留影响该账号下的所有用户级服务，只有在确认没有其他服务依赖时才考虑关闭。

## 使用和验证

- 在「资源总览」按单卡可用显存筛选，或切换到表格按余量排序。1 GiB = 1,024 MiB。可用显存按当前可参与筛选的 GPU 汇总，负载达到 80% 时计为高负载。负载低不保证显卡空闲。
- 仅在已登录的页面请求数据时采集。每台机器两次采样之间至少间隔 60 秒。刷新按钮复用缓存，慢主机单独等待。离线、维护、过期和采样不完整的机器不进入候选。过期读数仍保留采样时间供参考。
- 「我的文件」按主机切换，支持面包屑、输入绝对路径、显示隐藏文件和当前列表搜索。单次只取前 1,000 条元数据。链接只可尝试进入目录。无法访问时显示授权、路径或连接错误。
- 「主机管理」仅管理员可见。维护状态写入开发机的私有文件，影响所有成员的显示和筛选。标记与解除都不会调用远程管理操作。

运行自动化测试无需真实服务器。部分测试会用临时目录和本机 OpenSSH 的只读 SFTP 子进程。

```sh
python3 -B -m unittest discover -s tests -v
node --check static/app.js
```

Node.js 只用于可选的 JavaScript 语法检查。真实联调应逐台核对采样时间、显存单位和挂载点。权限拒绝使用指定测试目录或临时夹具，勿在科研数据上试写。
