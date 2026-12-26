# 新 Demo 贡献模板

## 目录

- `demo/<name>/spec.md`：需求 / 功能说明
- `demo/<name>/rtl/`：参考 RTL
- `demo/<name>/tb/`：可执行测试平台（如 iverilog / cocotb）
- `demo/<name>/config_*.yaml`：各 PDK 的 LibreLane 配置（如适用）

## 必填信息

- Demo 名称与用途：
- 功能说明 / 接口协议：
- RTL 文件清单与顶层模块：
- 测试平台命令与期望输出：
- 目标 PDK 与配置：
- 已知边界 / 未覆盖项：
- NoiseProfile 标定计划（≥11 个等价变体，或写「未获得 + 原因」）：
- 运行证据（run_id / 文件 / 时间 / 命令）：

## 验收

- 新增 `tests/test_<name>_demo.py` 或纳入现有 M 级测试：
- 真实运行证据非空，不以单测冒充真实流程输出。
