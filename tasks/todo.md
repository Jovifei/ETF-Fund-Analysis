# 本轮文档与编译产物整理

- [x] 建立原目录基线，核对归档证据、程序引用、相对链接和生成目录。
- [x] 归类文档，移除已完成的旧 PR 清单，更新文档地图和提交手册。
- [x] 复核链接和提交门禁，清理可重建的本机编译产物，记录验证结果。

旧 PR 清单可以用 `git show f60c69b:docs/PR_CHECKLIST.md` 查回。现行文档的 107 个相对链接全部通过，83 个历史断链与整理前一致。Python 编译、JavaScript 语法和 Vue 构建通过。全量初跑碰到仓内临时目录限制和一次子进程超时。修正路径后按四组覆盖同一批 3,123 个用例，单独复验分组中一次未重现的 Bridge 失败。最终覆盖为 3,098 项通过、25 项环境跳过，每次运行的 JUnit 均留存。

本机的 23 个旧缓存或构建目录已从原位置移到项目 `.local/docs-cleanup-checks-bf778c/recoverable/`，可恢复。项目 Hub 读取版本时返回 `WinError 10061`，本轮结果留在这里。

# 2026-10-15 本机优先一期阻断修复（执行中）

Jovi授权修复→测试→网页GPT复审→通过后受控部署；详细验收：[计划](plans/2026-10-15-phase1-blockers.md)。原目录/数据不覆盖，不把许可UNKNOWN升级。当前源码5ece78d，本地2103+23跳过/前端204/浏览器Mock7通过；公网/调度并未通过。集中收据docs/audits/PHASE1_BLOCKER_REPAIR_20261015.md。

- [x] R1/R2 接收激活、code/config、并发与统一预算负例/修复。
- [x] R3 网页同代读取、缺项/期限及fallback边界。
- [x] R4 全云研究写入口守卫，私有事务保留。
- [x] R5/R6/R7 本机身份/准入/partial/对账与调度源码门禁；真实运行和完整job ledger仍待专项验收。
- [x] 最终源码全量后端、锁定前端/类型/构建与静态检查，固定SHA回传。
- [ ] 网页端GPT独立源码复审与精确CI；失败继续修复。
- [ ] 通过后新备份、不可变镜像与回滚部署；公网/正常consumer/资源验收，双交易日观察单列。

# 当前任务

## 2026-10-25 本机与服务器数据占用核账

- [x] 只读核 F 盘研究库与云端 PostgreSQL 的原始行情行数和最近日期，区分当前数据与旧留存。
- [x] 逐项核服务器展示包、数据库卷、备份、Docker 层及其他顶层目录占用，解释 40 GiB 磁盘去向。
- [x] 区分磁盘与 RAM，用实测数字说明容量边界和增长风险，不删除任何文件。

Review：F 盘研究库 68,962 条日线至 10-23，云端遗留库 22,327 条至 10-09；服务器 28 GiB 已用由 Docker 约 13 GiB 和非 Docker 约 15 GiB 基本对齐，备份 1.56 GiB 在 `/opt` 内，4 GiB swap 文件在非 Docker 内，未重复相加。无删除或生产数据写入。收据：`docs/audits/STORAGE_LOCATION_AND_DISK_20261025.md`。

## 2026-10-25 本机定时任务静默恢复

- [x] 核原 ETF 任务 XML 备份、动作参数与无控制台解释器，保留回滚路径。
- [x] 按原触发器恢复 ETF 调度，只替换可见控制台启动方式；17:15 自然运行退出码 0、无新增 Windows Terminal。
- [x] 药箱通道换为 `wscript.exe` 隐藏启动；隔离验证退出码传递，17:24 自然运行 Node/SSH 与状态文件更新、无新增终端。
- [x] 复核参数/触发器未变并记录限制：ETF 对账任务下次自然运行待 10-26；药箱转发启动不等于模型健康。

Review：Jovi 明确允许自动执行，但要求不弹窗、不抢聊天输入。原 ETF Live XML 与 Reconcile XML 均备份于 `E:\Claude_allow\Download\ETF-chain-fix-20261023`；Live 曾删除后恢复为 `pythonw.exe`，对账任务仅替换执行器。药箱原 XML 同处备份，GUI 启动器为 `E:\AI_Tools\Codex\data\medbox-model-channel\launch-hidden.vbs`，退出码传递测试与自然运行通过；连接健康未晋升。`agent-browser` 空白 Chrome 自动化实例已定点结束，日常 Chrome 未动；无法凭已复用 PID 追溯到具体聊天任务。未改数据、策略或计算代码。

## 2026-10-25 自选旧报价纠正与线上复验

- [x] 固定 v1.0.8 基线、线上展示包和自选/持仓旧报价根因；保留 Owner、F 盘与生产持仓。
- [x] 先写失败测试：local_bundle 自选只读已批准展示包报价，未覆盖标的不给云端 10-09 旧价；过期包只显示历史状态。
- [x] 最小实现并验证受影响 API、前端与完整后端测试；自审并取得固定 SHA/CI。
- [x] 受控发布、读回线上版本与数据状态；自选仅维护代码清单，份额/成本未知，不自动生成持仓。

Review：PR57 `1c1a500` 合 main `23c20b6`，文件树相同；v1.0.9 三服务同镜像、健康与 Reader 34 条通过。收藏 6 项中 1 项有批准包报价、5 项缺价，旧云端报价不再回退；正常登录/手机、私有报价覆盖与交易日自然调度分别待验。本阶段未改策略、Provider、账户持仓或生产数据库内容。Jovi 暂不提供 CSV/截图，后续自行在页面收藏所持基金。收据：`docs/audits/RELEASE_1_0_9_20261025.md`。

## 2026-10-25 最新代码查收与交接事实对齐

- [x] 核 main `18686f1` 与 PR55 合并 `1e5294d` 的祖先/差异；查 v1.0.7 调度、依赖与版本，聚焦 114 PASS/1 SKIP、npm audit 0、进度视图校验及公网 health `1.0.7`。
- [x] 仅修 `STATUS.md`、`HANDOFF.md` 当前身份/版本/任务/待验门槛与 PR55 验收文档旧时点文字；保留原发布收据和历史证据。
- [ ] 自审文档差异，运行进度视图/版本合同与 diff check；独立文档分支提交、GitHub PR/CI 后合入最新 main。
- [ ] 将 Obsidian 本项目当前进度更新到 v1.0.7，并核镜像文档；不启动 S8、云盘删除或生产变更。

Review：执行中。此批只做文档事实对齐；新业务代码和生产状态均不改。

## 2026-10-25 v1.0.7 收盘结算重试槽 + 依赖安全清零（Jovi 授权"继续完成和修改，然后提交部署"）

