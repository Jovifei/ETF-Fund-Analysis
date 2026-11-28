# OPERATIONS — 每次提交/收尾必须执行的步骤 + 错误记录

> 本文档是**必须执行的**。每次提交（或每个阶段收尾）前过一遍第一部分；每次遇到编译/测试/部署错误，把根因和解决方案**追加**到第二部分的记录表里，供后续会话直接复用。
> 建立：2026-11-07（docs 重组会话）。治理边界以 [AGENTS](AGENTS.md) 为准，本文不放宽任何门禁。

## 一、每次提交前必须执行（按顺序，全部通过才能提交）

```bash
# 0) 环境确认——必须用项目 venv，系统 Python 缺 sqlalchemy 等依赖会造成假失败
.venv/Scripts/python.exe --version && .venv/Scripts/python.exe -m pytest --version

# 1) 全量测试门（AGENTS.md 规定）
.venv/Scripts/python.exe -m pytest -q

# 2) 编译门
.venv/Scripts/python.exe -m compileall -q backend/app

# 3) 前端语法门
node --check backend/app/static/app.js
```

Windows 的全量 pytest 包含写入合成凭据的用例。执行前把测试进程的 `TEMP`、`TMP` 和 pytest 的 `--basetemp` 指到获准工具工作区下独立、非 Git 的验证目录，例如 `E:\AI_Tools\Codex\etf-verify\`。测试收据可留在项目的 `.local/`。

附加规则：

1. **版本联动**：改 app 版本号时，四处联动 + CHANGELOG 必须同步（`test_release_version` 会锁定这一点）；没升版本的策略修改不提交。
2. **策略类改动**（指标/特征/权重/阈值/门控/字段口径）必须升版本并跑 AGENTS.md 的策略门；**禁止**为单次回测结果自动调阈值。
3. **文档移动或删除**后，检查索引、受影响的相对链接和锚点。用 Git 搜索脚本、配置和测试对旧路径的引用。确认程序依赖的路径仍可用，核对 `git diff --check` 和 `git diff --cached --check`。入口与固定路径见 [文档地图](docs/README.md)。
4. **git 纪律**：`git pull --ff-only`；不在 main 上直接开发；提交前 `git status` 确认没有把别人的未提交修改（如其他会话的 AGENTS.md 草稿）一起打包。
5. **数据口径冲突**（复权/单位/时间）→ 停止信号生成，不做猜测；Mock 数据结果必须阻断 actionable。
6. **Hub 报告**：阶段收尾、阻塞出现时按 AGENTS.md 的 hub 块用 `bound_report.py` 上报；连接失败保留 pending JSON、停止自动重试并明示错误。

本机清理前先核对目录是否由构建或缓存生成，以及是否有进程或本地网页正在使用。Vue 的 `backend/app/workspace_dist/` 可在仓库根通过 `npm run build --prefix frontend` 重建，本机网页需要该目录才能启动。测试报告、发布收据和回滚备份单独保留。

### 部署上线（每次发布按此顺序，2026-11-08 实战验证）

```bash
# 1) 前置：main CI 三 workflow 全 success；确认 alembic head 与生产库一致
.venv/Scripts/python.exe -m alembic heads          # 对比生产 alembic_version

# 2) 备份（先备份再切，不可跳过）
#    服务器：pg_dump -Fc → sha256 → pg_restore -l 验证 TOC 条数

# 3) 本机构建镜像（服务器内存小、多项目共存，不要在上面构建）
docker build -f backend/Dockerfile -t china-fund-decision:deploy-<sha> .

