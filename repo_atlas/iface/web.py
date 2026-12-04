"""FastAPI composition and server-rendered workbench."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import sessionmaker

from repo_atlas.adapters.db import Base, SqlStore, make_engine
from repo_atlas.adapters.filesystem import LocalSourceReader
from repo_atlas.adapters.model_client import build_model
from repo_atlas.adapters.security import SecretBox
from repo_atlas.app.assistant import AssistantService
from repo_atlas.app.catalog import CatalogService
from repo_atlas.app.guides import GuideService
from repo_atlas.config import Settings
from repo_atlas.domain.analysis import build_snapshot
from repo_atlas.domain.errors import DomainError, RevisionConflict, TaskConflict
from repo_atlas.domain.records import FileRecord

ROOT = Path(__file__).resolve().parents[2]
templates = Jinja2Templates(directory=str(ROOT / "templates"))


def _short(value: str, length: int = 12) -> str:
    return value[:length] if value else ""


templates.env.filters["short"] = _short
templates.env.globals["format_status"] = {
    "queued": "排队中", "running": "执行中", "completed": "已完成", "failed": "失败",
    "cancelled": "已取消", "cancel_requested": "正在取消", "paused": "已暂停",
    "awaiting_confirmation": "待重新确认",
}


def build_graph(files: list[FileRecord], edges: list[Any], selected_id: str = "") -> dict:
    shown = files[:12]
    columns = 2 if len(shown) <= 6 else 3 if len(shown) <= 9 else 4
    width = 620
    height = max(300, 100 + math.ceil(max(1, len(shown)) / columns) * 132)
    positions = {}
    for index, file in enumerate(shown):
        col, row = index % columns, index // columns
        positions[file.path] = (28 + col * ((width - 56) / columns), 44 + row * 132)
    nodes = []
    for file in shown:
        x, y = positions[file.path]
        nodes.append({
            "file": file, "x": x, "y": y, "w": (width - 56) / columns - 18,
            "selected": file.id == selected_id, "error": bool(file.error),
        })
    lines = []
    for edge in edges:
        if edge.source_path in positions and edge.target_path in positions:
            sx, sy = positions[edge.source_path]
            tx, ty = positions[edge.target_path]
            lines.append({
                "x1": sx + 80, "y1": sy + 28, "x2": tx + 80, "y2": ty + 28,
                "source": edge.source_path, "target": edge.target_path, "line": edge.line,
            })
    return {"nodes": nodes, "lines": lines, "width": width, "height": height, "truncated": len(files) > 12}


def module_groups(files: list[FileRecord]) -> list[dict]:
    groups: dict[str, list[FileRecord]] = {}
    for file in files:
        head = file.path.split("/", 1)[0] if "/" in file.path else "根目录"
        groups.setdefault(head, []).append(file)
    return [{"name": name, "files": items} for name, items in sorted(groups.items())]


def excerpt(file: FileRecord, focus_line: int = 0, limit: int = 70) -> dict:
    lines = file.text.splitlines()
    start = max(1, focus_line - 18) if focus_line else 1
    end = min(len(lines), start + limit - 1)
    return {
        "start": start,
        "lines": [{"number": number, "text": lines[number - 1]} for number in range(start, end + 1)],
    }


def create_app(settings: Settings | None = None, model: Any = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.db_url)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    store = SqlStore(factory)
    secrets = SecretBox(settings.secret_key, settings.data_dir)
    catalog = CatalogService(store, LocalSourceReader())
    guides = GuideService(store)
    assistant = AssistantService(store, secrets, model or build_model(settings.model_mode),
                                 model_mode=settings.model_mode,
                                 confirmation_ttl=settings.confirmation_ttl_seconds,
                                 max_model_calls=settings.max_model_calls,
                                 task_deadline_seconds=settings.task_deadline_seconds)
    app = FastAPI(title="Repo Atlas", version="0.3.1")
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
    app.state.store = store
    app.state.assistant = assistant
    app.state.catalog = catalog
    app.state.guides = guides

    def render(request: Request, name: str, context: dict, status_code: int = 200) -> HTMLResponse:
        base = {
            "request": request,
            "preferences": store.get_preferences(),
            "ai_config": store.get_ai_config(),
            "nav": "home",
        }
        base.update(context)
        return templates.TemplateResponse(request=request, name=name, context=base, status_code=status_code)

    def error(request: Request, message: str, status_code: int = 400, title: str = "无法继续") -> HTMLResponse:
        return render(request, "error.html", {"message": message, "title": title, "nav": ""}, status_code)

    @app.get("/", response_class=HTMLResponse)
    def landing(request: Request) -> HTMLResponse:
        repos = store.list_repositories()
        snapshot = store.latest_snapshot(repos[0].id) if repos else None
        files = store.list_files(snapshot.id) if snapshot else []
        edges = store.list_edges(snapshot.id) if snapshot else []
        if snapshot:
            graph = build_graph(files, edges, files[0].id if files else "")
            stats = {"modules": len(files), "edges": len(edges),
                     "snapshots": sum(repo.snapshot_count for repo in repos)}
        else:
            sample = build_snapshot(catalog.reader.read(str(catalog.sample_root())).sources)
            stats = {"modules": len(sample.modules), "edges": len(sample.edges), "snapshots": 0}
            graph = {"nodes": [], "lines": [], "width": 620, "height": 300, "truncated": False}
        return render(request, "landing.html", {"repos": repos, "snapshot": snapshot, "graph": graph,
                                                "stats": stats, "nav": "home"})

    @app.get("/app", response_class=HTMLResponse)
    def dashboard(request: Request) -> HTMLResponse:
        repos = store.list_repositories()
        tasks = store.list_tasks()[:5]
        guide_list = store.list_guides()[:5]
        latest = store.latest_snapshot(repos[0].id) if repos else None
        return render(request, "dashboard.html", {"repos": repos, "tasks": tasks, "guides": guide_list,
                                                  "latest": latest, "nav": "workspace"})

    @app.get("/app/repositories", response_class=HTMLResponse)
    def repositories(request: Request) -> HTMLResponse:
        return render(request, "repositories.html", {"repos": store.list_repositories(), "nav": "repositories"})

    @app.get("/app/repositories/new", response_class=HTMLResponse)
    def new_repository(request: Request) -> HTMLResponse:
        return render(request, "repository_new.html", {"nav": "repositories"})

    @app.post("/app/repositories/new")
    def create_repository(request: Request, name: str = Form(""), root_path: str = Form("")) -> Response:
        try:
            repo, _snapshot = catalog.create_repository(name, root_path)
        except DomainError as exc:
            return error(request, str(exc), 422, "项目尚未建立")
        return RedirectResponse(f"/app/repositories/{repo.id}", status_code=303)

    @app.post("/app/repositories/sample")
    def create_sample(request: Request) -> Response:
        try:
            repo, _snapshot = catalog.create_repository("Fulfillment 样例", str(catalog.sample_root()))
        except DomainError as exc:
            return error(request, str(exc), 422, "样例未能读取")
        return RedirectResponse(f"/app/repositories/{repo.id}", status_code=303)

    @app.get("/app/repositories/{repository_id}", response_class=HTMLResponse)
    def repository_detail(request: Request, repository_id: str) -> HTMLResponse:
        repo = store.get_repository(repository_id)
        if not repo:
            return error(request, "项目不存在或已删除。", 404, "找不到项目")
        snapshots = store.list_snapshots(repository_id)
        latest = snapshots[0] if snapshots else None
        return render(request, "repository_detail.html", {"repo": repo, "snapshots": snapshots,
                                                          "latest": latest, "nav": "repositories"})

    @app.post("/app/repositories/{repository_id}/snapshots")
    def new_snapshot(request: Request, repository_id: str) -> Response:
        repo = store.get_repository(repository_id)
        if not repo:
            return error(request, "项目不存在。", 404, "找不到项目")
        try:
            _repo, snapshot = catalog.create_repository(repo.name, repo.root_path)
        except DomainError as exc:
            return error(request, str(exc), 422, "新快照失败")
        return RedirectResponse(f"/app/snapshots/{snapshot.id}/map", status_code=303)

    @app.get("/app/snapshots/{snapshot_id}/map", response_class=HTMLResponse)
    def map_workbench(request: Request, snapshot_id: str, file: str = "", view: str = "") -> HTMLResponse:
        snapshot = store.get_snapshot(snapshot_id)
        if not snapshot:
            return error(request, "快照不存在。", 404, "找不到快照")
        files = store.list_files(snapshot_id)
        if not files:
            return error(request, "这个快照没有可读取的 Python 文件。", 404, "快照为空")
        selected = next((item for item in files if item.id == file), files[0])
        edges = store.list_edges(snapshot_id)
        graph = build_graph(files, edges, selected.id)
        focus = selected.symbols[0]["line"] if selected.symbols else 0
        effective_view = view or ("list" if "Mobi" in request.headers.get("user-agent", "") else
                                  store.get_preferences().default_view)
        return render(request, "workbench.html", {
            "snapshot": snapshot, "files": files, "groups": module_groups(files), "selected": selected,
            "edges": edges, "graph": graph, "excerpt": excerpt(selected, focus, 46),
            "view": effective_view, "nav": "workspace",
            "incoming": [edge for edge in edges if edge.target_path == selected.path][:12],
            "outgoing": [edge for edge in edges if edge.source_path == selected.path][:12],
        })

    @app.get("/app/snapshots/{snapshot_id}/files/{file_id}", response_class=HTMLResponse)
    def source_reader(request: Request, snapshot_id: str, file_id: str, line: int = 0) -> HTMLResponse:
        snapshot = store.get_snapshot(snapshot_id)
        selected = store.get_file(snapshot_id, file_id)
        if not snapshot or not selected:
            return error(request, "文件不在当前快照。", 404, "找不到源码")
        focus = line or (selected.symbols[0]["line"] if selected.symbols else 0)
        return render(request, "source.html", {"snapshot": snapshot, "selected": selected,
                                               "source": excerpt(selected, focus, 400), "nav": "workspace"})

    @app.get("/app/assistant", response_class=HTMLResponse)
    def assistant_page(request: Request, snapshot_id: str = "") -> HTMLResponse:
        repos = store.list_repositories()
        snapshot = store.get_snapshot(snapshot_id) if snapshot_id else (
            store.latest_snapshot(repos[0].id) if repos else None)
        files = store.list_files(snapshot.id) if snapshot else []
        snapshot_options = [snap for repo in repos for snap in store.list_snapshots(repo.id)]
        return render(request, "assistant.html", {"repos": repos, "snapshot": snapshot, "files": files,
                                                  "snapshot_options": snapshot_options, "nav": "assistant"})

    @app.post("/app/assistant/preview", response_class=HTMLResponse)
    async def assistant_preview(request: Request) -> HTMLResponse:
        form = await request.form()
        snapshot_id = str(form.get("snapshot_id", ""))
        goal = str(form.get("goal", ""))
        scope = [str(item) for item in form.getlist("scope")]
        snapshot = store.get_snapshot(snapshot_id)
        if not snapshot:
            return error(request, "先完成一次仓库扫描。", 422, "没有可用快照")
        try:
            confirmation = assistant.create_confirmation(snapshot_id, goal, scope)
        except DomainError as exc:
            return error(request, str(exc), 422, "范围尚未确认")
        selected = [item for item in store.list_files(snapshot_id) if item.id in set(confirmation.scope)]
        config = store.get_ai_config()
        return render(request, "assistant_confirm.html", {
            "snapshot": snapshot, "confirmation": confirmation, "selected": selected,
            "config": config, "config_fingerprint": assistant.config_fingerprint(), "nav": "assistant",
        })

    @app.post("/app/assistant/confirm/{confirmation_id}")
    async def assistant_confirm(request: Request, confirmation_id: str, background: BackgroundTasks) -> Response:
        form = await request.form()
        try:
            task = assistant.confirm(confirmation_id, str(form.get("page_fingerprint", "")))
        except TaskConflict as exc:
            return error(request, str(exc), 409, "需要重新确认")
        except DomainError as exc:
            return error(request, str(exc), 422, "无法创建任务")
        background.add_task(assistant.run, task.id)
        return RedirectResponse(f"/app/tasks/{task.id}", status_code=303)

    @app.get("/app/tasks", response_class=HTMLResponse)
    def tasks(request: Request) -> HTMLResponse:
        return render(request, "tasks.html", {"tasks": store.list_tasks(), "nav": "assistant"})

    @app.get("/app/tasks/{task_id}", response_class=HTMLResponse)
    def task_detail(request: Request, task_id: str) -> HTMLResponse:
        task = store.get_task(task_id)
        if not task:
            return error(request, "任务不存在。", 404, "找不到任务")
        snapshot = store.get_snapshot(task.snapshot_id)
        guide = store.get_guide(task.result_guide_id) if task.result_guide_id else None
        files = [item for item in store.list_files(task.snapshot_id) if item.id in set(task.scope)]
        needs_reconfirmation = assistant.needs_reconfirmation(task)
        can_resume = (
            task.status in {"failed", "paused"} and not needs_reconfirmation
            and task.attempts < task.max_attempts
        ) or (
            task.status == "running" and task.lease_until < time.time() and task.attempts < task.max_attempts
        )
        return render(request, "task_detail.html", {
            "task": task, "snapshot": snapshot, "guide": guide, "files": files,
            "checkpoint": task.checkpoint, "needs_reconfirmation": needs_reconfirmation,
            "can_resume": can_resume, "nav": "assistant",
        })

    @app.get("/api/tasks/{task_id}")
    def task_api(task_id: str) -> JSONResponse:
        task = store.get_task(task_id)
        if not task:
            return JSONResponse({"error": "not_found"}, status_code=404)
        return JSONResponse({"id": task.id, "status": task.status, "step": task.step,
                             "attempts": task.attempts, "error": task.error,
                             "model_attempts": task.model_attempts, "model_successes": task.model_successes,
                             "guide_id": task.result_guide_id})

    @app.post("/app/tasks/{task_id}/cancel")
    def task_cancel(request: Request, task_id: str) -> Response:
        try:
            assistant.cancel(task_id)
        except DomainError as exc:
            return error(request, str(exc), 404, "找不到任务")
        return RedirectResponse(f"/app/tasks/{task_id}", status_code=303)

    @app.post("/app/tasks/{task_id}/resume")
    def task_resume(request: Request, task_id: str, background: BackgroundTasks) -> Response:
        try:
            resumed = assistant.resume(task_id)
        except TaskConflict as exc:
            task = store.get_task(task_id)
            if not task:
                return error(request, "任务不存在。", 404, "找不到任务")
            return render(request, "task_detail.html", {
                "task": task, "snapshot": store.get_snapshot(task.snapshot_id),
                "guide": store.get_guide(task.result_guide_id) if task.result_guide_id else None,
                "files": [item for item in store.list_files(task.snapshot_id) if item.id in set(task.scope)],
                "checkpoint": task.checkpoint, "needs_reconfirmation": assistant.needs_reconfirmation(task),
                "can_resume": False, "resume_error": str(exc), "nav": "assistant",
            }, 409)
        except DomainError as exc:
            return error(request, str(exc), 404, "找不到任务")
        if not resumed:
            return error(request, "该任务不可恢复：可能已结束、已取消或已用完尝试次数。", 409, "无法恢复")
        background.add_task(assistant.run, task_id)
        return RedirectResponse(f"/app/tasks/{task_id}", status_code=303)

    @app.post("/app/tasks/{task_id}/reconfirm")
    def task_reconfirm(request: Request, task_id: str) -> Response:
        try:
            confirmation = assistant.create_reconfirmation(task_id)
        except DomainError as exc:
            return error(request, str(exc), 409, "无法重新确认")
        snapshot = store.get_snapshot(confirmation.snapshot_id)
        selected = [item for item in store.list_files(confirmation.snapshot_id)
                    if item.id in set(confirmation.scope)]
        return render(request, "assistant_confirm.html", {
            "snapshot": snapshot, "confirmation": confirmation, "selected": selected,
            "config": store.get_ai_config(), "config_fingerprint": assistant.config_fingerprint(),
            "reconfirm": True, "nav": "assistant",
        })

    @app.get("/app/guides", response_class=HTMLResponse)
    def guide_list(request: Request) -> HTMLResponse:
        repos = store.list_repositories()
        snapshot_options = [snap for repo in repos for snap in store.list_snapshots(repo.id)]
        return render(request, "guides.html", {"guides": store.list_guides(), "snapshot_options": snapshot_options,
                                               "nav": "guides"})

    @app.post("/app/guides/new")
    async def guide_new(request: Request) -> Response:
        form = await request.form()
        snapshot_id = str(form.get("snapshot_id", ""))
        try:
            guide = guides.create_manual(snapshot_id, str(form.get("title", "")), str(form.get("goal", "")))
        except DomainError as exc:
            return error(request, str(exc), 422, "指南尚未创建")
        return RedirectResponse(f"/app/guides/{guide.id}", status_code=303)

    @app.get("/app/guides/{guide_id}", response_class=HTMLResponse)
    def guide_detail(request: Request, guide_id: str) -> HTMLResponse:
        guide = store.get_guide(guide_id)
        if not guide:
            return error(request, "指南不存在。", 404, "找不到指南")
        snapshot = store.get_snapshot(guide.snapshot_id)
        return render(request, "guide_detail.html", {"guide": guide, "snapshot": snapshot, "nav": "guides"})

    @app.post("/app/guides/{guide_id}/save")
    async def guide_save(request: Request, guide_id: str) -> Response:
        form = await request.form()
        guide = store.get_guide(guide_id)
        if not guide:
            return error(request, "指南不存在。", 404, "找不到指南")
        headings = form.getlist("heading")
        bodies = form.getlist("body")
        section_keys = form.getlist("section_key")
        sections = []
        for index, heading in enumerate(headings):
            sections.append({"heading": str(heading), "body": str(bodies[index]) if index < len(bodies) else "",
                             "key": str(section_keys[index]) if index < len(section_keys) else ""})
        try:
            guides.save(guide_id, sections, int(str(form.get("revision", "0"))),
                        str(form.get("title", guide.title)), str(form.get("status", "draft")))
        except RevisionConflict as exc:
            current = store.get_guide(guide_id)
            return render(request, "guide_detail.html", {"guide": current, "snapshot": store.get_snapshot(guide.snapshot_id),
                                                          "nav": "guides", "conflict": str(exc)}, 409)
        except DomainError as exc:
            return error(request, str(exc), 422, "指南未保存")
        return RedirectResponse(f"/app/guides/{guide_id}", status_code=303)

    @app.get("/app/guides/{guide_id}/export")
    def guide_export(guide_id: str, format: str = "markdown") -> Response:
        guide = store.get_guide(guide_id)
        if not guide:
            return Response("指南不存在", status_code=404)
        body, media, filename = guides.export(guide, format)
        return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    @app.get("/app/me", response_class=HTMLResponse)
    def me(request: Request) -> HTMLResponse:
        repos = store.list_repositories()
        return render(request, "me.html", {"repos": repos, "tasks": store.list_tasks()[:5],
                                           "guides": store.list_guides()[:5], "nav": "me"})

    @app.post("/app/me")
    async def save_me(request: Request) -> Response:
        form = await request.form()
        store.save_preferences(str(form.get("display_name", "")), store.get_preferences().default_view,
                               store.get_preferences().export_format)
        return RedirectResponse("/app/me", status_code=303)

    @app.get("/app/settings", response_class=HTMLResponse)
    def settings_page(request: Request) -> HTMLResponse:
        return render(request, "settings.html", {"nav": "settings"})

    @app.post("/app/settings")
    async def save_settings(request: Request) -> Response:
        form = await request.form()
        store.save_preferences(str(form.get("display_name", "")), str(form.get("default_view", "map")),
                               str(form.get("export_format", "markdown")))
        return RedirectResponse("/app/settings", status_code=303)

    @app.get("/app/settings/ai", response_class=HTMLResponse)
    def ai_settings(request: Request) -> HTMLResponse:
        return render(request, "ai_settings.html", {"nav": "settings", "notice": request.query_params.get("notice", "")})

    @app.post("/app/settings/ai")
    async def save_ai(request: Request) -> Response:
        form = await request.form()
        try:
            assistant.save_config(str(form.get("base_url", "")), str(form.get("model", "")),
                                  str(form.get("api_key", "")))
        except DomainError as exc:
            return render(request, "ai_settings.html", {"nav": "settings", "error": str(exc)}, 422)
        return RedirectResponse("/app/settings/ai?notice=saved", status_code=303)

    @app.post("/app/settings/ai/test")
    def test_ai(request: Request) -> Response:
        try:
            message = assistant.test_connection()
        except DomainError as exc:
            return render(request, "ai_settings.html", {"nav": "settings", "error": str(exc)}, 422)
        return render(request, "ai_settings.html", {"nav": "settings", "notice": message})

    @app.post("/app/settings/ai/delete")
    def delete_ai_key() -> Response:
        store.delete_ai_key()
        return RedirectResponse("/app/settings/ai?notice=deleted", status_code=303)

    @app.get("/help", response_class=HTMLResponse)
    def help_page(request: Request) -> HTMLResponse:
        return render(request, "help.html", {"nav": "help"})

    @app.exception_handler(404)
    def not_found(request: Request, _exc: Exception) -> HTMLResponse:
        return error(request, "这个地址没有对应页面。可以返回工作台继续。", 404, "页面不存在")

    return app


def main() -> None:
    import uvicorn

    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host="127.0.0.1", port=settings.port)


if __name__ == "__main__":
    main()
