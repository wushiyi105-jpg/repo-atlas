"""Exercise real forms and capture Repo Atlas at four viewport widths."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from playwright.sync_api import Browser, Page, sync_playwright

BASE = os.environ.get("REPO_ATLAS_BASE_URL", "http://127.0.0.1:8041")
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


def goto(page: Page, path: str) -> None:
    response = page.goto(BASE + path, wait_until="networkidle")
    if response is None or response.status >= 400:
        status = "no-response" if response is None else response.status
        raise RuntimeError(f"GET {path} failed with HTTP {status}")


def wait_for_completed_task(page: Page, task_url: str, timeout_seconds: int = 45) -> None:
    for _ in range(timeout_seconds):
        goto(page, task_url.replace(BASE, ""))
        if page.locator("a:has-text('打开指南')").count():
            return
        page.wait_for_timeout(1000)
    raise RuntimeError("task did not complete within the model budget window")


def run_real_flow(browser: Browser) -> dict:
    project = Path("artifacts/browser-project")
    if project.exists():
        shutil.rmtree(project)
    project.mkdir(parents=True)
    (project / "browser_only.py").write_text(
        "class BrowserFlow:\n    def confirm_scope(self):\n        return 'browser-form-import'\n",
        encoding="utf-8",
    )
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    goto(page, "/app/repositories/new")
    page.fill("#name", "浏览器导入样板")
    page.fill("#root_path", str(project.resolve()))
    with page.expect_navigation(wait_until="networkidle"):
        page.click("button:has-text('读取并建立快照')")
    if "/app/repositories/repo_" not in page.url:
        raise RuntimeError(f"form import did not land on repository detail: {page.url}")
    repo_id = re.search(r"/app/repositories/(repo_[^/?#]+)", page.url).group(1)
    map_href = page.locator("a[href*='/app/snapshots/'][href$='/map']").first.get_attribute("href")
    if not map_href:
        raise RuntimeError("repository detail did not expose a snapshot map link")
    snapshot_id = re.search(r"/app/snapshots/([^/]+)/map", map_href).group(1)
    goto(page, f"/app/snapshots/{snapshot_id}/map")
    if "browser_only.py" not in page.inner_text("body"):
        raise RuntimeError("map does not show the selected project's unique file")
    if "repo_atlas/" in page.inner_text("body"):
        raise RuntimeError("map contains the Repo Atlas source tree instead of only the selected project")
    goto(page, f"/app/assistant?snapshot_id={snapshot_id}")
    page.fill("textarea[name='goal']", "核对浏览器表单导入的入口与改动范围")
    for box in page.locator("input[name='scope']").all():
        box.check()
    with page.expect_navigation(wait_until="networkidle"):
        page.click("button:has-text('预览发送范围')")
    if "确认这次发送" not in page.inner_text("body"):
        raise RuntimeError("preview did not reach the confirmation page")
    with page.expect_navigation(wait_until="networkidle"):
        page.click("button:has-text('确认并创建任务')")
    if "/app/tasks/task_" not in page.url:
        raise RuntimeError(f"confirmation did not land on task detail: {page.url}")
    task_id = re.search(r"/app/tasks/(task_[^/?#]+)", page.url).group(1)
    wait_for_completed_task(page, f"/app/tasks/{task_id}")
    link = page.locator("a:has-text('打开指南')").first.get_attribute("href")
    if not link:
        raise RuntimeError("completed task did not expose a guide link")
    guide_id = re.search(r"/app/guides/(guide_[^/?#]+)", link).group(1)
    goto(page, f"/app/guides/{guide_id}")
    original = page.locator("textarea[name='body']").first.input_value()
    marker = "浏览器回归补充：这条修订来自真实表单保存，不是预置数据。"
    page.locator("textarea[name='body']").first.fill(original + "\n\n" + marker)
    with page.expect_navigation(wait_until="networkidle"):
        page.click("button:has-text('保存草稿')")
    if marker not in page.locator("textarea[name='body']").first.input_value():
        raise RuntimeError("guide edit was not persisted through the real save form")
    with page.expect_download() as download_info:
        page.click("a:has-text('导出 Markdown')")
    download = download_info.value
    export_path = Path("artifacts/guide-export.md")
    download.save_as(export_path)
    exported = export_path.read_text(encoding="utf-8")
    if marker not in exported:
        raise RuntimeError("exported Markdown does not contain the saved revision")
    checks = {
        "form_repository_id": repo_id,
        "form_snapshot_id": snapshot_id,
        "form_project_root": str(project.resolve()),
        "unique_file_visible": "browser_only.py",
        "task_id": task_id,
        "guide_id": guide_id,
        "guide_revision_marker": marker,
        "export_sha256": hashlib.sha256(export_path.read_bytes()).hexdigest(),
        "export_bytes": export_path.stat().st_size,
    }
    context.close()
    return checks


def capture_views(browser: Browser, ids: dict) -> list[str]:
    out = Path("artifacts/ui")
    out.mkdir(parents=True, exist_ok=True)
    captured: list[str] = []
    viewports = [
        ("desktop", 1280, 900, False, False, None,
         [("landing", "/"), ("dashboard", "/app"), ("map", f"/app/snapshots/{ids['snapshot_id']}/map?file={ids['file_id']}"),
          ("task", f"/app/tasks/{ids['task_id']}"), ("guide", f"/app/guides/{ids['guide_id']}"),
          ("ai-settings", "/app/settings/ai")]),
        ("tablet", 768, 1024, False, False, None,
         [("landing", "/"), ("map", f"/app/snapshots/{ids['snapshot_id']}/map?file={ids['file_id']}"),
          ("task", f"/app/tasks/{ids['task_id']}"), ("guide", f"/app/guides/{ids['guide_id']}")]),
        ("phone390", 390, 844, True, True, IPHONE_UA,
         [("landing", "/"), ("map", f"/app/snapshots/{ids['snapshot_id']}/map?file={ids['file_id']}"),
          ("task", f"/app/tasks/{ids['task_id']}"), ("guide", f"/app/guides/{ids['guide_id']}")]),
        ("phone360", 360, 800, True, True, IPHONE_UA,
         [("landing", "/"), ("map", f"/app/snapshots/{ids['snapshot_id']}/map?file={ids['file_id']}"),
          ("task", f"/app/tasks/{ids['task_id']}"), ("guide", f"/app/guides/{ids['guide_id']}"),
          ("new-project", "/app/repositories/new")]),
    ]
    for label, width, height, is_mobile, has_touch, user_agent, shots in viewports:
        options = {"viewport": {"width": width, "height": height}, "device_scale_factor": 1,
                   "is_mobile": is_mobile, "has_touch": has_touch}
        if user_agent:
            options["user_agent"] = user_agent
        context = browser.new_context(**options)
        page = context.new_page()
        for name, path in shots:
            goto(page, path)
            filename = f"{label}-{name}.png"
            page.screenshot(path=str(out / filename), full_page=True)
            captured.append(filename)
        context.close()
    return captured


def main() -> None:
    seed_ids = json.loads(Path("artifacts/ui-ids.json").read_text(encoding="utf-8"))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        flow = run_real_flow(browser)
        ids = {**seed_ids, **{
            "project_id": flow["form_repository_id"],
            "snapshot_id": flow["form_snapshot_id"],
            "task_id": flow["task_id"],
            "guide_id": flow["guide_id"],
            "file_id": seed_ids["file_id"],
        }}
        captured = capture_views(browser, ids)
        browser.close()
    Path("artifacts/ui-ids.json").write_text(json.dumps(ids, ensure_ascii=False, indent=2), encoding="utf-8")
    payload = {"flow": flow, "screenshots": captured, "viewports": [1280, 768, 390, 360]}
    Path("artifacts/ui-flow.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"captured": len(captured), "task": ids["task_id"], "guide": ids["guide_id"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
