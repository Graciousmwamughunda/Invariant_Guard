import pytest

from invariantguard.reporting import ReportPrerequisiteError, render_report


def test_report_refuses_missing_experiment_artifacts(tmp_path):
    template = tmp_path / "template.md.j2"
    template.write_text("{{ tables }}", encoding="utf-8")
    with pytest.raises(ReportPrerequisiteError):
        render_report(tmp_path / "results", template, tmp_path / "report.md")

