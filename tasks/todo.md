# 2026-12-26 发布边界与时效复核（ETF-20261226-04）

本轮在同一交付候选中复核独立审查发现的实质风险。保留首次合格受理、研究口径、单一生产者、已有数据和服务状态。

- [x] 用可变输入、同元数据异内容、回收前替换、时钟回拨复现并验证缓存安全。涉及展示存储、加载与过期状态测试。
- [x] 验证三角色实际登记、重名变量、额外实例、第二次读回和计划绑定，补齐命令与登记表负例。涉及两个只读工具、演练手册与测试。
- [x] 复核单包双侧硬限、分块超时和重复回执中断。涉及上传与接收、调度和落盘证据，先写回归再改调用方。
- [ ] 以最后提交重验工作树、同提交 CI、回退、时效与实际采用条件。正式操作另作判断。因子和 60 日覆盖验证独立留在本机，不混入展示端改动。

## 本轮复核

复现缓存与交付边界，修复后 163 项专项通过。断网三轮切换与回退通过。全量与同提交 CI 跟随最终候选记录，正式发布独立验收。见[变更记录](../docs/变更记录/ETF-20261226-04.md)。

# 2026-12-26 本地计算与云端轻量交付（ETF-20261226-03）

基线 `59cc2aa`。目标是减少纯展示实例的常驻和收包开销，同时保留真实身份核验、完整图表、账户隔离、后台心跳和回退能力。本机保留行情、指标、策略与原始回执，公开变更不含私人数据和服务器证据。

- [x] 对照禁用调度、展示后台、登录与读包的实际调用链。先用冷启动和连续收包复现，验证按需加载、内存峰值和故障恢复。普通运行模式不改变。
- [x] 比较真实归档的编码、传输体积、解码和受理。先写失败用例，保留旧客户端、分块、认证、请求上限、重放保护和严格首次受理口径。离线同包读回与负例通过后才能给出上线建议。
- [x] 比较本地、镜像、网站挂载的身份登记与预期来源。验证历史身份可回退、缺失和错配拒绝、切换不覆盖旧任务，保留 34/34 真实日线和人工批准要求。
- [x] 核对应用与测试的源码摘要，完成专项、全量、编译、界面、传输和隔离回退验证。
- [ ] 按最终提交逐项核对独立复核和 CI，结果随 PR 留存。正式发布仍须通过主机容量、时钟、恢复、生产身份、制品及真实交付验收。

## 本轮复核

后端 3718 项通过，25 项跳过。静态脚本 45 项、工作台 381 项通过。覆盖展示端冷启动、滚动缓存、传输边界、三角色身份切换和回退。隔离回放仍有尾盘样本超过时限。未将仿真计为真实交易日，未改正式服务和生产任务。过程见 [运维记录](../OPERATIONS.md) 与 [变更记录](../docs/变更记录/ETF-20261226-03.md)。

# 2026-12-26 决策复算与交付核验（ETF-20261226-01）

本轮验收追加项见 ETF-20261226-02。冷启动时没有同配置前日指标，原展示包与重放等级可能不一致。两项共同完成后才能评估交付。

- [x] 固定主干、登记产包版本与研究配置，分开核对日线、研究分数、五档、交付时效。
- [x] 按交易日和上市覆盖审查缺口、字段、单位和价格基准，核查第二源与停牌证据。保留原始输入，缺证据只标未知。
- [x] 先写失败测试，再补本地只读复核入口。复用已受理包、现有研究价格转换、指标及等级算法。公开测试仅用合成数据。
- [x] 冻结方向、窗口与成本，在本地复算并按时间前推验证，反查未来泄漏、假信号及买卖冲突。对比基线与候选，保留不确定性。
- [x] 将同代码、同交易日、同批次的五档与图表强度分歧显示在详情页。先写组件回归，再修改展示。保持既有算法、历史标签与受限价基。
- [x] 复验本地持久化、脱敏投影、网站受理与展示、过期拒绝和去重。复查容量与时钟，区分自然任务和隔离结果。
- [x] 补查全量测试触发的跨年问题。收盘复核、行情对照与价位结构共用同一 XSHG 日历。按上交所通知校验 2027 年市场日期，不改交易日门控规则。T+1 和 T+5 独立验证，未知日期不越过、不填价。覆盖已知假期、跨年、未知边界、缺价和已有观测。
- [x] 运行专项、全量、编译、静态检查及独立评审。差异、失败和回退方式见变更记录与操作手册。禁止自动调参或以离线结果放行生产。

**复核**　[变更与验收](../docs/变更记录/ETF-20261226-01.md)。第一项完整回归通过 3,675 项，跳过 25 项。前端通过 381 项。前日比较的额外回放单列，未放行生产。

## ETF-20261226-02 收盘前日比较

- [x] 在隔离库内用不含昨日指标的日线重放，定位前一日缺失与未确认下穿。不得篡改旧版快照或认可其他配置的指标。
- [x] 做有前日、无前日、异配置和中断情形的对照，先写回归。查阅指标服务、前日读取、信号分级、稳定性、决策看板及导出合同。
- [x] 只在指标服务按已确认的相邻交易日生成有限、可追溯的前日比较输入。下游共用校验后的已存结果，不能绕开时间、复权或身份校验。无效时停用缺乏依据的方向判断。
- [x] 固定计算版本和证据，验同一组输入有无昨日缓存的差异、时间泄漏、断档及损坏。专项、全量、独立复审及隔离上传复验。保持真实任务和线上数据不变。

**复核**　[变更与验收](../docs/变更记录/ETF-20261226-02.md)。Windows 最终全量回归通过 3,689 项，跳过 25 项，零失败、零错误。同版冲突、行情断档与跨拆分时停止分级。保留先前的正式登记和任务，后续采用须另行验收。

# 2026-12-24 本地邮件生产者身份核对（ETF-20261224-09）

- [x] 对照通知注册脚本、回执查询、生产者登记表、构建摘要与队列去重。固定产包候选，资源与时效证据仅留本机。
- [x] 先复现工作树版本与产包版本不一致，覆盖默认预览、投递、缺失登记、错误覆盖和成对参数。
- [x] 仅改通知入口的身份选择，保持时效、内容验证、日历、显式预览、SMTP 配置和幂等约束。
- [x] 复验通知、生产者登记与时槽。复核见[变更记录](docs/变更记录/ETF-20261224-09.md)。
- [ ] 以固定提交验证全量回归与远端检查。生产者切换和邮件实收另验。

# 2026-12-24 展示包连续发布验证（ETF-20261224-08，续同一云端候选）

- [x] 复现完整包连续切换时的峰值，核对分块接收、直接发布、指针恢复、缓存和配额测试。无配置、外部契约或导出改动。
- [x] 先测无回收、最少回收、损坏内容、受保护指针和单项缓存的解析峰值，再改读取与预算规划。
- [x] 稳定性验收要求三角色。撤回二服务配置，改为仅给展示 API 选择实测过的内存参数，保留调度容器、原开关和后台健康检查。
- [x] 同输入对比时间和驻留，复核异常文件及失败回退。详见[八轮对照和专项验证](../docs/变更记录/ETF-20261224-08.md)。
- [ ] 固定候选后核对全部后端用例、同 SHA CI 及主干制品隔离切换。

# 2026-12-24 展示 API 与小内存发布验证（ETF-20261224-07）

- [x] 核对第一批合并、时槽、展示包边界、现有启动依赖与部署配置。
- [x] 复现并隔离展示 API 启动时的研究导入，覆盖真实路由、鉴权、关停和非展示计算。
- [x] 验证可选的展示部署配置，保留真实 Worker 和已禁用调度的容器；在隔离 PG16 比较容量与查询。
- [x] 完成进程对比、数据库回退和独立复核，核对部署前置检查。
- [x] 4ca5ef8 全量 3633 项通过、25 项跳过。9 组隔离回放与基准业务指纹一致。
- [ ] 与连续发布优化一同核对最终 CI 与主干制品。
- [ ] 正式采用须通过资源、时钟、备份与维护窗口检查；生产结果单列。

**复核**　[专项、对照与回退](../docs/变更记录/ETF-20261224-07.md)。专项通过，资源节约只计隔离实测，部署凭证另存。

# 2026-12-24 云端展示进程按需加载（ETF-20261224-06）

- [x] 复现展示 Worker 与禁用调度器加载研究依赖，确认心跳、禁止研究写入、任务执行与时槽调用点。
- [x] 先测后改。推迟研究服务导入，保留真实心跳、任务保护、时槽和启用调度行为。
- [x] 隔离对比原版与候选的内存、启动、健康和调度，完成测试与复核。
- [x] #100 已合并，cc3e2d1 主干三项 CI 通过，隔离恢复已验。
- [ ] 正式切换与回退须另有实证。

**复核**　[测试与回退](../docs/变更记录/ETF-20261224-06.md)。冷启动、按时调度、后台心跳与证据包边界复验通过。隔离测量只支持候选评估，发布仍需单独验收。

# 2026-12-14 图文准备逐标来源（独立离线候选）

- [x] [ETF-20261214-02](../docs/变更记录/ETF-20261214-02.md)：同标的概览与详情来源不匹配、缺失、空白、带边空白或非字符串时均拒绝；12 例回归、专项 79 通过，离线全量 3577 通过、27 跳过、0 失败。各轮有交集，不能相加。
- [ ] 待独立复核。需要可核验的供应商时间契约和正式发送侧同批记录，不能根据本次合成测试推断降级原因，不补齐裸时间。

# 2026-12-14 14:30 报价时限（隔离候选）

- [x] [ETF-20261214-01](../docs/变更记录/ETF-20261214-01.md)：修复图文候选封装跨界误放行；合成分阶段与单槽预览回放新增 14 例，针对性 97 例通过，全量 3567 通过、25 跳过、0 失败。
- [ ] 取得 12 月 11 日同批脱敏时间线以定位真实慢段，核对正式端交接前复核与幂等证据。未接正式发信端，未部署，未补发。

# 2026-12-01 自然槽失败与日线覆盖诊断（独立候选）

2026-12-02 独立审阅续修（仅第二目录 etf-pipeline-final-20261201-07；原目录全量门继续运行，禁止并行写入）：

- [x] 确认唯一诊断调用位于核心写入/事件 flush 之后，TaskService 的正常入口与 bootstrap 复用该方法。
- [x] 先补真实存储查询异常、RuntimeError 资格异常、外层提交和核心错误不被吞掉的反例：2 失败/1 通过；额外核心事务丢失反例 1 失败。
- [x] 固定返回覆盖；仅在活动且可安全保存点隔离的事务内查询存储，失败回滚保存点并返回 null/unavailable；连接或核心事务已丢失则继续抛出。
- [x] 定向红→绿及最终静态检查，向父任务交回固定源码启动完整门：最终 6 模块 69 通过、0 跳过/失败/错误、退出 0，43.855 秒；编译、JS 语法及 diff 均退出 0。收据在第二目录 `.local/review-validation/`。

- [x] 核对 a0c2fc2 基底及生产者相关源码、TaskService 既有失败持久化；启用 ponytail full。
- [x] 先补服务调用、报价资格、新批次、修订冲突、外层提交失败及 dispatch/ledger 白名单红测：11 失败、退出 1；实现后 11 通过、退出 0。
- [x] 复用同一 on_task/run_id 写入固定阶段和原因；成功只在外层提交完成后报告。TaskService 仍自行保存唯一失败 TaskRun。
- [x] 运行定向回归、编译、JS 语法及 diff 检查，记录实际结果和下一切片。

首切片范围仅 fast 路径诊断及字段保留；不修改供应商、策略、守卫、调度、正式任务或数据库。下方另记父任务续授权的 full/日线观察切片。

复核：9 模块 201 项中 200 通过、1 跳过、退出 0；最终三模块（含 17 项新增）135 项中 134 通过、1 跳过、退出 0，52.928 秒。跳过原因为 Windows 无 symlink 权限。UTC/+08:00 等价时间、未知异常类型净化、随意/恶意诊断码拒绝均通过；编译、JS 语法和 diff 检查退出 0。收据位于 `.local/validation/`。尚未执行全量后端、CI、生产采用或自然槽验收；未提交、未访问供应商或账户。

父任务续授权的有界切片：

- [x] 确认日线 `coverage[].received_through` 是已验证返回批次，库内另有共享历史资格选择函数可复用；不得把裸最新日期标成合格。
- [x] full 路径同 run_id 固定阶段及独立 commit；服务/结算/闭市/捕获验证和回滚反例先红。
- [x] 单独增加返回批次/库内共享历史资格观察，原 coverage、状态、适配器、重试和信号门不变；混合复权、缺量额、旧批次与既存当日合格历史反例先红。
- [x] 定向回归与最终静态检查，补充实际证据和边界。

续修复核：固定最终源码的 12 模块为 262 项中 261 通过、1 跳过、0 失败/错误、退出 0，232.760 秒；含实际 TaskRun 持久化、unknown=null、原重试限制、闭市结算、fast/full 及源资格。v103 模块单独 33 通过。较早 19 模块组合为 369 通过/1 跳过/1 失败，未称全绿：比较用例依赖共享库内快照与墙钟顺序，原行情函数加较新合成快照可复现，未改该业务或测试掩盖失败。详见 OPERATIONS 及 `.local/validation/daily-final.xml`、`v103-isolated.xml`、`daily-regression.xml`、`comparison-base.xml`。最终编译、JS 语法、diff 均退出 0；完整后端、组合顺序风险、CI、生产/自然槽及大库性能尚未完成。

# 2026-11-29 本地 Gmail 封装与通知边界续修（执行中）

Jovi 最新澄清：不向 ETF Bot 发消息，允许直接修运行文件和自动发件设置；先采用其只读导出与 SHA256SUMS 作资料。本地修复已完成自动验收，接下来进入正式运行侧的备份、隔离验证和受控安装阶段。允许指定 Magpie API CLI 子代理；不补发、不用旧正式包、不另启并行发布者。工作区继续为本主目录与原分支，保留已有改动；ponytail full，先反例再最小实现。

