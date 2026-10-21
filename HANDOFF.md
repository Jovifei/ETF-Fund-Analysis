# 当前工程交接

**2026-11-30 当前证书与入库收尾**：复核HTTPS严格校验及26项合同通过，证书有效至2027-02-28T18:39:33+08:00，公网指纹64639af925b4。重新加载前公网已是新证书，本轮仅检查配置并平滑reload，不归因续期签发。应用仍为1.0.14/7f4eea6，main/Tag六条CI成功；发布与CI收尾文档转独立分支提交，生产Tag不移动。旧证书过期段落属于当时观察，当前已非阻断；certbot-renew.service失败原因仍待核，timer仍存在。见[证书回执](docs/audits/HTTPS_CERTIFICATE_20261130.md)。

**历史复核（2026-11-30T19:10:32.498531+08:00，证书当时已过期）**：Tag复跑三条CI已各自读回success，最后主CI于北京时间2026-11-30 01:02:35结束，精确SHA7f4eea6；不使用新Tag工件替换已验原main镜像。当时应用内网1.0.14/鉴权正常，三角色原镜像运行、重启0；公网TLS严格校验失败，所呈证书于2026-11-30T12:44:16+08:00过期。凌晨的网站验收是当时实证，不能当作该次检查时HTTPS有效。仅记录新问题，未改证书或部署。详见[CI最终回执](docs/audits/CI_V1_0_14_FINAL_20261130.md)。

**2026-11-30最终上线结果（优先于下方进行中及历史记录）**：网站https://etf.joviluma.com已于2026-11-30T00:43:00.458183+08:00（Asia/Taipei）部署1.0.14并验证；源码7f4eea6、Tree56d55431、固定Tag v1.0.14已远端读回。实际服务器镜像ID7d41ddc92ef2，来自CI索引3c2ad8b64af5同一已校验归档、20层逐项一致。恢复库兼容/最终SDK回归/生产schema通过；公网26项、Chrome桌面及WebKit手机视口10个未登录路由、三角色状态/镜像/重启0/错误计数0均通过。首轮公网ConnectTimeout已自动回退并复验13，最终第二次切换通过，未改Nginx。仅CLI，未控制桌面或Bot；登录后业务、真机、自然槽、正式Gmail/18:00仍待验。完整身份/回退/限制见[发布回执](docs/audits/RELEASE_1_0_14_20261130.md)；[独立测试prompt](docs/audits/WEBSITE_INDEPENDENT_TEST_PROMPT_20261130.md)由Jovi转交。Tag复跑三条CI已各自读回success，最后主CI于北京时间2026-11-30 01:02:35结束，精确SHA7f4eea6；不使用新Tag工件替换已验原main镜像。部署前main三条已成功。Hub仍连接拒绝，未伪造上报。


> **2026-11-30 00:35后接续，以此条及实时回执优先**：Jovi再次明确仅CLI，不控制桌面、不操作Bot。Docker29.7.2已实时就绪，复用已下载完整ZIP，384775220字节/API SHA ec2489c5f4afe55dce86fd3ca4a0f823525fed20ad1328517a83864910ac6f2e；tar SHA10bcf838f962c131cf9a5af4f93a1795aaab1aba9b5272766f985081403a26f6。最终镜像在原隔离恢复PG上schema/页面/CSP/401/404及非root均通过，镜像内AKShare1.20.70的原腾讯离线回归1通过/退出0。785份源/版本输入未变。**当前切换事务正在执行，尚未据此宣布上线成功或创建Tag。**
>
> 证据仍在`E:\AI_Tools\Codex\tmp\etf-runtime-20261129-01`。Docker29索引ID3c2ad8b64af5→linux/amd64清单25ed71260f66→服务器Docker26配置ID7d41ddc92ef2，从同一已校验归档重算摘要链，服务器20个RootFS层逐项一致，非重建/替代镜像。`image-identity-map.json`、`main-image-validation.json`、`final-image-sdk-test-3.json`及`image-staged-server.json`为准。
>
> 首次预检发现工具漏传原部署环境文件入口，导致生产/禁Mock为空，未停止生产。只给Docker Compose传原容器标签声明的`/opt/china-fund-decision/.env`路径，未打开/回显或修改凭据内容，公开配置与运行中基线逐项一致；新事务助手`/opt/china-fund-decision/backups/deploy-website-r14-bcd18953604f.py`，SHA bcd18953604f5a9a3baf4073efcd0758ca39cdecdc4b270faea5144e90734f55，self-test及`website-preflight-envfile.json`通过。最终仅镜像、APP_VERSION、MARKET_PROVIDER三类差异，生产者29fe/9efe身份保持。
>
> `apply-and-verify.py`已启动；它在apply成功后自动跑公网21项、三服务/数据库/脱敏日志/迁移检查、桌面Chrome与WebKit手机视口10路由，任何后验失败会调用同助手rollback。恢复本会话时先读`website-apply.log`、`website-deployment.json`、`website-deployed-http.json`、`website-runtime.json`、`website-browser.json`和可能的`website-postcheck-rollback.log`，再核实时公网/容器，勿重复apply。独立测试prompt已写`docs/audits/WEBSITE_INDEPENDENT_TEST_PROMPT_20261130.md`，由Jovi转交，不主动联系测试Bot。

