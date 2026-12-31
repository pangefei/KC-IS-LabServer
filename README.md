# LabServer

实验室成员在同一页面比较各主机的 GPU 负载和可用显存，按需查看自己有权列举的目录。管理员可检查分区余量和容量趋势、发布限时维护说明、管理平台账号，也可在目标机逐次授权后[开通新成员的 Linux 账号](PROVISIONING.md)。页面不提供文件编辑、终端、任务提交、预约、抢占或停机操作。

当前版本是本机联调 Demo。只绑定 `127.0.0.1`，监控和文件查询无需改动实验主机的系统配置。可选的 Linux 开通功能需要管理员单独部署。多人正式上线前还需处理受控入口、HTTPS、独立成员凭据和真实多账号验收。实现取舍见 [架构与上游项目](ARCHITECTURE.md)。

## 直接体验模拟数据

在本目录使用 Python 3.10+ 运行下列命令，标准库即可。

```sh
python3 -B server.py --demo --port 8766
```

打开 [本机模拟版](http://127.0.0.1:8766)，点击「体验管理视图」或「体验成员视图」。模拟版只使用内置样例，不读真实主机清单，不发起 SSH。成员视图的三号机故意未绑定，便于检查权限提示。模拟账号、密码修改与维护标记在进程重启后清空。请勿录入真实个人信息或密码。

也可执行 `python3 -B export_demo.py`，在上一级生成 `LabServer-demo.html`，复制到个人电脑直接打开。文件包含内联样式、图标和模拟数据，无外部资源。初始展示管理员视图，顶部可切换角色。离线版用于体验界面，真实权限由服务端执行。

## 管理员巡检

![模拟数据下的主机管理与存储巡检](docs/storage-demo.png)

1. 从「资源总览」点击分区提醒，或打开「主机管理」。按「需处理」查看空间或 inode 已用率达到 90% 的分区，达到 95% 或普通用户可用 inode 为 0 时标为紧张。阈值按页面显示的向上取整百分比计算。inode 是文件系统为文件和目录分配的索引节点，数量耗尽时，即使仍有空间也可能无法创建文件。
2. 「可用变化」与近 24 小时内最早的一条记录比较，负值表示可用空间减少。表内标明起算时间。样本不足、总容量发生变化或数据不可核实时不比较。点「容量趋势」可查看近 24 小时或 7 天的实测点，拖动滑块或用方向键查看具体时间。相邻记录超过 10 分钟或总容量变化时曲线断开。
3. 「待核实」列出过期、挂载异常等问题。先核对主机状态和挂载配置。点「生成提醒」可预览当前需处理分区的容量和时间，复核后自行复制给成员。平台不会发送消息、扫描个人目录或清理文件。
4. 确需避免成员选用某台机器时，点击「标记维护」。说明对成员可见，请勿填写账号、地址或凭据。可选择 1、4、24 小时后自动结束，或手动结束。维护期间暂停该机的显卡推荐和新账号开通。SSH、已有实验和个人目录查询保持原样。容量提醒本身不会自动标记维护。

历史依赖按需采样。没有人浏览需要指标的页面时不会采样，空档内发生的变化无法追溯。初次使用可能只有一个点。普通成员可查看当前资源和维护说明，容量历史与变化对比仅管理员可见。

## 接入已配置的校园网主机

开发机需要 Linux、Python 3.10+、OpenSSH 客户端。本机目录查询还需要现有的 `/usr/lib/openssh/sftp-server`。采集对象需要 Linux、Python 3 和可用的 `nvidia-smi`。未使用前端构建工具、Python 第三方包或远程采集服务。

目录采用下列相对位置。仓库只包含源码和示例，同级 `private/` 仅供运行账号访问。

```text
workspace/
  labserver/
    server.py
    account.py
    metrics.py
    history.py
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
    storage.local.sqlite3
```

**已有现场配置时跳过初始化。** 新工作区从源码目录执行下列命令，然后编辑副本。请保留已有配置。

```sh
umask 077
mkdir -p ../private
cp -n config.example.json ../private/labserver.local.json
```

- `hosts` 中的 `alias` 用于主机采集和已授权的开通连接。保留 `local` 表示本机，其他值对应 `../private/ssh_config` 中的直连别名。`mounts` 填实际挂载点。缺失或重复挂载会显示部分指标缺失。
- `storage.local.sqlite3` 由 Python 标准库在首次取得分区数据时创建。每个挂载点每 5 分钟最多保留一条记录，查询范围为最近 7 天，下次写入时清理旧数据。数据库不可用时仍显示实时读数。请限制 `private/` 的访问权限，勿将历史库上传至公开仓库。
- `users` 的键为初始平台账号，使用英文字母、数字、连字符或下划线。角色为 `admin` 或 `member`。`bindings` 按主机编号单独绑定远端 Linux 身份，默认没有文件访问权。管理员同样需要绑定。网页创建的用户如需个人文件权限，应先核实本人身份，再由运维人员在配置中以同一账号添加绑定。
- 例如某成员的 `bindings` 可为 `{"3":{"alias":"member-node3","user":"linux_member"}}`。别名必须指向该成员自己的已授权身份，禁止复用管理员的采集身份给其他人。本机 `local` 只适用于 Linux 身份与服务运行用户一致的本人。账号绑定和主机清单更改后重启本程序。
- SSH 配置仅使用已授权的校园网直连目标、已核实的主机公钥和个人密钥。私钥放在个人 SSH 目录，切勿放入项目或发布物。监控和文件查询不会将已有的 SSH 密钥或主机地址发给浏览器。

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

首次部署在开发机普通终端设置初始管理员的平台密码，至少 12 个字符。不要复用 Linux 登录密码。下列操作在仓库外保存加盐密码摘要。重设密码会使该账号的旧会话失效，无需重启服务。已有管理员无需重复设置。

```sh
python3 -B account.py admin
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

## 用户管理

登录管理员账号，在「用户管理」中按账号、显示名或邮箱搜索，也可筛选已启用、待设置和已停用的账号。以下五项操作只改变 LabServer 的平台记录。

1. **新建用户**　填写登录账号、显示名和可选的联系邮箱，默认角色为普通成员。账号固定，最多 32 位，以字母或数字开头。邮箱只作联系信息，系统不自动发邮件。将创建时仅显示一次的设置码通过私密渠道交给本人，有效期 24 小时。
2. **首次设密**　成员从登录页点击「使用设置码」，输入账号、设置码和自己的新密码，然后正常登录。设置码一次有效，不能代替密码登录。遗失或过期可请管理员重新生成。
3. **编辑信息**　可以修改显示名、邮箱和角色。变更角色会让所有旧会话失效。管理员不能降级自己、停用自己或替自己重置密码。所有登录用户都可点侧栏的钥匙图标，验证当前密码后修改个人密码。
4. **重置密码**　签发新码后，旧密码、旧码和旧会话立即失效。新码有效期为 30 分钟。对已绑定文件的账号，管理员重置后暂停文件访问，即使设置了新密码也不会自动恢复。由可信运维人员在开发机线下核实本人身份，使用 `python3 -B account.py 平台账号` 通过受信任的终端重新设密后恢复原绑定。不得将终端权限或 SSH 凭据交给平台用户。自己使用原密码改密不会影响正常文件访问。
5. **强制退出或停用**　强制退出仅撤销会话。停用还会禁止登录，撤销待使用的设置码，保留用户资料和 Linux 绑定。重新启用不会恢复旧会话。已设密账号可重新登录，未设密账号需重新领取设置码。

新版本兼容旧的 `login-<账号>.local.json`。账号密码、设置码仅保存加盐摘要，账号资料和状态在同一私有记录中保存。已通过界面编辑的资料优先于初始配置。Linux 绑定仍只从 `labserver.local.json` 读取。日常管理通过界面操作即可，无需手动删除凭据文件或重启。备份时妥善保护整个 `private/`。

### 开通服务器

保存新成员的平台设置码后点「继续开通服务器」，或在成员列表点「开通服务器」。每次选择一台主机，按[管理员操作说明](PROVISIONING.md)在目标机终端为同名新用户授权。输入短期授权码和当前管理员的平台密码，确认 Docker 和 Conda 权限后，核对指纹并下载一次 `用户名_machine编号.pem`。模拟模式仅预览。

**私钥无口令，持有者可使用该账号。常规 Docker 组具有主机 root 级能力。** 平台不会保存该私钥或自动绑定个人文件。停用平台账号不影响 SSH 登录。真实建号仅适用于完成预检和授权的 Ubuntu 24.04 主机。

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
- 「主机管理」仅管理员可见。旧版手动维护标记继续有效，首次修改维护状态时按新格式保存。标记与解除都不会调用远程管理操作。

运行自动化测试无需真实服务器。部分测试会用临时目录和本机 OpenSSH 的只读 SFTP 子进程。

```sh
python3 -B -m unittest discover -s tests -v
for file in static/*.js; do node --check "$file"; done
```

Node.js 只用于可选的 JavaScript 语法检查。真实联调应逐台核对采样时间、显存单位和挂载点。权限拒绝使用指定测试目录或临时夹具，勿在科研数据上试写。
