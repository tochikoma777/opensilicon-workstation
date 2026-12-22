# RFC 目录与流程

> 架构、状态机、Adapter 规范、Agent 接口、噪声方法变更走 `docs/rfcs/`，由负责人裁决后再引入（`原始需求-版本2.md` §11、`docs/决策台账.md` D15）。

## 如何提交

1. 复制 `docs/rfcs/0000-template.md` 为 `docs/rfcs/NNNN-<short-title>.md`（四位递增编号）。
2. 填写动机、证据等级、兼容影响、验收脚本改动与替代方案；未获得的数据写「未获得 + 原因」，推演标「推演」。
3. 在 `docs/文档维护日志.md` 登记新增文档。
4. 提交 PR 并在 `docs/记录/变更溯源.md` 登记来源、真实性证据、正优化判定与裁决状态；裁决状态为「待裁决」时不得进入定稿结论。
5. 负责人裁决后更新本文档与相关规格；被否决或被取代的 RFC 保留原文，不删除。

## 模板清单

- `docs/rfcs/0000-template.md`：RFC 模板（动机 / 证据等级 / 兼容影响 / 验收脚本改动）
- `.github/PULL_REQUEST_TEMPLATE.md`：PR 模板
- `docs/contribution-templates/new-adapter.md`：新 EDA adapter 模板
- `docs/contribution-templates/new-pdk.md`：新 PDK 模板
- `docs/contribution-templates/new-demo.md`：新 demo 模板
