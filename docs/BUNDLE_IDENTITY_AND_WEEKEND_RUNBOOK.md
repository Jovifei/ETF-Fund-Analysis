# 展示包身份与周末发布运维手册

适用对象：本机（Windows）计算端与云端 ECS 只读展示端的日常运维。目的是让"网站空白"这一类故障能在 5 分钟内定位到唯一原因，而不是逐个猜。

## 1. 架构边界（不可越过）

- 采集、清洗、确定性计算、指标/预测全部在本机完成；产物是**有界展示包**（bundle），签名后 HTTPS 上传。
- 云端 ECS 只做三件事：认证、个人持仓/自选事务、读取展示包渲染页面。云端**不得**运行行情抓取或回测（`SCHEDULER_ENABLED=false` 即为此边界）。
- 展示包有效期 2 小时；过期包仍可显式读取，但必须标记为历史（`is_stale=true` / `historical_identity`）。
- `actionable=false`、资格 `UNKNOWN`、`not_calibrated` 不因任何运维动作改变。

## 2. 展示包身份 ≠ 应用版本（故意解耦）

云端 api 用环境变量 `SHADOW_SYNC_CODE_SHA` / `SHADOW_SYNC_CONFIG_HASH` 与每个包 manifest 里的 `code_sha` / `config_hash` 比对。不匹配时默认读取返回空（fail-closed），页面显示"尚无可消费批次"。

解耦是必要的：只改网站代码的发布不能把已有包作废。但解耦必须靠登记表维持秩序：

- 登记表：`config/bundle_identity_registry.json`（当前批准的生产者身份，按批准日期排序，最后一条即"当前生产者"）。
- 部署前门禁：

```bash
python scripts/check_bundle_identity.py \
  --code-sha "$SHADOW_SYNC_CODE_SHA" --config-hash "$SHADOW_SYNC_CONFIG_HASH"
```

退出码 0 = 已登记生产者；1 = 未登记（先修身份，不要把空网站当数据故障）。

### 推进生产者身份（只有这一条路）

1. 在**干净工作树**里确认真实交易日取得 34/34 合格日线（全量 run 成功，报价诚实降级不算）。
2. 同一工作树导出并上传至隔离接收端，核对回执 `accepted` 和默认读取 `total=34`，保留资格审查和人工批准记录。
3. 更新登记表：新增条目（新 `code_sha`/`config_hash`/`approved_at`），旧条目用 `superseded` 记录。
4. 发布候选同时改 `SHADOW_SYNC_CODE_SHA`/`CONFIG_HASH`，跑上面的门禁。
5. 在正式窗口上传同一已登记来源的合格新包。复验服务器首次回执 `accepted`、默认读取 `total=34, is_stale=false`。失败立即按已演练的方案回退。

### 发布展示服务与切换生产者分开验收

只更新网站时，目标与回退都填当前已批准的生产者身份。应用镜像提交与生产者提交分别记录。更换生产者时，先完成上面的交易日资格审查。新身份的首次验证要在隔离接收端完成，正式接收端持续校验现用身份。隔离回执不计入正式时效。

1. 从已批准的发布材料取目标和回退的完整提交及配置摘要，以及将实际挂载的登记表文件。用本机 Python 3.11 或更新版本生成检查输入。输入只含两个身份对和原文件的 SHA-256。旧的单对查询只回答登记问题。
2. 先把双身份检查结果写入本次发布专用的新文件，复核后把其 SHA-256 单独固定到发布记录。分机执行需要同版项目工具、已审登记表和原计划。执行机从独立发布记录取 `REVIEWED_PLAN_SHA256`，不从待验输入重新生成。所有命令必须退出 0。示例使用 Bash。Windows 上保留两个文件原字节，换行转换也会造成摘要不符。
3. `before` 检查三个容器仍使用回退身份，`after` 检查目标身份。两次都要求同一份已审登记表已经只读挂载，覆盖原生产者和回退所需身份。若挂载落后，先停止切换，在隔离栈验证补齐的登记表。正式修复挂载须在具备备份、还原和回退能力的获准窗口独立完成，不能拿旧表摘要替代已审摘要。
4. 两阶段都核对项目、容器角色和运行状态、展示模式、禁用调度、启用接收、完整身份、只读绑定文件摘要及容器 ID 稳定性。检查仅读取 Docker 的指定字段和登记表摘要。按 Compose 标签确认运行角色各一份。重复或大小写冲突的环境变量、额外副本、前后摘要变化均须阻断。这里要求文件级只读绑定，目录级挂载不能通过这项检查。不要输出完整容器配置、凭据或带签名的地址。

```bash
set -euo pipefail
set -C
python scripts/check_bundle_identity.py \
  --registry "$REVIEWED_REGISTRY" \
  --code-sha "$TARGET_CODE_SHA" --config-hash "$TARGET_CONFIG_HASH" \
  --rollback-code-sha "$PREVIOUS_CODE_SHA" --rollback-config-hash "$PREVIOUS_CONFIG_HASH" > "$NEW_PLAN_FILE"
sha256sum "$NEW_PLAN_FILE"
```