# 4) 镜像内验证：akshare 版本、腾讯历史测试、alembic heads/check
# 5) 沙盘演练：独立项目/网络/副本库/独立端口跑 upgrade head + health + 401 + workspace_image_smoke
# 6) 传输：docker save | gzip | ssh 'gunzip | docker load'
# 7) 切换：停旧容器（保留）→ compose --env-file .env -f new.yml up -d → 等 healthy
# 8) 上线核验：本机 8080 + 公网 health、未认证 401、CSP、api/worker 日志无 error、restarts=0
```

部署硬规则：编排文件从上一版已验证规格派生并 `diff` 留痕；身份环境变量（生产者 sha）不随应用镜像改动；旧镜像与旧容器保留到下次发布；回滚 = `compose down` + `docker start` 旧容器（零迁移时无需迁移文件旁挂）。

## 二、错误记录与解决方案（持续追加，最新在上）

| 日期 | 错误现象 | 根因 | 解决方案 | 预防 |
| --- | --- | --- | --- | --- |
| 2026-11-28 | 18:00 已建立未就绪 status，合格晚到结算包仍可新建 eod；盘中也存在 status 后的 late 建单 | kind 属于队列唯一键，分发入口仅检查正常类型，没有检查同槽 status | 生成前检查同 session／slot／recipient 的 status；保留明确拒绝原载荷重试。三个反例先失败，独立审阅后六个新参数场景及原专项共 64 项通过 | 分别核 accepted／ambiguous／中断／明确拒绝，使用两个不可变批次并独立确认资格；本机通过不等于 Box 采用 |
| 2026-11-28 | 拒绝后重试的合成测试整对象相等断言失败 | Notification 每次运输附带当前尝试时间，时间元数据本就变化；不可变要求针对 ID、正文和绑定 | 改为逐项核 notification_id／subject／body／binding，仍要求仅一行队列、两次尝试后 ACCEPTED | 用契约界定载荷与尝试元数据；不得放宽实际身份或正文校验 |
| 2026-11-28 | 原生例程编辑只生成聊天草稿；Box 定义不能从该界面直接读取 | 客户端以 Bot 消息完成例程管理，当前没有已授权的只读导出消息 | 草稿清空且未发送；准备只读导出指令和完整验收表，等待适用授权；不据历史 Bot 自述修改生产 | 区分 UI 可见例程、完整定义、实际脚本与已部署字节；外部消息须有明确授权 |
| 2026-11-28 | 项目 Hub revision 当前返回 WinError 10061；集成说明文件缺失 | 本机 Hub 服务拒绝连接，未取得新 revision；缺文件的原因未核 | 保留本轮 hub-revision.txt 和待上报事实，停止自动重试，不编造 revision 或成功报告 | 连接恢复后读取实际 revision 和模板，人工核对新事件；不能套用其他工作树身份 |
| 2026-11-28 | 本机静态首页冒烟的文本相等断言失败，但 HTTP 为 200 | 文件文本读取会归一化换行，HTTP 内容保留原字节，比较口径不一致 | 改为比较响应与构建文件的原始字节和 SHA-256；568 字节完全一致，原生入口 73 项通过，本轮完整结果见 ETF-20261128-01 | 产物验收使用文件字节、长度和校验值，文本语义检查另列 |
| 2026-11-28 | Firefox 移动布局上下文失败；Firefox／WebKit 触点 API 为 0，却能派发可信触控事件 | Firefox 不支持 `isMobile`；`maxTouchPoints` 不能单独证明模拟输入能力 | Firefox 仅关闭不支持的移动布局选项；各浏览器保留 `tap`，以五次以上可信 `touchstart` 和真实画布负控验收，附加实际触点元数据 | 先验证实际事件，分开记录布局仿真、输入事件和真机验收，不伪造能力 |
| 2026-11-28 | WebKit 的 Tab 焦点离开导航；修复后 Escape 未返回打开按钮 | 旧陷阱只拦截首尾，依赖原生遍历；打开时保存的 activeElement 不保证是打开按钮 | 显式处理每次正反向移动并明确保存打开按钮。补焦点循环／外部恢复／空候选单测，E2E 正反各 25 次及 Escape／断点检查 | 保留真实浏览器焦点包含断言、Escape 恢复和断点解锁；不把静态候选单测当作实际键盘验收 |
| 2026-11-28 | Edge 触控响应式测试将 DPR 2 判为失败 | 浏览器实际返回 `2.0000000596046448`，环境值断言误用了严格相等 | 环境 DPR 使用六位小数精度，真实画布像素及两个错误尺寸负控不变；串行复验各浏览器 | 浮点环境 API 与整数像素契约分别断言，不能放宽实际尺寸检查 |
| 2026-11-28 | 项目虚拟环境新进程报 `Failed to import encodings module`，B 版对照测试失去有效环境 | `.venv/pyvenv.cfg` 指向的基础 Python 目录缺少标准库；缺失原因未查明，不能归因源码 | 保留 B 版退出码 -1 和未完成日志，不作源码测试结论；独立 Python 3.13.13 完整后端通过后，按 Jovi 单独授权重绑定本机虚拟环境。python/pythonw 及原生入口 73 项通过，未触发任务 | 跑完整测试前同时校验解释器、`encodings` 实际路径、依赖及共享计划任务引用；原配置可字节恢复，但恢复原故障状态不等于健康回退 |
| 2026-11-28 | 浏览器用例全部无法启动 | Playwright 默认 headless shell 可执行文件不存在，不是页面断言失败 | 保存原失败报告，显式使用已安装 Chrome；Firefox/WebKit 下载到获准工具下载目录后独立复验 | 不能把 `executablePath()` 返回的预期路径当成已安装；先验证可执行文件存在 |
| 2026-11-28 | Edge 验收提示 18085 服务端口已占用 | 与 Chrome 响应式用例并行，共用固定服务端口 | 不终止未知进程、不复用现有服务；待上一组结束后串行重跑各浏览器，保留初次失败记录 | 共享端口、数据库或输出目录的验证包不能并行 |
| 2026-11-28 | 单独注册 18:00 仍可能建／发送其他槽，过期积压可能阻断结算通知 | 所选槽未传到 CLI／队列；发送前无效项占用了每轮四次调用额度 | `--slots` 贯穿注册器、CLI 和队列消费；锁内记录无效项审计后继续选取有效项，保留四次真实尝试上限。新增反例先失败，专项 60 项通过 | 验证任务定义到实际消费的完整入口、旧积压、槽过滤、17:40 同批绑定及重入去重；不能由此推断线上未送达原因 |
| 2026-11-28 | 项目 Hub 上报无法取得 revision | 本地连接返回 WinError 10061，服务状态未证实 | 本轮未成功上报；按契约停止自动重试，在回执保留待补项 | 不伪造 revision、event 或已上报状态，连通恢复后人工对账再提交新事件 |
| 2026-11-27 | 移动弱网问题的发布候选复验结案 | 轻量矩阵、压缩和图表按需加载上线前需要固定提交重测 | `63a5d17` 本地后端全量通过，GitHub 四组检查和生产镜像冒烟通过；本地两页实际弱网阈值通过。正式生产验收待完成 | 将测试结果绑定到提交、源码树和镜像收据，按自然档另验实际运行 |
| 2026-11-27 | 发布前移动弱网复验中，总览首屏过慢，切换图表曾超过交互阈值 | 总览重复传输包含详情证据的整行快照。首屏还提前载入未打开的图表模块，切换大图时重复调用尺寸计算 | 页面显式使用同批轻量矩阵。共享行情和静态资源按请求协商压缩，图表按需载入并由尺寸观察器更新。正在复验 | 保存同版 Lighthouse、交互事件和浏览器用例结果，记录网络及 CPU 设置 |
| 2026-11-27 | 轻量矩阵测试的收盘日期与夹具不符 | 请求未固定测试构造的快照，取到了引导过程生成的更晚快照 | 全量、轻量和详情都显式使用同一快照 ID。专项断言通过 | 同批对账先固定快照或批次 ID |
| 2026-11-27 | PR #72 的浏览器冒烟 7 项定位失败，登录复验另有 1 项失败 | 测试仍把嵌入版当作默认视图，直接在默认设置页或个人中心查找已移到页签下的控件 | 从实际默认视图及「原版嵌入视图」「数据与设备」「AI 模型服务」「系统管理」入口继续原断言。本地冒烟 44 项、登录 6 项、响应式 18 项通过 | 前端布局调整需同步复验所有浏览器配置，覆盖真实默认页和显式入口 |
| 2026-11-26 | 行情 SDK 的超时计时晚于进程启动，策略邮件的残缺闸门或字符串 `false` 可进入渲染 | 进程启动后仍给满额等待时间，渲染入口按已出现字段和真值判断 | 将启动计入总预算，超期直接回收。正式策略档将缺项和非布尔结果判未就绪，收盘复核拒绝损坏或空的闸门报告 | 专项 113 项通过，全量 3113 通过、25 跳过。源文件和 JUnit 收据绑定到同一候选树 |
| 2026-11-26 | 全量 3124 项中，数据访问子进程硬超时用例失败 | 全量中耗时 5.47 秒，超过 5 秒断言。未改动基底与候选单跑均通过，长跑时超出预算的原因待核 | 保存全量及两个单跑收据，保留阈值和全量门禁 | 在全量环境复验耗时与子进程回收，单跑结果单列 |
| 2026-11-26 | 全天 12 档未产包，其中 15 次基底校验失败 | `e5e2df0` 把基底生成校验时钟固定为运行开始时间，晚于开跑的正常 bars 完成时刻被拒绝 | 本地复验 `29fe6e3`，用完成时刻校验并检查运行锁定的结算交易日，跨结算边界或清单日期错配时拒绝落盘。生产采用待核 | 在发布前用可控时钟覆盖完成延迟、跨结算边界和日期错配 |
| 2026-11-26 | 15:15、16:10、16:40 六次尝试必需 bars 失败或仅部分完成 | 同运行 ID 的行情审计表明 AkShare 仅价格口径未验证，Sina 标记不支持，腾讯回退多次缺目标交易日 | 保留覆盖门槛，等待可验证的当日完整数据或获批数据源后复验 | 将行情覆盖、基底校验和网站受理分别记账 |
| 2026-11-26 | 邮件渲染中的威科夫、道氏和 ATR 列显示占位 | slim 未输出 `structure_v1`，CLI 也未读取 sidecar 文件 | 本地抽取器恢复同批结构字段，sidecar 必须匹配代码与观察日。Grok 路径采用待核 | 在真实 CLI 到 HTML 的合成链路中覆盖三列及错日 sidecar |
| 2026-11-25 | 全量测试中的 SMTP 配置、AI 合成密钥和本机启动夹具报仓外路径要求 | pytest 基础临时目录放在项目 `.local` 下，触发私有文件的 Git 目录保护 | 将测试的 `TEMP`、`TMP`、`--basetemp` 改到获准的非 Git 工具子目录 | 验证前核对夹具要求和临时目录祖先 |
| 2026-11-25 | `test_file_lease_is_cross_process_and_not_released_before_commit` 的子进程超过 10 秒 | 首轮运行超过用例自己的时限，单独复验未重现，原因未证实 | 保留首轮失败记录，单独复验该用例后再评估整套结果 | 子进程超时先记录现场和复验结果，再决定是否属于持久问题 |
| 2026-11-25 | `test_signed_client_real_user_round_trip_and_revocation` 在分组复验返回 422 | 同一用例在首轮全量和独立运行均通过，触发条件未证实 | 保留分组失败收据，单独复验 Bridge 测试文件，8 项通过、1 项平台跳过 | 记录分组与独立运行的结果，保留原测试断言 |
| 2026-11-14 | Windows 全量 pytest 两处预存失败：`test_structure_weight_replay` 多用例（代码抛 `frozen_formula_source_changed_review_required`，测试期望 `source_code_identity_mismatch`）、`test_historical_archive[symlink]` | 前者高度疑似 CRLF 检出改变冻结公式文件哈希（CI ubuntu 绿、Windows 挂）；后者为 Windows 符号链接权限。均已在 main `1c0fd6d` 上复现 = 预存，非新改动引入 | 未改（语义裁决留 structure 负责人）；部署判读按"CI 绿 + Windows 环境类"放行并记录 | Windows 涉及文件哈希/符号链接的测试失败先与 main 对照定性，再决定是否阻断 |
| 2026-11-08 | 沙盘演练起 API 失败：`生产环境必须配置已存在的 OCR_TRANSIENT_ROOT`，随后 `local_paddle 必须配置已存在的 OCR_LOCAL_MODEL_DIR` | `APP_ENV=production` 时配置校验要求 OCR 相关目录存在且私有；生产编排靠 tmpfs 与挂载满足 | 演练时补 tmpfs `/var/lib/china-fund-decision/ocr-transient` + `OCR_TRANSIENT_ROOT`，并显式 `OCR_MODE=disabled`（生产规格本就完整） | 本地演练若用 `APP_ENV=production`，必须一并带上生产的 OCR 环境变量与 tmpfs，否则会误判镜像有问题 |
| 2026-11-07 | docs 重组后 `test_password_auth::test_deployment_handoffs…` 失败 | 该测试断言 6 份部署文档存在且含认证标记，其中 2 份 V070 文档在删除清单内；引用扫描输出被截断漏检 | 测试文档清单改为 4 份活文档（ALIYUN 移至 docs/guides/，已验证全部承载 6 个标记） | 引用扫描不得截断输出；删除文档前对 `backend/tests` 全量 grep 文件名 |
| 2026-11-07 | ✅已修复：下行 PR63 timeout 守卫回归 | — | 守卫已改为 `not kwargs.get('timeout')` 并合入 main（fix/bounded-tencent-timeout-20261107）；`test_tencent_history_freshness` 恢复通过 | 同下 |
| 2026-11-07 | 拉取 PR #63 后 `test_tencent_history_freshness` 失败（timeout 记录为 None） | akshare 1.18.94 的 `stock_zh_a_hist_tx` 内部总是显式传 `timeout=None`，而 `_BoundedTencentRequests` 的注入守卫 `'timeout' not in kwargs` 只判断键存在，导致传输层超时没注入 | 守卫改为 `not kwargs.get('timeout')`（None 视为未设置；调用者显式正值保留）——待修复 | 传输层改动后必须跑全量 pytest；注意 `akshare>=1.17.0` 无上界，函数行为随版本漂移 |
| 2026-11-07 | pytest 直接收集失败 `ModuleNotFoundError: No module named 'sqlalchemy'` | 用了系统 Python 而不是项目 `.venv` | 统一用 `.venv/Scripts/python.exe -m pytest` | 见第一部分步骤 0 |
| 2026-11-07 | 研究库 `daily_bars` 出现 ±50%~+221% 单日"收益"（512480/512200/516160/513100 等 11 只） | 份额拆分/合并未复权，provider 的 `close/pre_close/pct_change` 都带伪影 | 分析侧按交易所涨跌幅界限确定性剔除（非跨境 ±20.5%、QDII ±30%），不修复猜测；接入侧建议加价格界限校验+拆分因子修复 | 数据摄入管道加界限校验；口径冲突按 AGENTS.md 停止信号 |
| 2026-11-06 | codex-project-hub 上报连接拒绝（WinError 10061） | Hub 服务未运行 | 保留 pending JSON，停止自动重试，人工恢复后再报（契约要求） | 收尾时先探活再批量上报 |
| 2026-10-25 | 周末网站空白事件 | 周末无结算数据触发 board-only 临时路径 | 见 `docs/audits/INCIDENT_20261025_WEEKEND_BLANK_SITE.md`；缺口问题仍 OPEN | 周末空窗缺口修复前排期 |
| 2026-09-02 | 镜像启动时报 `ModuleNotFoundError: argon2` | Docker 构建上下文带入旧的本地 `.egg-info`，setuptools 复用了缺少依赖的元数据 | 提交 `0d5f7e4` 排除构建上下文中的 `.egg-info`，重建镜像并增加容器启动冒烟检查 | 修改依赖后同时检查镜像构建和临时容器启动 |

## 三、本文件维护规则

- 错误表**只追加不删改**历史行；撤销某条结论时新加一行说明。
- 新增必执行步骤时同步更新 AGENTS.md（如有冲突以 AGENTS.md 为准）。
- 步骤全部通过才允许提交；跳过的步骤必须在提交说明里写明原因。

## 2026-11-27 自然档预检

- 正式策略邮件从 Grok Bot 的 ETF Bot 例程运行，Box 为 Bot 云电脑。11:40 正式例程因 G7 桌面连接失败，只发送了未就绪通知。午后打开现有 Grok Bot 客户端，读回本机在线，等待下一自然档核实恢复。脚本发布前须在同一云电脑确认当前文件校验值、备份与例程引用。
- 项目 Hub 当前版本查询返回 WinError 10061。没有取得新事件模板，暂停自动重试。自然档证据留在项目任务记录。
