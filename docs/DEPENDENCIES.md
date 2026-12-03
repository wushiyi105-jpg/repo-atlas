# Dependency decisions

The initial facts layer uses Python ast, tokenize, pathlib, dataclasses and hashlib. Typer provides a stable CLI with typed choices and help. Development dependencies are pytest and Ruff; checks run in GitHub Actions.

uv.lock pins the initial CLI and development dependencies; CI syncs it with uv 0.13.12. Web/persistence/model dependencies from PRODUCT_STANDARD.md will be added as their real adapters are implemented, with an updated lock. Do not claim the future FastAPI/SQLAlchemy/model stack is already present. No Aider or Repomix code is included as a dependency.
