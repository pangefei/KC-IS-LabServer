# 为成员开通单台 Linux 主机

开通程序需要单独安装，以下步骤供获批后由管理员手动操作。每次创建一个新账号，加入 `docker` 和 `conda` 组，使用 SSH 公钥登录。[Docker 官方文档](https://docs.docker.com/engine/install/linux-postinstall/)说明，加入 `docker` 组会获得主机 root 级能力。仅为获准拥有该权限的成员开通。

## 每台目标机首次部署

1. 确认目标机为 Ubuntu 24.04，具备 Python 3、OpenSSH 和系统账号管理工具。核对平台主机编号对应的校园网直连目标及主机指纹。平台走本机回环或受保护的 SSH 隧道，禁止通过明文网络传送授权码和私钥。
2. 在受管理员控制的可信副本中审核同一版本的 `issue.py` 和 `host_accounts.py`。确认安装目录及上级路径由 root 管理，普通用户无法替换文件。若已有部署，先人工核对版本和正在进行的授权。
3. 在目标机上述副本所在目录安装两个文件。无需常驻特权服务，无需给平台账号授予 sudo。

```sh
sudo install -d -o root -g root -m 0755 /usr/local/libexec/labserver
sudo install -o root -g root -m 0644 issue.py host_accounts.py /usr/local/libexec/labserver/
```

程序在建号前后分别核验 `sshd -T -C user=用户名`。要求 SSH 支持 Ed25519，使用个人公钥文件，并通过 `AuthenticationMethods publickey` 或关闭其他登录方式来限定公钥登录。它不改写服务器策略。如有按来源地址匹配的规则，管理员还需按真实来源核对 [OpenSSH 的生效配置](https://man.openbsd.org/sshd.8#T) 和首次登录。新账号密码字段使用 [OpenSSH 所述的无效密码占位符](https://github.com/openssh/openssh-portable/blob/V_9_6_P1/sshd.8#L287-L312) `NP`，不设置空密码，也不触碰已有账号。

## 每次开通

1. 核实新成员身份和授权范围。平台账号须为已启用或待设置密码的普通成员，文件身份未锁定，且尚未绑定该机。用户名与 Linux 用户名一致，须以小写字母开头，限小写字母、数字、下划线和短横线，最长 32 个字符。目标机须已配置且未进入维护状态。
2. 在**目标机管理员交互终端**运行下列命令。替换所有尖括号占位符。机器编号填 `2`、`3` 或 `4`。平台连接账号指目标机上接收结果的已有 Linux 账号，本地采集时填平台进程账号，远程时填平台 SSH 登录账号。

```sh
sudo /usr/bin/python3 -I -B -S /usr/local/libexec/labserver/issue.py approve '<机器编号>' '<新成员用户名>' '<平台连接账号>'
```

3. 保持终端开启。平台管理员在网页用户管理中选定同一成员和机器，核对 Docker、Conda 权限，输入自己的当前平台密码和终端显示的 **3 分钟单次授权码**，确认开通。终端只接受一次连接，输错授权码也可能消耗授权。不要把授权码当作成员设置平台密码的邀请凭据。
4. 授权核验后，目标机检查同名用户、组和家目录均不存在，`/home` 由 root 管理且组和其他用户不可写，`/etc/skel` 不含 SSH 配置。还会核实仅公钥登录策略、Ed25519 和个人公钥文件路径，检查现有 `docker`、`conda` 组以及对 `/run/docker.sock` 的写权限和对 `/opt/miniconda3/bin/conda` 的读取与执行权限。创建后按新账号身份复核权限。
5. 成功后在网页下载 `<用户名>_machine<机器编号>.pem`。文件是**无口令的 Ed25519 OpenSSH 私钥**。平台不提供事后重新下载。核实接收者后通过实验室批准的加密渠道单独交付，确认收妥后清除中转副本。不要粘贴到聊天、工单、日志或代码库。

## 成员验收

在个人电脑非共享、不同步的目录保存文件。Linux 用 `chmod 600 '<私钥文件>'` 限制访问。Windows 在文件属性的「安全 → 高级」中确认所有者为本人，禁用继承，仅保留本人访问权限，参见 [Windows OpenSSH 私钥权限](https://github.com/PowerShell/Win32-OpenSSH/wiki/Security-protection-of-various-files-in-win32-openssh#user-private-key-files)。

在 Linux 终端或 Windows PowerShell 中先执行第一条命令。将输出的 SHA256 指纹与目标机管理员终端显示的新成员公钥指纹核对，一致后才执行第二条。首次连接还要独立核对服务器主机指纹。任一指纹不符立即停止。

```sh
ssh-keygen -y -f '<私钥文件>' | ssh-keygen -lf - -E sha256
ssh -F none -o IdentitiesOnly=yes -i '<私钥文件>' '<用户名>@<校园网地址>'
```

登录后检查所属组包含 `docker` 和 `conda`，Docker 返回客户端和服务端版本，Conda 返回版本。无需启动容器、拉取镜像或创建环境。

```sh
id -nG
docker version
/opt/miniconda3/bin/conda --version
```

开通不会自动建立平台 SFTP 绑定。停用平台账号或重置平台密码不会撤销 Linux 登录、公钥或组权限。离组时需分别核查平台与各目标机。

## 失败恢复

- 明确提示尚未授权、授权过期或预检失败时，先核对编号、账号、连接身份及终端结果。确认没有创建任何资源且原因已解决后，才可重新授权。不要为通过预检放宽 sshd 策略或共享目录权限。
- 提示部分创建、出现超时或断线、管理员会话失效、下载失败时，**停止重试**。终端可能已完成创建。管理员应先核查目标机用户名、个人组、附加组、家目录、SSH 公钥及指纹，记录机器编号和时间。程序不会自动删除账号。禁止覆盖已有账号、公钥或直接删除家目录。
- 私钥丢失、错发或指纹不符时，按实验室凭据事件流程由管理员核实并撤销相关授权，检查是否有正在运行的任务，再人工决定如何恢复或更换密钥。