- [x] 台账取证：15:15 槽 0/34、16:10 槽 3–6/34 每日 FAILED（数据源收盘后渐进发布）；密集快槽实测 ~125s 无容量冲突——"容量协调"重新定性为"结算重试缺失"。
- [x] RED→GREEN：新增 16:40/17:40 全量结算重试槽（schedule/dispatch/stability 三模块 + 守卫测试显式更新 + SETTLEMENT_SLOTS 导出）。
- [x] vitest 4.1.12 / esbuild 0.28.2 官方最小修复，npm audit 0 漏洞；前端 228/类型/构建全绿、产物哈希不变。
- [x] 修复 test_audit_release_20260913 硬编码 '1.0.5'（v1.0.6 时潜伏，全量测试抓出）→ 从 pyproject 派生。
- [x] 全量 pytest 于 dcffa8e 退出码 0；v1.0.7 版本联动 + CHANGELOG；提交推送。
- [x] 受控发布：DB 备份恢复校验 → 镜像 d85d40cd（冒烟 SLOTS_OK/1.0.7）→ candidate 三容器统一 → 公网/本机 health=1.0.7。
- [x] 本机任务迁移 etf-v1-0-7-dcffa8e 工作树 + Trigger1 窗口 3h→4.5h（其余字段不动）；手动运行 LastResult=0。
- [x] 清理 76 条远端 + 18 条本地已合并分支；收据/台账/STATUS 更新。
- [ ] 周一（10-26）验证 16:40/17:40 首次实跑、当日结算是否当晚落地、两个真实交易日观察。
- [ ] Jovi 手机实测结论回收；S8 数据资格、云盘保留策略另排。

Review：本轮无策略公式/阈值改动；资格保持 UNKNOWN/actionable=false/not_calibrated。回滚：服务器 `release-v1-0-7-dcffa8e-20261025/rollback.sh`（回 v1.0.6）。

## 2026-10-25 v1.0.6 受控发布与本机任务对齐（Jovi 授权"提交安装到手机测试"）

- [x] 发现 PR55 已由 Jovi 合 main（`1e5294d`）；本地对齐 origin/main 并把 PR53/54/55 验收收据与远端交接文档入册（`2ae17a6`），代码与已测 1e5294d 逐字节一致。
- [x] v1.0.6 版本四处联动（pyproject/config/package.json/lock）+ 根目录 `CHANGELOG.md` 版本记录入口；`test_release_version.py` 2/2、compileall、node check 通过（`6a4aa10`）。
- [x] 部署前实测更正生产身份：切换前 api=`1a4b665`、worker/scheduler=`freshness-825767c`（旧记载 9fe 已过期）。
- [x] 受控发布：DB 备份恢复校验通过 → 分层镜像 `sha256:69e60fef…` → candidate.yml 三服务统一 → compose 渲染验证后切换 → 公网/本机 health=1.0.6、JS 一致、匿名 401、容器稳定 0 重启。
- [x] 本机两任务仅迁移 Action 至 `E:\worktrees\etf-v1-0-6-6a4aa10`（--expected-sha=6a4aa10…）；手动运行 LastResult=0；view-sync 与新接收端 `already_accepted` 往返。
- [x] 收据 `docs/audits/RELEASE_1_0_6_20261025.md`、PROJECT_PROGRESS 台账更新并 --check 通过、STATUS/HANDOFF 刷新。
- [ ] 10-26（周一）起自然定时触发与两个真实交易日观察；Jovi 手机实测（https://etf.joviluma.com）。
- [ ] Hub Win10061 修复补报；调度容量协调；子 agent 通道（GLM-5.3-Flash 供应商不可用）恢复后再用。

Review：本轮无策略/阈值改动；资格保持 UNKNOWN/actionable=false/not_calibrated。回滚：服务器 `release-v1-0-6-6a4aa10-20261025/rollback.sh` + 旧工作树 + DB 备份。

## 2026-10-24 PR55 上下文 availability P2 接手

- [x] 完整读取另一 Agent 接手文件并核 PR51/52/54 最新 SHA、祖先关系、旧完整测试收据与 Owner 脏文件。
- [x] 独立分支先 RED 后修复签名接收、已有坏包读取及两个 GET；新候选 `4476858` Windows 全量 2640 PASS/24 SKIP，Vue228、受控认证浏览器1、静态与高危安全门通过。
- [x] Draft PR55 的两组完整 ci、两组 workspace 合同和跨平台检查在同一 SHA 全 SUCCESS；未部署。
- [x] 网页 GPT 的最终回复不可加载后，经 Jovi 授权在私有 PR55 发布一条复审评论并从 GitHub 读回：SOURCE/CI/MAIN 三项 PASS，无可执行 P0/P1/P2；评论专用项目指令例外已撤销。
- [x] 复审 PASS 后由 Jovi 本人于 10-24 在 GitHub 合 main（`1e5294d`）；部署于 10-25 经 Jovi 新授权完成（见 2026-10-25 小节）。

Review：PR55 固定 head `447685865ced4f7f5a05337b7652d5f4052c04e9`、tree `bab9d33d0055a69149add8a0f758dcf38be943bf`；10-24 合并提交 `1e5294d` 同 tree。10-25 文档更正基线 main@`18686f1` 另含后续 v1.0.6/v1.0.7 发布与文档提交；PR55 收据见 `docs/audits/PR55_LOCAL_ACCEPTANCE_20261024.md`，生产以版本收据为准。Hub 当轮 revision WinError10061，未发送事件。

## 2026-10-24 PR53 后继远端整合阶段（Jovi 已授权）

- [x] 对账 PR53 `fdaf542`、PR51 `f6d0d33`、PR52 `9aa1f49` 与 `main`，形成完整大阶段接力输入。
- [x] 核官方安全公告、PR51 Vite 7.3.7 精确补丁及认证浏览器失败位置；写 `docs/handoffs/REMOTE_INTEGRATION_STAGE_20261024.md` 并镜像 Obsidian。
- [x] 在同一“基金决策”项目聊天交远端完整整合合同，要求独立新分支、失败测试、修复、CI、自审和固定 SHA/tree（Jovi 批准仅本次 GitHub-only 路线；`c2c_6b31` 已发送并显示在同一聊天）。
- [x] 接收远端最终提交，独立核合并关系、完整 CI、受控浏览器与本地专项：PR54 `b98d683`/tree `9f533cf`，两组完整 ci、两组 workspace 合同、跨平台检查全 SUCCESS；本地 Windows 全量 2614 PASS/24 SKIP、Vue228、受控认证浏览器1 PASS。
- [x] 更新本地审计和 Obsidian 进度，核对两份镜像文档哈希；移除“基金决策”项目指令中的一次性 `c2c_6b31` GitHub-only 例外并读回验证。Hub 此前 revision 因 Win10061 未发送，按其失败契约未自动重试；不合并或部署。

Review：Jovi 授权的整合已在独立 Draft PR54 完成，原 PR51/52/53 与 `main` 未改写、未合并或部署。固定 SHA 的本地全量和 GitHub 当前检查均通过；PR 正文顶部已补最终 SHA/测试收据并读回，C2C 本地任务状态记为 DONE 且清除过时 checkpoint。受控 Mock/认证浏览器不替代生产账号、真实收盘/自然两个交易日、实体手机或数据许可/PIT/OOS/校准。C2C named tunnel 仍未在本阶段修复，本次按 Jovi 的单次 GitHub 插件授权完成；未变更代理/防火墙。完整收据见 `docs/audits/PR54_LOCAL_ACCEPTANCE_20261024.md`。