> **2026-11-29 23:00左右网站发布准备断点（本条优先于下方历史）**：PR #73 已以 merge 合入 main `7f4eea6d17c5ae3791e24230ced7ce3426820aef`，Tree `56d55431c43646291809b15990b4960d6af1e9c3`。受验候选 `3ffc83c6e12044bb4765a9fe32d427bad86645fa` 与 main Tree 完全相同；PR四条CI、main三条push CI均成功。应用源码为1.0.14候选，**生产仍为1.0.13，未切换、未创建v1.0.14 Tag**。本轮达到AGENTS约两小时边界，停在工件取回，不能称部署完成。
>
> 工作仍在主目录／原修复分支，未建工作树、未切换本机分支。新增提交38e637c（ETF-20261129-03，非Mock标识必须显式false）及3ffc83c（04，四处版本同步）已推送；原有tasks两文件修改保留。收尾文档和操作记录有未提交修改，应保留，不要reset。不要修改旧轻续交接文件或用其旧SHA覆盖本条。
>
> Jovi再次纠正后已停止Bot客户端操作：本轮只曾打开客户端及云电脑的连接中／仅观看入口，没有取得控制权、发送消息、输入远程命令或触发例程。**网站部署走现有SSH `aliyun-etf`，无需Bot。** 正式Gmail采用／18:00另验；不得把旧摘要里的邮件路线当网站前置，不再索要Bot管理入口，不补发、不用旧正式包或另启发送者。

## 本轮已实证的发布前置

- 证据根 `E:\AI_Tools\Codex\tmp\etf-runtime-20261129-01`。最终1.0.14版本合同2通过；完整后端3277项中3252通过／25跳过、0失败／错误、退出0，1091.669秒。785份源／版本输入前后不变；入库后31份原始字节相同、754份仅CRLF/LF差异，零其他差异。见 `release-full-1/receipt.json`、`release-source-binding.json`、`main-merge-binding.json`。
- 指定Magpie DeepSeek Flash完成补丁／版本／部署事务只读审查，实际模型及工具结果通过，父代理独立验证；两个早期大材料审查超时已保留诊断，未采用。子工具输入已核仅Read、无凭据路径。C2C doctor仍为workspace_mismatch，没有ChatGPT远端审阅，不得重启或删除其他工作区的连接冒充修复。
- main CI：ci `46272787006`、workspace-ci `46272787151`、audit-platforms `46272787122` 均成功。见 `main-ci-final.json`。PR #73已关闭合并，无需再次合并或再跑同一业务修复。
- 生产旧三服务镜像仍为 `sha256:8e69b308a9b3dbed43b37e3527e6c50d28f2404425464340ccaea361d6ae7069`；原Compose `/opt/china-fund-decision/etf-deploy-e542273/new.yml`，外部网络 `china-fund-decision_backend`，API宿主127.0.0.1:8080。旧角色api／worker／scheduler都保留，未停止或重建。运行APP_VERSION=1.0.13、local_bundle、scheduler=false、mock fallback=false；声明生产者SHA仍29fe6e3，不能随网站镜像盲改。
- DB备份 `/opt/china-fund-decision/backups/pre_release_1_0_14_20261129T134242Z.dump`：443740953字节，SHA256 `eb33f08d4a3d690914e342a2ec368567dcccef1a7088b9d64e110401aaa1e88c`，TOC463；确认备份库就是应用实际连接的库。下载在 `E:\Claude_allow\Download\Codex\ETF-1.0.14-backup\`，SHA复核通过、NTFS权限收紧。实际隔离PG恢复109秒退出0，45张public表，迁移头b7c8d9e0f1a2与源码／生产一致；真实角色／ACL没有恢复到测试角色。
- 隔离恢复库容器 `etf-r14-restore-20261129-1355`／ID `04e8096d66f9fa3ed8aa49dc2c8e87ada817f45b6c2da432e5d0d934a2e5b579`，network=none，已在收尾停止，数据保留在证据根 `restore-data-1`。下次核对ID／标签后启动它；不要再次pg_restore到已有库。`restore-environment.json`／`database-restore-receipt.json`为准。
- 原Compose已备份，SHA `ee0148b51fcf29e112430ea07916d4a9ea09be482d800a47764716dcd22b949e`。同前缀 `.local-store.tar.gz` 219864686字节、SHA `ddf68f72db9126c41778ef1a4bdc00ccc4773e9dcecf485da09165ef6d4432db`，gzip通过、前后80项元数据一致；`.registry.json` SHA `17ff5c15bbae181708ccbdf18e6a4a432ba51a3be76dd61127ad7c852e6e8224`。未读取／导出.env或AI-key挂载内容。
- 公网当前1.0.13的21项页面壳／静态／CSP／重定向／401合同通过。旧 `audit_workspace_deployment.py` 把现用307别名误判为200失败，原失败保留；不要改写为原脚本通过。现用契约见 `verify-public-website.py`，两别名应307到`/#etf-decisions`。正常登录、真机、自然槽和实际邮件均未因此获得验收。

