"""Derive a real uart_apb traceability matrix from demo spec/RTL/TB + M0 evidence."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SPEC_REL = "demo/uart_apb/spec.md"
RTL_FILES = {
    "uart_top": "demo/uart_apb/rtl/uart_top.v",
    "uart_tx": "demo/uart_apb/rtl/uart_tx.v",
    "uart_rx": "demo/uart_apb/rtl/uart_rx.v",
    "fifo": "demo/uart_apb/rtl/fifo.v",
    "config": "demo/uart_apb/config.yaml",
}
TB_FILE = "demo/uart_apb/tb/tb_uart.v"

REQUIREMENT_DEFS: list[dict[str, Any]] = [
    {
        "id": "REQ-INTERFACE",
        "text": "顶层 uart_top 提供 APB 从接口 + UART RX/TX 引脚",
        "impl": [
            ("uart_top", r"module uart_top\s*\("),
            ("uart_top", r"\bpsel\b.*\bpenable\b.*\bpwrite\b"),
            ("uart_top", r"\bprdata\b"),
            ("uart_top", r"\bpready\b"),
            ("uart_top", r"\bpslverr\b"),
        ],
        "tests": ["T01", "T02", "T03", "T07"],
        "gates": ["G1", "G2", "G5"],
    },
    {
        "id": "REQ-MODULES",
        "text": "模块分解 osw_fifo/osw_uart_tx/osw_uart_rx/uart_top",
        "impl": [
            ("fifo", r"module osw_fifo\s*#\("),
            ("uart_tx", r"module osw_uart_tx\s*\("),
            ("uart_rx", r"module osw_uart_rx\s*\("),
            ("uart_top", r"module uart_top\s*\("),
        ],
        "tests": ["T07"],
        "gates": ["G2"],
    },
    {
        "id": "REQ-CLOCK",
        "text": "时钟 50MHz（20ns）、8N1、目标波特率 115200",
        "impl": [
            ("config", r"CLOCK_PERIOD:\s*20"),
            ("uart_tx", r"shift_reg\s*<=\s*\{1'b1,\s*data,\s*1'b0\}"),
        ],
        "tests": ["T01", "T07"],
        "gates": ["G1", "G2"],
    },
    {
        "id": "REQ-BAUD",
        "text": "默认波特率分频 434，BAUD=0 按 434 处理",
        "impl": [
            ("uart_top", r"16'd434"),
            ("uart_top", r"baud_reg\s*==\s*16'd0"),
        ],
        "tests": ["T01", "T02"],
        "gates": ["G1"],
    },
    {
        "id": "REQ-APB",
        "text": "APB 32-bit 字访问、pready=1、pslverr=0、paddr[5:2] 选寄存器",
        "impl": [
            ("uart_top", r"assign pready\s*=\s*1'b1"),
            ("uart_top", r"assign pslverr\s*=\s*1'b0"),
            ("uart_top", r"paddr\[5:2\]"),
        ],
        "tests": ["T02", "T03", "T04"],
        "gates": ["G2"],
    },
    {
        "id": "REQ-REGMAP",
        "text": "寄存器映射 CTRL/STATUS/BAUD/TXDATA/RXDATA/FIFO_LEVEL 与复位值/读写语义",
        "impl": [
            ("uart_top", r"ADDR_CTRL\s*=\s*4'd0"),
            ("uart_top", r"ADDR_STATUS\s*=\s*4'd1"),
            ("uart_top", r"ADDR_BAUD\s*=\s*4'd2"),
            ("uart_top", r"ADDR_TXDATA\s*=\s*4'd3"),
            ("uart_top", r"ADDR_RXDATA\s*=\s*4'd4"),
            ("uart_top", r"ADDR_FIFO_LEVEL\s*=\s*4'd5"),
        ],
        "tests": ["T01", "T02", "T03", "T04", "T05", "T06", "T08", "T09", "T10"],
        "gates": ["G1", "G2"],
    },
    {
        "id": "REQ-FIFO",
        "text": "TX/RX FIFO 深度 8、宽度 8 bit，满/空与溢出边界",
        "impl": [
            ("fifo", r"parameter WIDTH\s*=\s*8"),
            ("fifo", r"parameter DEPTH\s*=\s*8"),
            ("fifo", r"wire do_push\s*=\s*push && !full"),
            ("uart_top", r"\.WIDTH\(8\),\s*\.DEPTH\(8\)"),
        ],
        "tests": ["T04", "T05", "T06", "T08", "T09"],
        "gates": ["G2"],
    },
    {
        "id": "REQ-TX",
        "text": "TX 在 CTRL[0]=1 且 FIFO 非空时发送起始位、8 位 LSB first、停止位",
        "impl": [
            ("uart_tx", r"module osw_uart_tx"),
            ("uart_tx", r"assign tx\s*="),
            ("uart_top", r"ctrl_reg\[0\].*!tx_empty.*!tx_busy"),
        ],
        "tests": ["T07"],
        "gates": ["G2"],
    },
    {
        "id": "REQ-RX",
        "text": "RX 2FF 同步器去亚稳态，起始位中点确认、每位中点采样，停止位有效后入 RX FIFO",
        "impl": [
            ("uart_rx", r"rx_meta\s*<=\s*rx"),
            ("uart_rx", r"rx_sync\s*<=\s*rx_meta"),
            ("uart_top", r"rx_push\s*=\s*rx_valid"),
        ],
        "tests": ["T06", "T07", "T08"],
        "gates": ["G2"],
    },
    {
        "id": "REQ-BOUNDARY",
        "text": "必测边界：复位、APB 读写、FIFO 空/满与溢出、RX/TX 回环、波特率配置",
        "impl": [
            ("uart_top", r"if\s*\(!resetn\)"),
            ("uart_rx", r"if\s*\(!resetn\)"),
            ("uart_tx", r"if\s*\(!resetn\)"),
        ],
        "tests": ["T01", "T02", "T03", "T04", "T05", "T06", "T07", "T08", "T09", "T10"],
        "gates": ["G3", "G4", "G5"],
    },
]

TEST_LABELS = [
    ("T01", "BAUD reset value"),
    ("T02", "BAUD readback"),
    ("T03", "CTRL readback"),
    ("T04", "STATUS tx_empty/rx_empty"),
    ("T05", "TX FIFO drained"),
    ("T06", "RX FIFO has byte"),
    ("T07", "UART loopback data"),
    ("T08", "RX FIFO popped"),
    ("T09", "STATUS after transfer"),
    ("T10", "CTRL disabled"),
]


def _latest_m0_bundle(root: Path) -> Path | None:
    for path in reversed(sorted((root / "evidence").glob("m0-pass-r1-*"))):
        if (path / "evidence.json").is_file():
            return path
    return None


def build_demo_traceability(root: Path | str = ROOT) -> dict[str, Any]:
    root = Path(root)
    spec_path = root / SPEC_REL
    spec_text = spec_path.read_text(encoding="utf-8")
    version_digest = sha256(spec_path.read_bytes()).hexdigest()
    sources = {
        name: (root / rel).read_text(encoding="utf-8")
        for name, rel in RTL_FILES.items()
    }
    tb_text = (root / TB_FILE).read_text(encoding="utf-8")
    m0 = _latest_m0_bundle(root)
    m0_evidence = (
        json.loads((m0 / "evidence.json").read_text(encoding="utf-8")) if m0 else {}
    )
    sim = m0_evidence.get("sim") or {}
    tests_passed = sim.get("tests_passed") == 1
    coverage = sim.get("coverage") or {}
    toggle_ratio = coverage.get("ratio")
    requirements = []
    trace_edges: list[dict[str, Any]] = []
    test_ids_used: set[str] = set()
    missing: list[str] = []
    for req in REQUIREMENT_DEFS:
        for source_name, pattern in req["impl"]:
            if not re.search(pattern, sources[source_name], re.MULTILINE):
                missing.append(f"{req['id']} impl {source_name}:{pattern}")
            trace_edges.append(
                {
                    "src": req["id"],
                    "dst": RTL_FILES[source_name],
                    "relation": "implemented_by",
                    "version_digest": version_digest,
                    "created_by": "traceability-builder",
                }
            )
        requirements.append(
            {
                "id": req["id"],
                "text": req["text"],
                "version_digest": version_digest,
                "priority": "must",
                "source": SPEC_REL,
            }
        )
        for test_id in req["tests"]:
            label = dict(TEST_LABELS)[test_id]
            if label not in tb_text:
                missing.append(f"{req['id']} test label missing in tb: {label}")
            test_ids_used.add(test_id)
            trace_edges.append(
                {
                    "src": req["id"],
                    "dst": test_id,
                    "relation": "verified_by",
                    "version_digest": version_digest,
                    "created_by": "traceability-builder",
                }
            )
        trace_edges.append(
            {
                "src": req["id"],
                "dst": "COV-VCD-TOGGLE",
                "relation": "covered_by",
                "version_digest": version_digest,
                "created_by": "traceability-builder",
            }
        )
        for gate in req["gates"]:
            trace_edges.append(
                {
                    "src": req["id"],
                    "dst": gate,
                    "relation": "reviewed_by",
                    "version_digest": version_digest,
                    "created_by": "traceability-builder",
                }
            )
    tests = [
        {
            "id": test_id,
            "label": label,
            "result": "pass" if tests_passed and test_id in test_ids_used else "not_run",
            "source": TB_FILE,
        }
        for test_id, label in TEST_LABELS
        if test_id in test_ids_used
    ]
    tests.append(
        {
            "id": "COV-VCD-TOGGLE",
            "label": "VCD toggle coverage",
            "result": (
                f"toggle={toggle_ratio:.3f}" if isinstance(toggle_ratio, (int, float)) else "unevaluated"
            ),
            "explanation": (
                "line/cond 覆盖率未采集 + 原因：L-2 未锁定 coverage 工具；"
                "仅使用 M0 真实 VCD toggle coverage，不把 toggle 当 line/cond 通过"
            ),
            "boundary": "低于 90% 阈值时不聚合为覆盖通过，仅作为覆盖边记录并保留原因",
        }
    )
    return {
        "requirements": requirements,
        "tests": tests,
        "trace_edges": trace_edges,
        "trace_meta": {
            "spec_version_digest": version_digest,
            "m0_evidence_bundle": m0.name if m0 else None,
            "sim_passed": tests_passed,
            "vcd_toggle_coverage": toggle_ratio,
            "coverage_boundary": (
                "line/cond 覆盖率未采集（L-2）；仅链接 M0 真实 VCD toggle coverage 并记录解释"
            ),
            "missing_checks": missing,
        },
    }
