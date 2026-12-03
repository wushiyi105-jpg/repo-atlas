from repo_atlas.domain.analysis import build_snapshot
from repo_atlas.domain.models import Snapshot
from repo_atlas.ports.sources import SourceReader


def map_repository(root: str, reader: SourceReader) -> Snapshot:
    batch = reader.read(root)
    return build_snapshot(batch.sources, batch.skipped)