## 唯一当前断点：主干镜像尚未取回校验

main的生产镜像工件：artifact ID `15315533656`，名称 `production-image-46272787006`，ZIP384775220字节，API SHA256 `ec2489c5f4afe55dce86fd3ca4a0f823525fed20ad1328517a83864910ac6f2e`。不要用旧QA镜像13cd29a8或旧PR工件替代。

GitHub下载工具已取回引用，但本机传输慢；第一次校验调用遭Node运行时空闲重置，未执行，重新初始化后才开始传输。阶段结束时已重置自有下载内核，**只留下180830181字节未校验部分文件**：

`E:\Claude_allow\Download\Codex\ETF-1.0.14-release\main-7f4eea6d17c5ae3791e24230ced7ce3426820aef-15315533656.zip.part`

部分文件SHA `ff5c99f61c22335fb5732914b75c286a821ae3ab73820596e67e34375c171e64`，不是完整工件SHA，不可改名冒充ZIP或用于部署。见 `artifact-download-stopped.json`。没有把已签名下载地址写入交接；引用应只在下载工具与客户端内存间传递，不打印或落盘。

## 下一阶段按此顺序执行，不再重跑未变的业务修复

1. 刷新main精确SHA／CI／生产状态，保留Owner修改。取回上述同一工件；可设计严格校验Content-Range的断点续传，或以新文件名完整下载并保留旧部分文件。现有 `artifact-downloader.mjs` 只支持首次完整下载、已有.part会拒绝、超时10分钟；不要原样无限重试。所有下载先在E盘Codex下载目录。
2. 完整ZIP必须匹配上述API SHA。检查其中tar校验、release-inventory的source_sha=7f4eea6、Tree=56d55431、版本1.0.14、迁移头b7c8d9e0f1a2。镜像ID尚未读回，不能猜。`test-release-image.py` 已准备但**未执行**；需先核对并启动已有隔离恢复库，再做实际最终镜像／schema／页面与401兼容测试。必要时修验证器，不改已封定业务源码来适配工具。
3. 最终镜像通过后传到原SSH服务器，核Docker加载的不可变ID／源标签，设置唯一release标签。服务器空闲磁盘本轮观察约6.2GB，重新预检，不在服务器构建，不删除旧回退资产。
4. 服务器事务脚本已保护暂存为 `/opt/china-fund-decision/backups/deploy-website-r14-fce9831b3530.py`，SHA `fce9831b3530883778127f05ae5923ffd06f8b0961cf9a3038082b9d47515096`，仅self-test执行过，preflight/apply均未执行。参数需 `--source`7f4eea6完整SHA、`--tree`56d55431完整Tree、`--image-id`来自实际清单。脚本核最小配置差异、非root UID、备份、local_bundle、禁Mock／禁scheduler和生产者身份，先用一次性容器校验真实配置，再允许切换；部分停止／健康失败会恢复旧角色。配置只拟更新镜像、APP_VERSION=1.0.14、MARKET_PROVIDER=composite，生产者三项身份不变。
5. 通过preflight才执行apply；查API／worker／scheduler、错误摘要、401、真实静态资源与公网21项合同。失败立即rollback旧服务。只有实际成功后才创建固定Tag v1.0.14并记录源码／镜像／校验值／部署时间和结果；正式邮件／18:00仍另验。补齐版本页、STATUS、HANDOFF、OPERATIONS与任务review；按Jovi规则询问当前项目知识库的更新分类，未获新确认不要自动写知识库。

