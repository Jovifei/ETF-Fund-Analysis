# 当前项目状态

2026-11-28 本机运行与发布准备：Jovi 已取消向 ETF Bot 发消息，旧待授权路线终止。`5850470` 的完整测试身份已现场复核；新增真实 Uvicorn／ASGI 生命周期和现有 HTTP 冒烟通过，43 个前端文件与原验收构建逐项一致。本轮只改文档，业务字节不变。源码／前端归档及发布清单在工具目录生成并自校验；本机 Docker 引擎连接失败，镜像、生产身份、备份回退和 Box／18:00 投递仍未验，不宣称全面生产恢复或已部署。见 [ETF-20261128-03](docs/变更记录/ETF-20261128-03.md)。

2026-11-28 正式邮件续修：工作在主项目目录分支 `修复/ETF-20261128-正式邮件验收`，以 `5434c35` 为起点。ETF 知识库当前进度、工作流两页已追加并读回。本机通知新增同槽 status 生成前去重，独立审阅后专项 64 项通过；最终后端全量 3133 项通过、25 项跳过、0 失败，退出码 0，修改源码／测试前后字节一致。正式 Box 发送实现、完整例程及 18:00 绑定尚待核实，未安装或发信。证据和回退见 [ETF-20261128-02](docs/变更记录/ETF-20261128-02.md)，正式链的缺图阻断、MIME 和结算分离要求见 [验收清单](docs/handoffs/ETF_MAIL_ACCEPTANCE_20261128.md)。不补发，不用旧包。

2026-11-28：**按 Jovi 最新要求修复主项目目录，停止等待缺失的 39e9370 原始对象**。
- 本机分支 `修复/ETF-20261128-仓库修复`：基于 `b806913` 吸收现有最新候选 `63a5d17` 的业务源码及测试，原有 9 个未提交文件已逐字节备份，文档分类保留。
- 本轮修复通知所选槽未传到 CLI／队列、过期／损坏积压耗尽发送额度，以及 WebKit 导航焦点循环／返回。补充真实入口、17:40→18:00 同批绑定、去重、尝试上限和跨浏览器触控／键盘回归。
- 后端完整 3127 项通过、25 项平台／可选依赖跳过；前端完整 273 项、六组浏览器 122 项、编译／语法／TypeScript／构建通过。证据绑定实际 JUnit、退出码和 837 个源码／测试文件校验值。
- 按 Jovi 单独授权，在测试通过后把共享 `.venv` 重绑定到工具目录 Python 3.13.13；python/pythonw 及原生入口额外 73 项通过。项目本机前端安装 43 个已验证产物，ASGI 首页与构建文件字节一致；没有触发任务。
- 正式计算的本机工作树及任务引用核到 `29fe6e3`；本轮不改该树或任务，未独立读取远端运行容器。Box 正式图文发件器另有缺图工单，本机纯文本 SMTP 不能替代其验收。
- 本机未查到 18:00 通知任务绑定，实际启用及送达未知。11 月 27 日 14:30 自然批次有同批 accepted；现存上传错误属于另一个 16:23 批次，不能归因当槽 HMAC／nonce。
- 本轮变更、实际验证与回退见 [ETF-20261128-01](docs/变更记录/ETF-20261128-01.md)。以下条目为各日期历史事实。

2026-11-10：**结构因子（威科夫/道氏/ATR）主表三列、2026-11-09 真实行情数据与五期限预测落地完成（98ba055）并成功发布生产环境**。
- 分支与镜像：基于 main（3ce3a74）的独立分支 codex/sector-drawer-v1-20261108（HEAD 98ba055），生产镜像 china-fund-decision:deploy-98ba055（Image ID 2cb3e62e52a0）。
- 完整闭环阶段 1-5：
  - 阶段 1：排查修复 Windows 定时任务 0x8007010B 退出码，\ETF-Local-Live-Compute 恢复 Exit 0；
  - 阶段 2/3：后端 local_compute.py 与 read_model.py 保持 ROW_FIELDS_V2 导出 structure_v1/structure_shadow；前端 WorkBuddy 与 Vue Matrix 落地「威科夫结构」「道氏趋势」「ATR 波动风险」三列，支持缺失向后兼容与极高/高/中/低风险档；
  - 阶段 4：收盘后补取 34/34 真实 2026-11-09 行情，重算技术指标、三项结构因子及五期限预测（1/3/7/20/60）；
  - 阶段 5：导出 Signed Display Bundle（Sequence 1794246476660，Bundle ID 4d12c49f8b...），生产 Accepted 接收并持久化；生产镜像无迁移安全发布（Alembic Head b7c8d9e0f1a2），API 认证请求 5 期限全部 200 OK 且 100% 具备结构因子。
- 资产与回滚：切流前全量备份完成（fund_pre_98ba055_cutover_20261110_013325.dump，424MB，TOC 478 条）；旧镜像与旧容器停止保留，支持秒级回滚。
- 审计收据：见 docs/audits/PRODUCTION_DEPLOYMENT_RECEIPT_20261110.md。资格持续 UNKNOWN / actionable=false / not_calibrated。

