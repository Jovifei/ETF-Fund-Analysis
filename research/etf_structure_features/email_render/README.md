# Phase A email/slim wiring (box runtime mirror)

Production runtime path: `/workspace/etf_slot/email_render/`.

- `extract_slim.py` → `slim_version=etf-email-slim-v1.1`; optional per-row `structure_v1` (flat) or `--structure-sidecar`.
- `attach_structure_v1.py` → join shadow `{header,rows[]}` flat structure_v1 onto existing slim by `ts_code`.
- `render_strategy_email.py` → columns 威科夫 / 道氏 / ATR风险桶; missing → —; proxy disclaimer once.

Does **not** change `assign_grade` / five-档 weights.

## 2026-11-29 本地准备入口（不发送）

公开入口为 [prepare_strategy_email.py](../../../scripts/prepare_strategy_email.py)，使用明确的原始完整 `local-display-v2` 包、其可信 accepted 回执、本次 G1–G7 文件和确切日期／槽／批号；不能传旧 manifest、外部 render-id 或 latest。入口在生成前验证原包与逐代码报价，自己生成 UUID4、独占目录，要求本次 renderer 退出 0，随后再核源字节／批次／正文／每图 SHA、CID 与时效。原包总览的 `contains_mock` 必须为显式布尔 `false`；缺失、空值、数字或字符串均视为来源未确认，阻断准备。

输出仅属于本次 UUID 目录：`preflight.json`、`gmail-args.json`、`prepared.eml` 和渲染日志。只有当前进程退出 0 且本次 preflight ready 才是准备成功；没有 SMTP／Gmail API 调用、任务注册或投递。不要从上次目录抄回 ID 或参数重用。盘中窗口为 `[槽位, 槽位+10分钟)`，下午报价最旧不超过 600 秒，早档至少当日 11:29。

[gmail_payload.py](gmail_payload.py) 使用当前 Gmail 的 `htmlBody` 和 `{content:<base64>, filename, mimeType:"image/png", inline:true}` 附件对象。离线 related MIME 每个实际 `img/src=cid:` 对应一张有效 PNG；普通文本／注释里的 CID 不算。计划图失败或缺失必须未就绪，不能退成无图策略邮件。`prepared.eml` 是离线规范样件，不是连接器实际发送前原件，也不证明 Gmail 按 filename 生成 CID。

原 host 的真实 `market_summary.py` 和绘图依赖须按确认版本具备；本仓不提供其静默替代。测试中 stub 只检边界，不证明正式摘要或真实图表内容。当前完整原包入口不接受未证明派生关系的 slim 作为 accepted 原包。盒端源码与此镜像不同，本轮未操作或安装到 ETF Bot，也没有启用 18:00 通知。证据与回退见 [ETF-20261129-02](../../../docs/变更记录/ETF-20261129-02.md)。
