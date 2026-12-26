# 新 PDK 贡献模板

## 目录与入口

- `pdk_configs/<pdk>/pdk.yaml`
- `adapters/pdk.py` 可解析的 `id / family / variant / digest / volare_digest / signoff_decks / full_chip`
- `tests/test_<pdk>_pdk.py`（`signoff_deck_inventory()` 与 `can_compare()` 测试）

## 必填信息

- PDK 名称 / 版本：
- 固定 commit 或 volare digest（未获得写「未获得 + 原因」，禁止写 `latest` 或浮动 tag）：
- 官方来源与获取命令：
- 许可证与署名/保留声明义务（PDK 不重分发）：
- `signoff_decks.required` 与实测 `signoff_deck_inventory()` 结果：
- 是否含 `io ring` / `seal ring` / full-chip 模板：
- `can_compare()` 可比键与跨 PDK 禁止优劣声明约束：
- NoiseProfile 标定状态（≥11 次配对运行；未标定写「未获得 + 原因」）：
- 复算命令与证据路径：
