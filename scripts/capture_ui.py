"""Capture real desktop and mobile pages from a running Repo Atlas server."""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8041"


def main() -> None:
    ids = json.loads(Path("artifacts/ui-ids.json").read_text(encoding="utf-8"))
    out = Path("artifacts/ui")
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        desktop = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
        page = desktop.new_page()
        shots = [
            ("desktop-landing.png", "/"),
            ("desktop-dashboard.png", "/app"),
            ("desktop-map.png", f"/app/snapshots/{ids['snapshot_id']}/map?file={ids['file_id']}"),
            ("desktop-source.png", f"/app/snapshots/{ids['snapshot_id']}/files/{ids['file_id']}?line=1"),
            ("desktop-task.png", f"/app/tasks/{ids['task_id']}"),
            ("desktop-guide.png", f"/app/guides/{ids['guide_id']}"),
            ("desktop-ai-settings.png", "/app/settings/ai"),
        ]
        for name, path in shots:
            page.goto(BASE + path, wait_until="networkidle")
            page.screenshot(path=str(out / name), full_page=True)
        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=1,
            is_mobile=True,
            has_touch=True,
            user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"),
        )
        phone = mobile.new_page()
        for name, path in [
            ("mobile-landing.png", "/"),
            ("mobile-map.png", f"/app/snapshots/{ids['snapshot_id']}/map?file={ids['file_id']}"),
            ("mobile-guide.png", f"/app/guides/{ids['guide_id']}"),
        ]:
            phone.goto(BASE + path, wait_until="networkidle")
            phone.screenshot(path=str(out / name), full_page=True)
        browser.close()
    print(f"captured {len(list(out.glob('*.png')))} screenshots")


if __name__ == "__main__":
    main()
