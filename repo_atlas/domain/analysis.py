"""Python AST facts, with explicit limits on what an import edge means."""

import ast
from pathlib import PurePosixPath

from repo_atlas.domain.models import Edge, ImportRef, Module, Snapshot, Source, Symbol


def module_name(path: str) -> str:
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[0] == "src":
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


class _Facts(ast.NodeVisitor):
    def __init__(self) -> None:
        self.scope: list[str] = []
        self.symbols: list[Symbol] = []
        self.imports: list[ImportRef] = []

    def _definition(self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef, kind: str) -> None:
        self.scope.append(node.name)
        self.symbols.append(Symbol(".".join(self.scope), kind, node.lineno, node.end_lineno or node.lineno))
        self.generic_visit(node)
        self.scope.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._definition(node, "class")

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._definition(node, "function")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._definition(node, "async_function")

    def visit_Import(self, node: ast.Import) -> None:
        for item in node.names:
            self.imports.append(ImportRef(item.name, (), 0, node.lineno))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.imports.append(ImportRef(node.module or "", tuple(x.name for x in node.names), node.level, node.lineno))


def analyze(source: Source) -> Module:
    """Parse without importing or executing the supplied program."""
    package = PurePosixPath(source.path).name == "__init__.py"
    name = module_name(source.path)
    try:
        tree = ast.parse(source.text, filename=source.path)
    except (SyntaxError, ValueError, RecursionError) as exc:
        line = getattr(exc, "lineno", None)
        issue = f"{type(exc).__name__} at line {line or '?'}"
        return Module(source.path, name, source.sha256, package, (), (), issue)
    facts = _Facts()
    try:
        facts.visit(tree)
    except RecursionError:
        return Module(source.path, name, source.sha256, package, (), (), "AST nesting exceeds supported depth")
    return Module(source.path, name, source.sha256, package, tuple(facts.symbols), tuple(facts.imports))


def _targets(owner: Module, ref: ImportRef) -> tuple[str, ...]:
    if ref.level:
        package = owner.name.split(".") if owner.is_package else owner.name.split(".")[:-1]
        if ref.level > len(package):
            return ()
        prefix = package[: len(package) - ref.level + 1]
        base = ".".join([*prefix, *([ref.module] if ref.module else [])])
    else:
        base = ref.module
    candidates = [base] if base else []
    candidates.extend(f"{base}.{name}" if base else name for name in ref.names if name != "*")
    return tuple(candidates)


def build_snapshot(sources: tuple[Source, ...], skipped: tuple[str, ...] = ()) -> Snapshot:
    modules = tuple(analyze(s) for s in sorted(sources, key=lambda s: s.path))
    names: dict[str, list[str]] = {}
    for module in modules:
        names.setdefault(module.name, []).append(module.path)
    edges: set[Edge] = set()
    unresolved: list[str] = []
    for module in modules:
        for ref in module.imports:
            resolved = False
            ambiguous = False
            for target in _targets(module, ref):
                paths = names.get(target, [])
                if len(paths) > 1:
                    ambiguous = True
                elif paths:
                    resolved = True
                    if paths[0] != module.path:
                        edges.add(Edge(module.path, paths[0], ref.line))
            if not resolved or ambiguous:
                reason = "ambiguous local module" if ambiguous else "external, dynamic or unavailable module"
                unresolved.append(f"{module.path}:{ref.line}: {ref.module or '.' * ref.level} ({reason})")
    ordered = tuple(sorted(edges, key=lambda e: (e.source, e.target, e.line)))
    return Snapshot(modules, ordered, skipped, tuple(unresolved))