复核并固定上述摘要后，用发布记录中的摘要和同一个文件执行以下步骤。

```bash
python3 scripts/check_display_overlay.py producers "$DISPLAY_PROJECT" --phase before \
  --registry "$REVIEWED_REGISTRY" --plan-sha256 "$REVIEWED_PLAN_SHA256" < "$NEW_PLAN_FILE"
```

通过只代表登记和运行配置相符。按 [发布清单](../OPERATIONS.md) 另核同提交 CI、制品、两次容量、时钟、迁移、隔离恢复和切换窗口。保留原任务、队列、上次受理指针和发布材料，避免两个生产者同时运行。采用后仅重跑最后的检查，把 `before` 改成 `after`。保留原输入与固定的摘要。核对后台心跳、登录隔离、工作台首页与静态资源、默认页同批 34 只，确认来源审计和新鲜度。身份检查通过仍需独立执行 `scripts/workspace_image_smoke.py`。任一不符，恢复旧镜像、登记表、身份、指针和唯一旧任务，重新验旧版，留存失败记录。

### 慢链路传输

- 先发布接收端，默认保留 gzip。通过隔离的签名、限额、过期、回退和回执验证后，才在已批准且支持新版传输的本地生产者**进程内**设置 `SHADOW_SYNC_COMPRESSION=xz`。只适用于 `upload_bundle_auto` 的单请求 v2 包，包括相同归档的重试。旧版 v1、分块协议和原始 `upload_bundle` 保持原路径。未知编码会阻断发送。
- 仅压缩传输，保持序号、全量图表、业务内容和回执身份。单请求发送与解码各受 16 MiB 上限及接收配置约束，XZ 解码器另限 12 MiB。限制作用于不同阶段，整个 API 的常驻和峰值会更高。发送前检查包大小和本地耗时，传输后核对首次受理时间、同序号、同摘要、读回范围与时效。
- 超时后核对不可变归档和接收证据。沿用原任务对同包重试。收到 `already_accepted` 只说明历史受理已存在，原首次合格受理时间缺证时保持未知。禁止用重试时间补记达标。需要退回时先将本地设置恢复为 `gzip`，核对收包，再按发布流程回退接收端。

禁止：把包里读到的 SHA 直接抄进环境变量；跳过第 1 步；只为"让页面有数"而放宽身份比对。

## 3. 周末 / 节假日发布（board-only 逃生门）

非交易日没有合法全量出包路径：`_closed_research_session` 要求当天是已验证交易日，普通全量的 `refresh_quotes` 会以 `partial` 拦截必需任务。周末网站因此会在包过期后变空——这是设计内的诚实空态。

需要周末延长展示时，用合同内的 board-only 路径（只从本机已存行重建决策板，不采集行情）：

```bash
"<venv>/Scripts/python.exe" "<worktree>/scripts/run_local_compute.py" run \
  --root <数据根> --profile live --provider public_composite \
  --config <数据根>/config/live.json \
  --expected-sha <工作树 HEAD> \
  --private-research --skip-trade-day-check --board-only
```

- 先核对 `<worktree>` 的 `git rev-parse HEAD` 等于登记表当前 `code_sha`，否则中止。
- 它**不产生新行情**，只是把已存结果重新发布并延长有效期（2 小时）。
- 每个交易日 11:40 起的正常槽会自动接管，无需人工。

### 退出码必须看进程，不看管道

`run_local_compute.py` 失败时返回非零，并在 stdout 末行打印 `{"exit_code": N, "status": "failed", ...}`。

```bash
python ... run ... | tee run.log
echo "${PIPESTATUS[0]}"     # bash
```

或直接检查日志最后一行是否含 `"status": "failed"`。**不要**只看 `echo $?` 或尾部 grep 结果。

## 4. 网站空白的排障顺序

1. **身份**：跑 `scripts/check_bundle_identity.py`；未登记 → 身份问题，不是数据问题。
2. **有没有包**：容器内 `ls -lt /app/.local/display-cadence-*/`，看 `latest.json` 的 `sequence`/`expires_at`。
3. **过期没有**：`expires_at` 已过 → 诚实空态；跑第 3 节流程或等下一个交易日槽。
4. **覆盖**：`total` 是否 34；某代码 404 `local_display_instrument_not_published` = 该标的不在本批 universe。
5. **报价新鲜度**：`status=stale` 表示源时间超出 600 秒观测窗口或整包过期；`is_realtime=false` 是正常状态，不是故障。

## 5. 明确禁止

- 在 ECS 上跑抓取/回测/重算，或打开 `SCHEDULER_ENABLED` 让云端回填研究数据。
- 手改生产数据库、`latest.json` 或包文件。
- 用成本价、旧报价或 Mock 数据填"缺失"的展示值。
- 超过 2 小时有效期后仍把包内容描述为当前数据。
