from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_required_environment_files_exist() -> None:
    required = (
        "compose.yaml",
        "Dockerfile",
        "requirements.lock",
        "pyproject.toml",
        "datasets/schema_fixtures/chinook_derived/v1/schema.sql",
        "datasets/schema_fixtures/chinook_derived/v1/seed.sql",
    )
    assert all((PROJECT_ROOT / path).is_file() for path in required)


def test_postgres_fixture_is_disposable_and_version_pinned() -> None:
    compose = (PROJECT_ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert "postgres:16.4-bookworm" in compose
    assert "/var/lib/postgresql/data" in compose
    assert "tmpfs" in compose


def test_dependencies_are_exactly_pinned() -> None:
    for line in (PROJECT_ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            assert "==" in line, f"dependency is not exact-pinned: {line}"