- [x] 读取用户导出、哈希清单和本地镜像源；确认本机 renderer 与盒端 hash 不同，不冒充同版或覆盖回旧版。现有 18:00 本地逻辑仍以 17:40 结算绑定，正式 Bot 无相应绑定为业主提供的现场证据。
- [x] 圈定本轮调用链：本地研究 renderer 的 manifest／计划 PNG，Gmail 内容封装和独立离线 MIME，准备 CLI，通知 dispatch 的 cutoff／18:00，相关 fixture／测试及操作文档；不更改策略指标或前端。
- [x] 合成 Gmail 适配器先红；已按用户指定 API 启动器派出仅工具目录候选实现，固定模型 qiniu/deepseek/deepseek-v4.1-flash-1017，父代理审查与整合。
- [x] 正确 htmlBody／base64 附件对象／inline 与 CID 一一对应；空图、错图、未引用／重复 CID 及损坏 PNG 均阻断，离线 EML 逐部复核。
- [ ] 独立审阅后重新圈定：预检必须读取调用方明确指定的同批原包与 accepted 回执，复用已有完整性／回执校验并比对实际输入 SHA；本次随机 render-id 不从旧清单复制。缺依赖时本次身份不能取得 ready；报价时间覆盖全部行且必须带时区，CID 以实际 img/src 解析。补反例后再进入全量，原 82 项只记为审阅前专项。
- [x] 渲染阶段保存完整计划图／字节与 SHA，失败将当前槽标未就绪；准备入口核确切日期／槽／批次，自己生成本次ID和独占目录并验真实子进程成功，不发送邮件。
- [x] 截止前入队／实际发送时钟守卫，旧late阻断；维持accepted／ambiguous／明确拒绝及18:00→17:40语义，最终相关183项通过。
- [x] 合规专用层完成CZSC／DuckDB及PG依赖补验；不改生产依赖。
- [x] Windows3246通过／25跳过、Linux3249通过／22跳过，均退出0；基础平台互补及专项后3271／3271用例在适用环境通过。637共有文件完全一致，Linux额外10份研究文件同样冻结；13项静态、31个JS、11文档96链接通过。
- [x] 指定API DeepSeek Flash完成只读证据核验，父代理复跑并纠正摘要637→337数字误写；C2C当次连接失败未作远端审阅。
- [x] 按已有授权将候选按变更编号01／02提交到原分支；实际SHA以Git和工具交付回执为准。
- [ ] 同提交CI／合并／最终镜像与生产备份回退分别验。
- [ ] 不发Bot消息，直接定位正式运行文件／自动发件设置，备份原件和明确更新回退；真实依赖／同版合成验证通过后才安装，不重跑档位。
- [ ] 自然三档同批34/34、产包、网站、PNG／CID和真实邮件原件；17:40结算与18:00绑定／通知分开验，不补发、不用旧包。

新证据根 `E:\AI_Tools\Codex\tmp\etf-mail-api-20261129-01`；上一阶段完整 Linux 3155／22 跳过已通过，网页性能和浏览器证据仍保留，按受影响源变化决定复验。

# 2026-11-29 网页性能、无障碍与发布验收（历史进展，未放行）

工作区 `E:\project\ETF-Fund-Analysis`，分支 `修复/ETF-20261128-正式邮件验收`，基底 `3983186`。保留原有未提交改动；不补发、不用旧正式包、不触发自然档。按知识库 00／02 指南及 ponytail full 执行。

- [x] 剖析接口：保留完整指标、批次、配置和用户隔离；修复重复投影与计算，缓存仅保存不可变公共研究数据，鉴权逐请求执行。
- [x] 数据库模式同条件 30 VU：1,294 请求、零错误、P95 320.21ms；实际网站模式另验。
- [x] local_bundle 真实 ASGI 合同及 HTTP：34 只同 generation，错代／错时间拒绝、私有不缓存；同条件 30 VU 1,294 请求、零错误、P95 139.69ms。夹具为合成，不能代替正式行情。
- [x] 修复筛选组状态、可访问名称、Space／Enter、表头、对比度、焦点与 favicon；前端完整最新 final6 为 323 项通过。
- [x] 同版移动冷缓存三次 TBT 185.092／84.582／71.457ms，LCP 1468.836／1365.626／1360.601ms、CLS 全 0、无障碍全 100；12 次真实触控 INP 80ms；30 VU API P95 229.78ms、零错误。原网络／CPU 设置、阈值和完整测量路径未放宽。
- [x] 修复深书签前方延迟布局展开的真实时序；四引擎主流程与账号 final5 共 224 项、响应式 final6 共 72 项，合计 296 通过。首轮因离屏卡断言前缺真实滚动而失败，保留原断言并补视口／加载状态检查，不提高超时。
- [x] 修复旧研究 trade_score 缺值填中性和历史 ATR 未来范围；完整输入权重／阈值保持，补身份／口径与前缀不变反例。58 项专项、类型检查和独立复核通过。
- [x] PostgreSQL 16 空库迁移、实际容器 API、合成库备份恢复及响应字节比对通过；只清理本轮带标签资源。此镜像前端早于最终候选，不能当发布镜像。
- [x] 后端全量 final4：3177 收集，3152 通过／25 跳过、0 失败、退出 0；629 份后端源码／测试前后一致。独立只读复核未发现可证 P1/P2。
- [x] 正式身份只读核实：`aliyun-etf`、`etf-deploy-e542273`、三服务同镜像 `8e69b308…`，声明 `29fe6e3`／`local_bundle`；两栈 scheduler 标志均 false。实际 247 份源码三服务一致，244 份与声明提交字节相同，另 3 份差异均已核；当前候选保留异常处理与只落已结算日线保护。
- [x] 最终 Dockerfile 构建成功：`13cd29a8…`，772 份受验文件前后一致，基底 `3983186` 不是候选提交身份；43 资源字节相同，迁移／HTTP／合成恢复、同代 34/34 local_bundle、非 root／许可／gzip 及资源清理通过，父进程独立复核。
- [ ] Linux Python 3.12 完整回归：以最终镜像为基底，仅测试层添加工具，源与数据隔离、禁网运行、前后哈希／JUnit／退出码齐备；不把 Windows 完整测试替代实际部署运行时。
- [ ] 固定最终源码及镜像、完整检查、回滚资产与当前部署配置；全部放行条件满足后才提交、合并、部署。
- [ ] 正式 Box 的实例／发送实现／回退、同批 PNG-CID／发送前 MIME／Gmail 原件，以及 17:40 结算、18:00 通知分别验收；本人手机 Safari／微信仍须真实设备证据。
- [ ] 16:12 更新：原 Grok Bot 云电脑已连接并取得桌面控制；转入同一 ETF 发送文件的只读定位，再决定最小候选和合成验证。不得使用界面返回的临时访问 URL／令牌访问未授权接口，不向 Bot 发消息、不触发例程或发信。Linux 全量仍在运行，已见一项失败，待真实回执定位。

证据根：`E:\AI_Tools\Codex\tmp\etf-perf-20261129-01`。ChatGPT 项目连接校验失败，未用于执行；GLM Flash 仅作无工具方案审阅，DeepSeek Flash HTTP 401 的失败结果未采用。Hub revision 连接拒绝，未伪造上报成功。正式容器、例程、数据库和计划任务尚未改动。原生 Grok Bot 已找到，ETF Bot 可见三个正式槽和周六检索；编辑只预填聊天草稿，已清空未发送。电脑视图显示连接中，尚未取得原发件源码；18:00 未列于该 Bot 的四项列表，不能据此断言其他平台没有。

## 本轮文档与编译产物整理（历史记录）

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

## 2026-11-26 ETF 故障恢复

- [x] 对账正式档位、必需任务、产包与网站受理回执。
- [x] 用合成时钟复验生产者候选及结算边界。
- [x] 复现邮件 slim 遗漏，恢复结构字段，核对渲染入口并拒绝异日 sidecar。
- [x] 分别记录 17:40 结算、18:00 通知、部署身份和证据缺口。
- [x] 收齐候选全量离线回归结果。
- [ ] 全量门禁通过后提交并走独立评审。
- [ ] 恢复目标日行情覆盖，绑定生产者、接收端和发件器版本。
- [ ] 验收同档正式产包、网站受理与读回、PNG/CID、发送前 MIME 和邮箱回执。

### 复核

- 11 月 26 日账本共 12 档、21 次尝试，运行版本均为 `e5e2df0`。15 次基底校验失败，6 次必需的 `refresh_bars` 失败或部分完成。当天零导出、零网站受理回执。最新留存受理为 11 月 25 日 11:40，序列 `1795578389889`。
- 产包用同一个合成时钟在 `e5e2df0` 复现失败，在 `29fe6e3` 验证通过。跨 15:15 或清单交易日错配会拒绝写入。邮件修复已写回项目，三列渲染和异日 sidecar 阻断已通过回归。测试与候选差异在项目内的 `.delivery-validation/etf-incident-20261126-29fe6e3/`。
- 候选 83 项通过，主项目邮件回归 8 项通过，Python 编译和 JS 语法检查通过。合成邮件实际渲染 4 张 PNG，与 4 个 HTML CID 和 4 个本地 MIME 图片一一对应。正式发件器的预发送 MIME 和 Gmail 原件仍缺。
- 候选全量回归 3098 通过、25 跳过、1 失败，退出码 1。硬超时测试在全量耗时 5.47 秒，超过 5 秒断言，候选和未改动的 `29fe6e3` 单跑均通过。全量门禁待通过。Hub 读取 revision 被拒绝连接，未取得上报版本。
- 17:40 两次尝试的 bars 均完成 34/34，随后基底校验失败。18:00 预览验证只接同日 17:40 的完整受理包，错槽和错日只生成未就绪状态，重复触发无新通知。正式通知启用和投递仍缺回执。Grok Bot 会话状态缺正式基线。
- 本地运行目录检出 `29fe6e3`。正式计划任务、接收端容器和 Grok 发件器的已加载版本待核。尚缺 `39e9370` 提交对象。生产恢复验收待签发。
- 邮件变更记录见 [ETF-20261126-01](../docs/变更记录/ETF-20261126-01.md)。

### 后续发布与正式验收

- [x] Jovi 已授权按同版全量通过、具备回滚和下一自然档验收的条件部署。
- [x] 核 Windows 排程与网站接收端当前绑定。排程及生产者目录均为 `29fe6e3`，网站接收容器配置的生产者版本同为 `29fe6e3`，接收镜像为 `deploy-e542273`。
- [ ] 取 jjdot 的原始 Git 对象 `39e9370fdc34bc368df8f91d732b6d150f3eff90`，在项目内复核父提交和全量测试。
- [x] 查既有备用行情入口及目标日样本，复验缺数据时拒绝发布。
- [ ] 复验各自然档全部标的的当日覆盖。东财样本请求失败，腾讯两个公开样本盘后有目标日日线和量额，FTShare 探测限流。
- [x] 备份并校验排程、账本、研究库和网站数据库。现用接收镜像保留。
- [ ] 切换并核生产者与接收端版本一致。
- [ ] 核下一自然 11:40 同批行情、产包、网站受理和邮件；独立验收 17:40 结算和 18:00 通知。

### 发布准备复核

- Windows 排程仍为 Ready，下一触发为北京时间 2026-11-27 11:38:38。网站健康接口实测 200，三个运行容器接收版本一致。jjdot 已读私聊，当前仓库和网站宿主 Git 均尚无该提交对象。
- 行情覆盖和重试回归 39 项通过。现场样本确认腾讯的目标日数据后来可取，正式全量覆盖和时点须按自然档复核。
- 本机备份见 `.delivery-validation/release-20261126-20261126-221308/`，排程 XML 已读回核对，两份 SQLite 已通过 quick_check 和 SHA-256。网站 PostgreSQL 备份位于 `/opt/china-fund-decision/backups/etf-release-20261126-HUKksX/pre-cutover.dump`，约 444 MB，TOC 463 项，SHA-256 校验通过。
- 生产部署待原始对象及同版全量门禁。本轮 Hub 仍拒绝连接，未上报。

### 本轮修复和复验范围

- [x] 复现并修复邮件闸门缺项和类型错误，正式策略档需要 G1–G7 明确通过。
- [x] 把行情 SDK 子进程启动计入超时预算，真实 Windows 进程回收断言保持并通过专项测试。
- [ ] 合并已验证的邮件、行情 SDK 和产包修复，固定候选来源后执行同版全量门禁。
- [ ] 对齐发布的生产者、网站接收版本和发件器，再按自然档独立验收。

现候选树为 `dce5eee5ea0e50e3f7c6c4e33438a2cf33357ac8`，基底 `29fe6e3`。第一次全量因独立审阅发现收盘复核的损坏闸门文件可能被误判通过而中断。复审确认后，专项 113 项通过，Python 编译和 JS 语法检查通过。新候选全量退出 0，3113 通过、25 跳过，超时回收用例在全量耗时 0.281 秒。源文件哈希、差异和全量收据在 `.delivery-validation/etf-release-20261126-rc2/`。

独立审阅发现腾讯调用的另一种位置参数兼容风险。正式排程对应 Python 环境中已安装的 AKShare 使用 `params=` 关键字，走现有目标日缓存刷新和有界重试路径。目标日日线和完整量额仍需当档验证，覆盖门槛保留。

已按完整 SHA 向官方 Git 仓取 `39e9370`，返回无该对象。jjdot 已读两次请求，当前未见交接回复。待原件或替代基底授权。Hub 新阶段读取 revision 仍拒绝连接。

### 正式发布候选

- [x] Jovi 已授权使用基于现行生产 `29fe6e3` 的独立修复。
- [x] 固定独立 Git 提交并复验精确提交的全量、编译、语法与邮件合成链。
- [x] 推送短期分支并创建 PR。
- [ ] 收齐 GitHub CI 与独立 PR 审阅，确认正式邮件运行目录的更新和回滚入口。
- [ ] 核对回滚文件和现有配置，按已授权窗口切换。
- [ ] 核对下一自然档的行情、网站受理、同批邮件，并分别核 17:40 和 18:00。

