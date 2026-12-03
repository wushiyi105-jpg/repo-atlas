from typing import Protocol

from repo_atlas.domain.models import ReadBatch


class SourceReader(Protocol):
    def read(self, root: str) -> ReadBatch: ...