“基金决策”项目指令的一次性 `c2c_6b31` GitHub-only 例外已移除并重开设置验证，长期远端主责/限仓库 GitHub 规则和“仅限项目”记忆保留。原长聊天目前无法加载，不影响已在 GitHub 核实的提交和 CI。主 checkout 的文档和任务记录保留未提交，生产与私有数据未触碰。

## 2026-10-23 远端大阶段接力准备

- [x] 核对旧会话、当前 main、运行与验收边界，形成五项精简接力信息。
- [x] 阅读并归纳 Obsidian 本项目文章，按当前证据更新知识库。
- [x] 写远端交接文档：审核旧阶段、修复真实缺陷、自主选择并完成下一阶段、测试复审、GitHub 固定 SHA 接收合同。
- [x] 修复本项目 Codex with ChatGPT 连接并核对绑定项目；发送一次完整阶段任务（`c2c_a7f2`）。
- [x] 收到远端方案后核对变更范围，代码改动前向 Jovi 征询授权；两次完整阶段均获授权，最终在独立 Draft PR54 固定 SHA `b98d683` 接收，完成本地 Windows 全量、前端与浏览器验证。

### PR53 本地固定 SHA 接收

- [x] 核 GitHub PR53 Draft、head `bdf3dd0caa07b37c9bdda3ddc02c5bda1e9a2f02`、tree `a00e620cd0ccb8578853795f3eb42a5033c97b94` 和 CI 最新状态（当前为候选，待新 SHA）。
- [x] 在隔离 E 盘工作树检出精确 head，保护根目录及旧接收树的现有文件。
- [x] 独立审查历史接收证明、固定代读取、API/网页状态与测试边界；两项 P2 已回传同一远端聊天待修复。
- [x] 运行受影响后端、前端单测/类型/构建、静态与受控认证浏览器检查；本地全量两次中断，按 INTERRUPTED 记录，同 SHA GitHub 完整 ci 成功。
- [x] 形成按固定 SHA 的本地接收结论 **CHANGES_REQUIRED**，复审发现已回传并经远端修复；依赖安全门仍未通过，不合并或部署。

### Review

当前 `main`/GitHub main 为 `1a4b6652f49c412145d12812fa02820ba0a80991`；接力文档 `docs/handoffs/REMOTE_LONG_STAGE_20261023.md`。Obsidian 五篇主笔记按逐篇 DryRun/checkpoint 更新，交接文档已镜像。远端 `c2c_a7f2` 已核对工作区并给出“精确包接收与有界消费闭环”的文件级方案，见交接文档第五节；Jovi 已授权本轮范围和限仓库 GitHub 插件。网页项目指令保存后已重新打开核对；远端 PR53 固定候选 SHA 已收到。根目录 `git diff --check` 通过；本地未改业务代码或部署。Hub revision 查询 WinError 10061，未生成事件或冒报成功。

PR53 首轮候选 `bdf3dd0` 已在 `E:\project\ETF-Fund-Analysis\.local\c2c-a7f2-acceptance-20261023` 精确检出，tree `a00e620...`。本地五个后端相关测试文件 exit 0、Vue 210/210、类型、构建、compileall、静态 JS 和 diff check PASS。独立审查找到固定代大序列和主动 reload 复用旧 GET 两项 P2，已送远端同一任务继续修复。远端 CI：audit-platforms/postdeploy-ci PASS；workspace-ci 的依赖安全门 FAIL，后续前端/浏览器 SKIPPED；全量 ci 已 FAIL，两项容量滚动测试本地独立复现。详细收据：`docs/audits/PR53_LOCAL_ACCEPTANCE_20261024.md`。

远端后继 `850c007` 先补两项 P2 回归，再以 `f89b3826b637df95e0310a5fdb2a36e21912f9b8` 修复；隔离树曾检出此 SHA/tree `309bb523b5c8d793e8f15b05a51bdae66d707e6d`。本地相关后端测试 exit0、`query.test.ts` 8/8、类型检查与增量 diff check PASS；当时容量滚动两例仍失败，随后由 `fdaf542` 修复。未合并或部署。

最新远端 `fdaf5426585d64800dbff60656797cd75306f19e`/tree `6c2450558b2f862e4fc5fbd6929a1999c6ae7d33` 已将容量合成夹具与明确回收断言补齐。隔离树同 SHA 本地八后端模块149/149、Vue218/218、typecheck/build、受控认证 Playwright1/1、compileall/静态JS/diff检查通过；完整本地 pytest 两次执行中断，不记 PASS。GitHub 同 SHA 完整 ci、audit-platforms、postdeploy-ci 成功；workspace-ci 因既有依赖安全门 FAIL，前端/浏览器 CI 跳过。PR53仍 Draft，未合并或部署，正式结论和界限见 `docs/audits/PR53_LOCAL_ACCEPTANCE_20261024.md`。

## 2026-10-14 主分支整理（Jovi授权）

- [x] 分支与脏工作树盘点；隔离整合树接收a2adee5，原Owner保留。
- [x] 整合有效源码/未推修复与接收端候选，审查旧分支重复/替代关系；Owner市场上下文追加亦已纳入。
- [x] 全量与针对性验证，更新真实当前卡点与状态。
- [x] PR46合main，根目录已快进对齐；19份缓存改可回滚归档（删除被自动审批拦截）。

结果：docs/audits/MAIN_CONSOLIDATION_20261014.md。源码整合不表示部署/许可/PIT/OOS/手机或所有云端写入退休完成。

执行计划：tasks/plans/2026-10-14-main-consolidation.md；生产部署、数据和算法资格不随整合晋升。

最终目标与全部阶段任务保留在[总路线](../docs/PROJECT_MASTER_ROADMAP.md)和[进度台账](../docs/PROJECT_PROGRESS.json)；本文件只列当前交付及尚未完成的关键门槛。

## 图表方向与价格口径

- [x] 用同一kind/type精确三态方向解析连接画线、图例和依据；未知不推断方向。
- [x] 在原始/研究价格不匹配时移除研究趋势线，保留原始数值、成交量、成本及合法研究/同口径趋势线。
- [x] 保存RED/GREEN、196前端、1762后端/11跳过、独立138项/30投影边界及类型/构建证据。
- [x] 精简状态文档；保持全部实现、测试和本批审计字节，JSON生成MD/HTML。
- [x] 必要前端依赖安全更新：Vue3.5.42/Vitest4.1.11/source-map-js1.2.2，隔离196前端/类型/构建通过，audit0高危/严重/中危。
- [ ] 原分支新候选非强制发布与精确三项CI（包括完整浏览器门槛）。
- [ ] 趋势修复的新浏览器截图及实际交互验收，不继承方向显示两例旧浏览器证据。
- [ ] 当前部署身份/回退条件核验、部署和正常线上验收。

