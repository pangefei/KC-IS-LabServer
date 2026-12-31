# LabServer 首版架构

首版供校园网内本机联调。用 Python 标准库提供仅监听回环地址的 HTTP 服务，页面使用原生 HTML、CSS 和 JavaScript。沿用现有 OpenSSH 和 Linux 账号，三台主机均无需新增常驻采集服务。多人上线前需另行确定托管主机、HTTPS 和访问范围。

## 两条访问路径

**共享资源总览**　登录成员共享每台机器的最新快照。访问总览时，[metrics.py](metrics.py) 独立检查各机缓存。每台机器一次采样结束后至少等 60 秒才会再次采样，无人访问时停止轮询。单机超时不会阻塞其他主机。失败时保留上次成功的时间和数据并标为过期，首次采集失败则显示离线。

示例配置中，二号机在本地执行 [probe.py](probe.py)，三、四号机经校园网 SSH 直连。服务端通过标准输入将固定脚本交给 `python3 -I -B -S -`，读取 CPU、内存、已配置的挂载点和 `nvidia-smi` 逐卡指标。相同设备号的挂载点只计一次。显存筛选仅供选机参考，不预约 GPU，也不调度或停止科研任务。

**进程健康检查**　[用户级 systemd 服务](deploy/labserver.service.in)通过本机 HTTP 请求验证应用能正常响应。健康接口不触发登录、SSH 或指标采样。单台计算主机离线只影响它自己的状态，避免将远端故障扩大成平台重启。

**个人文件查询**　[server.py](server.py) 按登录用户和主机编号查找个人身份绑定。浏览器只能提交主机编号和目录路径。未绑定时拒绝查询，管理员也受此限制。[files.py](files.py) 每次请求单独打开 SFTP 会话，只列目录和元数据，返回后关闭。允许输入家目录外的绝对路径，访问范围由对应 Linux 身份及 SFTP 策略决定。

本地模式仅在绑定账号与服务进程身份一致时运行 `sftp-server -R`，只能验证本地只读目录查询。远端模式使用个人绑定通过 SSH 启动 SFTP 子系统，应用只发送查询所需的协议请求。远端账号原有权限不变。

真实配置、账号绑定、容量历史和维护状态保存在源码仓库外。[模拟模式](demo.py) 使用独立的账号、指标和目录数据，不连接真实主机。

## 存储巡检与维护

- **采集**　借鉴 [Prometheus node_exporter 的文件系统采集](https://github.com/prometheus/node_exporter/blob/master/collector/filesystem_linux.go)，从同一次 `statvfs` 读取普通用户可用空间、inode 数量及使用率。逐项记录未挂载、重复设备和读数异常。只查询管理员已配置的挂载点。
- **历史**　参考 [Beszel](https://github.com/henrygd/beszel) 的历史视图，复用原有按需采样。[history.py](history.py) 通过本机 SQLite 按主机编号、挂载路径和 5 分钟时间段记录最后一次成功读取的时间、总量和余量。失联时保留旧快照供查看，禁止用它生成新记录或容量提醒。管理员通过 `POST /api/storage/history` 查询已配置路径的历史，不向目标机发送请求。图表留出采样空档，不预测耗尽时间。
- **维护**　参考 [Uptime Kuma 的维护说明和时间窗口](https://github.com/louislam/uptime-kuma/wiki/Maintenance)。服务端按当前时间核验维护是否生效，资源筛选、目标选择和开通接口沿用同一状态。开通进行中禁止对同机开始维护，防止建号后无法交付唯一私钥。维护标记不会暂停监控或停止实验。

## 平台用户与文件授权

账号列表、停用和强制退出参考 [Grafana 的服务器用户管理](https://grafana.com/docs/grafana/latest/administration/user-management/server-user-management/)。首次设密流程借鉴 [Keycloak 的临时密码与首次改密](https://www.keycloak.org/docs/latest/server_admin/)。结合 [OWASP 密码重置建议](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)，管理员只看到短期一次性设置码。签发后原密码和会话即失效，成员设密后需重新登录。

服务端在同一临界区内核对当前角色与账号状态，消费设置码或完成账号变更。终端与网页共用文件锁和原子替换。每个用户使用独立的私有文件，旧记录无需迁移。新建账号没有文件身份，角色变更不能增加 Linux 文件权限。管理员重置他人密码时暂停该账号已有的文件访问，避免持有设置码的人直接继承文件权限。会话被撤销后，进行中的目录查询也会在返回前重新检查。

## 目标机单次授权

平台进程保持普通用户身份。管理员在目标机可信终端启动 [issue.py](issue.py)，指定主机编号、成员名和连接账号。授权进程限时监听一个本地 Unix 套接字，只接受一次连接。平台核验角色、当前密码和成员状态后，[provision.py](provision.py) 通过固定的本地命令或校园网 SSH 将授权码交给客户端。管理员密码不会转发。套接字两端核验进程身份，目标机核对一次性授权码。

目标机使用 OpenSSH 在 `/run` 的私有临时目录生成独立 Ed25519 密钥，核对公私钥后清理临时文件。[host_accounts.py](host_accounts.py) 只创建全新同名用户，验证登录策略、组权限和个人公钥路径。平台在返回结果前再次核对账号和会话，响应禁止缓存。私钥仅在本次响应中交付，不能通过用户列表或事后接口取回。若建号后交付失败，按[人工核查步骤](PROVISIONING.md)处理。

## 开源项目取舍

首版参考以下项目的设计，未引入其源码或部署组件。

| 项目与许可证 | 可借鉴之处与取舍 |
| --- | --- |
| [Beszel](https://github.com/henrygd/beszel) · MIT | 历史曲线和告警适合长期监控。[GPU 采集](https://beszel.dev/guide/gpu)需要在目标主机运行 Agent，待允许部署采集端时再评估。 |
| [Termix](https://github.com/Termix-SSH/Termix) · Apache-2.0 | [指标插件](https://github.com/Termix-SSH/Plugin-Host-Metrics)的 SSH 免安装采集最贴近当前需求。[共享主机](https://docs.termix.site/guide/sharing/)默认沿用所有者凭据，可改为个人认证。`View` 允许连接，[文件插件](https://github.com/Termix-SSH/Plugin-File-Manager)还支持编辑和删除。首版仅实现个人身份下的目录查询。 |
| [GPU Observatory](https://github.com/MicDZ/gpu-observatory) · MIT | 借鉴逐卡看板。原方案需逐机运行上报程序，设备数据按所有者隔离，课题组共享总览还需调整授权模型。 |
| [OpenSCOW](https://github.com/PKUHPC/OpenSCOW) · MulanPSL-2.0 | 可参考科研门户的用户与管理员分工。现阶段只需比较资源和查询目录，待有统一作业提交与调度需求时再评估集群平台。 |
