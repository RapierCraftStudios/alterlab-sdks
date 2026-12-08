"""``outcome``/``outcome_reason`` are typed (#43323). Parsed from source so the test
runs without the SDK's runtime dependencies."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "alterlab" / "types.py"


def _class(name):
    tree = ast.parse(SRC.read_text())
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)


def _fields(cls):
    return {n.target.id: ast.unparse(n.annotation) for n in cls.body if isinstance(n, ast.AnnAssign)}


def test_outcome_fields_are_typed():
    fields = _fields(_class("ScrapeResultBody"))
    assert fields["outcome"] == "Optional[str]"
    assert fields["outcome_reason"] == "Optional[str]"


def test_job_result_uses_typed_body():
    assert _fields(_class("JobStatusResponse"))["result"] == "Optional[ScrapeResultBody]"
