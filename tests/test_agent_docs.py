"""The documents that route an agent through the repository must not point at nothing or leave a module out."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "vball_footage"
LINK = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")


def _documents() -> list[Path]:
    return [ROOT / "AGENTS.md", *ROOT.glob("docs/*.md"), *ROOT.glob("tests/**/CONTEXT.md"), *ROOT.glob("src/**/CONTEXT.md")]


def test_links_in_agent_documents_resolve() -> None:
    broken = [
        f"{document.relative_to(ROOT)}: {target}"
        for document in _documents()
        for target in LINK.findall(document.read_text())
        if "://" not in target and not (document.parent / target).exists()
    ]
    assert broken == []


def test_every_module_is_in_the_package_map() -> None:
    listed = set(re.findall(r"(?m)^- `(\w+)\.py`", (PACKAGE / "CONTEXT.md").read_text()))
    assert listed == {module.stem for module in PACKAGE.glob("*.py")} - {"__init__"}
