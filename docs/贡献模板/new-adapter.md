# 新 EDA Adapter 贡献模板

> 模板不是免检通行证；提交前请确认满足 `原始需求-版本2.md` §5.3 M 级依赖准入与 D9。

## 目录

- `adapters/<tool>/adapter.yaml`
- `adapters/<tool>/parser.py`（或等价物）
- `adapters/<tool>/progress_anchors`（如适用）
- `tests/test_<tool>_adapter.py`（独立 smoke test）

## 必填信息

- 工具名称 / 版本锁定 `version_pin`：
- 容器镜像 `image_digest`（未获得写「未获得 + 原因」）：
- 官方来源、许可证与 copyleft 合规记录：
- `metric_schema`（单位 / 方向 / 阈值 / baseline / noise_profile）：
- `exit_criteria` 三值表达式：
- `progress_anchors`（日志锚点）：
- 沙箱边界（non-root / 只读根 fs / seccomp / env allowlist）：
- smoke test 命令与结果：

## 验收脚本改动

- 受影响的 `ci/` 脚本 / V 检查 / 证据字段：
- 失败、超时、缺依赖时的诚实降级结果：
