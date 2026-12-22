# 社区演示日材料（M4）

> 用于负责人 / 社区演示的本地演示脚本。所有命令在仓库根目录执行；真实运行结果写入 `evidence/m4/demo-day.json`。

## 演示前检查

```bash
python -m pytest tests/ -q
python tests/smoke_bootstrap.py
python -m ci.run_m4_evidence
```

## 演示流程

1. 展示 V9 spm 逐 PDK 自验证据：`evidence/m4/spm-3pdk.json`（SKY130A / IHP SG13G2 真实 pass；GF180MCU 未获得 + 原因）。
2. 展示第二 demo T 标定：`evidence/m4/noise-profile-spm-sky130a.json` 与 `evidence/m4/spm-noise-calibration.json`。
3. 启动 UI 演示（需前端构建）：

```bash
npm --prefix web/frontend ci
npm --prefix web/frontend run build
python -m uvicorn web.backend.app:app --host 127.0.0.1 --port 8000
```

4. 打开浏览器访问 `http://127.0.0.1:8000/`，按 Flow → Review → Logs → Layout → Compare → Diagnostics → Traceability → Evidence → Agent 顺序演示，并打开 ⌘K 命令面板。
5. 复算演示：

```bash
python -m osw.cli reproduce m0-pass-r1 --pdk-root pdk --threads 4
python -m ci.run_spm_3pdk --threads 2
```

## 截图与外部反馈

- 截图：未获得 + 原因：演示日尚未实际举行，未采集截图；不伪造文件。
- 外部试用者 / 贡献者：未获得 + 原因：无外部参与者记录（见 `docs/community/feedback-ledger.md`）。