证据：[方向显示](../docs/audits/S4_U08_SR_DIRECTION_DISPLAY_20261005.md)、[趋势价格口径](../docs/audits/S4_U09_TREND_PRICE_BASIS_20261005.md)。

## 持续关键路径

- [ ] S8-F0真实5m/15m访问权限、存储许可、量额单位、时间/PIT与有界可行性验证。
- [ ] 正常私有读取/R10及实体手机验收；平台健康、Mock或桌面模拟不能替代。
- [ ] 当前实现与历史阶段证据映射；131个任务五维状态与13项历史发布清单不自动晋升。
- [ ] 方向形成后按总路线安排S4补缺与S5–S7价值顺序，不因一次修复扩大范围。

资格保持UNKNOWN、actionable=false、calibration_status=not_calibrated；自动交易和运行时激活保持关闭。未修改业务数据或历史Git提交。
# Owner-authorized local execution with remote review —2026-10-11
Jovi explicitly authorizes local code implementation/tests; webGPT reviews actual fixed GitHub source and decides next stages. Previous receive-only rule replaced for this stage. Root/other AI work preserved; independent codex/local-execution-20261011 from e722ad5. No live providers, private data, production deployment or automatic trading here.
- [x] Isolate source and clarify single writer to remote Chat.
- [x] Failure-first sector evidence cutoff/mock/unit/source/freshness contract repair; old core/sector contract summary blocking.
- [x] Disabled shadow local compute/export + bounded content-addressed atomic sync + scoped HMAC auth + expiry/replay/order gates + Windows scheduling implementation.
- [x] Primary-source open-source assessment and existing-code reuse mapping; preserve licenses.
- [x] Independent review and affected regression/static/frontend checks; inspect aggregate diff. Final fullf514 backend1851 PASS/23 SKIP/0 FAIL;198 Vue and exact PR-event CI workflows PASS.
- [x] Commit phased actual source; GitHub PR45 delivery; webpage review accepts disabled1d boundary, no deploy recommendation.
- [x] Publish final consolidated test receipt and fixed-SHA receiver instructions after final full test result.
- [ ] Separately qualify long-lived scheduled jobs, public staging HTTPS and real provider/data rights before production cutover.
Current tests frome722 baseline are55backend+197frontend PASS, not reused as new candidate result. Source transport6908544 is docs-only and not merged here.

Review: fixed implementationf514a6e/treeba18dbfe, owner state preserved; one-time Windows offline task and actual local TLS/restart replay proof passed. Full120 affected backend and198 Vue passed, full1595 backend1825/23 recorded by exact identity. Detailed result boundaries and preserved failures: docs/audits/LOCAL_COMPUTE_IMPLEMENTATION_20261011.md. New architecture remains default disabled, Mock-only,1d-only; no production claim.

## 2026-10-15 一期发布继续执行（本地决策）

Jovi已明确暂不使用不可用网页GPT，由本地独立复审和执行。保护原目录、F盘原库、生产账户持仓与回滚资产；不伪造网页批准或资格。

- [x] 固定1d6739a中间源码：后端2134通过/23跳过、Vue205/类型/构建、真实Chrome隔离Mock7通过；旧失败保留。
- [x] 独立只读交叉复审未发现新增P0/P1；34只实际展示投影低于16MiB，原数据不搬云端。
- [x] 真实全量抓取复现新阻断：34/34日线成功，但夜间报价全部仅因20分钟实时窗partial；未导出/上传，退出1证据保留。
- [ ] 失败优先补closed-session-input-v1：显式private闭市研究、verified交易日和本次完整同日收盘数据；不把报价标实时，不放行任意required partial。
- [ ] 最终完整/专项/精确CI通过，重新冻结SHA/tree，独立复审并ff-only合main。
- [ ] 新一致备份完成CRC/hash、精确源码层镜像验证、独立store预装并受控切换，失败回滚原16链。
- [ ] 真本地计算→HMAC公网回执→同代消费核验，迁移原有任务到固定源码/单写者，正常登录与两真实交易日观察独立记录。

## 2026-10-16 无损展示数字编码

- [x] RED：15项安全整数/负零/布尔/非整数边界、字段与K线保留、规范化后哈希及预算回归先失败。
- [x] 最小parts编码与显式版本；15项专项、104项组合、compileall/Node/diff检查通过，独立只读复审PASS，冻结提交。
- [ ] 仅从ab84真实输入与9dd派生结果导出新SHA包，校验34覆盖、16MiB、integrity、隐私空态；不上传。

Review: 仅展示JSON数字编码变化，负零、布尔及非整数保留；数据字段/图层/公式/预算不变。真实包另行验收，尚未上传/激活；Hub revision查询因WinError10061失败，未冒报成功或自动重试。

## 2026-10-16 本机优先一期实际发布

- [x] R1–R11修复/负例/回归；PR48合main并快进根目录，固定运行9fe/tree7f321。
- [x] 最终全量2241通过/23跳过、104聚焦、Vue205/类型/构建及7组精确CI绿。
- [x] Jovi免本轮网页GPT复审，本地工程复审通过。
- [x] 新一致备份校验、398发布哈希及不可变镜像；v4切换9fe/image93d/schemaf0，原配置绑定核对通过。
- [x] 已有自有任务仅迁移Action，原Principal/8triggers/Settings保留；手动真实执行LastResult0，canonical F新采集→派生→导出均9fe→签名HTTPS accepted新代1792087932590。
- [x] API容器内只读Reader验证进程同代/时点/hash、同步域预算、健康/资源、匿名登录边界通过；本地真实34包浏览器QA证据独立保留。
- [x] 14研究表短窗exact/INSERT/UPDATE/DELETE/heap/total bytes差分全零；只记短窗，不冒两交易日。
- [ ] 首要：约6分38秒运行与最密5分钟slots协调、job ledger/漏slot恢复；自然触发及两个真实交易日验收。
- [ ] 正常认证用户/私有持仓人工验收，手机/DPR2/标签叠字/不等价价格专项，7–14日soak。
- [ ] 云盘约1.13GB（十进制）且旧原始数据保留：另行审计容量/保留规划，不能称容量已解决。
- [ ] 权限/许可/PIT/OOS/校准独立补证，持续UNKNOWN/actionable=false/not_calibrated。
- [ ] Hub NOT_SENT（Win10061）恢复后按原契约处理，不能伪造已发送。

评审：实际本机到签名公网接收及运行Reader链路已跑通；普通认证网页、自然调度、多日及数据/策略资格分别待验收。旧v3失败回滚和首次本地因配置计划暂停的失败均保留，不能改成PASS。完整收据docs/audits/PHASE1_RELEASE_20261016.md。

# 2026-10-16 cadence recovery

