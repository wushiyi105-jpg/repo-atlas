import os

import pytest

from repo_atlas.adapters.filesystem import LocalSourceReader
from repo_atlas.app.mapping import map_repository
from repo_atlas.domain.export import markdown


def test_reader_ignores_runtime_and_hidden_directories(tmp_path):
    (tmp_path / "app.py").write_text("import os\n", encoding="utf-8")
    for name in (".git", ".venv", "node_modules", "data", ".private"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "secret.py").write_text("password = 'fixture'\n", encoding="utf-8")
    batch = LocalSourceReader().read(str(tmp_path))
    assert [s.path for s in batch.sources] == ["app.py"]


def test_source_encoding_is_respected(tmp_path):
    (tmp_path / "legacy.py").write_bytes(b"# coding: latin-1\nname = '\xe9'\n")
    assert "é" in LocalSourceReader().read(str(tmp_path)).sources[0].text


def test_size_limit_reports_skipped_input(tmp_path):
    (tmp_path / "big.py").write_text("x" * 30, encoding="utf-8")
    batch = LocalSourceReader(max_file_bytes=10).read(str(tmp_path))
    assert not batch.sources
    assert "file size limit" in batch.skipped[0]


def test_file_count_limit_makes_partial_result_explicit(tmp_path):
    for name in ("a.py", "b.py"):
        (tmp_path / name).write_text("value = 1\n", encoding="utf-8")
    batch = LocalSourceReader(max_files=1).read(str(tmp_path))
    assert len(batch.sources) == 1
    assert "file count limit" in batch.skipped[0]


def test_total_bytes_limit(tmp_path):
    for name in ("a.py", "b.py"):
        (tmp_path / name).write_text("x = 1\n", encoding="utf-8")
    batch = LocalSourceReader(max_total_bytes=7).read(str(tmp_path))
    assert len(batch.sources) == 1
    assert "total size limit" in batch.skipped[0]


@pytest.mark.skipif(os.name == "nt", reason="Windows developer-mode symlink privilege is environment-specific")
def test_symlink_cannot_read_outside_root(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    external = tmp_path / "outside.py"
    external.write_text("private = True\n", encoding="utf-8")
    (root / "link.py").symlink_to(external)
    batch = LocalSourceReader().read(str(root))
    assert not batch.sources
    assert "symbolic link skipped" in batch.skipped[0]


def test_markdown_keeps_source_locator_and_boundaries(tmp_path):
    (tmp_path / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    result = markdown(map_repository(str(tmp_path), LocalSourceReader()))
    assert "app.py:1-2" in result
    assert "do not prove runtime call paths" in result
