"""PDK adapter: locked PDK metadata, signoff deck inventory and comparability."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from orchestrator.contracts import ContractError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PDK_CONFIGS_ROOT = ROOT / "pdk_configs"
DEFAULT_PDK_ROOT = ROOT / "pdk"
DEFAULT_DECK_PATTERNS: dict[str, tuple[str, ...]] = {
    "drc": ("**/libs.tech/klayout/drc/**/*.drc", "**/libs.tech/magic/**/*.drc"),
    "lvs": ("**/libs.tech/klayout/lvs/**/*.lvs", "**/libs.tech/netgen/**/*.lvs"),
    "lyp": ("**/*.lyp",),
    "lef": ("**/*.lef",),
    "io_ring": ("**/*io*",),
    "seal_ring": ("**/*seal*",),
}


def _config_path(pdk_id: str, configs_root: Path) -> Path:
    return configs_root / pdk_id / "pdk.yaml"


@dataclass
class PDKAdapter:
    """Declarative PDK metadata plus read-only local inventory checks.

    ``digest`` must be measured/obtained before EDA runs. When it is ``null``
    the adapter reports ``locked=false`` and never fabricates a digest.
    """

    id: str
    family: str
    variant: str
    source: str | None
    digest: str | None
    license: str | None
    full_chip: Mapping[str, Any]
    signoff_decks: Mapping[str, Any]
    config_path: Path
    raw: Mapping[str, Any]
    pdk_root: Path = DEFAULT_PDK_ROOT

    @property
    def locked(self) -> bool:
        return isinstance(self.digest, str) and bool(self.digest.strip())

    def resolve_root(self) -> Path | None:
        """Locate the local PDK directory for the locked digest."""
        if not self.locked:
            return None
        root = self.pdk_root.resolve()
        candidates = [
            root / self.id,
            root / self.variant,
            root / "volare" / self.family / "versions" / str(self.digest) / self.variant,
        ]
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
        for candidate in sorted(root.glob(f"**/{self.variant}")):
            if candidate.is_dir():
                return candidate
        return None

    def signoff_deck_inventory(self) -> dict[str, Any]:
        """Return measured presence of signoff decks and full-chip assets."""
        deck_config = self.signoff_decks if isinstance(self.signoff_decks, Mapping) else {}
        required = list(deck_config.get("required") or DEFAULT_DECK_PATTERNS.keys())
        configured = deck_config.get("patterns") or {}
        patterns: dict[str, tuple[str, ...]] = {}
        for name in required:
            value = configured.get(name) if isinstance(configured, Mapping) else None
            if isinstance(value, list) and value:
                patterns[name] = tuple(str(item) for item in value)
            else:
                patterns[name] = DEFAULT_DECK_PATTERNS.get(name, (f"**/*{name}*",))
        root = self.resolve_root()
        found: dict[str, list[str]] = {name: [] for name in required}
        missing: list[str] = []
        if root is None:
            reason = (
                "未获得 + 原因：PDK digest 未锁定（未探测）"
                if not self.locked
                else f"未获得 + 原因：本地 PDK 根目录缺少 {self.id} 锁定版本"
            )
            return {
                "pdk_id": self.id,
                "locked": self.locked,
                "installed": False,
                "root": None,
                "required": required,
                "found": found,
                "missing": required,
                "complete": False,
                "reason": reason,
            }
        for name in required:
            hits: set[str] = set()
            for pattern in patterns[name]:
                for path in root.glob(pattern):
                    hits.add(path.relative_to(root).as_posix())
                    if len(hits) >= 50:
                        break
                if len(hits) >= 50:
                    break
            found[name] = sorted(hits)[:50]
            if not found[name]:
                missing.append(name)
        return {
            "pdk_id": self.id,
            "locked": self.locked,
            "installed": True,
            "root": root.as_posix(),
            "required": required,
            "found": found,
            "missing": missing,
            "complete": not missing,
            "reason": None if not missing else f"missing decks/assets: {missing}",
        }

    def can_compare(
        self,
        other: "PDKAdapter | Mapping[str, Any]",
        *,
        design_revision: str | None = None,
        other_design_revision: str | None = None,
        rule_set: str | None = None,
        other_rule_set: str | None = None,
        run_digests: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Return comparability decision for two PDKs without cross-PDK ranking.

        Cross-PDK side-by-side comparison is allowed only when both PDKs are
        locked and the design revision / rule set match, but better/worse
        verdicts remain forbidden across different PDKs; each PDK must be
        signed off with its own measured NoiseProfile.
        """
        other_adapter = other if isinstance(other, PDKAdapter) else coerce_pdk_adapter(other)
        reasons: list[str] = []
        if not self.locked:
            reasons.append(f"{self.id}: PDK digest not locked")
        if not other_adapter.locked:
            reasons.append(f"{other_adapter.id}: PDK digest not locked")
        if design_revision is None or other_design_revision is None:
            reasons.append("design_revision missing for one or both runs")
        elif design_revision != other_design_revision:
            reasons.append("design_revision differs")
        cross_pdk = self.id != other_adapter.id
        if rule_set is None or other_rule_set is None:
            reasons.append("rule_set missing for one or both runs")
        elif not cross_pdk and rule_set != other_rule_set:
            reasons.append("rule_set differs")
        comparable = not reasons
        return {
            "pdk_a": self.id,
            "pdk_b": other_adapter.id,
            "comparable": comparable,
            "cross_pdk": cross_pdk,
            "better_worse_allowed": bool(comparable and not cross_pdk),
            "signoff_requires_noise_profile_per_pdk": True,
            "keys": [
                "design_revision",
                "rule_set_a",
                "rule_set_b",
                "pdk_id",
                "pdk_digest",
                "run_digest_a",
                "run_digest_b",
            ],
            "values": {
                "design_revision": design_revision,
                "design_revision_b": other_design_revision,
                "rule_set": rule_set,
                "rule_set_b": other_rule_set,
                "pdk_a_digest": self.digest,
                "pdk_b_digest": other_adapter.digest,
                "run_digest_a": (run_digests or {}).get("a"),
                "run_digest_b": (run_digests or {}).get("b"),
            },
            "reasons": reasons,
            "note": (
                "跨 PDK 仅可并排展示与各自噪声阈值内签核，禁止以跨 PDK 指标判定优于/劣于"
                if cross_pdk
                else "同 PDK 比较仍须以各自实测 NoiseProfile 分档，T 未标定不得判优劣"
            ),
        }