Hub revision本轮WinError10061连接拒绝，没有上报成功；草稿 `hub-pending-status.json` 缺实时revision，不是有效已发送事件，不自动反复重试或伪造revision。下一轮仍使用实际主目录／实际分支身份。

以下为各阶段历史，旧“尚未提交／draft”等说法不得覆盖上面实时身份。

> **2026-11-29 最新接力**：本轮183项专项和最终双环境全量已过：Windows3246／25跳过、Linux3249／22跳过，零失败／退出0；跨平台及合规专项覆盖3271／3271用例。Windows637／Linux647文件前后未变，共有637份相同，汇总在 `etf-mail-api-20261129-01/final-evidence.json`。网页及邮件修复按变更编号01／02提交到原分支，实际SHA以Git和工具交付回执为准，未部署。指定API DeepSeek Flash实际运行证据核验，父代理纠正摘要637误写337；C2C当次连接失败未作远端审阅。Jovi已澄清禁止发Bot消息，但允许直接修运行文件和发件设置，继续备份／隔离验收后安装；不另启发送者、不补发、不用旧包。18:00实际绑定与送达仍单列未验。见 [本轮记录](docs/变更记录/ETF-20261129-02.md)、[正式清单](docs/handoffs/ETF_MAIL_ACCEPTANCE_20261128.md)，下方为历史。

> **2026-11-29 性能续修最新接力**：本机后端 3152／25 跳过、前端 323、四引擎浏览器 296，通过；同运行时三次 TBT 185／85／71ms、LCP <1.5 秒、INP 80ms、无障碍 100，API P95 230ms／零错误。最终镜像 `13cd29a8…` 的 43 资源严格相同，迁移、真实容器 HTTP、同代 34/34 local_bundle、合成恢复通过，父进程已重算备份和清理状态。完整机器证据 `E:\AI_Tools\Codex\tmp\etf-perf-20261129-01\final-evidence.json`；当前继续补 Linux 3.12 全量，然后同提交 CI／合并门禁、新生产备份与回滚。原正式发件入口在原生 Grok Bot → ETF Bot → 动态，不再索要业主不熟悉的“管理链接”；可见三个槽但编辑只生成聊天草稿，已清除未发送，云端源码和 18:00 未核。未提交、合并或改生产；不要把本机通过宣称邮件恢复。详见 [ETF-20261129-01](docs/变更记录/ETF-20261129-01.md)。不补发、不用旧正式包，17:40 与 18:00 分开验。

> **2026-11-29 网页指南验收**：按知识库 00／02 指南验收并修复同步鉴权阻塞事件循环。最终原生后端 3140 通过／27 跳过，鉴权专项 88 通过／1 跳过、修复后四引擎账号 24 及刷新／离线／搜索 12 通过；前端 273 与本阶段完整浏览器矩阵 280 保留对应版本边界。同条件 30 VU 错误率 0.00%、P95 3161.08ms，超过本轮 500ms 目标；额外 TBT／无障碍及生产门禁仍未完成，不称全面全绿；本轮未提交、合并或部署。详见 [ETF-20261128-04](docs/变更记录/ETF-20261128-04.md)。 不联系 ETF Bot、不补发、不用旧包。

> **2026-11-28 本机运行与发布准备**：Jovi 不再要求向 ETF Bot 发消息，旧导出待授权已取消，不再催问。固定 `5850470` 的完整测试证据复核通过；本轮真实 Uvicorn／ASGI 生命周期及健康、页面、资源、CSP、401／404 冒烟通过，前端 43 个文件与此前已验收构建一致。只改文档，业务／测试不变；工具目录生成按实际提交固定的源码／前端准备包及清单。Docker 两个本地引擎管道不可达，镜像构建、实际生产身份／备份／回退以及 Box 缺图、18:00 绑定仍未验，因此未部署。详见 [ETF-20261128-03](docs/变更记录/ETF-20261128-03.md)。

