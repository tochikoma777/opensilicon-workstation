"""阶段 0 定稿审查门禁（零重依赖，仅 pytest）。

把通用流程文档 §4.9 与执行手册 §5.1 落成可判定检查，不依赖执行者自觉：
检查客观结构（溯源表格、裁决状态、拦截规则、命令三处一致、文档头、
登记表覆盖），并对解析逻辑本身写负例测试证明门禁能拦住违规。

本文件属启动包工程骨架，不是 OSW 实现代码。
"""

from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]

TRACE = "docs/记录/变更溯源.md"
GATE_SCRIPT = "tests/test_stage_review_gate.py"

DOCS = [
    "docs/参考/原始需求.md",
    "docs/决策台账.md",
    "docs/设计方案.md",
    "docs/执行手册.md",
    "docs/文档维护日志.md",
    "docs/状态.md",
    "CODEBUDDY.md",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    "docs/记录/数据源手册.md",
    "docs/记录/开发日志.md",
    "docs/记录/成本预算.md",
    "docs/记录/经验固化.md",
    "docs/记录/功能总览.md",
    "docs/记录/验收报告/README.md",
]

HEADER_FIELDS = [
    "**文件名**",
    "**当前版本**",
    "**对应 tag**",
    "**生成日期**",
    "**维护方**",
    "**上游文档**",
    "**标注约定**",
    "**本文档唯一回答的问题**",
]

# 常用命令必须在 CODEBUDDY / README / CONTRIBUTING 三处一致
CMDS = [
    "python -m pip install pytest",
    "python -m pytest tests/ -q",
    "python -m pytest tests/test_doc_headers.py -q",
    "python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q",
    "python tests/smoke_bootstrap.py",
    "python -m pytest tests/test_stage_review_gate.py -q",
]

ALLOWED_VERDICTS = {"已裁决", "不适用", "待裁决", "已回滚"}
ALLOWED_IN_FINAL = {"是", "否"}
REQUIRED_COLUMNS = 7  # 位置/改动/来源/真实性/正优化/裁决状态/是否进入定稿结论

# 中英 README 共同事实锚点（语言无关的版本/数字/标识/路径），防止英文翻译版随中文更新而漂移
README_FACT_ANCHORS = [
    "v1.0.0", "0b9e944", "ba590a7", "24/24", "8/8 pass",
    "1367", "XOR=89", "65 pin mismatch", "91.36%", "102ms", "109ms", "16/16",
    "19 passed", "T=[0,0]", "0/3", "D25", "D26", "D27", "full-chip", "ui-fixture",
    "deepseek-flash", "GF180MCU", "IHP SG13G2", "SKY130A", "uart_apb",
    "LibreLane 3.0.17", "S0~S15", "R1~R4", "SKIPPED/not_enabled",
    "docs/状态.md", "docs/决策台账.md", "docs/设计方案.md", "docs/执行手册.md",
    "docs/记录/结项总结报告.md", "CODEBUDDY.md", "CONTRIBUTING.md", "CHANGELOG.md",
]

# 英文版不得残留的过时里程碑口径（头已对齐、正文停在旧阶段的历史故障）
README_EN_STALE = [
    "V1~V8 honestly 5/8", "pending owner acceptance", "M4 (in progress)",
    "Not done before v1.0", "docs/rfcs/", "docs/contribution-templates/", "v0.5.0-m4",
]


def check_readme_parity(zh, en):
    """返回中英 README 事实一致性失败原因列表；空列表表示通过。"""
    failures = []
    for anchor in README_FACT_ANCHORS:
        if anchor not in zh:
            failures.append(f"中文版缺锚点 {anchor}（请同步锚点表）")
        elif anchor not in en:
            failures.append(f"README.en.md 缺事实锚点 {anchor}")
    for stale in README_EN_STALE:
        if stale in en:
            failures.append(f"README.en.md 残留过时口径 {stale}")
    for cmd in CMDS:
        if cmd not in en:
            failures.append(f"README.en.md 缺常用命令 {cmd}")
    return failures


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def parse_change_rows(text):
    """抽取「## 变更清单」到下一个二级标题之间的表格数据行。"""
    in_section = False
    rows = []
    for line in text.splitlines():
        if line.startswith("## "):
            if in_section:
                break
            in_section = line.startswith("## 变更清单")
            continue
        if not in_section or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != REQUIRED_COLUMNS:
            continue
        if cells[0].startswith("---") or cells[0] in ("位置",):
            continue
        rows.append(cells)
    return rows


