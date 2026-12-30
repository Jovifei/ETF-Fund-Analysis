# 阿里云 ECS 展示端部署指南

正式采用按 [运维清单](../../OPERATIONS.md) 检查同一提交、镜像摘要、主机容量、时钟、身份登记与回退窗口。行情、日线、研究计算及备份仅在本机处理。共享主机只保留当前运行和展示所需状态，不安装备份任务、不创建副本或备用服务。

## 安全组

推荐入站规则：

| 端口 | 来源 | 用途 |
|---|---|---|
| 22/TCP | 你的固定公网 IP/32 | SSH |
| 80/TCP | 0.0.0.0/0（有域名时） | ACME/跳转 HTTPS |
| 443/TCP | 0.0.0.0/0 或仅你的 IP | HTTPS 看板 |

不要开放：

- 5432 PostgreSQL；
- 8080 应用内部端口；
- 2375/2376 Docker API；
- 全端口 `1/65535`。

应用 Compose 已将 8080 绑定 `127.0.0.1`，数据库没有宿主机端口映射。

阿里云官方安全组文档强调最小权限，80/443 可按需公开，而 SSH/管理端口应限制到可信 IP；新的基础安全组除组内通信外默认拒绝其他入站。参考：

- https://www.alibabacloud.com/help/en/ecs/user-guide/start-using-security-groups
- https://www.alibabacloud.com/help/en/ecs/user-guide/best-security-practices

## 1. 安装 Docker

项目提供：

```bash
sudo bash deploy/aliyun/bootstrap_host.sh
```

脚本优先识别 Alibaba Cloud Linux，使用阿里云内网镜像仓库或 Alibaba Cloud Linux 4 的 Moby；不适配时才回退 Docker 官方安装脚本。安装方式应与阿里云当前文档核对：

https://www.alibabacloud.com/help/en/ecs/user-guide/install-and-use-docker

## 2. 准备制品

在本机核对已审源码、制品与生产编排。只传输验过的应用镜像及运行必需的非敏感配置，复用现有保密配置。禁止在展示机上构建、补行情或初始化研究库。旧版一键部署和更新脚本已停止执行。

## 3. 配置

```bash
cp deploy/.env.production.example .env
python3 scripts/generate_secrets.py
chmod 600 .env
```

填入真实值。建议先保持：

```env
LLM_ENABLED=false
SCHEDULER_ENABLED=false
```

浏览器认证使用数据库账户：显式设置 `AUTH_ENABLED=true`，使用 PostgreSQL `DATABASE_URL`、保持
`AUTO_CREATE_SCHEMA=false` 与 `AUTH_COOKIE_SECURE=true`，完成迁移后在服务器本地运行
`fund-decision auth-bootstrap-admin` 创建首个管理员。浏览器提交用户名和原始密码，
会话只存在 Secure HttpOnly SameSite cookie。不要保存或回显明文密码。
生产环境不得配置 `AUTH_USERNAME`、`AUTH_EMAIL`、`AUTH_PASSWORD_HASH`、`AUTH_SESSION_SECRET` 或旧 Bearer 凭据。

保留既有受监控的服务、调度策略和只读挂载，不随展示端更新切换生产者。

## 4. 验收

在本机 Docker 中以独立项目、隔离网络和副本库验证健康、未登录拒绝、登录后的展示范围、重复接收和上一版回退。不得向正式任务或线上站点发送演练数据。

## 5. 临时私有访问

最安全的首次访问方式是 SSH 隧道：

```bash
ssh -L 8080:127.0.0.1:8080 user@ecs-public-ip
```

本机浏览器访问 `http://127.0.0.1:8080`。

## 6. Caddy HTTPS

安装 Caddy 后复制并修改：

```bash
sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

需要：

- 域名 A/AAAA 记录；
- 安全组开放 80/443；
- `fund.example.com` 改成真实域名；
- 可增加 Caddy Basic Auth；浏览器仍使用应用账户密码会话。`PRIVATE_ACCESS_TOKEN` 仅是非生产迁移/测试兼容项；生产数据库账户认证会拒绝该配置，不能保留或作为部署凭据。

使用 Nginx 时必须关闭 `/api/events` 的代理缓冲并把 read timeout 调长，示例已包含。反代必须覆盖客户端传来的 `X-Forwarded-For`，而 Compose/Dockerfile 已禁用 Uvicorn proxy-header trust，登录限流不会接受任意转发链。

## 7. 备份与恢复

由本机发起，通过加密连接将数据库导出流直接写入本机受限目录，远端不创建归档、临时导出或校验文件。核对导出退出码、完整性、清单和实际恢复。镜像及回退材料也只保留在本机。核查既有定时器及备份目录，变更示例不会自动停用已安装任务。任何存量处置必须先核实引用及本机可恢复性，单列审批。

## 8. 日志和监控

Compose 将每个容器日志限制为 20 MiB × 5。至少监控：

- API health；
- 容器重启次数；
- 磁盘空间；
- PostgreSQL 连接和本机备份结果；
- Provider 连续失败；
- 盘中实时行情数量；
- scheduler 最近成功任务时间。

可先使用阿里云云监控和简单 HTTP 探针，不必第一天就引入完整 Prometheus/Grafana。

## 9. 更新和回退

只在原发布门槛通过且获准的窗口内原位替换目标应用。保留当前数据库卷、认证与用户状态、幂等回执、当前展示及原子切换必需内容。复核健康、认证、同批展示与资源峰值，核查没有新增备份或备用栈。失败时从本机流式送回已验证的旧镜像，按已演练配置恢复并复验。数据库变更单独评审，不自动覆盖、降级或清理。