- [x] Verify current source, clean Owner tree, real Windows action and runtime baseline.
- [x] Define scoped execution/acceptance contract in docs/plans/2026-10-16-cadence-recovery.md.
- [x] Deliver persistent slot/job ledger, latest-slot recovery and same-package upload replay.
- [x] Deliver verified settled-base fast updates without changing numerical or qualification contracts.
- [x] Test dispatcher and preview owned Windows migration/rollback; native disabled probe restored from saved XML, actual task unchanged.
- [ ] Complete exact-source tests, independent review and webpage GPT review.
- [ ] Controlled deployment and actual local task verification.
- [ ] Arrange two verified trading-day slot/latency/cloud-zero-growth observation; report pending until observed.


## 2026-10-26 定时数据—决策—网站—邮件只读排障

范围：先检查与报告，不修改业务代码、调度、数据或发送邮件；基线 E 根 7b3a575，固定生产者 dcffa8e，网站 v1.0.12。

- [x] 核当前版本、实际 Windows 触发器与今天退出码。
- [x] 对账本机 slots/attempts/jobs、原始行情与决策时点。
- [x] 读回服务器默认批次与接收/请求证据，定位上传失败边界。
- [x] 查明 AI/邮件实现及可得投递证据；邮件来自 mail.grokbot.com，外部任务当前启停尚未取得。
- [x] 输出原因、修复优先级和端到端验收合同，独立复核。

Review：只读排查及独立复核完成，证据交叉检查与 git diff --check 通过；未运行新代码测试。网站停盘中批次、日终报价合同/快槽时效/AI邮件归属缺口详见 docs/audits/DAILY_PIPELINE_GAP_20261026.md。Windows Result=0 不能代表全链路成功。Hub revision 查询本次 WinError10061，未发送，不自动重试；未改代码/任务/生产数据，未发送邮件。


## 2026-10-26 每日完整链路修复计划

计划：`tasks/plans/2026-10-26-daily-pipeline-repair.md`。仅计划，尚未授权本轮新代码/运行切换。

- [x] 现场证据、当前源码与既有能力映射。
- [x] 独立复核full/base复用、下游报价污染风险、邮件唯一owner及故障隔离。
- [x] 冻结P0–P4范围、失败优先测试、同SHA验收与无损回滚合同。
- [ ] P0 持久错误/分项耗时/全天状态。
- [ ] P1 完整同日结算研究依据、输入选择与网站发布。
- [ ] P2 快槽性能、有效窗与同包恢复。
- [ ] P3 唯一邮件任务、同批AI解释、投递与缺席状态。
- [ ] P4 精确CI/独立及网页复审、受控发布、同批收件与两交易日自然验收。

Review：本轮只写计划与任务记录；命令均为未来验收要求，无新代码测试/发布/发信声明。保留上一轮报告与其他Agent工作。Hub连接拒绝未上报。

Review：Jovi 已授权本次检查、按价值整合与指定临时快照清理；运行代码的独立缺口不随此项整理宣布修复。子 Agent 使用 gpt-6.1-terra / max，父 Agent 负责最终复核与变更。

Review：审计结论及隔离复现见 `docs/audits/SETTLED_TEST_CLOCK_REVIEW_20261028.md`。原 `6442c7e` 有内部输入信任及历史背景截止边界缺口，未合入本分支；尚无其外部 HTTP 可利用或生产污染的证据。

## 2026-10-29 审计收尾：诊断耗时可见性 + 沪深300 占比研究设计（Jovi 要求新分支完成）

- [x] 从 origin/main `f7993b4` 新建隔离工作树 `E:\worktrees\etf-audit-completion-20261028`（分支 `codex/audit-completion-20261028`），不改动其他 Agent 的工作树与分支。
- [x] 稳定性报告每个槽位新增 `diagnostic_phases`（阶段、状态、耗时、观测数、首失败分类），只做测量，不参与 PASS/FAIL 判定。
- [x] 失败优先测试：外来源、负耗时、NaN、未知状态的行被忽略；已恢复的失败仍可见但不改变交付状态。
- [x] 聚焦测试 `test_local_stability.py` 50 项通过。
- [x] 沪深300 头部基金市值/流通市值比例：实测现有 Provider 无指数自由流通市值分母，只提交研究设计与数据准入门槛，不实现伪计算。
- [x] 数据源选型：Jovi 决定不付费，首期走零凭证前瞻采集（中证官方成分 + 东财全市场快照 + 场内基金净值快照），Tushare 2000 积分仅作为将来免费攒够后的回填升级；“头部”= 全部跟踪沪深300 的 ETF，分子两种口径都做。见 `tasks/plans/2026-10-29-hs300-ratio-data-source-selection.md`。
- [x] 全量 pytest（退出码 0，进度 100%，含跳过项）、compileall 与 node --check 通过。
- [ ] 本地提交后推送分支，PR/复审通过后再合并。

Review：本轮只改本地稳定性报告的测量字段并新增研究设计文档，不改指标公式、信号权重、仓位阈值、Provider 或生产数据库；资格保持 UNKNOWN、actionable=false、not_calibrated。设计文档见 `tasks/plans/2026-10-28-hs300-passive-ratio-research.md`。

## 2026-10-29 沪深300 占比 Phase 1（零凭证前瞻快照，Jovi 批准“执行吧”）

- [x] 白名单新增 `index_stock_cons_csindex`、`fund_etf_fund_daily_em`。
- [x] Provider 新能力：`fetch_index_constituents`、`fetch_stock_float_market_caps`、`fetch_etf_nav_snapshot`、`fetch_etf_catalog`；AKShare 实现、Composite 转调、其余默认 `CapabilityUnavailable`。
- [x] 表 `hs300_passive_ratio_snapshots` + 迁移 `b7c8d9e0f1a2`（down_revision `f0e1d2c3b4a5`）；临时库 upgrade → downgrade → upgrade 通过，列/索引核对一致。
- [x] `Hs300RatioService`：研究写守卫、Mock 拒绝、冻结清单只读、两种分子口径、收盘后且当日快照校验、成分 100% 覆盖、比例越界拒绝、质量哈希幂等 upsert；恒 `actionable=false`、`changes_grade=false`、`qualification=UNKNOWN`、`not_calibrated`。
- [x] 任务注册 `refresh_hs300_ratio`（不并入 `full_pipeline`）。
- [x] `config/hs300_etf_universe.json` 以 `status=provisional` 占位；`scripts/derive_hs300_etf_universe.py` 供 Jovi 本机派生并 `--confirm --owner` 冻结。
- [x] 新增 `backend/tests/test_hs300_passive_ratio.py` 19 项通过；聚焦回归 67 项通过；compileall、node --check 通过。
- [x] 新增只读研究 API `GET /api/workspace/hs300-ratio` 与测试 `test_hs300_ratio_api.py`。
- [x] 前端市场总览增加研究卡片与测试 `overview-context.test.ts`；保持 `research_only=true`、`actionable=false`。
- [x] 全量 `pytest -q` 通过（2026-10-29，两次基线对照后确认 green，`PYTEST_EXIT=0`）；`compileall`、`node --check`、ruff 通过。
- [x] 全量首轮暴露 `test_multi_user_ownership` 两项红测：基线 `f7993b4` 全量 green，本分支新增的 1 条 TaskRun 把 bootstrap 的 20 条窗口顶满，而这两项用 `datetime.now(UTC)` 建行、SQLite 丢偏移量后按墙钟排序落后 8 小时。已改为按应用时钟（`settings.timezone`）打戳，断言不变。
- [x] 独立评审补强：单位净值逐只拒绝 `nav_date > as_of`（`fund_nav_future`）、成分名单日期晚于估值日拒绝（`constituent_date_after_as_of`）、收盘价复用 `data_contract.row_units_verified` 并要求质量哈希（`fund_close_unqualified`）、结果补 `observation_kind`/`observed_at`。先写 7 项失败测试再实现，现 25 项全过。
- [ ] 仍待决策：本轮是否补一个只读 API/页面入口（当前表只写不读）。
- [ ] Jovi 在本机（可访问东财）运行派生脚本，逐只核对后冻结清单。
- [ ] 推送分支后开 PR，复审通过再合并（未获 PR 授权前不自动开）。

