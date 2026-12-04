# Repo Atlas

A source-linked map for onboarding into an unfamiliar Python repository, with an editable change-entry guide.

Version **0.2.0** includes a local single-user workspace, SQLite snapshots, a source-linked multi-page workbench, guide revisions, encrypted BYOK settings and resumable model tasks. Static import edges are explicitly evidence, not runtime call paths. Target repositories are never executed.

## Main flow

1. Choose a local Python directory; Repo Atlas stores a bounded Repository/Snapshot with file SHA-256 values.
2. Inspect modules in the graph, node inspector and source reader.
3. Describe a change goal and select the exact files to send; preview the destination, model and confirmation fingerprint.
4. The model judges entry candidates, plans registered tools, reads actual excerpts, explains evidence and generates a guide.
5. Edit and save a new guide revision, publish it, or export Markdown/JSON.

## Run

```bash
uv sync --locked
uv run repo-atlas serve
# http://127.0.0.1:8041
```

CLI export remains available:

```bash
uv run repo-atlas scan ./examples/fulfillment --format markdown
```

## Safety boundary

No repository code is executed. Hidden directories, runtime data, virtual environments, symlinks and build output are skipped. Model access uses a user-supplied compatible endpoint and encrypted server-side key; only confirmed files and tool observations are sent. Tools cannot run shell/SQL or read arbitrary paths.

Verification uses mocked models only. Real model quality and real user trials remain user-verified.

Author: Luo Zhizhi · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 15071889700.

MIT licensed; original implementation, no forks or imported project history.