def check_change_rows(rows):
    """返回失败原因列表；空列表表示门禁通过。"""
    failures = []
    if not rows:
        return ["变更清单无数据行"]
    for cells in rows:
        location, change, source, evidence, positive, verdict, in_final = cells
        label = f"{location} / {change[:24]}"
        for idx, name in ((2, "来源"), (3, "问题真实性证据"), (4, "正优化判定")):
            if not cells[idx] or cells[idx] == "—":
                failures.append(f"{label}: 缺 {name}")
        if verdict not in ALLOWED_VERDICTS:
            failures.append(f"{label}: 非法裁决状态 {verdict}")
        if in_final not in ALLOWED_IN_FINAL:
            failures.append(f"{label}: 非法「是否进入定稿结论」值 {in_final}")
        if verdict == "待裁决" and in_final == "是":
            failures.append(f"拦截：{label} 待裁决却已进入定稿结论")
        if verdict == "已回滚" and in_final == "是":
            failures.append(f"拦截：{label} 已回滚却仍留在定稿结论")
    return failures


# ---- 客观结构检查 ----


def test_trace_doc_header():
    text = read(TRACE)
    trace_match = re.search(r"\*\*对应 tag\*\*：`([^`]+)`", text)
    status_match = re.search(r"\*\*对应 tag\*\*：`([^`]+)`", read("docs/状态.md"))
    assert trace_match and status_match
    tag = trace_match.group(1)
    assert tag == status_match.group(1), "变更溯源与状态文档头对应 tag 不一致"
    assert re.fullmatch(r"v\d+\.\d+\.\d+(?:-m\d+)?", tag), f"非代码里程碑或发布 tag 格式: {tag}"
    for field in HEADER_FIELDS:
        assert field in text, f"变更溯源文档头缺 {field}"


@pytest.mark.parametrize("section", ["## 变更清单", "## 需求事实核验", "## 方案正确性核验", "## 独立复核与拦截结论"])
def test_trace_sections_exist(section):
    assert section in read(TRACE), f"变更溯源缺 {section}"


def test_change_rows_are_well_formed():
    rows = parse_change_rows(read(TRACE))
    assert len(rows) >= 10, f"变更清单行数不足: {len(rows)}"
    failures = check_change_rows(rows)
    assert not failures, "定稿审查门禁拦截：\n  - " + "\n  - ".join(failures)


@pytest.mark.parametrize("rel", ["CODEBUDDY.md", "README.md", "CONTRIBUTING.md"])
def test_commands_consistent_in_three_places(rel):
    text = read(rel)
    missing = [cmd for cmd in CMDS if cmd not in text]
    assert not missing, f"{rel} 缺常用命令: {missing}"


@pytest.mark.parametrize("rel", DOCS)
def test_doc_tag_and_header(rel):
    text = read(rel)
    tag_line = next((line for line in text.splitlines() if "**对应 tag**" in line), "")
    assert "`" in tag_line and not tag_line.endswith("``"), f"{rel} 对应 tag 缺失"
    for field in HEADER_FIELDS:
        assert field in text, f"{rel} 文档头缺 {field}"


def test_maintenance_log_registers_all_deliverables():
    log = read("docs/文档维护日志.md")
    cards = [
        path.relative_to(ROOT).as_posix()
        for path in sorted((ROOT / "docs/任务卡").glob("*.md"))
    ]
    missing = [rel for rel in DOCS + [TRACE, GATE_SCRIPT] + cards if rel not in log]
    assert not missing, f"维护日志未登记: {missing}"


