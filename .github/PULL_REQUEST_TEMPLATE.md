## 变更类型

- [ ] 文档 / 模板
- [ ] 新 demo
- [ ] 新 EDA adapter
- [ ] 新 PDK
- [ ] Agent 提示词 / 评测
- [ ] 架构 / 状态机 / Adapter 规范 / Agent 接口 / 噪声方法（必须附 RFC）

## 自检

- [ ] 已按路径显式 `git add`，未使用 `git add -A`，未执行 `git clean -fd`
- [ ] 未编造数据/结果；未获得写「未获得 + 原因」，推演标「推演」
- [ ] 新增依赖满足 D9 M 级准入（许可证白名单 + `docker compose up` 后无需手动构建 + CI smoke）
- [ ] 无密钥/凭据入库或写入日志/报告
- [ ] 未改变的表态保持诚实（`INCONCLUSIVE`/`unevaluated`/`within_noise`/`WAIVED`/`SKIPPED` 不显示为通过）

## 类型专用信息

### 新 demo（`demo/<name>/`）

- 需求 / spec 路径：
- RTL 与测试平台路径：
- 本地运行命令与结果：
- 是否含 NoiseProfile 标定计划：

### 新 adapter（`adapters/<tool>/`）

- `adapter.yaml`：`version_pin` / `image_digest` / `metric_schema` / `sandbox` / `exit_criteria`
- parser 与 progress anchors：
- 独立 smoke test：
- 许可证与来源记录（`docs/licenses.md` / `deploy/copyleft_sources.yaml`）：

### 新 PDK（`pdk_configs/<pdk>/` + `PDKAdapter`）

- 固定 commit / volare digest 与获取命令：
- `signoff_deck_inventory()` 实测结果：
- `can_compare()` 契约与噪声阈值 T 标定状态：
- 许可证（不重分发）与署名义务：

## 关联证据

- 证据文件 / run_id / 时间 / 复算命令：
- `docs/记录/变更溯源.md` 登记状态：