Review：新增均为只读取数能力与独立研究快照表，不改指标公式、信号权重、仓位阈值和市场门控；不写生产数据库，不启用自动交易；资格保持 UNKNOWN、actionable=false、not_calibrated。
- [x] 网页复审反馈补强（2026-10-30）：actions_api 校验 computed_at 时间必须为当日盘后（>=15:00）才标记 same_day_post_close_snapshot，否则标记 research_snapshot；补齐空表 no_snapshot、local_bundle 未发布、零网络/零写库断言；前端补测两项不可用状态展示。
- [x] 网页复审二次补强（2026-10-30）：统一盘后收盘时间判定至 SETTLEMENT_CUTOFF (15:15)；test_hs300_ratio_api 引入 SQLAlchemy before_execute 拦截器验证零写库并对比行状态全字段、拦截外部网络与 Provider refresh 调用；测试 15:14:59/15:15:00 临界点。

## 2026-10-30 生产切换前核验

- [x] 核对目标 main、现有服务健康、定时生产者身份及数据库备份完整性。
- [x] 找到六份旧配置候选并校验复制；组合配置哈希未匹配运行容器记录，隔离容器已验证哈希比对方法。
- [x] 备份容器记录中仍存在的 16 份 Compose 文件并逐份核对 SHA-256；未复制环境文件。
- [x] 在隔离空 PostgreSQL 16 复现：目标迁移完成后，旧镜像的原 Alembic 启动命令因未知 revision 失败；没有接触生产数据库。
- [x] 在隔离空库确认新表为空时 downgrade 后旧镜像可启动；降级删除新表，不能推断真实数据可安全回退。
- [ ] 恢复或在隔离环境验证可回滚的完整 Compose 配置和镜像。
- [ ] 将固定 CI 镜像产物保存到允许目录并验证镜像身份。
- [ ] 在隔离数据库上验证迁移和旧版回退；处理上次输出到工具记录中的同步凭据。
- [ ] 完成生产切换并验证 API、worker、scheduler、身份和展示包。

Review：生产尚未切换。上次清理已删除部分回滚配置与旧镜像；本轮发现并保留证据。详细记录见 `E:\Claude_allow\Download\ETF-deploy-recovery-20261030\DEPLOY_PREFLIGHT.md`。

## 2026-10-30 继续恢复生产回滚和部署（Jovi 授权）

- [x] 复核线上服务、目标提交及已有备份，保留当前容器和镜像。
- [x] 隔离复现：保留目标迁移文件时，旧版可在含合成持仓和新表数据的数据库启动；确认旧版启动仍有清理副作用。
- [x] 找到两份历史配置候选并隔离暂存，保持对来源和生产等价性的区分。
- [ ] 找回可验证的配置链，或验证保留原容器的完整替代回滚路径。
- [ ] 取得并核验目标 CI 镜像；如不可用，评估固定源码离线构建及镜像专属测试的证据与限制。
- [x] 在无网络隔离 PostgreSQL 中恢复真实备份，核验恢复流哈希、目标迁移及旧 API 启动和重启；仅比较选定表的行数，不声称所有字段未变。
- [x] 在合成库验证只读旧容器的条件降级路径，以及非空、序列、权限、注释、失败和并发负例；确认实验脚本存在并发序列配置竞态，尚非生产回滚工具。
- [ ] 继续核实真实展示包、worker 和 scheduler 的迁移及回退兼容性，并处理上次工具记录中的同步凭据暴露。
- [ ] 满足回滚和部署门槛后，切换并验收 API、worker、scheduler、展示包与身份。

Review：隔离试验不等同生产回滚；未删除现有容器、数据库、归档或其他项目资产。目标 CI 镜像仍未落地，四份历史配置与旧启动脚本仍缺；生产仍为旧版本。GitHub 元数据显示仓库公开，与先前记录不一致，未修改可见性。

## 2026-10-30 继续自主恢复与部署（Jovi 授权）

- [x] 复核当前 main、线上健康及已有备份/隔离演练证据。
- [ ] 自主取得固定 CI 镜像到允许的 E 盘目录，校验压缩包、内部归档、源码身份及镜像身份。
- [ ] 找回或重建可核验的生产配置，保留旧容器、挂载、数据及凭据。
- [ ] 修复并在隔离环境验证完整的回滚入口、失败保护和目标迁移兼容性。
- [ ] 满足生产门槛后备份并部署，核对镜像、API、worker、scheduler、展示包及回滚，失败立即回退。

Review：部署仅在凭据不暴露、配置与回滚可证实、目标镜像验证通过后执行；禁止清理受保护资产。

## 2026-10-31 生产切换完成（Jovi 授权"验证通过后部署上线"）

- [x] 按运行容器观测规格重建独立 Compose 项目，逐项核对命令/用户/挂载/安全选项/健康检查/端口一致，应用环境变量摘要一致。
- [x] 修复 .env 与线上实际值漂移（APP_VERSION、MARKET_PROVIDER、REGISTRATION_ENABLED、SCHEDULER_ENABLED），生成器改为取线上真值并拒绝密钥同类偏差。
- [x] 建立并验证只读挂载目标迁移文件的旧镜像回滚路径（真实备份副本上 b7 库健康启动，45 表与新表数据保留）。
- [x] 以同一 Dockerfile 与同一源码树重建镜像，复跑 CI 镜像检查（迁移、health、workspace_image_smoke、alembic check、只读研究接口契约），并固定 akshare==1.20.2 复跑数据源测试。
- [x] 切换前新备份发布并独立校验；服务器 8 份历史备份与 11:48 备份保留；旧容器仅停止。
- [x] 生产切到 8cceba1 镜像，数据库升到 b7c8d9e0f1a2，API/worker 健康，未认证 401，账户/收藏/持仓行数不变。
- [ ] 待处理：仓库公开可见性与既往记录不一致；同步凭据轮换；SMTP 配置与真实投递；.env 漂移修正；pyproject 依赖固定决策；HS300 清单冻结与占比任务排期。