> **2026-11-28 正式邮件续修**：Jovi 已授权 ETF 项目知识库更新，既有当前进度／工作流两页已追加并字节读回。主项目新分支 `修复/ETF-20261128-正式邮件验收` 已修本机 status 后晚到包另建 eod／late 的漏洞，补强专项 64 项通过，最终后端全量 3133 项通过／25 项跳过／0 失败，退出码 0，修改源码／测试前后字节一致。正式 ETF Bot 三档及主 Bot 全例程列表均未见 18:00 结算；尚不能排除其他执行方。实际 Box 发送实现／完整例程、并行执行者和回退能力还未导出，不能安装或宣称正式邮件修好。例程编辑实际是 Bot 消息入口，当前只读导出消息尚未发送；没有试信、补寄或触发任务。参见 [ETF-20261128-02](docs/变更记录/ETF-20261128-02.md) 与 [正式邮件验收清单](docs/handoffs/ETF_MAIL_ACCEPTANCE_20261128.md)。

> **2026-11-28 本轮接力**：Jovi 已改为以当前最新版修复仓库，不再等待 `39e9370`。工作在主项目目录的新分支 `修复/ETF-20261128-仓库修复`，已吸收 `63a5d17` 并保留原有文档分类及未提交内容备份。后端 3127 通过／25 跳过、前端 273 通过、浏览器 122 通过，编译／语法／类型／构建通过。测试结束后按授权修复共享虚拟环境并安装本机前端；原生入口另测 73 项、首页字节校验通过。本轮代码、测试、环境恢复及回退见 [ETF-20261128-01](docs/变更记录/ETF-20261128-01.md)，操作错误持续记入 [OPERATIONS](OPERATIONS.md)。未触发生产任务、发信或推送。
>
> 后续现场验收分为三件：Box 图文邮件的同批 PNG／CID／发送前 MIME／收件原件；已核验交易日的自然档同批行情、产包和网站；17:40 结算与 18:00 通知各自的启用和投递证据。本机通知入口尚无计划绑定证据，不可将源码支持写成已安装或已送达。14:30 的现存自然批次已受理，401 所属请求尚无原件，不猜根因。

> **2026-11-10 状态更新**：结构因子主表三列（威科夫/道氏/ATR）、2026-11-09 真实收盘行情与五期限预测已全部闭环，生产已部署镜像 china-fund-decision:deploy-98ba055。展示包 1794246476660 已公网 accepted 接收并同代读回，零迁移安全切流，API/Worker healthy，认证端点 5 期限 34 只 ETF 100% 返回结构因子，旧容器与镜像完整保留支持秒级回滚。详见 docs/audits/PRODUCTION_DEPLOYMENT_RECEIPT_20261110.md。

> **2026-11-09 状态更新**：板块研判与结构因子落地（P0-P6）已全部闭环，生产已部署镜像 china-fund-decision:deploy-0e2f888。零迁移安全切流，API/Worker healthy，公网 HTTPS 及 Vue 前端正常，旧容器与镜像完整保留支持秒级回滚。详见 docs/audits/PRODUCTION_DEPLOYMENT_RECEIPT_20261109.md。


> **2026-11-07 当前状态以 STATUS.md 顶部条目为准**：工作在集成分支 `muse/consolidate-20261107` 上进行（结构线 + Stage B 已合入、威科夫/道氏/ATR 已接入决策、文档已瘦身），main 与生产均未动。本文以下为 2026-10-27 交接记录。

2026-10-27。目标：本机定时采集和确定性研究→有界展示包→网站更新；同批AI解释和邮件需独立投递证据。数据/持仓/配置及回滚资产受保护，不自动交易。

## 当前执行

- 隔离树整理见 `docs/audits/ISOLATED_WORKSPACE_REVIEW_20261028.md`：PR60 `5555225` 已经精确CI及网页源码/工件复审核入 main `0bbc54a`，当前工作分支同步主线。原 `6442c7e` 的唯一夹具修复已等效吸收，四个运行文件暂不接收且原分支保留。两份临时性能库已清理约2.24 GiB，诊断脚本/聚合结果/清理收据留本机，不提交数据库。E根五份Owner草稿已字节备份，快进同步须原样保全，最终状态以本机同步收据为准。

