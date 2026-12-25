import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_oracle_and_ground_truth_do_not_import_system_under_test() -> None:
    paths = [
        ROOT / "src/invariantguard/benchmark/ground_truth.py",
        *(ROOT / "src/invariantguard/oracle").glob("*.py"),
    ]
    forbidden = ("invariantguard.verifier", "invariantguard.decision", "invariantguard.pipeline")
    assert not any(any(name.startswith(prefix) for prefix in forbidden) for path in paths for name in _imports(path))