def test_gate_mechanism_documented():
    manual = read("docs/执行手册.md")
    codebuddy = read("CODEBUDDY.md")
    end = read(".codebuddy/commands/end.md")
    assert "### 5.1 定稿审查门禁与拦截规则" in manual
    assert "不依赖 Agent 自觉" in manual and "自审只作素材" in manual
    assert "test_stage_review_gate.py" in codebuddy
    assert "test_stage_review_gate.py" in end
    assert "档位建议" in end


def test_t0_general_layer_is_project_free():
    """T0 通用层不得出现项目特定档位名 / OSW 项目名。"""
    t0_path = ROOT / "从0到1开发流程与规范.md"
    if not t0_path.is_file():
        pytest.skip("未获得 + 原因：本地只读流程文档不入库")
    t0 = t0_path.read_text(encoding="utf-8")
    gate_section = t0.split("### 4.9 阶段 0 定稿审查门禁")[1].split("\n### ")[0]
    for term in ["flash", "OpenSilicon", "OSW", "uart_apb", "SKY130"]:
        assert term.lower() not in gate_section.lower(), f"T0 §4.9 混入项目特定内容: {term}"
    assert "能力档位建议" in t0


# ---- 负例测试：证明门禁能拦住违规 ----


def _row(verdict="已裁决", in_final="是", source="主依据 §X", evidence="原文引用", positive="不削弱不变量"):
    return ["位置A", "改动A", source, evidence, positive, verdict, in_final]


def test_gate_rejects_missing_source():
    failures = check_change_rows([_row(source="")])
    assert any("缺 来源" in f for f in failures)


def test_gate_rejects_pending_entering_final():
    failures = check_change_rows([_row(verdict="待裁决", in_final="是")])
    assert any("待裁决却已进入定稿结论" in f for f in failures)


def test_gate_rejects_rolled_back_still_in_final():
    failures = check_change_rows([_row(verdict="已回滚", in_final="是")])
    assert any("已回滚却仍留在定稿结论" in f for f in failures)


def test_gate_rejects_illegal_verdict():
    failures = check_change_rows([_row(verdict="差不多")])
    assert any("非法裁决状态" in f for f in failures)


def test_gate_accepts_valid_rows():
    assert check_change_rows([_row(), _row(verdict="不适用"), _row(verdict="待裁决", in_final="否")]) == []


# ---- 中英 README 事实一致性门禁与负例 ----


def test_english_readme_parity_with_chinese():
    failures = check_readme_parity(read("README.md"), read("README.en.md"))
    assert not failures, "中英 README 事实一致性门禁拦截：\n  - " + "\n  - ".join(failures)


def test_english_readme_tag_matches_status():
    en_tag = re.search(r"\*\*对应 tag\*\*：`([^`]+)`", read("README.en.md"))
    status_tag = re.search(r"\*\*对应 tag\*\*：`([^`]+)`", read("docs/状态.md"))
    assert en_tag and status_tag and en_tag.group(1) == status_tag.group(1), \
        "README.en.md 对应 tag 与状态文档不一致"


def test_readme_parity_rejects_missing_anchor():
    zh = "v1.0.0 " + " ".join(README_FACT_ANCHORS) + " " + " ".join(CMDS)
    en = zh.replace("XOR=89", "")
    assert any("XOR=89" in f for f in check_readme_parity(zh, en))


def test_readme_parity_rejects_stale_marker():
    zh = "v1.0.0 " + " ".join(README_FACT_ANCHORS) + " " + " ".join(CMDS)
    en = zh + " M4 (in progress)"
    assert any("过时口径" in f for f in check_readme_parity(zh, en))


def test_readme_parity_rejects_missing_command():
    zh = "v1.0.0 " + " ".join(README_FACT_ANCHORS) + " " + " ".join(CMDS)
    en = zh.replace(CMDS[1], "")
    assert any(CMDS[1] in f for f in check_readme_parity(zh, en))
