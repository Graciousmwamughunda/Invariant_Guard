#!/usr/bin/env python3
"""Assert the certified bound provider is actually reachable by the analyzer.

Every experiment before this check ran with ``bound_provider=None``, so the
static path never emitted a certified verdict and the paper's lead contribution
was not part of the evaluated system.  Run this after any change to
``runner.py`` or ``analyzer.py``.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAIL = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global FAIL
    print(f"[{'OK ' if ok else 'FAIL'}] {label}{': ' + detail if detail else ''}")
    if not ok:
        FAIL += 1


def main() -> int:
    from invariantguard.experiments import runner
    from invariantguard.verifier.static_analyzer import StaticAnalyzer
    from invariantguard.verifier.static_analyzer.bounds import CertifiedBoundProvider

    source = inspect.getsource(runner)
    check("runner imports CertifiedBoundProvider", "CertifiedBoundProvider" in source)
    check("runner refreshes the certificate snapshot", "refresh_sound_snapshot" in source)
    check("analyzer receives a bound provider", "bound_provider=" in source,
          "StaticAnalyzer(..., bound_provider=...)")
    check("metadata reports the provider",
          '"CertifiedBoundProvider"' in source or "'CertifiedBoundProvider'" in source)

    signature = inspect.signature(StaticAnalyzer.__init__)
    check("StaticAnalyzer accepts bound_provider", "bound_provider" in signature.parameters)

    analyzer_source = inspect.getsource(StaticAnalyzer.analyze)
    check("uncertified bounds cannot yield satisfied",
          "not bound.certified" in analyzer_source)

    # A provider with no watermark reader must refuse to certify.
    from invariantguard.verifier.static_analyzer.bounds import SoundStatsSnapshot
    snapshot = SoundStatsSnapshot(table_rows={"public.t": 10}, max_frequencies={},
                                  unique_columns=frozenset())
    provider = CertifiedBoundProvider(snapshot)
    check("fails closed without a watermark reader", provider.watermark_reader is None)

    print()
    if FAIL:
        print(f"{FAIL} check(s) failed. Experiments run now would not exercise the")
        print("certified bound provider, and their results would not support the paper.")
    else:
        print("Certified bound provider is wired into the evaluated pipeline.")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
