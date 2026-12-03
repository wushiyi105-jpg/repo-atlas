"""Read only bounded Python inputs below the explicitly selected root."""

import hashlib
import io
import os
import tokenize
from pathlib import Path

from repo_atlas.domain.models import ReadBatch, Source

EXCLUDED = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "data", ".idea", ".vscode"}


class LocalSourceReader:
    def __init__(self, max_files: int = 500, max_file_bytes: int = 262_144, max_total_bytes: int = 8_388_608) -> None:
        if min(max_files, max_file_bytes, max_total_bytes) <= 0:
            raise ValueError("Source limits must be positive")
        self.max_files = max_files
        self.max_file_bytes = max_file_bytes
        self.max_total_bytes = max_total_bytes

    def read(self, root: str) -> ReadBatch:
        selected = Path(root).resolve(strict=True)
        if not selected.is_dir():
            raise ValueError("Select a repository directory")
        sources: list[Source] = []
        skipped: list[str] = []
        total = 0

        def walk_error(exc: OSError) -> None:
            skipped.append(f"directory unreadable: {type(exc).__name__}")

        for parent, dirs, files in os.walk(selected, followlinks=False, onerror=walk_error):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED and not d.startswith(".") and not (Path(parent) / d).is_symlink())
            for name in sorted(files):
                if not name.endswith(".py") or name.startswith("."):
                    continue
                candidate = Path(parent) / name
                relative = candidate.relative_to(selected).as_posix()
                if candidate.is_symlink():
                    skipped.append(f"{relative}: symbolic link skipped")
                    continue
                if len(sources) >= self.max_files:
                    skipped.append(f"{relative}: file count limit reached")
                    return ReadBatch(tuple(sources), tuple(skipped))
                try:
                    if not candidate.resolve(strict=True).is_relative_to(selected):
                        skipped.append(f"{relative}: outside selected root")
                        continue
                    with candidate.open("rb") as handle:
                        raw = handle.read(self.max_file_bytes + 1)
                    if len(raw) > self.max_file_bytes:
                        skipped.append(f"{relative}: file size limit reached")
                        continue
                    if total + len(raw) > self.max_total_bytes:
                        skipped.append(f"{relative}: total size limit reached")
                        return ReadBatch(tuple(sources), tuple(skipped))
                    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
                    text = raw.decode(encoding)
                except (OSError, UnicodeError, SyntaxError, LookupError) as exc:
                    skipped.append(f"{relative}: {type(exc).__name__}")
                    continue
                total += len(raw)
                sources.append(Source(relative, text, hashlib.sha256(raw).hexdigest()))
        return ReadBatch(tuple(sources), tuple(skipped))
