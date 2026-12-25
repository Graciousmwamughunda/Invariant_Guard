"""Feature flags for the research extensions (used by the ablation study)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True, slots=True)
class ExtensionFlags:
    """Which extensions the extended provider applies.

    ``soundness_fixes`` is always on in the extended provider: the other
    extensions are only meaningful on top of a sound baseline.
    """

    exact_atoms: bool = False
    r6_joint: bool = False
    r7_overlap: bool = False
    r8_cascade: bool = False
    interval: bool = False

    def to_dict(self) -> dict[str, bool]:
        return asdict(self)


ABLATIONS: dict[str, ExtensionFlags | None] = {
    # ``None`` selects the untouched original CertifiedBoundProvider.
    "original": None,
    "fixed": ExtensionFlags(),
    "fixed+atoms": ExtensionFlags(exact_atoms=True),
    "fixed+r6": ExtensionFlags(r6_joint=True),
    "fixed+r7": ExtensionFlags(r7_overlap=True),
    "fixed+r8": ExtensionFlags(r8_cascade=True),
    "fixed+interval": ExtensionFlags(interval=True),
    "all": ExtensionFlags(True, True, True, True, True),
    # Leave-one-out: the complete system with one component removed.
    "all-minus-atoms": ExtensionFlags(False, True, True, True, True),
    "all-minus-r6": ExtensionFlags(True, False, True, True, True),
    "all-minus-r7": ExtensionFlags(True, True, False, True, True),
    "all-minus-r8": ExtensionFlags(True, True, True, False, True),
    "all-minus-interval": ExtensionFlags(True, True, True, True, False),
}

#: The five independently switchable components, in canonical order
#: (short name, ``ExtensionFlags`` field).
COMPONENTS: tuple[tuple[str, str], ...] = (
    ("atoms", "exact_atoms"), ("r6", "r6_joint"), ("r7", "r7_overlap"),
    ("r8", "r8_cascade"), ("interval", "interval"),
)


def ablation_name(flags: ExtensionFlags) -> str:
    """Canonical name of a component subset: ``fixed``, ``fixed+a+b``, ``all-minus-x`` or ``all``."""
    on = [short for short, field in COMPONENTS if getattr(flags, field)]
    if len(on) == len(COMPONENTS):
        return "all"
    if len(on) == len(COMPONENTS) - 1:
        missing = next(short for short, field in COMPONENTS if not getattr(flags, field))
        return f"all-minus-{missing}"
    return "fixed" + "".join(f"+{short}" for short in on)


def resolve_ablation(name: str) -> ExtensionFlags | None:
    """Flags for any ablation name: the named ones above or any ``fixed+...`` subset.

    Returns ``None`` for ``original`` (the untouched original provider).
    Raises ``ValueError`` for unknown names.
    """
    if name in ABLATIONS:
        return ABLATIONS[name]
    if name.startswith("fixed+"):
        parts = name.split("+")[1:]
        fields = dict(COMPONENTS)
        if parts and all(p in fields for p in parts) and len(set(parts)) == len(parts):
            return ExtensionFlags(**{fields[p]: True for p in parts})
    raise ValueError(f"unknown ablation {name!r}; use one of {sorted(ABLATIONS)} or fixed+<{'|'.join(dict(COMPONENTS))}>...")


def factorial_ablations() -> list[str]:
    """All 2**5 component subsets (full factorial design), by number of components."""
    names = []
    for mask in sorted(range(2 ** len(COMPONENTS)), key=lambda m: (bin(m).count("1"), m)):
        flags = ExtensionFlags(**{field: bool(mask >> i & 1) for i, (_, field) in enumerate(COMPONENTS)})
        names.append(ablation_name(flags))
    return names


@dataclass(frozen=True, slots=True)
class SummaryConfig:
    """Which exact summaries the snapshot builder computes (all by full scan)."""

    topk: int = 256
    histogram_buckets: int = 64
    joint_topk: int = 256
    max_text_avg_width: int = 64
    joint_pairs: tuple[tuple[str, str, str], ...] = ()  # (table, col_a, col_b)
    joint_pairs_from_indexes: bool = True
    commutation_certificates: bool = True
    self_reference_certificates: bool = True
    self_reference_max_depth: int = 64
    max_disjuncts_for_overlap: int = 16
    widening_iterations: int = 64
    statement_timeout_ms: int = 0  # 0 = no timeout for snapshot building


@dataclass(frozen=True, slots=True)
class ExtensionConfig:
    flags: ExtensionFlags = ExtensionFlags(True, True, True, True, True)
    summaries: SummaryConfig = SummaryConfig()
    cascade_depth_cap: int = 8
    max_cascade_paths: int = 4096

    @classmethod
    def load(cls, path: str | Path = "config/extensions.yaml") -> "ExtensionConfig":
        file = Path(path)
        if not file.is_file():
            return cls()
        data: dict[str, Any] = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        flags = ExtensionFlags(**(data.get("flags") or {}))
        summary_data = dict(data.get("summaries") or {})
        if "joint_pairs" in summary_data:
            summary_data["joint_pairs"] = tuple(
                tuple(item) for item in summary_data["joint_pairs"] or ()
            )
        summaries = SummaryConfig(**summary_data)
        return cls(
            flags=flags,
            summaries=summaries,
            cascade_depth_cap=int(data.get("cascade_depth_cap", 8)),
            max_cascade_paths=int(data.get("max_cascade_paths", 4096)),
        )

    def with_flags(self, flags: ExtensionFlags) -> "ExtensionConfig":
        return replace(self, flags=flags)
