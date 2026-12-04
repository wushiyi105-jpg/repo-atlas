# Dependency decisions

Repo Atlas uses Python 3.10+ and `uv.lock` is the single resolved environment. Runtime dependencies are deliberate adapters at the Web/persistence/model boundary:

- **Typer** — existing CLI with typed commands and stable help.
- **FastAPI + Uvicorn + Jinja2 + python-multipart** — local Web entrypoint, server-rendered pages and form handling. Business pages do not depend on a client-side framework.
- **SQLAlchemy + Alembic** — SQLite persistence and replayable schema migration. Domain and application modules do not import ORM classes.
- **httpx** — OpenAI-compatible chat-completions adapter with explicit timeout and no SDK lock-in.
- **cryptography (Fernet)** — encrypts user-supplied model keys at rest; page rendering only receives a mask.
- **pytest + Ruff** — CI-only development checks.
- **Playwright** — CI-only browser evidence, not a runtime dependency.

The scanner still relies on the standard library (`ast`, `tokenize`, `hashlib`, `pathlib`). No Aider, Repomix, tree-sitter or third-party repository-map implementation is included as a dependency. CI syncs the lock with uv 0.13.12 and verifies the migration from an empty database.
