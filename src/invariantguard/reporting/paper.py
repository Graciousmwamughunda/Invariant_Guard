from __future__ import annotations

from pathlib import Path
import os

import pandas as pd
from jinja2 import Environment, FileSystemLoader, StrictUndefined


class ReportPrerequisiteError(ValueError):
    pass


def render_report(
    results_dir: str | Path,
    template_path: str | Path,
    output_path: str | Path,
) -> None:
    results = Path(results_dir)
    required = [
        "table1_detection.csv",
        "table2_latency.csv",
        "table3_ablation.csv",
        "table4_scalability.csv",
        "figure1_architecture.png",
        "figure2_latency_breakdown.png",
        "figure3_detection_by_category.png",
        "figure4_safety_overhead_tradeoff.png",
    ]
    missing = [name for name in required if not (results / name).is_file()]
    if missing:
        raise ReportPrerequisiteError(
            "M7 cannot start before M6 produces every required artifact: " + ", ".join(missing)
        )
    tables = {}
    for name in required[:4]:
        frame = pd.read_csv(results / name)
        if frame.empty:
            raise ReportPrerequisiteError(f"{name} is empty")
        tables[name] = "```csv\n" + frame.to_csv(index=False).rstrip() + "\n```"
    template = Path(template_path)
    environment = Environment(
        loader=FileSystemLoader(str(template.parent)),
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    rendered = environment.get_template(template.name).render(
        tables=tables,
        # Keep rendered Markdown relocatable; absolute Windows paths make a
        # submitted report unusable on another machine.
        results_dir=Path(os.path.relpath(results, Path(output_path).resolve().parent)).as_posix(),
    )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rendered, encoding="utf-8")