Review：收据见 docs/handoffs/PRODUCTION_DEPLOYMENT_20261031.md。演练期间在 1.8 GiB 内存服务器上并行副本恢复与两套栈触发系统 OOM，波及同机 star-photo 容器（已自愈 healthy），是本机处置失误，后续禁止此类并行。

## 2026-11-06 深度项目审计与策略落地评估

- [x] 完成 STATUS/HANDOFF/路线图/验证清单/策略代码/相关测试与两次指定聊天深读。
- [x] 结论：发布链路已基本闭环，生产自然运行和科学策略资格仍未闭环。
- [x] 结论：八族策略已接入运行链，但回测口径不一致，不能称为已封版买卖策略。
- [x] 针对性测试 39 项通过；compileall 与 Node 语法检查通过；全量 pytest 未运行。

Review：当前应优先完成真实 PIT 14:30 数据与供应商/许可确认、同口径策略回放、purged walk-forward + pristine holdout、事件驱动约束回测、至少 20 个交易日 shadow run、人工批准，以及生产自然链路/登录/手机/SMTP验收。保持 UNKNOWN/actionable=false/not_calibrated。

## 2026-11-15 ZCode 会话：B 档切换完成 + 伪影修复 + 清理（待周一自然交付）

**已完成：**
- 身份链第 6 条已登记（df340e3/9efe8845，approved 2026-11-15）；ECS env 三件套与生产任务 pin 同步切到 df340e3；门禁 approved。
- integrate 分支新增 df340e3：冻结公式哈希平台无关化（CRLF 归一）、structure_decision 重冻结（us-markets 合并遗漏）、replay 原子写 Windows 兼容、archive symlink Windows skip —— Windows 全量两处伪影清零（61 passed + 1 skip）。
- ECS 清理完成：85%→77%，保留现行栈+上一代栈+最近 2 备份。
- 6442c7e（时钟解耦）审阅结论：编排层已由 research_input.base 驱动，服务层下沉改动当前不显化（槽全在 16:00 后）；基于旧 main 有冲突风险 → 建议原状保留，未来若加"09:00 前上一 session"槽再吸收。

**待办（周一 11-16 优先）：**
1. 周一自然槽（14:55–17:40）应交付首个 df340e3 包（34/34 + US 卡片真数据）——若未交付，检查 api 日志与 attempts 表。
2. 交付成功后：integrate 分支补登记表 append 提交 → 合并 integrate/us-markets-20261114 到 main（owner 已批"B 后一次合并"）。
3. 方案 A（周末空窗改合同：非交易日映射上一交易日）= 新会话新阶段，合同版本升级 + 失败测试先行。
4. 登录态浏览器验收：结构三列有值 + 美股卡片数据（owner）。

**回滚（B 档）：** ECS env 三件套指回 98ba055/9efe8845 + 重启（登记表 append-only，旧条目仍在）；任务 pin 指回 etf-live-98ba055 工作树 + --expected-sha 98ba055（XML 备份在 F:\ETF_Data\ETF-Fund-Analysis\state\）。

## 2026-11-15 Antigravity 阶段：首个 df340e3 生产展示包闭环验收

**已完成：**
1. **快照就位与验证**：解压并核验权威快照数据至 `F:\ETF_Data\ETF-Fund-Analysis\state\us-markets-snapshot\`，包含完整 3 组 6 系列美股研究快照（`us_markets_research_snapshot.json`）、历史 CSV（`us_markets_research_history.csv`）及来源审计（`us_markets_research_source_audit.json`）。
2. **本地全量计算与导出**：以已登记生产者身份 `df340e3fbbc64dac7b5d9429dadeb1108ebf3604` / 配置 hash `9efe8845e2e26406de22b30b08d0697f3c52b979f6d3e06b7a1398bcca21285b` 成功生成本地展示包 `bundle_1794722204253.json`。
3. **服务端接收回执**：成功向 ECS 生产服务器（`https://etf.joviluma.com/api/shadow/sync`）投递该包，取得 accepted 回执：
   - `bundle_id`: `b90469607b54b757363b8188f83f760127015e50b9a46b9b6ec2edc16cda1bda`
   - `sequence`: 1794722204253
   - 生产环境 `latest.json` 已实时切至该包。
4. **服务器 Reader 消费验证**：在生产容器 `etf-deploy-129840e-api-1` 内调用 `_local_reader` 实测：
   - 34 只 A 股 ETF 行情与威科夫、道氏、ATR 结构三列完整输出。
   - 美股研究 3 组（美股 CPO/光模块、美股存储、美股指数）及全部 6 个序列完整可用，`available: true`，数据截止日 `as_of: 2026-11-13`。
   - 前端代码包已内含对应组件（`UsMarkets-BcDLofKZ.js`、`UsMarketsResearchCard-BTNS1upd.js`）。
5. **合规边界锁定**：严格维持 `research_only=true`、`actionable=false`、`calibration_status=not_calibrated`，零自动交易、无券商连接；策略邮件槽（11:40/14:30/14:45）不受研究模块影响。
6. **Hub 报告记录**：通过 `bound_report.py` 向 Codex Project Hub 提交事件 `3734d805-210a-4230-82d4-0970ead46dc9`（revision 34 接收）。

**待办（周一 11-16 观察）：**
1. 用户在浏览器端登录后即可正常查看美股研究页及总览卡片。
2. 周一首个交易日自然槽启动时，观察 Windows 自然定时任务自动化调度。
3. 待周一自然调度首包稳定后，在适当节点合并 `integrate/us-markets-20261114` 至 `main`。

## 2026-11-15 生产变更：模型 API 通道受控启用（用户明确授权）
- **背景**：用户在网站前端管理页核验时发现模型 API 通道提示管理员尚未启用。
- **操作**：
  1. 在 ECS 宿主机私有目录 /opt/china-fund-decision/ai-key/ 创建合规主密钥 master.key（权限 0700/0600，属主 10001:10001 ppuser）。
  2. 备份生产 Compose 配置为 
ew.yml.bak_20261115_ai_enable。
  3. 更新 
ew.yml：挂载 /opt/china-fund-decision/ai-key:/var/lib/etf-private/ai:ro，注入 WORKSPACE_AI_API_ENABLED=true 与 WORKSPACE_AI_KEY_FILE=/var/lib/etf-private/ai/master.key。
  4. 重启生产容器并通过健康检查：pi-1 (healthy), worker-1 (healthy), scheduler-1 (Up)。
  5. 实测 i_profiles.capabilities() 返回 vailable: true、locked_reason: null，允许域名 pi.deepseek.com 与 pi.openai.com。
  6. 宿主机同机其他容器（jourvolt, medbox, star-photo 等）运行正常未受波及。

## 2026-11-19 生产部署 main（e542273）
- `deploy-e542273` 切流成功：api/worker healthy、公网 200、页面读取 34 只、线上 index-CC4X85TY.js 与本地 main 构建一致。
- 切流前备份 `fund_pre_e542273_cutover_20261118_233617.dump`（TOC 463 校验通过）；旧项目 `etf-deploy-eb259ee` 容器停止保留可回滚。
- 收据：`docs/audits/PRODUCTION_DEPLOYMENT_RECEIPT_20261119.md`。

