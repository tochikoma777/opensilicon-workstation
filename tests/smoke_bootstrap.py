"""启动包冒烟 / 文档校验：打印非空证据（交付件路径 + 行数），缺件即以非零退出。

必需路径只放入库交付件；项目根只读原件、本流程文档与 tmp/ 属于本地输入 /
本地产物，CI 全新检出不保证存在，故不列入必需路径。当前任务卡按阶段编号
动态取「最大且未完成」的一张，避免归档旧卡后固定路径失效。
"""

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

REQUIRED = [
    # 核心 8 份
    "docs/参考/原始需求.md",
    "docs/决策台账.md",
    "docs/设计方案.md",
    "docs/执行手册.md",
    "docs/文档维护日志.md",
    "CODEBUDDY.md",
    "README.md",
    "CONTRIBUTING.md",
    # 状态与人读入口
    "docs/状态.md",
    "CHANGELOG.md",
    # 命令（当前任务卡由 current_card() 动态加入）
    ".codebuddy/commands/start.md",
    ".codebuddy/commands/end.md",
    # 记录占位与验收报告索引
    "docs/记录/数据源手册.md",
    "docs/记录/开发日志.md",
    "docs/记录/成本预算.md",
    "docs/记录/经验固化.md",
    "docs/记录/功能总览.md",
    "docs/记录/验收报告/README.md",
    # 仓库基础件与工程骨架
    "LICENSE",
    ".gitignore",
    ".github/workflows/pr-smoke.yml",
    "tests/test_doc_headers.py",
    "tests/smoke_bootstrap.py",
]

# 只读输入（本地提供，CI 模式跳过）
OPTIONAL_INPUTS = [
    "docs/参考/协作规程.md",
    "docs/参考/输出规范.md",
    "docs/参考/经验库/全量.md",
    "docs/参考/经验库/执行版.md",
]


def current_card():
    """取阶段编号最大且未完成的任务卡；已归档 / 已完成卡自动跳过。"""
    candidates = []
    for path in (ROOT / "docs/任务卡").glob("*.md"):
        m = re.search(r"阶段(\d+)", path.name)
        if not m:
            continue
        if "**状态**：已完成" in path.read_text(encoding="utf-8"):
            continue
        candidates.append((int(m.group(1)), path))
    return max(candidates, default=(None, None))[1]


def main():
    missing = []
    total_lines = 0
    card = current_card()
    if card is None:
        print("[smoke] FAIL 没有未完成任务卡")
        return 1
    required = REQUIRED + [card.relative_to(ROOT).as_posix()]
    print("[smoke] 启动包交付件清单（路径 / 行数）")
    for rel in required:
        path = ROOT / rel
        if not path.is_file():
            missing.append(rel)
            continue
        lines = len(path.read_text(encoding="utf-8").splitlines())
        total_lines += lines
        print(f"  {rel}  {lines} 行")
    for rel in OPTIONAL_INPUTS:
        path = ROOT / rel
        state = "present" if path.is_file() else "skipped (CI mode)"
        print(f"  [input] {rel}  {state}")

    print(f"[smoke] 必需交付件 {len(required) - len(missing)}/{len(required)}，合计 {total_lines} 行")
    if missing:
        print(f"[smoke] FAIL 缺少: {missing}")
        return 1
    print("[smoke] PASS 启动包骨架完整，证据非空")
    return 0


if __name__ == "__main__":
    sys.exit(main())
