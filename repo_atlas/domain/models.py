"""Immutable source facts shared by readers and analyzers."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    path: str
    text: str
    sha256: str


@dataclass(frozen=True)
class Symbol:
    name: str
    kind: str
    line: int
    end_line: int


@dataclass(frozen=True)
class ImportRef:
    module: str
    names: tuple[str, ...]
    level: int
    line: int


@dataclass(frozen=True)
class Module:
    path: str
    name: str
    sha256: str
    is_package: bool
    symbols: tuple[Symbol, ...]
    imports: tuple[ImportRef, ...]
    error: str = ""


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    line: int


@dataclass(frozen=True)
class Snapshot:
    modules: tuple[Module, ...]
    edges: tuple[Edge, ...]
    skipped: tuple[str, ...]
    unresolved_imports: tuple[str, ...]


@dataclass(frozen=True)
class ReadBatch:
    sources: tuple[Source, ...]
    skipped: tuple[str, ...]