- 10-28 只读复核：17:40 自然槽实际 accepted、网站 Reader 同代34只截至10-28；10-27/28全天分别9/12和8/12交付，仍有早槽数据未齐和一次发送前校验失败。15:00原包的来源报价在重放时已超过8分钟；不得延长门槛或重发过龄包。首次发送前 `ValueError` 的具体分支未持久化，不能归因网络。
- 本地另有尚未推送的 `6442c7e`，与现生产和 main 分离。独立复审发现其接收未经验证的日期字典且 `as_of` 不截断未来背景；仅证明合成的内部服务边界，未证实外部 HTTP 利用或生产发布穿透。新独立分支只修结算测试夹具，不覆盖原提交或变更运行代码。
- PR58 固定 `2f4e8cc` 已合 main `0ceec87`；v1.0.13 网站已受控发布。生产者为固定干净树 `a0d52e4`，CI 烟测镜像 `737fe118…`，消费者期望 a0d/a12 配对，控制登记只读挂载；不把文档/控制提交冒充重新计算的生产者身份。主目录 Owner 未提交文件保留。
- 计划`tasks/plans/2026-10-26-daily-pipeline-repair.md`；10-26事实与JSON证据在`docs/audits/DAILY_PIPELINE_GAP_20261026.md`及同目录EVIDENCE文件。
- 已实现P0诊断、P1日线研究依据与下游输入隔离、P2投影复用及base分组。合法qfq/hfq、非目标背景历史时点、旧闭市证明/旧包兼容均补回归。
- P3 SMTP代码默认停用；Jovi明确稍后配置，继续网站修复。不得启用实际发送或将合成测试称作收件验收。
- `2f4e8cc` 的十项精确 CI 全绿；JUnit 2813 通过/16 跳过/0 失败，独立复核及网页扫描器缺陷关闭完成。网站健康、资源哈希及未认证 401 通过；生产 Reader 34 只日线截至 10-26，同批总览/详情/图表通过。两个 pythonw 任务 Action 已迁移，其余设置未动；手动有限重试578.215秒取得 accepted `1793045670621`，34只/五期限170预测及生产 Reader 同代核对通过；首轮33/34失败保留，自然任务尚未验收。

## 接续顺序

1. 查收 `docs/audits/RELEASE_1_0_13_20261027.md` 和 `DAILY_PIPELINE_PRODUCTION_20261027.json`；本轮手动恢复已闭环，数据源交易日10-26，不充作10-27自然触发。
2. 归档发布收据和状态文档，保留前后备份、旧镜像/store/身份、原任务 XML 与失败证据。正常生产用户 GET、手机和两真实交易日、7–14 日观察分别记账。
3. 独立核快槽时效目标与既有 RPS 历史成员选择缺口；保持旧数值比较、负例和完整资格门槛，不因发布删掉失败。
4. Jovi 后续完成 SMTP 本机隐藏输入后，再核唯一发送 owner、AI 来源、启用/真实收件和缺席通知；当前不得启动发送任务。网页继续使用同项目普通 Chat，不创建 Cloud Work。

保留UNKNOWN/actionable=false/not_calibrated。不得reset/clean/stash、强推、直写生产数据库或清理受保护资产；所有辅助后台进程必须隐藏启动。

## 浏览器认证部署契约

生产保持`AUTH_ENABLED=true`、持久`DATABASE_URL`、`AUTO_CREATE_SCHEMA=false`、HTTPS `AUTH_COOKIE_SECURE=true`；首次管理员由`auth-bootstrap-admin`初始化。已有用户与持仓保留，不把展示库当账户库，不回显凭据。

## 历史备注（2026-10-22，仅存档）

PR [#49](https://github.com/Jovifei/ETF-Fund-Analysis/pull/49) 于 2026-10-16 合并后，2026-10-22 只读远端核验记录当时 main 与调度候选均为 `3d1ab1696653403cab2f6942495a1abc0e8c5dfb`（tree `bd59fa1acc2ca50e9564e8f40e0109a77e0c86e2`），当时「候选未归主线、最终 CI 未结束」等说法属合并前记录。该轮只核对源码、PR 与 CI，未重跑应用测试、未部署、未接触真实数据库，不构成生产验收或当前运行身份证明。当前源码与生产状态以本文最新记录为准；精确 SHA 的 CI 核验见 [STATUS.md](STATUS.md)。
