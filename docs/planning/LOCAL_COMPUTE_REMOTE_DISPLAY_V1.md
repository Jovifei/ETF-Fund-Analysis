# 本机计算 → 远端展示（Local Compute / Remote Display）V1

> 分支：`feature/local-compute-remote-display-v1` · 基线 tip：`e722ad5`（origin/main，含 sector-timing #43）  
> 状态：Phase A 设计 + 薄实现 · **actionable=false** · **不升** `READ_MODEL_VERSION` · **本 PR 不合 main / 不部署**

## 1. 目标

Owner 本机（RTX 4070S + 常开 Codex/Bot，A 股交易时段在线）承担：

- 免费行情抓取、日线/指标/决策板/板块观察等重计算；
- 原始 K 线、重任务产物、大体量缓存 **只留本机**。

远端网站（阿里云）只接收 **展示用小快照**（覆盖写最新一份），用于登录后查看决策板与板块摘要，减轻远端磁盘与内存压力（镜像切换、日志、备份仍需单独清理策略）。

全程研究向：`research_only=true`、`actionable=false`、预测保持 `not_calibrated`。不同步原始 bars、不自动交易、不接券商。

## 2. 职责切分

| 留在本机 | 同步到远端（覆盖最新） |
|---|---|
| `daily_bars` / `market_bars` / 分钟线（若启用） | 决策板展示 JSON（`decision_board` 精简信封） |
| Provider 抓取缓存、临时文件、OCR 中间态 | `sector_timing`（至少 `digest`） |
| 全量 `refresh_*` 任务、Alembic 重计算作业 | `freshness` / `generated_at` / `synced_at` / `source_snapshot_id` |
| DuckDB/研究因子大批量产物 | 审计事件摘要（体积受限） |

远端 **不做**（或仅降级兜底）：例行 `refresh_bars`、大规模 sector 抓取、决策板全量重算。远端 API 以只读展示 + 接收同步为主。

## 3. 本机定时（A 股下午槽）

建议与现有决策板槽对齐（Asia/Shanghai），仅交易日：

| 本地时刻 | 动作 |
|---|---|
| 09:35 / 10:00…（可选） | 轻量行情/自选刷新（本机） |
| **14:30** | `refresh_decision_board`（或等价本机流水线）→ `export-display-snapshot` → `POST` 远端 |
| **14:45** | 同上二次确认推送 |
| 15:05 后 | 收盘确认快照（可选） |

例程/Codex 读本机 `18081` 决策台；推送成功后站上展示与本机一致。本机离线时：**不**在远端空算伪装新鲜度，站上显示「本机同步未更新」。

## 4. 同步合同（加法，不升读合同）

- 信封 schema：`display-snapshot-v1`（见 `display_snapshot_contract.py`）。
- **不修改** `READ_MODEL_VERSION`（当前 `decision-read-v110-flow-share-provenance`）。远端存镜像表，与本地 `decision_board_snapshots` 历史行分离。
- 强制写入：`research_only=true`、`actionable=false`、`calibration_status` 不得升为可操作。
- 单行覆盖：`display_snapshot_mirrors.slot_key = 'latest'` upsert；**禁止**无界追加历史。
- 体积上限：默认 2 MB（`DISPLAY_SNAPSHOT_MAX_BYTES`）；超限 soft-fail，不写库。

### 4.1 认证

- 环境变量：`DISPLAY_SNAPSHOT_SYNC_TOKEN`（建议 ≥32 字符；生产可单独配置，与浏览器会话分离）。
- 请求头：`Authorization: Bearer <token>` 或 `X-Display-Snapshot-Token: <token>`。
- 仅开放给 `/api/internal/display-snapshot`；**不**复用会拒绝 POST 的 legacy `PRIVATE_ACCESS_TOKEN` 路径。
- Phase B（可选）：HMAC（`timestamp + sha256(body)`）防重放；本 Phase 以共享密令 + TLS 为主。

### 4.2 API

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/internal/display-snapshot` | 本机推送；校验 schema → upsert `latest` → `EventLog` |
| `GET` | `/api/internal/display-snapshot` | 运维/本机回读（同 token） |
| `GET` | `/api/display-snapshot` | 已登录私有读（展示层；无镜像时 404 + 明确文案） |

### 4.3 CLI

```bash
fund-decision export-display-snapshot [--out path.json] [--push https://etf.example/api/internal/display-snapshot]
```

- 从本机最新决策板构建信封；无板时 soft-fail JSON（`ok=false`），退出码非 0。
- `--push` 时带 `DISPLAY_SNAPSHOT_SYNC_TOKEN`（或 `--token-env`）。

## 5. 远端保留 / 磁盘指引（与同步正交）

同步减的是 **业务原始数据与重算缓存**，不能替代运维清理：

1. 镜像：切换成功后保留 **最近 2** 个可回滚标签（如 `e722ad5`、前一 tip），删除更旧 `etf-workspace:*`。
2. 日志：容器/nginx 日志轮转，单文件与总容量封顶。
3. 备份：gzip SQL 保留有限份（例如 3～5）；旧备份下线到对象存储或本机。
4. 目标：根分区常用占用 < 85%；部署前若 > 90% 先 prune 再传镜像。

## 6. 失败模式

| 情况 | 行为 |
|---|---|
| 本机离线 / 未推送 | 远端保留上一份 `latest`；UI 标 `sync_stale` / 显示 `synced_at` 过旧 |
| Token 未配置 | `POST` → 503，文案说明需配置 `DISPLAY_SNAPSHOT_SYNC_TOKEN` |
| Token 错误 | 401 |
| Schema 非法 / actionable 试图为 true | 422；不写库 |
| 体过大 | 413；不写库 |
| 远端磁盘满 | 推送失败；本机保留导出文件，告警；**不**回退到远端全量抓取除非人工开启 |

## 7. Phase A 交付（本分支）

- [x] 本设计文档  
- [x] `DisplaySnapshotMirror` 表 + Alembic `i1b2c3d4e5f6`  
- [x] 合同模块 + Service upsert/overwrite  
- [x] CLI `export-display-snapshot`  
- [x] `POST/GET /api/internal/display-snapshot` + 私有 `GET /api/display-snapshot`  
- [x] 单测：schema、覆盖写、强制 research_only  

## 8. 明确不做（本 Phase）

- 不合 main、不生产部署本 PR。  
- 不升 `READ_MODEL_VERSION`、不改五档、不校准预测。  
- 不把完整 bars/quote 流水同步上云。  
- 不启用 Cursor Cloud Agent。

## 9. 下一步（Phase B，需 Owner 拍板后）

1. 本机 systemd/计划任务：14:30/14:45 自动 export+push。  
2. 前端总览/决策板在本地板缺失时回退读 `/api/display-snapshot`，并展示同步新鲜度条。  
3. 完成此前卡住的 `e722ad5` 镜像上云（与本架构正交；需本机在线传包）。  
4. HMAC 防重放 + 推送失败告警到例程。  
5. 远端 prune playbook 写成发布检查清单条目。
