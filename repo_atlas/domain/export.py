"""Render source-linked findings as a reusable onboarding note."""

from repo_atlas.domain.models import Snapshot


def _cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def markdown(snapshot: Snapshot) -> str:
    lines = ["# Repository map", "", "Static Python import and symbol evidence. No repository code was executed.", "",
             "| Source | Symbols | Parse status | SHA-256 |", "| --- | ---: | --- | --- |"]
    for module in snapshot.modules:
        lines.append(f"| {_cell(module.path)} | {len(module.symbols)} | {_cell(module.error or 'parsed')} | {module.sha256} |")
    lines += ["", "## Local dependencies", ""]
    for edge in snapshot.edges:
        lines.append(f"- {_cell(edge.source)}:{edge.line} imports {_cell(edge.target)}")
    lines += ["", "## Definition locations", ""]
    for module in snapshot.modules:
        for symbol in module.symbols:
            lines.append(f"- {_cell(module.path)}:{symbol.line}-{symbol.end_line} — {_cell(symbol.name)} ({symbol.kind})")
    lines += ["", "## Unresolved imports", ""]
    lines.extend(f"- {_cell(item)}" for item in snapshot.unresolved_imports)
    lines += ["", "## Skipped inputs", ""]
    lines.extend(f"- {_cell(item)}" for item in snapshot.skipped)
    lines += ["", "## Limits", "", "Import edges do not prove runtime call paths. Dynamic imports, external packages, and non-Python files are not resolved.", ""]
    return "\n".join(lines)
