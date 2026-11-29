# 文档地图

从这里找项目现行入口、按功能整理的文档，以及按日期保存的证据。新增文档放进对应目录，更新本页的入口链接。

| 要做的事 | 入口 |
| --- | --- |
| 查本轮 Gmail 缺图与通知截止修复 | [原包／CID／独占准备](变更记录/ETF-20261129-02.md) · [正式邮件待验](handoffs/ETF_MAIL_ACCEPTANCE_20261128.md) |
| 了解产品、启动网页、继续项目 | [产品说明](../README.md) · [启动和访问](../QUICKSTART.md) · [当前状态](../STATUS.md) · [工程交接](../HANDOFF.md) |
| 提交改动、查编译或测试故障 | [提交检查与错误记录](../OPERATIONS.md) · [逐次变更](变更记录/README.md) · [操作契约](../AGENTS.md) |
| 查本轮网页发布前验收及未放行原因 | [性能及无障碍修复](变更记录/ETF-20261129-01.md) · [知识库网页指南验收](变更记录/ETF-20261128-04.md) |
| 查当前架构和系统行为 | [架构](contracts/ARCHITECTURE.md) · [功能与数据合同](contracts/) · [支撑压力语义](SUPPORT_RESISTANCE_SEMANTICS.md) |
| 查本机、云端与邮件维护步骤 | [运维指南](guides/) · [云端部署](guides/ALIYUN_DEPLOYMENT.md) · [本机 SMTP](guides/LOCAL_SMTP_SETUP.md) |
| 查路线和阶段 | [总路线](PROJECT_MASTER_ROADMAP.md) · [规划](planning/) · [执行计划](../tasks/plans/) · [进度台账](PROJECT_PROGRESS.json) · [进度视图](PROJECT_PROGRESS.md) · [维护规则](PROJECT_PROGRESS_MAINTENANCE.md) |
| 查方法、策略研究和独立验证 | [研究记录](research/) · [美股研究](research/US_MARKETS_RESEARCH.md) · [结构因子](structure_v1/README.md) · [研究源码](../research/) · [验收规则](qa/) |

| 要查的历史 | 入口 |
| --- | --- |
| 环境、版本与交付回执 | [变更日志](../CHANGELOG.md) · [版本专题](versions/README.md) · [审计与发布证据](audits/) |
| 接手和工作沿革 | [交接记录](handoffs/) · [上一轮整理记录](handoffs/CONSOLIDATION_20261107.md) |
| 旧方案、旧用法或已删文档 | [历史归档](archive/) · [旧版使用说明](archive/planning-v1/USER_GUIDE.md) · [从 Git 找回旧文档](guides/HISTORY.md) |

审计收据和历史资料应按日期与对应提交阅读。既有历史记录保留当时的路径，已移除的旧文件可以按 [恢复说明](guides/HISTORY.md) 从对应提交读取。

## 程序引用的固定路径

- [14:30 工作台](ETF_1430_DECISION_WORKBENCH.md)、[支撑压力语义](SUPPORT_RESISTANCE_SEMANTICS.md)、[本地 Agent 提示](LOCAL_AGENT_PROMPT_ETF_1430.md) 由工作台合约测试检查。
- [交付范围](DELIVERY_P0_P4.md) 由研究配置引用。[Bundle 身份手册](BUNDLE_IDENTITY_AND_WEEKEND_RUNBOOK.md) 由身份检查脚本引用。[盘中刷新节奏](INTRADAY_REFRESH_CADENCE.md) 与决策板实现对齐。
- [A0D 验收收据](audits/DAILY_PIPELINE_A0D_ISOLATED_20261027.json)、[C39 验收收据](audits/DAILY_PIPELINE_C39_ISOLATED_20261027.json) 由 Bundle 身份登记引用。[生产数据新鲜度](qa/PRODUCTION_FRESHNESS_V2.md) 由生产数据门禁脚本引用。
- 进度台账和生成视图的路径由生成脚本使用。许可证和署名见 [LICENSE](../LICENSE)、[第三方 NOTICE](../THIRD_PARTY_LICENSES/NOTICE.md)。