发布提交 `a9c0abe0425dece1bc8eeeffcf3b00b3c1612e30` 已推送，使用 [PR #72](https://github.com/Jovifei/ETF-Fund-Analysis/pull/72) 审阅。精确提交验证为 3113 项通过、25 项跳过、零失败和退出码 0。专项 113 项通过，Python 编译、JS 语法、4 张 PNG/CID/本地 MIME、两份邮件脚本的提交绑定及打包校验均通过。正式 Box 运行目录更新与回滚入口待确认。发送任务不做手工补寄。网站 Compose 的现行服务配置哈希与三只容器一致。当前身份登记须等新提交在自然档产生合格批次。本轮 Hub 仍拒绝连接。

### 浏览器门禁复验

- [x] 在 PR 的合并基线上复现旧界面定位，修正浏览器测试实际入口，保留原业务断言。
- [x] Vite 构建、类型检查、前端单测 270 项、浏览器冒烟 44 项、登录 6 项和响应式 18 项均通过。
- [x] 按独立复核意见恢复个人中心的原验证入口，登录全套 6 项通过。
- [x] 预览 Windows 排程切换，候选路径和提交替换可逆，其余动作参数逐字还原。实机排程仍为 Ready，现场保持两条触发器。
- [ ] 收齐 GitHub 对 PR 新头及主干合并结果的检查与独立评审。

浏览器修复提交为 `bae21328ef36b613dff289b7a7df2cc7c6da7d9f`，基于合并提交 `85e25fe`。登录测试复核提交 `0f4bbb2fd519f5e8e6e379c6798a7c498c8d7dc9` 已推送到同一 PR。Windows 生产者候选仍用已独立复验的 `a9c0abe`，邮件采用同一候选的两份脚本打包。当前正式 11:40 首档计划于北京时间 2026-11-27 11:38:38 触发。验收须分别登记当日 34/34 行情与同批包、网站受理和读回、PNG/CID/正式 MIME 与 Gmail 送达，并单列 17:40 结算和 18:00 通知。

### 按 Obsidian 指南补验发布前门禁

- [x] 核 PR `0f4bbb2` 四组 CI 全绿。构建取 GitHub 合并提交 `f128f9e`，与 PR 头的源文件树一致。
- [x] 现网只读验证 HTTP 跳转、TLS 和关键安全响应头。Edge 44 项，Firefox 和 WebKit 引擎各 12 项通过。
- [x] 隔离弱网复现首屏超标。总览约 39.77 秒，详情约 4.36 秒。总览接口返回约 7 MB，含两份整行数据和详情专用 K 线及支撑压力证据。
- [x] 为矩阵轻量读取和静态压缩先写失败回归。修复后专项验证普通接口、历史收盘和 Range。
- [x] 本地使用实际网络限速与 4 倍 CPU 降速复验 LCP、CLS 和交互，总览与详情均达到指南阈值。
- [x] 性能候选通过类型检查和构建、Vitest 270 项、Chrome 全套 68 项，Edge、Firefox、WebKit 各通过 16 项核心流程。
- [x] 性能候选后端全量退出 0，3115 项通过、27 项跳过、零失败。
- [x] 性能候选新一轮远端四组检查均通过，包含生产镜像构建、隔离冒烟和产物导出。
- [ ] 确认正式发件器入口、同批合格自然行情和回滚条件后安装。

gzip 后合成矩阵传输约 42 KB。默认完整响应和按批详情仍提供原字段。一次实际施加弱网和 4 倍 CPU 降速的本地复验中，总览及详情 LCP 都约 1.45 秒，CLS 分别为 0.084 和 0。该次详情交互样本为 208 毫秒，超过指南 200 毫秒门槛。优化图表重复尺寸计算后继续复验。

移除图表进入／退出大窗的重复尺寸计算后，同样施加 150 毫秒延迟、1.6 Mbps 下载与 4 倍 CPU 降速。总览 LCP 1.51 秒、CLS 0、最长交互 32 毫秒，详情 LCP 1.30 秒、CLS 0.039、最长交互 144 毫秒。收据在 `.delivery-validation/etf-release-20261126-ci/web-performance-0f4bbb2-r9/`。本地全量 `web-release-verification/backend-full.xml`，同目录保留受测差异及退出码。

本地性能提交 `63a5d1761e7071108ffd5114e0fe99f23a6dc2a9` 已推送到 [PR #72](https://github.com/Jovifei/ETF-Fund-Analysis/pull/72)，源码树 `71e21905330c5792f4d1303845b7f41a39ca730a`。提交前已核受测差异字节一致。新头的 `ci`、`workspace-ci`、`audit-platforms`、`postdeploy-ci` 已触发。生产排程最近读回仍是 `29fe6e3`、Ready，回滚 XML 校验一致。

干净提交 `63a5d17` 用相同的实际弱网配置复测，LCP 为总览 1.73 秒、详情 1.41 秒。两页 CLS 为 0，交互样本分别为 32 和 192 毫秒。收据在 `.delivery-validation/etf-release-20261126-ci/web-performance-0f4bbb2-commit-63a5d17/`。

GitHub 四组检查对 `63a5d17` 全部通过。CI 实际检出 GitHub 合并提交 `5e11caf5e1ff35c8f4067f995dfb476c11fcc2c9`，其源码树与本地一致。[镜像构建、冒烟和产物](https://github.com/Jovifei/ETF-Fund-Analysis/actions/runs/45870220741) 均通过，产物 ZIP 的 SHA-256 为 `1e661c28ebf234adbd7381dcc5d5f1b00ea0a3d4ef62a5d6e890064f8465ff96`。

生产待放行。正式 Box 发件器的更新和回滚入口仍待确认，下一自然档要核同交易日新候选的合格行情并按流程登记生产者身份。11:40 同批产包、网站受理和读回、正式 MIME 和邮箱原件均待验。17:40 结算与 18:00 通知分别验收。Safari 及微信内置浏览器仅有相邻引擎覆盖，真机流程待核。

## 2026-11-27 自然档与正式发件器验收

- [x] 只读核对正式 Windows 计划、当前产包引用和网站接收容器。
- [x] 对照签字 Word 原件和交接记录，确认 ETF Bot 父例程发送、Box 渲染。验证 Gmail 只读查询。
- [x] 在项目内以两个固定源码版本演练两份渲染脚本的更新、校验失败时拒绝切换、回滚。
- [ ] 核对正式 11:40 例程与 Box 实例的绑定、现场脚本校验值、升级和回滚入口。
- [ ] 11:40 自然首档，以同一批次核实 34/34 合格行情、产包、网站受理和读回、G1–G7、PNG/CID、实际发送前 MIME、Gmail 原件。
- [ ] 17:40 结算，以当日 settled 会话核实 34/34、结算包和网站受理。
- [ ] 18:00 通知，分别核实正式机制是否启用，以及是否从当天 17:40 同批实际送达。
- [ ] 对照发布测试、生产者登记和回滚证据，确定安装是否满足条件。

本轮仅观测自然运行。11:40 首档的 Windows 预定触发为北京时间 11:38:38。Gmail 例程观察包含自然延迟，使用当日日期及正式槽，并以批次身份关联。部署实机的计算入口与网站接收器当前绑定生产者 `29fe6e3520d83cbd9a2b33e71cd86e21c16ef550`。签字 Word 原件 `06 ETF.docx` 的 SHA-256 为 `091aa25c779a6294e31393f67163c3e1cec858571360decd3104d04d332233e6`。当前 Box 管理绑定待补，计划内不补发、不使用旧包、不改自然调度。

08:52 预检。网站接收容器运行中，读回的默认指针仍生成于 11 月 25 日 11:45:55，今天交易档尚未触发。离线升级和回滚逐字校验了来自两个固定提交的两份渲染脚本，缺文件和文件哈希偏差都阻断了切换，回滚读回与基线一致。证据在 `.delivery-validation/etf-natural-20261127/mail-rehearsal/receipt.json`。账本观察器以 SQLite `mode=ro` 和 `query_only` 运行，按指定交易日和档位关联。Gmail 原件 CID 检查的合成用例覆盖匹配、缺图、空图、重复 Content-ID 和错误批次序号。待从正式 Bot 例程确认 Box 实例绑定、现场文件哈希和管理入口后，才有现场更新与回滚证据。

Jovi 已授权自行选择管理者。本轮由 Codex 管版本和回滚，沿用同一正式发信入口。Grok Bot 官方管理路径为 Bot 详情 → Routines → 对应例程。该产品的 Bot 共用账号下的持久云电脑。本机当前没有可打开的 Grok Bot 窗口或应用项，项目历史记录与官方管理路径可用于定位，正式例程的当前实例、文件版本和连接器类型仍待读取。现场回滚须先保存现行脚本及例程引用，再使用已验证的两个文件校验值切换版本，失败恢复保存的引用和文件。保留旧链路的停用与新链路启用证据，才能进行单发件器切换。参考 [Grok Bot 例程管理](https://docs.x.ai/grok-bot/skills-routines-and-automations) 和 [云电脑说明](https://docs.x.ai/grok-bot/computer-and-apps)。

### 11:40 首档

- 11:40:03 认领 attempt `a1f5feea40484839b7f9c166e8975187`，运行 `29fe6e3`。快速基底校验失败后同一 attempt 转全量。检查时基底仍为 11 月 25 日、旧生产者身份，无法作为当前快速基底。
- 同一次自然运行中，当日午间行情 run `22a44632301846d1a1f0e600a7433b9a` 实取、入库及覆盖均为 34/34。包内 34 条来源同日、时间戳核验且非 mock，详情诚实标注午休时段的非实时观察。34/34 日线阶段使用已结算的 11 月 26 日作为日线基底。
- 包序列 `1795751203341`、bundle ID `074634bd0288e7d2cefd6e7813e21f183c65b5ab651a46c57d412a4bb5f70a89`。本机 outbox 与导出清单匹配。网站 11:51:18 返回同批 `accepted`，默认读回 34 条、未过期、无 mock。收件包规范化字节的 SHA-256 与本机按同规则计算一致。
- 11:52 在 Gmail 的同档窗口尚无邮件。正式例程发送前的 G1–G7、PNG/CID 清单、MIME 和 Gmail 原件待核。

11:58:52 Gmail 实际收到了 11:40 的「数据未就绪」通知。已核原始 RFC MIME，类型为 multipart/alternative，1 个 HTML、0 个 CID、0 个内嵌 PNG，邮件无当批 bundle ID 或序列。通知报告 G7 的 Windows 桌面连接断开，未取得所需输入。在网站 11:51:18 已受理的前提下，故障区间收敛至发件方获取与核验输入。实际 Box 的 G1–G7 记录、渲染产物与正式发送前 MIME 仍未取得，现有通知不足以判断正式正文在封装阶段是否会丢图。

进一步查到已安装的 Grok Bot 由 Windows 的 grokbot 协议注册，二进制存在、当前未运行。计划在午间窗口结束后打开原有客户端，核该设备和正式例程的只读状态。只使用现有登录与权限，不运行例程 Test、不恢复旧批发送。

### 正式邮件运行位置和 G7 恢复

- 用 Windows 现有已签名 Grok Bot 客户端进入 ETF Bot。11:40、14:30、14:45 三条正式例程均启用。其「Bot 的电脑」在查看时处于运行中。交接记录中的 Box 是该链的持久云电脑，渲染路径为 `/workspace/etf_slot/email_render/`，用户连接的 Gmail 由正式父例程发信。当前两份脚本的现场校验值及运行时挂载仍待读回。
- 正式 11:40 报告记录 11:41:19–11:58:13 做了 9 次只读连接探测，均未连上 Jovi，因此 G1–G6、午间 G4 和网站受理也未被例程核验。11:58 的 Gmail 未就绪通知与报告匹配。
- 午间窗口结束后启动既有桌面应用，设备管理读回「Jovi · 当前在线」。未更改本地执行权限、例程指令或发送开关。下一次用 14:30 自然档核验桌面恢复后是否能完成实际取包、渲染和投递。
- 管理端入口已实见 ETF Bot → 对话详情 → 动态 → 对应例程的「编辑」和「暂停」。更新脚本须先在同一云电脑读回现行文件并校验备份，更新两份文件后复核运行引用和校验值。回滚恢复已备份文件及原例程引用。此现场备份及切换仍未实施。
- 12:26 本机未注册项目通知脚本对应的计划任务；已展开核对 ETF Bot 与主 Grok Bot 的例程。界面有 18:00 左右板块观察和 17:30 研究摘要，未发现与 17:40 结算批次绑定的正式 18:00 通知例程。晚上另核实实际送达。

## 2026-11-28 第三段补验与只读取证

- [x] 已读取 NEXT-PROMPT.md 与第一、第二段回执，核对当前生产源码仍为 29fe6e3。
- [x] 已核原始 C 提交 39e9370fdc34bc368df8f91d732b6d150f3eff90 的本机及远端可用性。本机对象缺失，GitHub 返回 422，旧下载 bare 仓库为 0 对象。
- [x] B 版隔离测试已执行并保留 stdout、退出码 -1。基础 Python 标准库缺失后测试受污染，停在 92%，没有完整 JUnit，不记为源码测试结论。临时产物位于 `E:\AI_Tools\Codex\tmp\etf-stage3-20261128-1039`。
- [x] 原始 C 对象补验由 Jovi 明确取消，改以当前最新版修复，不再等待或手抄该提交。
- [x] 只读核对 18:00 通知的设计、发送方、启用条件和本机留存：源码支持同日 17:40，未查到本机通知任务绑定，启用及真实送达未知。
- [x] 只读核对 11 月 27 日 14:30 上传：自然 attempt 为 DELIVERED，同批 receipt accepted；现存 16:23 TimeoutError 属于另一序列。HMAC／nonce 均缺事发请求证据，未改鉴权算法。
- [x] 第三段回执已整理为待提交交付物；追加时校验原前两段，提交后在原回执补实际提交与树身份。

Orca CLI 按本机技能入口解析为 orca，当前命令不可用。既有回执与实时仓库继续作为本轮证据来源。

### 11 月 28 日业主调整为修复当前最新版

Jovi 已明确取消等待 39e9370，改以当前仓库最新版修复。基线为本机最新候选 63a5d1761e7071108ffd5114e0fe99f23a6dc2a9。B 版隔离全量继续作为对照；截图中的 Box 试发仍为待批准状态。

- [x] 核现有最新版、当前主目录差异及生产工作树身份。
- [x] 逐字备份主目录 9 个未提交文件，在 `修复/ETF-20261128-仓库修复` 吸收最新版 27 个干净路径，保留文档分类。
- [x] 核 837 个业务源码／测试文件与项目内隔离副本字节一致；修复通知槽透传／消费范围及过期／损坏积压阻断。新增反例先失败，修复后专项 60 项通过，独立静态审阅无阻断项。
- [x] 主项目后端完整 3127 通过、25 跳过；项目内同字节副本前端完整 273、六组浏览器 122 通过，编译／语法／类型／构建通过。
- [x] 完成共享虚拟环境授权修复，python/pythonw 及原生入口额外 73 项通过；测试后安装本机前端 43 个文件，首页 568 字节及 SHA 与构建一致。
- [x] 18:00／401 证据、变更编号 ETF-20261128-01、错误记录、源码校验和回退均已准备为本地提交交付物；实际提交身份记入第三段回执。
- [ ] Muse 独立复核、Box 正式发件器的缺图工单及已核验交易日自然档仍须另行验收；17:40 与 18:00 分开，不补发或使用旧包。

11 月 28 日运行环境故障：项目 `.venv` 指向的基础 Python 缺少 `encodings`，新进程无法启动。完整测试通过后按 Jovi 单独授权重绑定到工具目录 Python 3.13.13，原配置已字节备份；正式任务下次启动将使用该运行时，本轮未触发任务。原生入口 73 项及 python/pythonw 检查通过。导航修复后前端重新完整验证 273 项，六组浏览器 122 项通过；当前业务清单 837 文件，后端源码与完整测试时保持一致。

本轮复核：实际执行、合成验证、本机安装与现场采用分别记录。B 对照没有完整 JUnit，C 获取被业主取消；不作 B/C 同对象对比。Box 邮件原件和自然档未核，不能将本机通过写成正式邮件已修复。项目 Hub 首次 revision 读取返回 WinError 10061，已停止自动重试，尚未上报。

## 2026-11-28 正式图文邮件与 18:00 通知续修

Jovi 已批准把上一轮修复、测试证据和待验事项更新到 ETF 项目知识库，并继续修复 Box 缺图及 18:00 通知，验收通过后再部署。不补发、不使用旧包。起点为 `5434c35`，所有本机工作仍在主项目目录；保留单一正式发件入口。

- [x] 核准现有 ETF 知识库目录／页面及三类目标，追加上一轮实测与明确未核项，读回验证。
- [ ] 核正式 Box 实例、三档例程、实际发送实现和缺图工单当前执行状态，先排除同项并行写入。
- [ ] 核 17:40→18:00 的正式归属及部署／启用绑定，区分 Box 图文邮件与可选本机纯文本 SMTP。
- [x] 本地通知 status 生成前去重已做最小修复、回退及独立审阅；两个不可变批次、拒绝重试、盘中正反边界合成回归通过。
- [ ] 固定实际 Box 候选及回退，补齐同批 PNG／CID／MIME、缺图阻断、唯一意图及结算隔离回归。
- [ ] 必需验证通过后部署相同候选，保留实际采用身份；真实试信仅在取得适用的明确发信授权后执行。
- [ ] 回读实际邮件原件并记录结果，已核验交易日自然档另验，不以合成或本机安装替代现场结果。

本阶段继续使用 ponytail：触达范围先核发件调用者、渲染与封装、例程／通知绑定、测试夹具、配置和回滚入口；不改策略公式或扩大收件范围。Orca CLI 当前不可用，未重装或切换账号。

阶段内复核：正式例程“编辑”实际预填 Bot 聊天草稿，尚未发送；已请求针对只读导出的外发消息授权。ETF Bot／主 Bot 完整例程列表未见 18:00 结算，尚不能排除其他执行方。打开 Box 屏幕使 UI 自动唤醒，未取得控制权或运行访客命令。Bot 历史去附件自述仅作线索，实际文件与发件器仍待取证。

本机独立缺陷：status 与 eod／late 的 kind 去重分离会让晚到包另建通知；三个反例先失败后做一行业务修复。独立审阅后补强为两个不可变批次、逐批摘要资格、明确拒绝原载荷重试及盘中正反边界，专项 64 项通过；最终完整后端 3133 项通过、25 项跳过、0 失败／错误，退出码 0，三个修改源码／测试文件前后字节一致。此前主动中断的全量不作通过。正式待验集中于 docs/handoffs/ETF_MAIL_ACCEPTANCE_20261128.md；本轮未修改生产源码、例程、计划或真实邮件。

阶段复核：本地候选可提交留存；Box 正式发件入口和 18:00 启用绑定未闭环，不部署。测试平台／可选依赖的 25 项跳过明示，前端没有改动，沿用父提交的已固定证据。安装前隔离验收与安装后自然档分开，不能以未来收件形成循环门槛。Hub 当前 revision 再次因 WinError 10061 失败，保留 hub-pending-facts.json，未伪造上报；外部桥未使用。本轮剩余风险是实际 Box 实现／并行执行者／回退未知、发送前原件能力未核、真实收件和自然档尚未验收。

## 2026-11-28 本机运行与上线准备核验

Jovi 明确取消向 ETF Bot 发送消息，要求确保项目正常运行并确认全面测试及上线准备。停止此前待授权的 Bot 导出路线，不再催该授权。现有部署授权及不补发、不使用旧包的约束保留；本地发布准备不依赖发送 Bot 消息，实际未核功能仍如实列出。

- [x] 当前 `5850470`、干净工作区、最终 JUnit／退出码／源码校验值已现场读回：3133 通过、25 跳过、0 失败。
- [x] 隔离测试配置与 SQLite，真实 Uvicorn／ASGI 生命周期及现有 HTTP 冒烟通过；所有数据、缓存和日志在获准工具目录，不读取 dotenv，不启动任务或外部取数。
- [x] 检查本机镜像工具、实际部署入口和回退门禁；源码打包预检 906 文件、前端 43 文件与此前通过构建相同，发布清单及自校验生成器已准备。
- [x] 留存运行证据、源文件校验及上线未核项；本轮文档提交后按实际 HEAD 生成归档与清单，成功状态及实际哈希在工具目录 package-receipt.json，不把本地通过写成生产已经恢复。

ponytail 范围：读取应用启动调用、配置与数据库生命周期、现有 HTTP 冒烟和发布清单；仅在工具目录写隔离验证／打包辅助文件，项目内只更新计划、教训、操作记录与交接。业务代码保持 `5850470` 的已测试字节；发现启动失败再补针对性反例与最小修复。

复核：第一次启动的页面断言失败来自测试未开现有 UI 开关，补齐后通过；没有改应用默认值。Docker 两个本地命名管道均不可达，未构建或验证镜像；实际生产身份、main CI、备份回退、Box 及 18:00 正式投递均保留未验，不切生产、不补发或使用旧包。Hub 本轮 revision 返回 10061，记录原始错误并停止自动重试。发布准备产物在工具目录生成，与文档提交绑定并核业务路径与 `5850470` 一致；不重复全量测试，也不把 25 项跳过说成通过。

归档生成器已实跑通过：906 源文件逐项 Git blob／CRC 校验、43 前端文件逐项既有验收哈希／CRC 校验。工具的 Windows 归档换行、清单路径分隔符两项错误已修，未放宽内容断言，细节记入 OPERATIONS。发布清单仍缺镜像运行依赖及 digest。最终文档提交后按新 HEAD 再固定当前准备包，旧原型及失败证据保留。

## 2026-11-28 按知识库网页指南验收

Jovi 要求按知识库 `软件发布前测试指南` 测试网站，判断是否达到合并、部署和安装条件。已完整读取 00 通用总纲及 02 PC+H5 指南；以 `3983186` 为起点，不向 ETF Bot 发消息、不补发、不用旧包。指南是验收依据，示例的安装、证书、线上压测命令不是额外操作授权。

- [x] 固定源码、指南版本及已有测试身份，完整读指南并建立适用范围；内部只读审阅账号安全覆盖与合并门禁。
- [x] 按页面闭环／异常输入／账号隔离／上传边界复验现有网站测试，对缺失的高风险场景补最少必要检查并修复真实缺陷。
- [x] 串行执行 Chrome、Edge、Firefox、WebKit 及断点／触控检查；区分浏览器仿真和 Safari／微信真机。
- [x] 完成受限条件下的本地性能与并发测试、安全头／缓存／SourceMap 检查；有权威公网来源时只做少量匿名只读核验。
- [x] 对每个指南清单项标通过、失败、未验或不适用，明确 P0/P1、CI／生产差距；修复后回归，更新证据、维护记录与交接再给合并／部署结论。

ponytail 范围：现有 frontend 单元／E2E、登录及账户 API、上传与错误处理、Web 中间件、构建及响应式样式；优先复用。仅在测试发现可复现缺陷时修改相关 callers／tests／fixtures／config，不改策略或生产；构建、报告、浏览器配置、临时数据库与辅助脚本只写本轮工具目录。正式站不压测、不登入、不读取凭据，不安装系统抓包根证书。

### 11 月 29 日并发失败后的最小修复重规划

完整后端首轮最终 3141 通过／25 跳过；前端 273、四引擎矩阵 280、最终指南正控 8 通过。性能实验核心 LCP／CLS／INP 达标，但 30 VU 出现 50.19% 失败与约 10 秒 P95，服务日志定位 QueuePool 在 async 鉴权依赖中的同步等待；不是生产故障定责。暂停原放行判定，先固定证据，缩小到这个阻断项，不同时重构 UI。TBT 797–1125ms 是额外实验目标未过（指南未规定 TBT 数字），无障碍和 favicon 404 另记待修，不冒充核心 INP 失败。

- [x] 新增稳定活性反例：阻塞同步鉴权时，独立 heartbeat 必须在释放前返回；原实现稳定失败，保留红证据。
- [x] 圈定 callers／配置／测试：require_private_access 的引用均为 Depends，无手动 await；改同步依赖让 FastAPI 在线程池执行，原身份／CSRF／会员检查不变，不增加连接池。
- [x] 独立只读审阅、鉴权／越权专项、修复后完整后端回归与源码身份固定。
- [x] 四引擎正式账号工作流复验、同一修复候选的移动指标及 30 VU 实验复验。
- [x] 更新本阶段指南矩阵、操作教训、知识库与回退；验收未全绿，候选和证据留存，未提交／合并／安装／部署。

### 2026-11-29 继续修复性能与无障碍

Jovi 明确要求完成剩余修复后再全面测试，通过后提交、合并部署。沿用主目录与未提交候选；15 项既有改动已字节备份，7 项已测源码哈希现场匹配。临时数据、输出和缓存限于 `E:\AI_Tools\Codex\tmp\etf-perf-20261129-01`，不补发、不使用正式旧包。规划使用可核实的 Codex with ChatGPT；当前连接校验失败不阻塞本地工作，Magpie Flash 仅接收必要材料，候选及结果由本地复核。

- [ ] 固定基底、旧候选和验收数据，定位接口调用／SQL／CPU／序列化耗时及首屏长任务，先建立失败基准。
- [ ] 最小修复接口瓶颈，保留用户隔离、generation／as_of、字段和指标口径；补对应反例与等价性检查。
- [ ] 修复首屏 TBT、ARIA 语义／名称与颜色对比度，处理缺失图标；补与真实页面相关的检查。
- [ ] 固定最终源码及产物，运行后端完整、前端完整、四引擎、移动指标和相同 30 VU 验收；记录失败及跳过项，全部复核后才提交。
- [ ] 完成实际 CI／部署身份／镜像／PostgreSQL／回退和正式投递必要验收，符合门禁后合并部署；自然档按同批独立核对，17:40 和 18:00 分开。

ponytail 范围：workspace API／read_model／candle_periods／chart 与调用者；Overview／决策矩阵／卡片及样式；pytest、Vue 单元、Playwright 和性能夹具。无关策略、发布阈值、生产配置和真实数据不改。CodeGraph 本仓未初始化，使用针对性源码检索补足；不为索引扫描全仓或触碰凭据。

### 2026-11-29 性能与无障碍修复中间复核

- 已完成首轮剖析：SQL 执行很短，旧图表逐格提取指标及热读取重复计算占主要 CPU；完整公开快照每请求解码约 7.7MB，30 VU 尚待最终复验。
- 已先红后绿：21 字段逐值等价及嵌套缓存隔离、历史／配置修订失效；SR 身份读取不再重算指标，谱系校验保留；纯图表研究缓存完整输入键及周期隔离。
- 已先红后绿：公开 overview 仅缓存不可变 JSON bytes，每请求重读最新完整 JSON／元数据，原读取合同复用；同 ID 修订、未来阻断、策略变化、theme／horizon 和调用者改写隔离通过。持仓、自选、会话不入缓存，鉴权和功能校验仍逐请求执行。
- 前端筛选 pressed 状态、可访问名称／Space、页脚颜色与 favicon 已修改；2 份相关单测 19 项通过。图表原因／自选键盘不会误导航；离屏布局优化正在真实浏览器测量。
- 证据根：`E:\AI_Tools\Codex\tmp\etf-perf-20261129-01`；所有当前结果为未提交源码候选，不替代最终同版全套、CI、镜像／回退与正式自然档验收。GLM Flash 只作无工具方案审阅；DeepSeek Flash 调用 HTTP 401，未采用其结果；ChatGPT 项目连接校验失败，未向其发送项目内容。

### 验收未放行后的接续项

- [ ] 定位并改善同一 30 VU 实验的响应延迟：当前 908 次全部 200，但总 P95 3161.08ms，图表端点 P95 3553.63ms；先做调用／SQL／CPU 剖析，保留用户隔离、generation／as_of 同批与真实显示内容，不以旧批次或改实验门槛凑结果。
- [ ] 处理额外 TBT 668.52–1114.47ms 及筛选组 ARIA、卡片可见标签／名称、页脚对比度和 favicon 404，按实际修改补最少必要反例，再固定候选复验。
- [ ] 补实际 Safari／微信、账号政策适用边界与公网压缩验收；仍需相同提交 CI、镜像／PostgreSQL 沙盘、正式部署身份／备份回退／监控，正式 Box 缺图与 18:00 绑定另验。全部达到放行条件后再提交／发布，不补发、不使用旧包。

阶段复核：按知识库 00／02 指南验收并修复同步鉴权阻塞事件循环。最终原生后端 3140 通过／27 跳过，鉴权专项 88 通过／1 跳过、修复后四引擎账号 24 及刷新／离线／搜索 12 通过；前端 273 与本阶段完整浏览器矩阵 280 保留对应版本边界。同条件 30 VU 错误率 0.00%、P95 3161.08ms，超过本轮 500ms 目标；额外 TBT／无障碍及生产门禁仍未完成，本轮未提交、合并或部署。详见 [ETF-20261128-04](../docs/变更记录/ETF-20261128-04.md)。检查完成不代表所有放行项通过；正式测试／备份恢复／部署身份和 Box 投递仍欠证，额外 TBT、无障碍及共享夹具逆序隔离列待修。

## 2026-12-05 ETF 研究结果阅读顺序

- [x] 固定主干 705002a，读取独立审核 c2c_e5a7，确认首页、手机、详情与既有 tests 的契约。
- [x] 先复现展示缺口，再实现同批筛选、可见原因和详情摘要。
- [x] 运行前端完整单测、类型检查、构建和隔离无头浏览器，归档未验证的实际生产项。
- [x] 交付网页候选。生产者、自然任务与部署按知识库交接。

复核记录见 [ETF-20261205-01](../docs/变更记录/ETF-20261205-01.md)。
# 阶段 1 开工单 ETF-20261206-02

- [x] Jovi 批准 SIG-01 至 SIG-05 的处置和阶段 1 的三个修复与既有回归。权限负例用隔离账号，普通账号及常用手机留阶段 3。首次合格受理、17:50:00 算超时，留阶段 2 落地。
- [x] 本机根为 `E:/project/ETF-Fund-Analysis`。远端主干 `705002a`。网页 `c26ab25 / 4cc9b6797d2bd95fbff9f4d82e2ca0e9e939d02c`，后端 `53ef606 / d1cdc409c75ddb326a0ea8a694b2aaf66a528495`。四个重叠文件选后端，组合基线树 `6583f7b66fd0e371b73aebb4987456d622c2a084`。独立候选以共同主干为父，原始候选保留审阅沿革。
- [x] B-01。在 `scripts/inspect_accepted_factors.py` 及其专项，先复现类目存在而数值缺失，再验无字段、null、布尔、字符串、非有限、零与负值。逐只诊断与原包评级/理由/完整性对照；错/缩短生产者、错配置/范围/日期/代次、Mock、篡改拒绝。
- [x] B-02。在 `indicator_state.py`、`signal_grade_service.py` 和评级测试，先验缺全部或任一前值，再验相等后下穿、真实下穿、持续低于、MACD 共触发、结构调整和历史读回。同一冻结输入双跑，档位与判定漂移为零。
- [x] W-01。在 `decisionSummary.ts` 与相关单测、受控浏览器，先复现默认窄屏缺过期标识。验新包旧行、跨日、同日结算证据、历史、未知时间、缺数和 Mock。标的及研究入口沿用原路由。
- [x] S1-05。回归原搜索、详情、同批及价口径、自选、本人持仓、匿名和错账号、登录登出及迟到响应、重复写入。完整验证留存 JUnit、前端报告和记录。
- [ ] S1-06。冻结候选、从原「基金决策」收书面复审。Jovi 接收候选及阶段 1 核验。阶段 3 真机签收单独登记。

### 阶段 1 本机复核

后端红测 13 项失败，前端红测 2 项失败。定向后端 214 项、权限及图表和结构复验 75 项、前端全量 359 项通过。120,960 组评级与 362,880 次结构调整的结果完全一致。隔离浏览器认证 7 项、响应布局 18 项、常规全套 50 项已通过。全量后端和原会话复审使用候选的固定收据。

## 2026-12-06 阶段 2 本机任务稳定

- [x] S2-01 冻结 12 槽、15 次尝试及来源摘要，缺证据的原受理、库存和自然触发保留未知。
- [x] S2-04 修正首次合格受理及结算严格边界，兼容读回旧版。
- [x] S2-02 区分来源和库内覆盖，复验已知缺口合成负例及事务护栏。
- [x] S2-03 定位且修复公开详情中的重复持仓读取，记录投影子阶段。
- [x] S2-05 完成 21 组隔离用例索引，核对事件夹具与重试状态。
- [ ] 固定候选的成对性能、完整后端测试、同提交 CI 和独立复审回执随交付登记。
- [ ] 后续阶段有单独授权后验证正式任务采用和自然触发。普通账号与实体手机由 Jovi 签收。

复核记录见 [ETF-20261206-03](../docs/变更记录/ETF-20261206-03.md)。历史结算已见迟到 162.060141 秒。同期约 123 秒间隔缺原始分段归因，按未知保留。

## 2026-12-07 S3-01A 组合工程候选

- [x] Jovi 确认 S3-01A，只组合并验收候选。
- [x] 核共同基线、两个精确父提交及三个文档冲突，联合作业不切换业主工作树。
- [x] 后端、前端、浏览器、21 组与 9 对回放的联合回归已完成，固定候选及验证证据。
- [ ] 同 SHA CI 和原会话独立复审回执随交付登记。
- [ ] 正式采用、两个真实交易日、普通账号和实体手机留待 Jovi 确认。

阶段 3 组合验收见 [ETF-20261207-01](../docs/变更记录/ETF-20261207-01.md)。

## 2026-12-12 展示包 34 码 scope 门禁（ETF-20261208-03）

- [x] 只读核实唯一机器可读的 34 码来源，与冻结文档第 4 节及生产配置逐项一致；未新增来源或改配置格式。
- [x] G1 生产者在计算前与写包前双重拒绝非批准集合，旧 33 码 pending 包不可回放。
- [x] G2 接收端在任何存储变更前返回 409，代际文件与 latest/previous 不变；既有已接受代际仍可读。
- [x] G3 新增只读回读脚本，稳定性报告标记 scope_approved 与 scope_mismatch；无新增外部告警通道。
- [x] 新增 24 项门禁测试并更新 9 个既有模块夹具；全量、编译和 JS 语法结果见变更记录。
- [ ] 不推送、不合并、不进入 86e5a1f 采用候选；2026-12-19 采用窗口前保持隔离。

门禁实现与验证见 [ETF-20261208-03](../docs/变更记录/ETF-20261208-03.md)。
## ETF-20261224-02 · 研究信号方向与图表单位复核

- [x] 核实图表、收盘分级、结构修正和研究分数的调用关系，先用合成反例复现问题。
- [x] 补齐 KDJ 输入检查，按实际交叉与柱值变化解释风险。生产分档权重和阈值不变。
- [x] 修正图表箭头位置、同日冲突、ATR 百分点与价格单位，保留原始触发依据。
- [x] 完成整仓、静态脚本、前端及隔离浏览器复验，记录范围和残余风险。
- [ ] 锁定远端候选，完成同 SHA CI、独立评审和策略采用审批。
- [ ] 通过生产资源、时钟、实际镜像回退与备份恢复检查，才可进入变更窗口。两天自然验收与普通账号真机签收仍待办理。

复核结论见 [变更记录](../docs/变更记录/ETF-20261224-02.md)。本次交付为本地候选。

## ETF-20261224-04 · 明确部分结算的计数证据

- [x] 核对生成、导出、交付复验三处的计数要求，补上缺失、越界、布尔与浮点反例。
- [x] 在交付复验入口拒绝不完整证据，验收正常部分结算、严格截止时间和盘中跳过。
- [x] 组合候选全量 pytest 通过 3611 项、跳过 25 项，失败与错误均为 0。9 组隔离账本逐组对照，详见[验收与回退](../docs/变更记录/ETF-20261224-04.md)。
- [x] 已核对 #98、#99 的同提交检查及主干合并结果。策略改动仍须单独审批。
- [ ] 核对 #97 更新后的提交、远端检查与主干合并树，按最终身份验收镜像。
- [ ] 通过资源、时钟、备份与实物回退、生产者登记和采用窗口检查后方可切换。上线后验两日自然交付和普通账号真机。


## ETF-20261224-05 · 隔离价格历史诊断测试

- [x] 固定相同测试代码，复现跨用例唯一键冲突。
- [x] 仅调整诊断测试的数据库夹具，原顺序 6 项、反向组合 11 项通过。全量 pytest 通过 3611 项，跳过 25 项，零失败、零错误。
- [ ] 重新核对推送和拉取请求两组检查，验收最终镜像。

## ETF-20261226-05 复核因子报告、新闻时间与三个月数据缺口

- [x] 在有真实形状面板的隔离用例中复现基准作用域错误。报告生成、排名、基准和研究限定都须验收。
- [x] 给新闻评分补齐截至当时的发布与采集边界，检查改稿、空主题、上海时间与 UTC。更新策略版本，不变更因子门槛和权重。
- [x] 对齐 KDJ 位置说明，保留原分类与已确认的交叉。
- [x] 仅传递经过验证的独立区间数和要求。详情、矩阵、总览兼容旧批次，区分缺失与零值，展示端不发起研究计算。
- [x] 完成独立复核、针对性测试、全量回归、构建和隔离读回。
- [x] 核对同 SHA 检查和合并树（#105）。生产采用与真实交付另验。

范围包括研究服务、新闻入库及读取、展示读模型、前端消费者、相关测试、配置版本和运维记录。测试使用合成输入。不增加正式数据源、交易逻辑、数据库迁移或生产身份。

复核结果见[变更记录](../docs/变更记录/ETF-20261226-05.md)。

## ETF-20261226-06 限制本地快照读取量

- [x] 复现逐只比较重复解码整个窗口、结算取单份摘要却读取全部历史的问题。
- [x] 保留最近 20 份的顺序和边界，仅读取相邻上一份。限制在本次导出按当前快照复用，避免跨导出缓存正文与个人信息。
- [x] 核对日期并列、窗口边界、同码首行、缺行和空库。比较查询的解码数、返回内容、内存和耗时。
- [x] 验证摘要随正文变化，执行针对性回归、编译和全量测试。
- [x] 核对固定提交的 CI 和合并树（#106）。部署条件独立验收。

范围为本地导出、工作台详情读模型、合成测试及运维文档。沿用原有行情、策略、数据库结构、展示协议、时效和生产者身份。

复核记录：并列、缺项与同码首行结果一致。专项 98 项通过，全量 3,758 项通过、25 项跳过，编译与静态检查通过。固定提交、CI 与实际部署分别验收。

## ETF-20261227-01 快速时段的价格区间计算

- [x] 复核快速任务采样结果和依赖关系，先用重复调用计数证明问题。
- [x] 仅复用同一历史计算内、同一截止点及相同确认触点的失败判断，禁止复用其他标的、配置或未来数据。
- [x] 对照同一批历史与合成边界，逐字段比较区间、源标识、失败原因、转换事件与哈希。不同则不纳入。
- [x] 通过价格结构与支撑阻力专项、完整回归、静态检查及历史结构回放。
- [x] 按固定提交检查 CI，回放每个时段的交付和首次合格受理，核验合并树。
- [x] 另验正式采用条件。不调整指标公式、阈值、样本条件或生产配置。
- [x] 同一基础校验读取一份日线，重验全部背景样本，最新任务、指标和预测只取一条。每次调用仍重新核对数据与身份。

### 阶段核对与接续

- 决策证据修复经 #105 合并，快照读取改动单列 #106。盘中计算改动沿用同一输出协议和错误处理。
- 已复现两项性能问题，另验混用复权和缺失历史。定向测试 150 项通过，全量 3,763 项通过、25 项跳过。74 组结构结果一致。交付回放单列。
- 仅在同一次调用内重用未匹配窗口。逐字段对照输出，筛查同日多价格口径、目标缺行与重新读取。合并不授权更换生产者身份，正式采用仍须另验。

核对详情和回退见[变更记录](../docs/变更记录/ETF-20261227-01.md)。

#107 已通过同提交检查并合并，合并树与候选一致。隔离回放不计为真实交易日验收。正式采用条件未齐，未部署。

## ETF-20261227-02 首次受理后断线的原回执

- [x] 复现单请求发布成功、回应丢失、重传仅有重复确认的场景。保留原五字段和首次受理时限。
- [x] 在签名校验、范围与生产者身份检查通过后，仅为最新一代保存原始受理凭据。限制磁盘占用，校验完整性和时钟，拒绝跨代、损坏和不可信路径。
- [x] 仅完整重传同一包才可取回原凭据。分块提交、旧接收端、历史记录及普通重复响应保持原有兼容性。生产者不得查询展示数据。
- [x] 同步验证客户端留存与账本。首次回执和重复确认分开保存，缺证保持未知，17:50:00 仍超时。
- [x] 验证发布失败、凭据丢失、轮换、错误身份、并发及回退。先专项，后全量、静态和隔离端到端。
- [x] 固定提交后另验同提交 CI、独立复核及合并树。
- [x] 发布条件单列。保留生产网站和正式任务，不补写历史账本。

范围为单请求接收及发送、命令行原包重试、相应测试和运维文档。沿用已有签名密钥、原有请求和原有回执正文。不增加数据读取接口、任务开关、数据库迁移或预测变更。

复核记录见[变更记录](../docs/变更记录/ETF-20261227-02.md)。专项 379 项通过，全量 3,787 项通过、25 项跳过。隔离断线演练找回原回执，三轮隔离切换及回退通过。尚未上线。

#108 同提交检查通过，合并树与候选一致。对复审提出的时序疑问，核对 1,120 组先后顺序与时区组合，未出现倒序误收。主干 3 个工作流通过，本机重跑专项 379 项通过。未部署。

## ETF-20261227-03 通知任务的固定东八区预览

- [x] 复现台北标准时间被拒绝，检查原有中国标准时间预览和时段选择。
- [x] 仅改注册脚本的时区校验。沿用本地观察任务的两个 Windows 时区标识，再验 UTC 偏移和夏令时。未知标识、错误偏移、启用夏令时都要中止。
- [x] 预览必须无副作用。保持已有任务保护、默认禁用、所选时段和通知发送边界。
- [x] 同步测试夹具、通知手册、运维和变更记录。通知专项 188 项通过，完整回归 3,797 项通过、25 项跳过，静态检查通过。

复核结果见对应 PR 的同提交检查和合并记录。双版本 PowerShell 隔离预览未调用注册，真实发信和生产验收另计。

本次只处理通知注册入口和相应材料。现有代码引用在通知命令行测试和本机设置手册。无需变更配置、导出、发送逻辑、操作系统、已注册任务或生产环境。

## ETF-20261227-04 观察脚本保留原生任务时间

- [x] 复现任务时间秒数与原生计划程序读数不一致。用两个脚本环境交叉核对，保留六字段投影，绝不导出完整命令参数。
- [x] 只改观察脚本中的 Windows 任务查询，绑定本机根目录和固定任务名，读取原生时间与最近结果。核时区、非零秒、缺失时间、退出码、读取异常和多动作拒绝。
- [x] 同步调度契约、运维、变更记录与隔离夹具。调度与交付专项 186 项通过，全量 3,804 项通过、25 项跳过。编译、静态检查和单迁移头通过。同提交 CI 结果及合并后复核另记在 PR 验收记录中。
- [x] 复核只读查询和拒绝路径。禁止启动任务、改注册、重置记录、补写历史时间或用计划时间代替服务器首次合格受理。

影响范围为 scripts/observe_local_cadence.py 中的 TASK_PROGRAM、调用方 _capture 的六字段契约和对应测试。无需修改接收端、发信、配置、数据库、导出结构或调度计划。观察器保留真实任务历史与日度验收分开的要求。

## ETF-20261228-01 工作台和 PostgreSQL 演练的迁移版本

- [x] 重现本地新库初始化后被旧版本号拒绝，核对隔离 PG16 实际迁移头、直接上版与旧脚本的差异。
- [x] 让工作台启动和 PostgreSQL 演练从本次检出的 Alembic 版本图读取唯一迁移头。启动只读核对，降级演练只认唯一直接上版。保留现有入口、登录和生产者隔离。
- [x] 覆盖当前、旧版、缺表和多版本数据库，检查多头和合并节点。实跑隔离 PostgreSQL 升降级与备份还原，复核测试、编译、语法和工作树。
- [x] 记录本地结果及回退。同提交 CI、应用发布和真实交易日资格各自验收。

涉及 scripts/run_workspace_live.py、scripts/qualify_postgres.sh、共用的迁移版本读取和 backend/tests/test_migration_schema_parity.py。使用隔离库及现有版本图，无需新增迁移、应用配置、数据源或生产变更。

### ETF-20261228-01 本地复核

工作台初始化、正常启动和旧库只读拒绝通过。隔离 PostgreSQL 16 实跑备份恢复，45 张表、194 个索引、203 项约束及合成记录一致。专项 52 通过、6 跳过。全量 3,804 通过、27 跳过，包含两项跨午夜样本。编译、脚本语法、迁移单头和差异检查通过。正式采用待单独验收。

## ETF-20261228-02 在闭市研究继续前核对详情报价

- [x] 复现新取报价和详情实际选中记录不同、计算后才拒绝导出的情况。保留原报价入库和任务记录。
- [x] 在闭市报价事务中提前按详情选择规则校验，验证只有一只不匹配、价格相同、时间相同及原有日线优先路径。导出时再次核对，避免计算期间更换输入。
- [x] 对照主干、专项、全量、编译与隔离运行，记录通过项、环境跳过和回退。固定候选后复核 CI。

影响 compute_local 的全量报价阶段、原有回调和测试夹具。复用现有行选择器与原始任务状态。现有闭市证明、结算日线、导出检查、消息和调度契约继续独立验证。

### ETF-20261228-02 本地复核

错批时保留部分完成及报价记录，后续研究阶段无新增记录。配对回放确认可用的完整日线仍能进入已结算研究路径。专项 296 项通过，全量 3,807 项通过、27 项按环境跳过，编译、语法和迁移单头检查通过。发布资格由真实交付另行验收。

# 2026-12-28 本地板块采集耗时与来源审计（ETF-20261228-03）

- [x] 经任务入口复现行业、概念、市场宽度三次调用只保存末次轨迹的问题，覆盖串行、并行、空值、失败回退和关闭审计。
- [x] 补查盘前复算前一交易日时的板块日期，覆盖已结算日线和闭市报价两种证明。核对展示包、概览、主题、详情及旧缓存隔离。
- [x] 覆盖任务入口返回文本错误的板块结果，检查部分完成、全缺失、入库、重复标准化及可选面板拦截，保留数值校验。
- [x] 仅在本地公开组合源及已有并行预算内并发取数。单独管理并关闭采集实例。按原顺序合并，数据库写入由主线程完成。保留直接注入、现有发布范围和数据资格校验。
- [x] 对照相同输入的持久化与耗时，验证完整回归、编译、静态检查。独立复核、固定提交和主干镜像单列验收。

**复核**　专项 593 项通过、2 项跳过。全量 3,817 项通过、27 项跳过，零错误、零失败。Python 编译、前端脚本语法、迁移头及差异格式检查通过。正式采用另验。 见[变更与验证](../docs/变更记录/ETF-20261228-03.md)。

## ETF-20261228-04 中证全指结算背景卡

- [x] 在本机复现旧源缺近期记录，验证独立的同指数、不复权、相邻两日开高低收，先补失败用例。
- [x] 仅在行情提供器为中证全指取经交易日历核对的两个已结算收盘。拒绝错码、缺日、混复权、乱值、超限及不可信时间，保留其他卡片和研究资格规则。
- [x] 验证真实来源、可选面板、完整测试和构建检查，记录回退方案。固定提交，分别核验分支和主干制品。

涉及 AKShare 市场背景入口、限时采集进程及指数测试，复用现有腾讯历史地址、结算时点和交易日历。此卡仅为历史展示，独立于分档、指标和预测输入。

**本地复核**　专项 204 项通过，2 项跳过。全量 3,836 项通过，27 项跳过。两组均为零失败、零错误。编译、浏览器脚本语法、迁移头及差异检查通过。 见[变更记录](../docs/变更记录/ETF-20261228-04.md)。

## ETF-20261228-05 观测失败定位

- [x] 先测试前置健康不符、同一角色多项异常、后置缺基线以及失败记录不暴露现场值。
- [x] 让前置采集与会话稳定性检查共用同一组健康条件和字段名，保留三角色、来源、时间、退出码与原有状态。
- [x] 用隔离输入验证旧版与新版的判定等价性，复核正常路径、拒绝路径和重启边界。

**本地复核**　观测专项 168 项通过，独立对照 6,048 组。补测多故障时的判定顺序。详见[验证与回退](../docs/变更记录/ETF-20261228-05.md)。

## ETF-20261228-06 可交易代理卡的来源与批次

- [x] 复现可交易代理卡没有合格行情，覆盖时间、交易日、错码、重复、降级、部分缺失和跨批误用。
- [x] 在组合提供器中隔离指数与已验证代理卡，复用新浪报价适配器。只显示有最新任务记录佐证的价格，历史快照保留。
- [x] 验证可选面板、服务、采集与读回，核对全量测试、编译、迁移与回退说明。

变更仅涉及新浪适配器、组合路由、市场背景服务、代理卡测试和说明。不改变主报价、日线、分档、指标、预测、生产任务或上传资格。

- [x] 核对 SQLite 读回时区、历史来源与展示窗口。只对带来源时间的代理报价套用更严格的时间上限，保留指数展示规则。

**本地复核**　完整套件 3,896 项通过，25 项跳过。编译、脚本语法、迁移头及差异检查通过。见[验证与回退](../docs/变更记录/ETF-20261228-06.md)。

## ETF-20261228-07 尾盘快槽锁释放后衔接

- [x] 用 CLI 与真实临时账本复现前一档交付越过下一个唤醒点。
- [x] 只在五分钟相邻档、下一档首分钟尝试一次，复用锁、交易日、身份、账本和原受理条件。
- [x] 核验未到点、失败、跨日、锁冲突与重复负例，保留历史真实超时。

复核结果　先复现 10 项失败。调度专项 272 项通过、1 项跳过，补充首收和输入变化后对应两组 90 项通过，范围有重叠。合成账本保留 307 秒的迟到首收，后一档在计划时点后 81 秒收到回执。没有改动正式任务或重写历史超时。

## ETF-20261228-08 盘中通知限时复查

- [x] 先复现四档各唤醒一次的问题，验收盘中起点至第十分钟、仅结算和时区拒绝。
- [x] 只变更新建模板的唤醒时点，保留配置、锁、明确收件人、同档去重和禁止迟发。
- [x] 验证隔离队列的分批就绪、边界状态和不重复。正式任务与真实收件另验。

复核结果　原模板在两个允许时区各失败 1 项。隔离样本生成于第 4 分钟，早放文件不能视为提前合格。修复后通知、摘要、队列和 Windows 触发预览共 104 项通过。未调用外部发信通道，未验收真实收件。

## ETF-20261228-09 单项 MACD 预警只作提醒

- [x] 固定口径先做历史时序回放、事件驱动组合、等权基准、成本和未来数据检查，保留研究限制。
- [x] 原分档、看板结构修正、分级与策略版本先复现再调整。不能变成买点，独立 KDJ 和确认死叉保留，缺失继续阻断。
- [x] 核对逐日候选、结构评分正负例、相关模块、全量回归和交付身份变化。生产启用单独验收。

复核结果　先冻结规则并按先收盘后次日开盘的顺序做事件驱动回放，包含整手、费用、滑点、等权持有对照和按季度检验。两套实现逐笔与逐日一致，独立截断核对未见未来数据差异。单项预警场景的交易次数减少，但调整暴露后区间跨零，未证明稳定超额。先复现 10 项失败，修复后分档、看板、结构和通知专项 147 项通过。全量以本提交检查为准。未启用生产策略。

## ETF-20261228-10 图文通知的同批报价时区

- [x] 从 SQLite 持久化行情与带偏移报价复现总览和详情的来源时间不一致。
- [x] 总览输出与原有新鲜度检查共用交易所时间口径，保留缺时、降级和异常保护。
- [x] 校验实际总览行、邮件严格入口及失效时间，不修改旧包和已发送记录。

复核结果　四个用例先失败，修复后通过。核对 SQLite 真实落库和读回、UTC 输入、来源时间缺失和降级。看板、行情权限、图文邮件、通知摘要与分档联合专项 224 项通过。Python 编译、JavaScript 语法、迁移头和差异检查通过。实际发件与收件另验。

### ETF-20261228-11 图文邮件总览历史对照

- [x] 定位推送和拉取请求两次失败，递归比对原有整行样本，确定唯一差异。
- [x] 在原始样本不变的前提下精确断言市场偏移，保留其他字段完整相等校验。
- [x] 重跑份额、看板与邮件回归，记录本地验证并单列远端提交检查。

复核结果　份额、看板、报价、图文入口和通知联合专项 299 项通过、0 项跳过。隔离注入历史时间漂移、价格变化、缺少来源时间和错误偏移，四项均被拒绝，未注入时整行相等。编译、脚本语法、迁移头与差异检查通过。远端结果按最新提交另验。

### ETF-20261228-12 展示包内存与本地导出

- [x] 保留旧版编码为独立对照，复现一次序列化全部图表带来的中间对象，检查异常输入仍拒绝。
- [x] 对本地展示包分段编码和计量，逐字节校验大小、排序、Unicode、数值、分块和接收语义。
- [x] 用相同的不可变输入比较内存与计算耗时，回归单项缓存、并发读写、重发和回退。
- [x] 单独跟踪行情重试、盘中排队及生产者切换门禁，不用隔离结果替代正式交付。
- [x] 补充同一交付路径的独立只读会话日线比对，保留共享事务、全列摘要与盘中重验。
- [x] 分别在本地导出、降级导出和接收校验分段计算图表摘要，保留逐字节兼容、无效输入拒绝和整包上限。

复核结果　展示包、接收、盘中校验及结算联合专项 540 项通过、0 项跳过。330 组生成样本和 12 组额外边界逐项核验。编译、前端语法、迁移头和差异检查通过。隔离回放中编码和摘要临时分配下降，进程峰值变化有限。盘中基线对照一致，正式时效、容量和切换尚未通过。

### ETF-20261228-13 盘后日线补取

- [x] 双线程同步屏障复现并行首轮过后在主线程上串行重试，检查未授权重试与审计串线。
- [x] 在现有线程池上限内分两轮取数，冻结每轮轨迹，主线程按原顺序写入审计和通过原校验的数据。
- [x] 对同一组输入比较旧版与候选结果，覆盖缺日线、权限、限流、格式、异常、无第三次请求与单线程回退。
- [x] 回归交付和结算，复核不修改正式任务、不改变时效、信号和生产者身份。

复核结果　历史补取与结算 97 项通过。行情、任务、账本与交付联合专项 615 项通过，Windows 符号链接权限不足跳过 1 项。另在隔离 Linux 容器以同一账本实现完成真实链接拒绝检查，目标目录未生成数据库。受控延迟 8 轮交替对照，覆盖、入库和逐次审计一致。正式时效与切换须另验。

### ETF-20261228-14 快算中的单次报价超时恢复

- [x] 复现本机私有快算在新浪明确超时后错失本批完整报价。保留原有其它来源优先级与时间要求。
- [x] 限定公开组合、快算、显式超时和同一批次，重取至多一次。保留两条独立审计，不能按文本匹配异常。
- [x] 覆盖二次超时、限流、权限、格式、连接、部分或空响应及正常降级，复核完整性、原始时点与回退。
- [x] 同提交测试并单列真实到数延迟、原任务与上线阻塞。

复核结果　行情与快算联合专项 431 项通过，0 项跳过。34 个合成代码、11 种模拟传输场景，逐次核对来源请求、时间和审计入库。实际完整交付和准时性需另验。

# 2026-12-28 盘中快算历史校验耗时（ETF-20261228-15）

- [x] 对照后三个盘中时段，分开记录输入到齐、计算、传输和受理。保留已发生的迟到。
- [x] 先复现同一轮快算反复处理相同历史数据，再验证后台标的、快照、配置和阶段间改写均能阻断。
- [x] 仅在本次快算内复用完整输入一致的历史分析，保留每次读取和导出独立校验。
- [x] 验证快算、结算、调度、展示回归和固定输入性能。完成编译、前端脚本语法、差异与迁移头检查。
- [ ] 合并前核对同提交 CI 和本机全量结果。正式时效、容量和生产者切换另行验收。

复核结果　快算、报价、调度和命令行专项 170 项通过，结算、展示和只读角色专项 202 项通过，均无跳过。八轮交替对照，40 次返回内容一致，源库摘要未变。每轮五次历史校验的耗时中位数从 14.64 秒降至 9.22 秒。 未改正式任务、策略或接收规则。

## ETF-20261229-01 展示进程按需加载模型适配器

- [x] 以独立解释器复现展示角色和心跳只读配置时加载未使用适配器，验证四个公开导出和错误属性。
- [x] 只调整分析包导入边界，保留类型、原有调用、配置校验、心跳和数据库行为。固定同一镜像分别测量冷启动与内存。
- [x] 复核角色隔离、模型网关和部署入口，执行编译、前端语法、迁移及差异检查，登记回退。主干制品和正式采用分别验收。

### 复核

本机全量 3967 项通过，25 项跳过，零失败。Python 编译、前端语法、迁移单头和差异检查通过。 269 项专项通过，模型适配器仍可按既有接口加载。独立复审后补测并发首次访问和星号导入。远端同提交检查、主干制品和正式采用各自验收。见[变更记录](../docs/变更记录/ETF-20261229-01.md)。

## ETF-20261229-02 盘中支撑压力与箱体回放

- [x] 用真实规模的隔离样本复现逐行读取时重复复制摘要的开销，确认快照身份与算法契约。先写历史可见性和摘要传递的失败用例。
- [x] 只在计算期间分离逐日摘要，继续传递所有前缀、版本与价格口径。利用已确认拐点的顺序加快窗口筛选，两端均包含。保持拐点、箱体、历史质量和预警口径不变。
- [x] 对照旧实现验证相同输出、独立区间和不同确认窗口。执行快照、回放、仪表板、盘中快算专项和全量测试。归档时延、模拟和正式执行独立报告。

### 复核

两项回归用例先失败。修正后专项 269 项通过，64 组箱体结果和 48,000 个窗口的边界对照与原实现相同。同日高低点、平台、空范围和不同确认期均有覆盖。嵌套元数据探针检查两条路径各 34 次，未携带额外标记，源帧与逐日前缀摘要不变。 本机全量 3970 项通过，25 项跳过，零失败。Python 编译、前端语法、迁移单头和变更检查通过。 固定输入交替八轮，每轮计算 34 份支撑压力结果，全部摘要与基线一致。不计写库的耗时中位数从 7.78 秒降至 5.30 秒。该对比存在同机负载波动，未测量完整生产时延。 同提交 CI、完整档位回放和正式首次受理独立核验。见[变更记录](../docs/变更记录/ETF-20261229-02.md)。

## ETF-20261229-03 总览与单只基金的阅读路径

目标是让电脑和手机用户打开总览就能找到基金，先核对数据日期和分档，再看同一批次的依据。参考公开 ETF 筛选器、开源组合工具和本地旧版测量，只采用交互思路。

- [x] 复核旧版首屏和路由，先补检验四项主导航、折叠入口、按分档或搜索过滤的用例。
- [x] 收起重复功能。保留全市场搜索、全量分档、同代详情、完整指标、原版视图、旧书签和管理员边界。
- [x] 小屏先读名单，详情先看价格、分档和三个月历史频率。样本不足展示原始证据，不跨期限替代。
- [x] 逐宽核查首屏、键盘、抽屉、分页、切换、过期、缺失、错误和刷新。复查程序不多读数据、不增加写入。
- [x] 通过类型、单元、构建、浏览器、后端兼容检查，独立复核并固定受测输入，准备同提交 CI。发布另验，不改任务和策略。

### 复核

- 通过本机类型、单元、构建及隔离浏览器检查。手机首条提前 794 像素，桌面首屏可见六条完整行。12 种宽度未见页面横向溢出。三种窄屏验证抽屉、返回、翻页和筛选交集。
- 电脑与手机各核对 34 份详情、34 幅日线图、170 项分期限结果。没有新增写请求，批次与代码不符时安全停止，缺失项保留解释。
- 本机后端全量 3970 项通过、25 项跳过，零失败。Python 编译、前端入口语法、迁移单头和变更检查通过。 同提交远端检查、合并、构建与真实采用须分别核验。未部署，未改任务或决策口径。

## ETF-20261229-04 登录回放与过期提示

发现登录后路径仍按改版前的两个提示位置与默认展开状态验收。将单独检查名单晚于标题过期时的可见信息。

- [x] 复现登录旅程失败，补验只有名单过期及标题已明确标记历史两种情况。
- [x] 为分档筛选关联可见批次说明。标题已提示时去重，名单独立过期时保留就近警示。保留原独立看板的日期和时效。
- [x] 验证键盘展开优先关注、跨宽度保留展开状态、同代详情和完整指标。补跑独立登录与多尺寸旅程。
- [x] 核对受测输入、构建及后端兼容，准备同分支新提交的独立远端验证。

### 复核

- 首轮远端两次相同失败已在本地复现。补齐登录后只读提示、迟到的过期信息及跨设备筛选验收。类型、构建与单元 398 通过，浏览器常规 52、登录 7、响应式 18 通过，均无跳过或重试。
- 保留所有旧证据及失败记录。同提交 CI、主干制品与正式采用必须分别核对，未部署。


## ETF-20261229-05 沪深京市场宽度的完整性

现场看到同一目录在备用路径漏掉北交所证券，同时存在超时、零星失败也会返回全市场家数的问题。用目录与返回代码逐项验收，保留来源、时间和独立审计。不会把不同快照拼接成一套行情。

- [x] 复现北交所 920 误映射、目录有多只但只返回一只、整批失败、重复与非有限值污染。先运行失败用例。
- [x] 统一两路沪深京 A 股范围，区分存托凭证。对已知范围逐批校验代码、时间和涨跌幅；来源冲突或证据不足不发布。
- [x] 明示宽度数据契约版本和上游，沿用已有持久化标识、过期门控、组合顺序及独立审计。宽度优先用含交易日的逐批报价，另一整表仅在自带日期且全量合格时才可回退。
- [x] 运行隔离行情对照、截断回放、盘中快算、服务层与全量测试。前后比对覆盖及耗时，固定输入并独立检查变更。
- [x] 旧库回放发现盘中快算仍可能沿用缺少新版证明的同日宽度。核对成功任务和对应的实际记录，拒绝沿用旧口径或被后续覆盖的内容。让可选面板验收从当日记录取时间，不因历史夹具混入而跳过。

### 复核

- 隔离复核确认旧批次可因家数相同而误用新行。现在核对任务、存储及重算摘要。合格快照能沿用，缺证与过期内容保留为空。
- 28 批合计 5584 只，按来源分别核对股票范围。31 组残缺或服务失败没有被接受。专项 333 项通过。本机全量 4025 项通过、25 项跳过，零失败。Python 编译、前端脚本语法、迁移单头和差异检查通过。
- 后续逐项核对 PR、同提交检查、主干制品和生产条件。尚未部署。

## ETF-20261229-06 网页视觉对齐与跨尺寸验收

- [x] 在上版页面复现总览内边线、工具高度、窄屏价格和详情数字错位。分别检查字体放大、长标签、非实时状态和缺值。
- [x] 对齐一级页面的内容外缘、统计区、筛选项、表头与数值列，保留二级页相同批次、证据和返回动线。按布局层级对齐，避免把不同层级的缩进改成相同值。
- [x] 让报价、涨跌、支撑、压力与成本按同行共享标签和值的行高，允许必要换行。持仓卡片对齐标题、数额、操作和说明。目录在极窄屏拆行，保留全量文本和键盘、触控操作。
- [x] 区分板块未更新、市场背景缺失和报价核验的对象，保留未知原因提示。检查数据就绪后的窄屏搜索提示和多项原因的句读。
- [x] 测量 320～1920 像素宽度、紧邻断点与放大文字的布局。键盘、分页、筛选、自选、持仓空状态、图表与回退做回归，核对真实构建资产和隔离视图。
- [x] 变更只影响页面布局、状态文案和验收。独立核对改动范围与验收证据。合并和部署分开判定。

### 验收实录

- 修复顶部工具、总览统计区、筛选、星标、持仓卡片和价格标签的边线与换行问题。保留有效的主题名，分开说明非必需的板块数据、市场背景和价格口径。
- 页面回归覆盖 320 至 1920 像素共 25 种宽度、放大文字和不支持子网格时的样式。在 5 种宽度逐只验证 34 份详情和 5 个周期，同批次约束、缺失状态、图表和分级保留。隔离浏览器不能代替原定的普通账号和手机验收。
- 类型检查、构建、400 项前端单测、82 项浏览器用例、16 项后端相关测试、编译、脚本语法和迁移单头通过。仅此项网页改动，正式采用继续独立判断。


## ETF-20261229-07 同一页面在不同字体下的搜索栏对齐

- [x] 固定原提交推送和拉取请求的两份失败记录。核对相同的控件、视口、文字比例和缺少的宽度，保留原验收阈值。
- [x] 精简重复的按钮文字，保留搜索含义、完整读屏名称、输入提示和键盘提交。仅触及目录页、响应式测试及随附记录。
- [x] 在 320 像素和换行边界复测实际文字宽度，核对不增加额外一行。同一构建重跑前端和浏览器测试，远端在原分支追加检查，成功后再考虑合并。

### 验收实录

- 初版在两条 Linux 浏览器检查的相同用例失败。320 像素宽度、文字放大 25% 时，输入框提示需 120 像素，实得 114 像素。原检查与阈值保留。
- 目录按钮仅显示“搜索”，读屏名称为“搜索目录”。本机同条件输入区增加 30 像素。保留完整输入提示、同排高度和位置，键盘回车发出正确查询。
- 本机类型检查、构建、400 项单测、52 项常规、7 项登录、23 项响应式和 16 项后端相关测试通过。再核 25 种宽度、5 种宽度全量明细和不支持子网格的样式。远端同提交验证另记。

## ETF-20261229-08 切换至窄屏时首帧对齐

- [x] 记录宽屏缩窄时的逐帧占位，用浏览器首个尺寸事件复现，区分过渡与静态排版。
- [x] 仅在进入抽屉布局时取消正文宽度和左边距的过渡。保留抽屉、键盘、减少动态效果设置及桌面动效。
- [x] 用原放大文字验收、断点和首帧检查重复验证。补运行说明、复盘和变更记录。
- [x] 已独立核对分支和主干的检查与构建制品。主干镜像内 47 个静态文件与同版本源码重建结果一致。未据此判定已部署。

### 本机复盘

- 测得过渡导致内容临时不足。缩短按钮改善了静态输入空间，仍要在抽屉出现时立即释放旧占位。旧版首帧相差 232 像素，调整后尺寸事件和第一动画帧均对齐。
- 25 种宽度对照、录入与抽屉回归通过。复核意见要求补验首个动画帧，已加入。保留完整文字和原误差阈值，未加等待规避问题。手机视口模拟不能代替设备签收。

## ETF-20261229-09 个人中心与其他页面共用标题对齐线

- [x] 固定页面切换时标题、主体卡片和返回入口的坐标，辨别页面与内容区的缩进。先在现有浏览器测试中复现。
- [x] 修改个人中心页头及面板样式，复用公共页头规则。保留页面标题关联、原有返回路径、账户权限、导航焦点和未登录说明。
- [x] 复现 320 像素宽放大文字后英文栏目换行造成的 24 像素偏移。清理可访问页面的重复英文标头，保留详情代码、类别、主题和美股研究边界。
- [x] 复现中等宽度放大文字时持仓文件栏超宽，测各自边线、相互遮挡、键盘与文件选择器。上传说明在中屏折成半行，补验说明与两列共同边线。样式只作用于持仓导入区。
- [x] 核对正常文字、放大文字、横竖布局边界和窄屏换行，再验收研究工具、设置与个人中心切换。运行构建、类型检查、单测、浏览器与后端相关检查。
- [x] 已记录实测、失败原因与回退方式。
- [x] 核对 #130 分支和主干制品。47 份前端文件与相同源码标准构建一致，网站发布另计。

### 本机复盘

- 逐项比较路由视图，保留基金详情元信息、研究限制和权限。个人中心用公共页头后，放大标题不再因换行偏移。持仓导入栏排除控件互相挤压，说明与表单共用两端边线。
- 复核建议补测每个控件与自身标签的边界，按实际控件字号放大。已在两个桌面浏览器验证，每个浏览器覆盖 120 个页面组合。另核对移动布局、导入文件选择与取消和账户键盘操作。未将模拟结果当成真机验收。
- 本机编译、类型检查、前端单测、三组浏览器回归和后端关联测试通过。保留失败轮次及原因，远端检查、主干构建与实际采用另验。

## ETF-20261229-10 自选列表在手机宽度内直接显示必要操作

- [x] 从离线预览复核表格实际宽度及两个操作在未滚动时的位置，先用浏览器回归测试重现。补查路由、旧表格断言和数据状态。
- [x] 限定修改自选视图及相应测试。小屏在同一条记录内显示名称与代码、行业、报价与涨跌、时间与数据状态、未覆盖说明、录入持仓与取消自选。保留原桌面表格、语义、确认流程和权限。
- [x] 隔离确认移除后焦点落到页面根。补测确认、撤销、失败、空列表和主动移开焦点。保留原确认与请求边界，仅在原操作控件失去焦点且用户未选择其他目标时恢复。
- [x] 验证未滚动时左右边界与操作命中区域、键盘前进与回退、长文本、缺价与正常两种状态、窄屏与宽屏、关键断点、放大文字与展示包。两种桌面浏览器实测，真实手机另计。
- [x] 执行构建、类型检查、界面及后端关联回归，记录失败、复盘和回退。
- [x] 独立审查指出不同项目删除请求可能交错。复现首个请求未返回时其余移除按钮仍可用。验证同一时间只处理一次确认，原有浏览与持仓入口不受影响。排查图表放大高度偶发采样过早。

- [ ] 按固定版本核对分支检查、主干制品和正式发布条件。

### 本机复盘

- 横向自动滚动能让点击测试成功，却会掩盖首次进入时按钮已经出界的问题。先量左右边线和两个按钮的命中位置，再执行操作。两个浏览器共 84 组通过，保留单份表格和六个列标题。
- 延后第一项请求后，第二项仍可触发的问题已复现。改为在调用开始时同步判断等待状态，确认后立即设防，两次重读结束才解除。含等待中补发点击的 40 组隔离检查均只发一次移除。保留主动转移焦点和取消确认的用户选择。
- 图表放大后曾读到与打开前相同的画布高度。按尺寸观察器的实际更新时机采样，原阈值下连续 6 次通过。首次登录套件未启动，已修正隔离环境的种子选择并重新验证。
- 构建、类型检查、单测 400 项、响应式 30 项、登录 7 项、业务 52 项、关联后端 20 项及编译、静态脚本和迁移检查均通过。真实手机、账号及正式发布单列验收。

## ETF-20261229-11 总览与详情的数字、图形与视觉均衡

- [x] 记录原版总览、移动列表、详情的阅读顺序、可见文字数和图形缺口。使用同批离线样本，先测试缺失和错误数据，不创造价格、概率或时间序列。
- [x] 在总览保留分类筛选与原有数据状态，用同批涨跌分布呈现方向、数量和缺项。按控件和数值基线对齐，简化重复栏目、日期和说明，保留风险和筛选结果。没有合格观测不绘图。
- [x] 详情复用已有日线，展示标的、期限、价格口径、时间范围和走势，不增加请求。保留原 K 线、研究警示、历史频率和不足原因。验证代码或批次不符、日期紊乱、口径切换及空数据。
- [x] 测量不同宽度、放大字号和缺项下的首屏文字、数值、几何位置与键盘操作。核对图形和原数据一一对应，图意可读且不只依靠颜色。
- [x] 跑前端构建、类型、单测、三套浏览器回归和后端关联检查。记录失败和回退办法。

### ETF-20261229-11 复核

- 两种图都用真实历史字段。前端 434 项、响应式 30 项、登录环境 7 项、主流程 52 项、关联接口 16 项通过。逐只核对柱位、日线点位、口径切换和键盘读数，25 种宽度对齐通过。
- 设计复核发现分布图的报价与收盘口径容易混淆，且逐项只靠鼠标提示。增加可见口径、键盘逐项访问和读屏名称后复验。显示范围、样本不足与仅供回看状态继续保留。
- [ ] 独立记录远端检查、固定镜像、实际环境和普通账号真机验收。保留原有发布门槛。

## ETF-20261229-12 总览图形与基金首行的均衡布局

- [x] 以同一份历史观测复现新图使首行下移的问题，记录两个版本首行和可见行数。范围为原生决策总览、涨跌图布局和相关响应式测试。保留同一项界面提案，不改变接口或行情。
- [x] 桌面让涨跌分布和六个分档并排，手机让折叠的优先关注与指标按钮同行。中间宽度防止数字黏连。无图、无关注、展开、筛选和完整指标模式均保留操作顺序。
- [x] 桌面 1440 × 900 首行不超过原版下方 30 像素且完整显示至少六行，手机 390 × 844 首行不低于原版可见位置。测试 320 至 1920、键盘、触控、长名称、放大和各档位。按钮高度至少 44 像素。
- [x] 收盘样本中出现了两只同名基金，在同一预览中标明两个代码，分布图逐只关联正确代码。保留两条独立原始记录和各自的跳转。手机不能只在标题属性里保留代码，需要检查两组代码的可见宽度及同号不同市场。
- [x] 复验构建、类型、浏览器和接口。
- [ ] 固定两个提交并各自核对 CI，合并后查主干镜像。若场地门槛未过，保留正式环境不动。

复核结果如下。

同一输入下手机第一张卡较改版前上移约 33 像素，桌面首行下移约 22 像素，完整显示六行。窄屏同名代码全部可见，按钮顶边和高度同步。常规、字号放大和历史回退各 25 种宽度通过。前端 435 项，浏览器 31、7、52 项，后端关联 16 项通过。两批各 34 只逐点复核通过。仍需另验主干制品和真机。

## ETF-20261229-13 本机盘中全量报价超时

- [x] 以合并后的总览和详情主干为基线。核查本机计算、任务服务、行情服务、组合来源与既有快算重试的调用顺序。仅调整盘中全量报价失败后的处理，复用现有来源时戳、交易日和时效判定。
- [x] 先经隔离 SQLite、可控新浪来源和真实任务执行链复现明确超时未重取，验证首次失败审计、二次成功和失败、部分返回、非交易时段、来源权限、实际范围、超时跨边界与不串任务。
- [x] 只允许已准入的本机私有研究公开组合在有效盘中同源同批重取一次。保留正常回退和原有校验，快算、闭市、策略、调度、导出与生产数据不改。
- [x] 按专项、全量、编译、前端语法、迁移头和差异复核依次验收。记录失败和回退。独立复审、分支与合并后主干检查、镜像和正式采用分开核验。

复核结果：首轮复现四项失败。修复后专项 369 项通过，全量 4051 项通过、25 项跳过。另核完整范围 17 组模拟网络场景。编译、脚本语法、迁移单头与差异检查通过。独立复核确认全量按调用判断，快算按实例控制。远端检查、镜像及正式时效以各自回执为准。

## ETF-20261230-01 展示端历史批次读取

- [x] 用单条缓存、已发布两代和指定历史批次重现来回解析。覆盖数字、摘要、并发、指针损坏、现用身份及回退。
- [x] 只改展示读取与对应测试。检查总览、详情、图表、市场和持仓读取共用的历史标记。保留身份、完整性、时效、回退指针和非文件存储接口。
- [x] 在同一基础镜像用同一份只读样本交替量测读取次数、峰值与时间，独立复审，验专项、全量和合并提交。
- [ ] 后续逐项核盘中后三档实际延迟与生产者准入，记录真实执行和隔离结果。

复核结果：历史选择器与完整摘要两项先复现重复装载。初版缺少匹配指针后的末次读回，增加失败反例后恢复该检查。专项 243 项通过，全量 4,055 项通过、25 项跳过。同一基础镜像、单条缓存、固定历史批次连续读取四次，六轮交替测量。每轮整包解析由八次降到一次，耗时中位数 5.431 → 0.685 秒，独立进程峰值中位数 161.84 → 122.74 MiB。该测量限于历史批次读取。 独立复核无阻塞。远端与主干 CI 待按提交核实。

## ETF-20261230-02 尾盘快算和重传衔接

- [x] 从调度入口复现受理跨档和全量日线反复装载，保留旧分支实际首收与失败证据。先测 14:45 → 14:50、14:50 → 14:55、14:55 → 15:00 正负边界。
- [x] 重传实际落账后可进入原有的一次相邻快槽衔接。逐次复核输入、持锁和待领状态，失败、撤销、超过首分钟或已领均停止。新档独立取价和首收。
- [x] 只在快算本轮、独立只读校验且全列输入相等时复用历史分析。保留共享会话、最终导出、单位、任务、时点、策略、范围、报价与快照核验。对照原结果并保留变更反例。
- [ ] 按固定提交验证远端检查、完整历史回放和隔离接收。正式两日时效与模拟结果单列。

复核结果　专项 619 项通过、1 项跳过。全量 4,067 项通过、25 项跳过。采用真实调度入口、独立账本和模拟回执复核 24 组边界，3 组接续成功，21 组按预期停止。同一份历史库交替测量八轮，每轮三次校验均返回相同完整清单。每轮耗时中位数从 3.302 秒降至 3.029 秒，命中时单次中位数从 0.903 秒降至 0.731 秒。

## ETF-20261230-03 生产者切换前核对登记原件和双触发器

- [x] 发布回退材料只存本机。核对旧清单，验证本机 Docker 备份与恢复，云端只保留必要运行状态。
- [x] 固定登记表的 Git 换行。复现 Windows 检出与镜像摘要差异，保留原件并逐字节核对，不改变批准内容。
- [x] 为已采用双触发器的任务增加显式保留模式。先测原工具不支持的路径，再核已审计划、双身份、原动作、窗口和独占设置，默认仅预览。
- [x] 用隔离测试验证备份后复查、只改动作、原主体与定时不变、故障回退及漂移拒绝。原八触发器入口保留。
- [x] 复验登记表、调度与发布检查，执行全量测试，补充运维说明和变更记录。正式资格、发布窗口与人工批准分别验收。

复核结果。专项 162 项通过。全量 4,081 项通过、25 项跳过。任务调度的变更与回退在隔离替身上验证。现场只读核对两组窗口，不执行替换。三种换行设置下的登记原件与镜像逐字节相符。本机断网 PostgreSQL 使用两次独立实例，恢复 1,000 行合成记录，拒绝截断归档。正式数据恢复、真实生产者批准和切换均未完成。

### ETF-20261230-04 · 云端不生成备份

- [x] 复现旧更新、部署与定时示例仍可在云端备份、构建或拉取研究数据。固定本机备份目录及误调用拒绝测试。
- [x] 停用危险旧捷径，保留本机工具，去除展示容器的备份挂载，修订在用指南。不碰运行实例、现有卷及正式任务。
- [x] 在本机 Docker 禁网验证拒绝路径、隔离导出、校验和与恢复，核对实际编排后运行专项及全量测试。
- [x] 复核部署差异和备份路径负例。
- [ ] 合入前核对同 SHA 检查，合入后单独核主干制品。生产替换按原门槛验收。

复核结果。Windows 首轮全量 4,083 项通过、39 项跳过。随后调整本机备份脚本的 Alpine 兼容性和对应断言，最终专项 143 项通过、19 项跳过。跳过的 19 项另在本机 Linux 容器中全部通过。编译、前端语法、单迁移头及差异检查均通过。最终提交的全量结果以同提交 CI 为准。 运行目录、正式任务及数据库均未变更。

### ETF-20261230-05 · 降低连续展示包发布峰值

- [x] 分开测量接收服务和发包进程，复现连续接收和重传时额外解析历史包的问题。
- [x] 发布端复用已验证的磁盘内容摘要。冷启动重新验证，保护原子提交、双指针、历史去重、实际文件变化识别和容量限制。
- [x] 轻量展示编排显式使用单项读取缓存。对照连续收包、穿插读取、损坏文件、历史回退、并发读取及冷启动。
- [x] 运行本机隔离 Docker、专项及全量测试。
- [ ] 合入前按同一提交核查远端检查，展示站发布与生产者资格分开验收。

复核结果。本机全量 4,091 项通过、39 项跳过。此前专项 171 项通过，追加并发用例后滚动发布专项 19 项通过。编译、前端语法、单迁移头和差异检查通过。本机 Docker 禁网测试将接收服务与客户端分进程运行，使用同一组隔离夹具，四次连续推送后重传一次。两版各三轮，单项缓存并穿插读取，使用轻量展示配置的内存分配参数。接收进程峰值中位数从 238.07 降至 199.46 MiB，结束驻留从 163.10 降至 157.07 MiB。首收耗时中位数从 0.96 增至 1.07 秒，重传从 0.69 增至 0.83 秒。仅为本机同输入对照。

### ETF-20261230-06 · 保护日线刷新窗口首日的昨收

- [x] 隔离复现滚动窗口丢掉已验证昨收，按历史来源、交易日期、口径、内容与摘要核实。
- [x] 仅在同一腾讯日线、窗口最早交易日、除缺失昨收外全部一致时保留原行；不得拼接不同来源或补造昨收。
- [x] 覆盖缺失、修订、乱序、来源变更、旧摘要异常和重复刷新。核对接入版本，复跑独立数据与全量测试。
- [ ] 固定提交并独立核验发布结果。正式数据库、任务和生产者切换单独验收。

复核结果。日线专项 62 项通过，相关模块 225 项通过。全量 4,105 项通过，39 项跳过。编译、前端语法、单迁移头及差异检查通过。 隔离验证先缺失、再补齐、再缩短日期范围，已核昨收不丢失。正式存量尚未改动。

### ETF-20261230-07 · 展示端按需精简

- [x] 先复现当前编排和观测对后台进程的依赖，默认保留三角色检查。
- [x] 仅显式选择单接口模式。阻止残留角色、错误挂载和跨模式复用观测记录。
- [x] 本机验配置渲染、单服务角色、数据库低内存参数与回退，对照实际资源。
- [ ] 独立核对主干、正式资格及部署阻塞。不得改动正式任务或数据库。

复核结果。本机全量 4122 项通过、39 项跳过。专项 211 项通过，编译、前端语法、单迁移头、差异检查通过。 本机单接口与数据库隔离联测通过。真实采用仍待容量、校时、登记、正式发布凭证和独立验收。

### ETF-20261231-02 · 恢复前端依赖审计

- [x] 复现依赖安全检查失败，确认受影响的依赖链与上游补丁。
- [x] 仅更新测试依赖的锁定版本、来源和校验值，保留审计策略及运行时依赖。
- [x] 在本机隔离环境按锁安装，核对依赖树、前端类型、用例和构建。记录剩余告警，合并与正式发布分开核验。

复核结果。隔离按锁安装并验证依赖包摘要，前端类型、435 项单测、构建及后端 12 项相关检查通过。同机两个隔离构建的 48 个资源逐字节一致。高风险告警由 1 项降至 0，剩余 5 项中等告警。本改动不代表部署。

### ETF-20261230-08 · 闭市全量报价故障处理

- [x] 复现已有日线齐全、首路报价超时造成的闭市缺项。
- [x] 仅同一次本机私有完整报价、明确闭市研究、同一已验证交易日限次重取。保留盘中边界、来源审计、完整性与非实时限制。
- [x] 验证跨日、超时、非首源、缺项、权限错误、结算临界时刻及重复超时。
- [ ] 固定候选，核对同提交检查与真实资格，正式采用另验。

复核结果。本机专项 237 项通过，全量 4135 项通过、39 项跳过。全量运行时的父提交与合并提交树相同，已核对实际改动文件摘要。编译、前端语法、单迁移头、差异检查通过。 闭市行情仍为非实时。正式采用条件未通过。

### ETF-20261231-01 · 仅展示服务的空闲内存

- [x] 以单条目读缓存复现数据已闲置但仍持有解析树的现象，核对准入和内存边界。
- [x] 仅在显式配置、对应展示目录和健康检查时机清除过期的内存引用。不等待读写锁，不增加后台任务。
- [x] 验证默认关闭、读取延长、锁竞争、活跃引用、前代、同包重传、健康和冷读代价。
- [x] 本机隔离对照和代码核验，区分正式采用条件。

复核结果。专项 113 项通过。完整回归 4144 项通过、39 项跳过，无失败。隔离实等 300 秒后，健康检查释放空闲引用，下一次读取能恢复。冷读增加耗时，峰值未下降。正式容量、时钟、登记和发布均需另验。

### ETF-20261231-03 · 生产者登记原件和运行版本

- [x] 本机复现旧原件缺少在用与回退身份、单对查询接受重复字段以及部署预检遗漏生产者版本字段。
- [x] 统一登记文件读入边界，固定发布所用原件摘要。仅增加显式只读文件覆盖，缺文件不创建，旧拓扑与仅接口拓扑各自验证。
- [x] 逐个容器核对两个生产者版本字段、实际只读挂载、两次摘要、运行集合和目标与回退。镜像版本独立核对。
- [x] 本机断网演练已批身份切换、回退与拒绝。不得改线上挂载、批准身份、数据、正式调度或时钟。

复核结果  专项扩展至十五个文件，484 项通过、1 项跳过。完整后端 4153 项通过、40 项跳过，无失败。编译、前端脚本语法、迁移单头和差异检查通过。本机核对摘要与身份 7 组，断网容器核对 12 组，另验 Linux 链接拒绝。正式变更仍受容量、校时、批准身份、发布摘要和窗口限制。

### ETF-20261231-04 · 三个月历史样本接续复核

- [x] 对已冻结的本机日线和更早的同源记录，复核不足、自然新增及已达标撤回。原算法和最少独立样本门槛不变。
- [x] 先测错摘要、错来源、换口径、时间穿越、重合期差异、量额错误、非连续交易日、重复字段和无资格记录。仅接受合格的连续末段。
- [x] 全部计算用内存副本和原始预测模块。对照全部启用背景及批准展示范围。保持正式库、已下载原件和网站不变。
- [x] 本机隔离接续复核，回归代码、检查时序、重复运行并与既有研究结果逐项比对。只交付诊断结果，不启用新预测或自动发送。

复核结果  合成专项 46 项通过。完整后端 4199 项通过、40 项跳过，无失败。两份新文件通过 Ruff，编译、前端语法、迁移单头和差异检查通过。接续前后可用性与独立重算一致。旧盘中夹具残留未来快照的顺序失败已另行复现，待单独隔离。未导入正式数据或改变参数。

### ETF-20261231-05 · 隔离盘中预测测试快照

- [x] 在仓库原测试上固定“次日盘中试算、当前看板、历史详情”顺序，定位两项读取失败的来源。
- [x] 只在产生模拟快照的测试模块内回滚未提交的写入，不改应用读写、共享测试库配置、交易时间、预期结果或保护规则。
- [x] 验证相同及倒序组合、写入前后已提交状态、扩展回归和前后文件摘要。旧快照与原历史测试不变。
- [x] 复核修复前后的写入路径和测试断言。合并请求与同提交检查单独留证。

复核结果  指定顺序与逆序各 6 项通过，事务结束后均未留下本次生成的快照。原 225 项和另 2 项背景数据检查共 227 项通过。完整后端 4199 项通过、40 项跳过，无失败。编译、静态检查、前端语法、单迁移头和差异检查通过。未变更生产代码、登记、部署或正式任务。

### ETF-20261231-06 · 显示涨跌的价格口径

- [x] 用合成行情复现无效价格保留涨跌、历史回落套用报价涨跌、收盘基数与报价基数不一致。锁定原始涨跌、日期、非实时和禁止操作语义。
- [x] 只在报价读取和旧展示包投影过滤错配字段。检查详情、自选、目录、持仓与本机摘要共用路径，不重写已签名数据，不修改行情、指标、研究策略与样本门槛。
- [x] 首页桌面与移动标明收盘、报价、暂算和待核口径，混合数据逐行区分。自选、目录和详情标明报价。历史收盘不能显示独立报价的涨跌。
- [x] 验证前后差异、有效零值、过期状态、未知口径、布局对齐、前后端回归、构建和独立评审。生产资格另验。
- [x] 覆盖全局搜索的报价变幅，验证本机摘要继续拒绝原始错误类型，过期回落保留历史口径。
- [x] 在共享数字工具增加严格有限数检查，供原始报价、旧包投影和摘要三处复用，拒绝布尔、字符串与超范围值。

复核完成。本机完整后端 4235 通过、40 跳过，前端 443 通过，类型检查和生产构建成功。Chrome 和 Edge 各五种视口核对四页，共 40 组。另在桌面和移动视口检查混合口径、历史回落和全局搜索。独立验证 24 组摘要接收与过期边界，原始展示内容保持完整。完整摘要预检与投影一起复审通过。生产资格、部署和用户签收另验。

## ETF-20270101-02 休市与跨年夹具

- [x] 在未加快算改动的基线上独立复现对账与板块测试失败，检查交易日与最新快照的真实选取规则。
- [x] 用已核验交易日检查未到期、已到期结果，另验休市日未知。板块数据在独立事务内按测试库已有日期构造并回滚。
- [x] 正反顺序、全量、编译、脚本语法及单迁移头校验，独立评审并记录实际结果。

**复核** 基线两个失败均已单独复现。正序 9 项、反序含日历与准入 46 项通过。全量 4236 项通过、40 项跳过。编译、脚本语法、Ruff 致命错误规则、单迁移头与差异检查通过。独立审查通过，原应用与交易日历无改动。

## ETF-20270101-01 盘中快算单轮历史分析

- [x] 复现六个短档并定位重复开销。覆盖命令行入场、内部三项任务、导出与传输前复核，分开验证跨轮隔离和共享事务。
- [x] 仅在同一次命令内复用相同输入的派生历史分析。保留每次真实重读全列、任务和快照校验。保留导出事务独立复算。
- [x] 先跑回归反例，再验证专项、全量、编译、语法、迁移头、受控复审与固定输入基线回放。

**复核** 本机九个文件 439 项通过。日期夹具修复合入后，十一文件复测通过。全量 4237 项通过、40 项跳过。编译、脚本语法、Ruff 致命错误规则、单迁移头和差异检查通过。 两项新增反例已转绿，独立复审和调用链核对完成。固定候选后复测六档，合并后的制品及正式现场单列。
