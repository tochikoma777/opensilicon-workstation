"""启动包文档头八要素校验（零重依赖，仅 pytest）。

必需路径只放入库交付件；本地输入件（项目根只读原件、本流程文档）与
被忽略的本地目录（tmp/）不列入校验，保证 CI 全新检出不会先于测试失败。
"""

from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]

# 完整文档体系：核心 8 份 + 状态 + 其余占位 + CHANGELOG
DOCS = [
    "docs/参考/原始需求.md",
    "docs/决策台账.md",
    "docs/设计方案.md",
    "docs/执行手册.md",
    "docs/文档维护日志.md",
    "docs/状态.md",
    "CODEBUDDY.md",
    "README.md",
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


@pytest.mark.parametrize("rel", DOCS)
def test_doc_exists(rel):
    path = ROOT / rel
    assert path.is_file(), f"缺少文档: {rel}"
    assert path.read_text(encoding="utf-8").strip(), f"空文档正文: {rel}"


@pytest.mark.parametrize("rel", DOCS)
def test_doc_header_has_eight_fields(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    missing = [field for field in HEADER_FIELDS if field not in text]
    assert not missing, f"{rel} 文档头缺要素: {missing}"


@pytest.mark.parametrize("rel", DOCS)
def test_tag_header_non_empty(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    match = re.search(r"\*\*对应 tag\*\*：`([^`]+)`", text)
    assert match and match.group(1), f"{rel} 文档头对应 tag 缺失"


def test_maintenance_log_registers_all_docs():
    log = (ROOT / "docs/文档维护日志.md").read_text(encoding="utf-8")
    missing = [rel for rel in DOCS if rel not in log]
    assert not missing, f"文档维护日志登记表未覆盖: {missing}"


def test_placeholder_docs_have_purpose_note():
    placeholders = [
        "docs/记录/数据源手册.md",
        "docs/记录/开发日志.md",
        "docs/记录/成本预算.md",
        "docs/记录/经验固化.md",
        "docs/记录/功能总览.md",
    ]
    for rel in placeholders:
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "占位" in text and "## 空态登记" in text, f"{rel} 占位说明或空态登记缺失"


def test_command_boundaries_not_deleted():
    start = (ROOT / ".codebuddy/commands/start.md").read_text(encoding="utf-8")
    end = (ROOT / ".codebuddy/commands/end.md").read_text(encoding="utf-8")
    assert "没有未完成任务卡" in start and "挂起" in start
    assert "任一失败即停下" in end and "停下，不执行 /clear、/init、/start" in end


def current_card():
    """取阶段编号最大且未完成的任务卡；与 smoke_bootstrap.py 同语义。"""
    candidates = []
    for path in (ROOT / "docs/任务卡").glob("*.md"):
        m = re.search(r"阶段(\d+)", path.name)
        if not m:
            continue
        if "**状态**：已完成" in path.read_text(encoding="utf-8"):
            continue
        candidates.append((int(m.group(1)), path))
    return max(candidates, default=(None, None))[1]


def test_current_card_is_self_contained():
    card = current_card()
    assert card is not None, "没有未完成任务卡"
    text = card.read_text(encoding="utf-8")
    for section in [f"## {i}." for i in range(8)]:
        assert section in text, f"{card.name} 缺 {section} 段"
    assert "## 4. DoD" in text and ("- [ ]" in text or "- [x]" in text), "DoD 不可勾选"
    assert "真实运行证据" in text, f"{card.name} 缺真实运行证据要求"
    assert "## 6. Agent 有异议可直接提" in text, "异议声明被删"