2026-11-09：**板块研判与结构因子落地完成（0e2f888）并成功发布生产环境**。
- 分支与镜像：基于 main（3ce3a74）的独立分支 codex/sector-drawer-v1-20261108（HEAD 0e2f888，Tree bfd9665），生产镜像 china-fund-decision:deploy-0e2f888（Config SHA sha256:251709d87ef4...）。
- 完整闭环 P0-P6：
  - P0/P1：修复结构因子顶档 KeyError:5、NaN/Inf/bool 防御、缺失量价累积、标的/周期/版本绑定、ATR 前缀不变性、Pivot confirmation lag 时间语义闭合；
  - P2：落地代表 ETF 与行业/概念双向权威映射（SectorRepresentativeConfig, SectorRepresentativeService）；
  - P3：展示包扩充指数图表与 ETF 30m/60m 周期能力，历史广度与结构事件对齐；
  - P4：前端落地 SectorDrawer.vue 侧边抽屉并与 Overview.vue 无缝集成，图表复用 EtfChart.vue / chartAdapter.ts；
  - P5：全量验证通过（pytest 2977 passed, vitest 234 passed, vue-tsc 0 error, vite build 干净无损, Playwright 23 passed）；
  - P6：生产环境零迁移安全发布（alembic head 保持 b7c8d9e0f1a2），API 与 Worker 健康检查 healthy，公网 HTTPS 验证通过。
- 资产与回滚：生产数据库切流前全量备份完成（fund_pre_0e2f888_cutover_20261109_215849.dump，sha256 c3838e3b...，TOC 478 条）；旧镜像 china-fund-decision:deploy-e086e83 与旧容器停止保留，支持秒级回滚。
- 审计收据：见 docs/audits/PRODUCTION_DEPLOYMENT_RECEIPT_20261109.md。资格持续 UNKNOWN / actionable=false / not_calibrated。

2026-11-07：工作转入集成分支 `muse/consolidate-20261107`（main 未动，仍为 `2dd06627`）。当日完成：结构线（威科夫/道氏/ATR）合入；Stage B（PR #67 的 codex/stage-b-pit-replay-20261106）已按所有者指示提前合入本集成分支（不等定稿）；**威科夫/道氏/ATR 正式接入实时决策**——决策板层有界调整，暂定权重 0.5、最多一档、不能单独造出可加仓/减仓，策略版本 signal-v0.7.6-structure-decision / signal-grade-v0.3.5-structure-decision，比例由所有者后续确定；文档瘦身完成（docs 根目录 100→28 篇，归档/删除清单见 CONSOLIDATION §12）。生产未变：生产者仍为 `a0d52e4` 一代，上述改动尚未部署、未合 main，待所有者验收。详见 `docs/handoffs/CONSOLIDATION_20261107.md` §10–§12。


2026-10-28 整理：PR60 最终 `5555225` 的十项精确 CI、同项目网页源码及工件复审通过，已合 main `0bbc54a`。当前工作分支已同步该主线；未推送 `6442c7e` 的夹具修复已在主线，其余运行改动因输入与历史截止边界未接收，原分支保留。两份本机临时性能数据库已按授权清理，约2.24 GiB，小型诊断材料保留；不涉及F原库或生产。E根Owner草稿已备份，同步须保留原内容。详见 `docs/audits/ISOLATED_WORKSPACE_REVIEW_20261028.md`。每日链路的自然运行及SMTP等剩余门槛仍未完成。

2026-10-28：网站 v1.0.13 仍健康，生产者 `a0d52e4`；当日 17:40 自然槽已接收批次 `1793180835826`，生产 Reader 总览34条、结算依据与决策板日期均为10-28，actionable=false。10-27/28分别9/12、8/12槽交付，不能判全天两日验收通过。当前独立修复仅更正结算测试夹具的固定时钟，不改变运行代码或策略；本地待接收提交 `6442c7e` 未合并，审计见 `docs/audits/SETTLED_TEST_CLOCK_REVIEW_20261028.md`。

2026-10-27：**v1.0.13 已受控上线**。PR58 固定 Head `2f4e8cc` 经十项精确 CI 和同一“基金决策”网页复审后合入 main `0ceec87`，tree 相同。实际计算生产者固定 `a0d52e4`，网站使用该源码 tree 的 CI 烟测镜像 `737fe118…`，身份登记表只读挂载。

本次修复将合格的已结算日线贯穿计算、导出和 Reader；保留原报价 partial/非实时标签、旧包兼容及发送前校验。精确 Head 的 CI JUnit 为 2813 通过、16 跳过、0 失败/错误；安全门、认证浏览器与响应式门禁通过。历史候选证据见 `docs/audits/DAILY_PIPELINE_CANDIDATE_20261027.md`。

公网健康与 CI 静态资源哈希验证通过，未认证研究 GET 返回 401；生产 Reader 已读回 34 只基金的 10-26 日线，总览、详情、日/周/月图同批。两项 Windows 任务仅迁移 Action，使用无控制台的 pythonw，原触发器/权限/设置保留。真实本机有限重试于04:17取得签名公网 accepted，新批次 `1793045670621` 已在生产 Reader 同代读回；首轮33/34失败保留。手动恢复与空轮询退出0均不充作自然运行成功。

SMTP：已准备默认停用的本机加密配置、摘要与投递队列；Jovi明确“稍后配置，先继续代码与网站修复”。不启用发送或通知任务，不以合成测试宣称真实收件。AI解释可用性与确定性研究、网站状态分别记录。

存储边界保持：研究数据与计算留F盘，云端只消费有界展示包并处理认证/个人事务；云端仍有遗留旧研究库，不擅自清理数据、配置、持仓或回滚资产。Jovi目前以收藏维护所持基金代码，份额/成本未知，不自动转换持仓。

仍待验：正常生产登录与本人手机、两个交易日自然运行、7–14 日观察、快槽源时间至接收 ≤4 分钟目标、真实 AI 解释及 SMTP 配置/投递。既有历史 RPS 前缀检查 2/3 失败，独立阻断研究资格晋升；发布准备期间一次 API 重启的完整原因未确认，保留收据，不记为无异常。

资格持续UNKNOWN / actionable=false / not_calibrated；不连接券商、不自动交易，不把版本发布当策略封版。