## 2026-11-18 ETF 分支合并（业主拍板后执行）
- 决策：研究标注合入 main；显示修复用 1827e79（两条 diff 相同只合其一）；structure-v1 Phase B1 暂不进 main；已含 main 的 5 条分支暂不删除。
- 合并：1578e1a（trade-signal + 收据）→ 5575395（UI 显示修复 1827e79），已推送 origin/main（5964c22..5575395）。
- 验证：vitest 33 文件/270 用例、vue-tsc、vite build、pytest 全量 exit 0。
- 生产：仍运行 deploy-eb259ee（研究标注版本）；显示修复尚未部署生产，待业主确认。ETF 群公告 #26；hub revision 37。

## 2026-11-17 规划：B 加权买卖因子引擎（B-c 软约束 + B-III 演进）【规划待执行，未开工】

> 经 /grill-me 与 Jovi 逐点确认的完整规划。A 部分已实现，B 部分待执行。数据/链路现状见本 section 的「链路核账」。

### 目标
用现成的六类指标（MACD/KDJ/RSI/威科夫结构/道氏趋势/ATR 波动）在窄区间内随历史 IC 缓慢加权更新，合成 0-100 综合买卖强度分 `trade_score`，映射成「可加/观望/可减」买卖档位并叠加到 K 线；全程 `research_only=true / actionable=false / not_calibrated`，达标才允许「转正」。

### 已确认决策（Jovi 拍板）
- **B-c 更新哲学**：软约束自适应——权重仅在窄区间（默认基线 ±20%）内随历史 IC 缓慢摆动，总权归一，全程不标 calibrated；自动累积 IC 记录，达到样本+walk-forward 门槛才可转正。
- **B-III 产物流向**：先做前端研究标注买卖点（B-I，今天就有）+ 每天累积历史信号事件（B-II，为转正攒证据）。
- **B-X 权重存储**：版本化 JSON 配置（新权重+版本号+IC 证据哈希，幂等写盘，可审计可回滚）。
- **B-P 落地顺序**：先前端读现有 bundle 数据现算画买卖点；B-Q（bundle 携带 trade_score、服务器也展示）作后续演进。
- **不用 GPU**：34 只×百根K线的因子加权+IC 是 CPU 秒级纯数学，4070S 不参与初始阶段。

### 已有基础（代码核实，勿重复造）
- 35 因子值已算好：`backend/app/utils/feature_store.build_feature_frame`（含 macd_norm/kdj_j/rsi14/atr_pct/volume_ratio/obv_slope/mfi14/cmf20/adx14/cci20/wr14/roc12/rsrs_zscore/rps20/60/120/chip_concentration）
- IC 评估引擎已存在：`backend/app/services/factor_analysis_service.py` 的 `factor_metric()`（IC/rank_IC/ICIR/spread/turnover），定位已是「diagnostic_only_not_strategy_promotion / UNKNOWN / walk-forward required」
- 前端结构因子标签已有：`frontend/src/lib/format.ts` 的 `wyckoffLabel/dowLabel/atrRiskLabel`
- 固定启发式权重已有：`signal_center_service.py` 的 sector_weights / heat(0.5/0.3/0.2) / coefficient
- **缺口（B 要新建的）**：1) 六类指标→trade_score 综合因子与窄区间加权；2) 权重随 IC 软约束更新的闭环（评估结果→更新版本化 JSON）；3) 买卖档位映射+阈值；4) 历史信号事件累积序列；5) 与现有 19:07 计算链的每日调度捆绑。

### 链路核账（2026-11-17 实测）
- 本地 19:07 生成 34 只决策 bundle（含五期限预测），当日 19:11 已 accepted 并落盘服务器 `/app/.local/display-v113-a0d52e4/`。
- 服务器生产配置 `workspace_research_source=local_bundle`，页面读该磁盘 bundle；`LocalDisplayReader.read_overview()` 实测返回 34 只、`generated_at=2026-11-17T11:07:57Z`。
- 结论：数据→决策→服务器→页面链路通；`decision_board_snapshots` 等 PostgreSQL 老表停在 10 月与本页面无关（非本链路数据源）。34/34 标记 `stale/unverified/research_only/actionable=false` 是公开源的诚实设计，非故障。
- 邮件推送仍缺 SMTP 配置（CONFIG_REQUIRED），按 Jovi 指示搁置。

### 待执行任务（开工时逐条勾选）
- [x] **(B 前奏 A)** 前端历史买卖点标注（P2-3 折衷）：历史段读 bars[].indicators 的 MACD/KDJ/RSI/ATR_pct 逐K线画买卖箭头；当前最新一根叠加威科夫/道氏/ATR 结构的 trade_score 锚点（structure_v1 作为 prop 传入 EtfChart）；结构因子自 B-II 起逐日累积。纯展示不动 bundle 契约。
- [x] (A-1) 基线触发规则 v0：买点(超卖金叉/超卖) + 卖点(超买见顶/死叉/TD9) + ATR p95 警示，research_only
- [x] (A-2) `frontend/src/lib/tradeSignal.ts`：signalSeries/classifyBar/tradeScore（六因子加权 0-100）
- [x] (A-3) chartAdapter 注册 tradeSignalPoint + tradeAnchorText overlay，历史 K 线买卖箭头 + 当前端锚点
- [x] (A-4) EtfChart 默认叠加 signalSeries；Detail.vue 传 structure_v1 算 tradeScore 锚点
- [x] (A-5) 验证：258 全量测试过 + vue-tsc 干净 + vite build 成功 + 真实 bundle 数据信号量合理（~7买/15卖/34只）
- [x] (A-6) 生产验证：公网 200；新容器 api/worker healthy；页面读取 34 只；线上 chunk 含 tradeSignalPoint（浏览器目检待 Jovi 自行登录确认）
- [x] (A-7) 提交/受控部署：分支 feature/trade-signal-annotations-20261118（eb259ee）；镜像 deploy-eb259ee；cutover 成功，旧容器保留可回滚；收据 docs/audits/PRODUCTION_DEPLOYMENT_RECEIPT_20261118.md
- [ ] (B-1) 设计 trade_score 合成与归一化（六类子分→0-100）【A 已完成基线 v0，B-c 演进遗留】
- [ ] (B-2) 版本化权重 JSON 方案 + 幂等写盘 + 审计哈希
- [ ] (B-3) 软约束自适应：权重在 ±20%/总权归一内随 IC 更新（B-c）
- [ ] (B-4) 买卖档位（可加/观望/可减）映射 + 阈值
- [ ] (B-5) 历史信号事件每日累积序列（B-II 证据，含 walk-forward 门槛判定）
- [ ] (B-6) 每日调度与现有 19:07 计算链捆绑
- [ ] (B 门禁) 全程 research_only/not_calibrated 标注；任何转正需双审查+人工批准 + walk-forward 报告
- [ ] (B-Q 后续) bundle 携带 trade_score，服务器页面同步展示
