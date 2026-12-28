# 本机 SMTP 安全配置

用途：配置独立、默认停用的本机纯文本 SMTP 通知。正式策略图文邮件由 Box 例程发送，其 PNG/CID 封装需要单独验收。本机 18:00 通知读取同交易日 17:40 已受理的结算包；产包、网站受理、SMTP 受理和真实收件分别核验。

授权码只由你在自己的终端隐藏输入，使用 Windows CurrentUser DPAPI 加密并保存在 F 盘私有目录；不写入聊天、仓库、命令参数或日志。

## 1. 终端配置（首选安全通道）

在大机终端执行以下命令：

```powershell
& 'E:\project\ETF-Fund-Analysis\.venv\Scripts\python.exe' 'E:\project\ETF-Fund-Analysis\scripts\run_local_notifications.py' configure --root 'F:\ETF_Data\ETF-Fund-Analysis' --confirm-owner-switchover
```

如果已有配置需要重新更新，追加 `--overwrite` 参数：
```powershell
& 'E:\project\ETF-Fund-Analysis\.venv\Scripts\python.exe' 'E:\project\ETF-Fund-Analysis\scripts\run_local_notifications.py' configure --root 'F:\ETF_Data\ETF-Fund-Analysis' --confirm-owner-switchover --overwrite
```

依次输入：
- SMTP登录邮箱（如 QQ/163 邮箱）
- SMTP服务器（如 smtp.qq.com / smtp.163.com）
- TLS端口（465 或 587）
- 对应模式（ssl 或 starttls）
- 收件邮箱（回车默认使用登录邮箱）
- 邮箱授权码（隐藏输入，终端不回显）

## 2. 启用 / 停用发送通道

配置保存后，如需单独开启或关闭发送，无需重新输入密码：

- **开启发送**：
  ```powershell
  & 'E:\project\ETF-Fund-Analysis\.venv\Scripts\python.exe' 'E:\project\ETF-Fund-Analysis\scripts\run_local_notifications.py' enable --root 'F:\ETF_Data\ETF-Fund-Analysis' --confirm-owner-switchover
  ```
- **停用发送**：
  ```powershell
  & 'E:\project\ETF-Fund-Analysis\.venv\Scripts\python.exe' 'E:\project\ETF-Fund-Analysis\scripts\run_local_notifications.py' disable --root 'F:\ETF_Data\ETF-Fund-Analysis'
  ```
- **查看状态**：
  ```powershell
  & 'E:\project\ETF-Fund-Analysis\.venv\Scripts\python.exe' 'E:\project\ETF-Fund-Analysis\scripts\run_local_notifications.py' status --root 'F:\ETF_Data\ETF-Fund-Analysis'
  ```

## 3. 网页端配置辅助（推送邮箱与 OpenAI Key）

系统在网页工作台提供了 **“⚙️ 推送与AI”** 弹窗：
- 用户登录后可直接绑定个人推送接收邮箱（如 `977191131@qq.com`）；
- 填写 OpenAI API Key 后，每日定时邮件会在确定性指标决策下方追加纯文字事实解读与风险提示（严格禁止模型篡改数值指标或生成交易指令）。
- 密钥与配置均在本机经 DPAPI / AES-GCM 安全加密存储。

## 4. 自动化 Windows 定时任务注册

预览和注册都要求 Windows 使用固定东八区。脚本只接受 `China Standard Time` 或 `Taipei Standard Time`，实际基础偏移须为 UTC+08，且系统须明确报告不支持夏令时。可先用 `Get-TimeZone` 核对这三项。脚本不会调整系统时区或时钟。时区合格也不能证明时钟已同步。

不带 `-Apply` 时仅预览。已有同名任务会被拒绝，注册新任务后默认禁用。先核查执行目录、收件范围和计划时段，实际启用与真实发送另行确认。

通过 PowerShell 注册每日定时通知任务（11:40, 14:30, 14:45, 18:00 槽）：
```powershell
powershell -ExecutionPolicy Bypass -File 'E:\project\ETF-Fund-Analysis\scripts\register_local_notification_task.ps1' -Apply
```
注册后任务默认处于 `Disabled` 状态，人工复核后右键启用即可。

只需结算通知时，先预览单独的 18:00 任务定义：

```powershell
& 'E:\project\ETF-Fund-Analysis\scripts\register_local_notification_task.ps1' -Slots @('18:00')
```

这条命令不注册任务。所选槽通过 `--slots` 传给 CLI，同时约束建单和队列消费；只支持 11:40、14:30、14:45、18:00，拒绝空集合、重复或未知槽。过期及载荷损坏的队列项保留失败审计并跳过，不占实际发送额度；每轮最多四次发送尝试。结果不明的通知仍不自动重试，未选择的槽保持原状。

### 盘中复查与去重

11:40、14:30、14:45 各自从起点到第 10 分钟每分钟唤醒，共 11 次。第 0 至 9 分钟只在同档合格包和回执都就绪时生成正常通知。第 10 分钟起不再发送该档正常通知，未建单时只允许生成状态通知。18:00 结算仍只唤醒一次。默认四档共 34 个每日触发时点。触发次数不代表发信次数，已建单的同一事件由原队列去重，结果不明的发送不自动重试。

预览和新建模板不会覆盖既有任务。正式替换前先备份旧任务，确认唯一发信通道、生产者身份、工作目录、时区和配置状态。在隔离环境核对触发时点、同一档只出一件、超时无正常件后才可切换。未配置 SMTP 时保持停用，未实际收件时不记为送达。回退时禁用新任务，恢复原定义和原启用状态，保留队列与发送记录。
