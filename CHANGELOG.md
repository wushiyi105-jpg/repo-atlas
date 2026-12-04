# Changelog

## 0.3.1 — 2026-12-04

Patch release for the two remaining Repo Atlas review edges. No change to v0.2.0 or v0.3.0 tags or assets.

- B1 (A3): read the model settings once per `_call`; use the same record for the task fingerprint check, key decryption and model request. A settings change between the check and the request can no longer redirect that request to an unconfirmed destination.
- B2 (A6): carry server-side unverified guide references and reasons across chapter edits and reordering; keep them on draft save, publication, revisit, Markdown export and JSON export. Verified refs are still the only links rendered as source evidence.
- Give each guide section a stable `key`; the edit form only supplies that key for identity, while refs and unverified items are resolved from the stored revision, not from browser-provided proof.
- Add a B1 behavioral test that swaps the stored config after the first read and asserts the real HTTP adapter still posts to the confirmed destination, plus a B2 web test covering reorder, draft, publish, revisit and both exports.

## 0.3.0 — 2026-12-04

Repair release for the first-sample review (A1–A9). No change to v0.2.0 tags or assets.

- A1: map each model capability to an explicit real prompt file; unknown capabilities fail before any HTTP call.
- A2: parse project creation from real form fields; reject empty or whitespace-only roots instead of scanning the process working directory.
- A3: persist the confirmed configuration fingerprint on the task; compare it before every model request; move to re-confirmation without spending a model attempt when it changes; add a fingerprint-bound re-confirmation page.
- A4: recover `running` tasks whose lease expired; reuse an existing guide after interruption and finalize idempotently; fail clearly when `phase=done` has no guide.
- A5: pre-deduct one model attempt per request, keep failed/unknown attempts, count successes separately, and enforce a task-wide deadline before external calls.
- A6: validate guide references against the confirmed task scope and actual `read_excerpt` windows; mark out-of-scope or unread claims `unverified` instead of fabricating source hashes.
- A7: persist tool-error observations, then let the same planner choose another action or stop; expose rejection reasons on the task page.
- A8: move model and secret contracts into `ports`; `app` and `domain` no longer import adapters; assembly stays in `iface`.
- A9: drive a real browser form from project creation through task completion, guide edit/save and Markdown export; capture 1280/768/390/360 viewports and check HTTP status on every navigation.
- Add `0002_confirm_budget` migration, 14 regression tests per Python version (46 total) and a local OpenAI-compatible stub for live HTTP evidence.

## 0.2.0 — 2026-12-04

- Add SQLite repositories, snapshots, source file versions, static edges and Alembic migration.
- Add FastAPI/Jinja multi-page workbench: landing, dashboard, project library/detail, graph and source reader.
- Add editable guide revisions with source-bound references and Markdown/JSON export.
- Add BYOK settings with encrypted key storage, masked display and active connection test.
- Add confirmation-bound model tasks with independent execution lease, attempts, cancellation, recovery and idempotent guide finalization.
- Add judgment, explanation, generation and tool-feedback planning adapters with a deterministic CI model.
- Add desktop/mobile Playwright evidence job and real web health check.

## 0.1.0.dev0 — 2026-12-03

- Started Repo Atlas as the first project of the next approved batch.
- Added bounded Python source collection, AST symbol locations, static import mapping and exports.
- Added CI-only domain/reader tests and the product/UI/model implementation brief.
