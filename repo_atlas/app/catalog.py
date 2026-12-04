"""Repository import and bounded snapshot creation."""

from __future__ import annotations

from pathlib import Path

from repo_atlas.domain.analysis import build_snapshot
from repo_atlas.domain.errors import ValidationFailure
from repo_atlas.domain.records import RepositoryRecord, SnapshotRecord
from repo_atlas.ports.sources import SourceReader
from repo_atlas.ports.store import Store


class CatalogService:
    def __init__(self, store: Store, reader: SourceReader) -> None:
        self.store = store
        self.reader = reader

    def create_repository(self, name: str, root: str) -> tuple[RepositoryRecord, SnapshotRecord]:
        if not root or not root.strip():
            raise ValidationFailure("请填写本机目录，不能用服务工作目录代替")
        root_path = Path(root.strip()).expanduser()
        try:
            root_path = root_path.resolve(strict=True)
            if not root_path.is_dir():
                raise ValidationFailure("选择的本机目录不存在或不是目录")
            batch = self.reader.read(str(root_path))
        except (OSError, ValueError) as exc:
            raise ValidationFailure(f"无法读取所选目录：{exc}") from exc
        if not batch.sources:
            raise ValidationFailure("所选目录没有可读取的 Python 文件，或全部被安全限制跳过")
        snapshot = build_snapshot(batch.sources, batch.skipped)
        sources = {source.path: source.text for source in batch.sources}
        return self.store.create_repository(name or root_path.name, str(root_path), snapshot, sources)

    def sample_root(self) -> Path:
        return Path(__file__).resolve().parents[2] / "examples" / "fulfillment"
