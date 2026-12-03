import hashlib

import pytest

from repo_atlas.domain.analysis import analyze, build_snapshot, module_name
from repo_atlas.domain.models import Source


def source(path: str, text: str) -> Source:
    return Source(path, text, hashlib.sha256(text.encode()).hexdigest())


@pytest.mark.parametrize(("path", "name"), [
    ("src/shop/orders.py", "shop.orders"),
    ("shop/__init__.py", "shop"),
    ("tasks.py", "tasks"),
])
def test_module_name(path, name):
    assert module_name(path) == name


def test_nested_symbols_preserve_locations():
    module = analyze(source("app.py", "class Store:\n    async def load(self):\n        return 1\n"))
    assert [(s.name, s.kind, s.line, s.end_line) for s in module.symbols] == [
        ("Store", "class", 1, 3), ("Store.load", "async_function", 2, 3),
    ]


def test_syntax_error_keeps_file_in_partial_result():
    snapshot = build_snapshot((source("bad.py", "def broken(:\n"), source("ok.py", "answer = 42\n")))
    assert len(snapshot.modules) == 2
    assert snapshot.modules[0].error.startswith("SyntaxError")
    assert snapshot.modules[1].error == ""


def test_internal_edge_has_import_source_line():
    snapshot = build_snapshot((source("shop/a.py", "from .b import value\n"), source("shop/b.py", "value = 1\n")))
    assert [(e.source, e.target, e.line) for e in snapshot.edges] == [("shop/a.py", "shop/b.py", 1)]


def test_relative_package_import():
    snapshot = build_snapshot((source("shop/__init__.py", "from . import orders\n"), source("shop/orders.py", "")))
    assert snapshot.edges[0].target == "shop/orders.py"


def test_external_import_is_unresolved_not_invented():
    snapshot = build_snapshot((source("app.py", "import external_library\n"),))
    assert snapshot.edges == ()
    assert "external_library" in snapshot.unresolved_imports[0]


def test_import_beyond_root_is_unresolved():
    snapshot = build_snapshot((source("shop/a.py", "from ...b import value\n"), source("b.py", "")))
    assert snapshot.edges == ()
    assert len(snapshot.unresolved_imports) == 1


def test_duplicate_module_names_are_not_arbitrarily_selected():
    snapshot = build_snapshot((source("src/shop.py", ""), source("shop.py", ""), source("app.py", "import shop\n")))
    assert snapshot.edges == ()
    assert "ambiguous" in snapshot.unresolved_imports[0]


def test_mapping_is_deterministic_across_input_order():
    inputs = (source("b.py", "import a\n"), source("a.py", ""))
    assert build_snapshot(inputs) == build_snapshot(tuple(reversed(inputs)))


def test_code_is_parsed_without_executing_it():
    module = analyze(source("unsafe.py", "raise RuntimeError('must not execute')\n"))
    assert not module.error