def coerce_pdk_adapter(
    source: PDKAdapter | Mapping[str, Any] | str | Path,
    *,
    pdk_root: Path | str | None = None,
    configs_root: Path | str | None = None,
) -> PDKAdapter:
    if isinstance(source, PDKAdapter):
        return source
    if isinstance(source, Mapping):
        return adapter_from_mapping(
            source,
            config_path=Path(
                source.get("config_path") or DEFAULT_PDK_CONFIGS_ROOT / f"{source.get('id', 'unknown')}/pdk.yaml"
            ),
            pdk_root=Path(pdk_root) if pdk_root else DEFAULT_PDK_ROOT,
        )
    path = Path(source)
    if path.is_dir():
        path = _config_path(path.name, configs_root or DEFAULT_PDK_CONFIGS_ROOT)
    elif not path.is_file():
        path = _config_path(str(source), configs_root or DEFAULT_PDK_CONFIGS_ROOT)
    if not path.is_file():
        raise ContractError(
            "PDK_CONFIG_NOT_FOUND",
            f"PDK config not found: {path}",
            {"field": "pdk_config", "fix": "Provide a known pdk id or pdk.yaml path"},
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping) or not raw.get("id"):
        raise ContractError(
            "INVALID_PDK_CONFIG",
            f"pdk.yaml must be a mapping with id: {path}",
            {"field": "pdk_config", "fix": "Add id/family/variant fields"},
        )
    return adapter_from_mapping(
        raw,
        config_path=path,
        pdk_root=Path(pdk_root) if pdk_root else DEFAULT_PDK_ROOT,
    )


def adapter_from_mapping(
    raw: Mapping[str, Any],
    *,
    config_path: Path,
    pdk_root: Path,
) -> PDKAdapter:
    pdk_id = str(raw.get("id") or "").strip()
    if not pdk_id:
        raise ContractError(
            "INVALID_PDK_CONFIG",
            "PDK config requires non-empty id",
            {"field": "pdk.id", "fix": "Set pdk id"},
        )
    digest = raw.get("digest")
    if digest is not None and (not isinstance(digest, str) or not digest.strip()):
        raise ContractError(
            "INVALID_PDK_CONFIG",
            "PDK digest must be null or a non-empty string",
            {"field": "pdk.digest", "fix": "Use measured digest or null with reason"},
        )
    return PDKAdapter(
        id=pdk_id,
        family=str(raw.get("family") or ""),
        variant=str(raw.get("variant") or pdk_id),
        source=raw.get("source"),
        digest=digest,
        license=raw.get("license"),
        full_chip=raw.get("full_chip") or {},
        signoff_decks=raw.get("signoff_decks") or {},
        config_path=config_path,
        raw=dict(raw),
        pdk_root=pdk_root,
    )


def load_pdk_adapter(
    pdk_id: str,
    *,
    pdk_root: Path | str | None = None,
    configs_root: Path | str | None = None,
) -> PDKAdapter:
    configs = Path(configs_root) if configs_root else DEFAULT_PDK_CONFIGS_ROOT
    path = _config_path(pdk_id, configs)
    if not path.is_file():
        raise ContractError(
            "PDK_CONFIG_NOT_FOUND",
            f"PDK config not found: {pdk_id}",
            {"field": "pdk_id", "fix": f"Create {path}"},
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ContractError(
            "INVALID_PDK_CONFIG",
            f"pdk.yaml must be a mapping: {path}",
            {"field": "pdk_config", "fix": "Provide mapping fields"},
        )
    return adapter_from_mapping(
        raw,
        config_path=path,
        pdk_root=Path(pdk_root) if pdk_root else DEFAULT_PDK_ROOT,
    )
