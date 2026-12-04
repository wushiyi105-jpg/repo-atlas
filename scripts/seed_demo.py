"""Seed a reproducible local demo database for screenshots; no external model calls."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from repo_atlas.adapters.db import Base, SqlStore, make_engine
from repo_atlas.adapters.filesystem import LocalSourceReader
from repo_atlas.adapters.model_client import build_model
from repo_atlas.adapters.security import SecretBox
from repo_atlas.app.assistant import AssistantService
from repo_atlas.app.catalog import CatalogService
from repo_atlas.app.guides import GuideService
from repo_atlas.config import Settings
from sqlalchemy.orm import sessionmaker


def main() -> None:
    settings = Settings.from_env()
    engine = make_engine(settings.db_url)
    Base.metadata.create_all(engine)
    store = SqlStore(sessionmaker(bind=engine, expire_on_commit=False, future=True))
    if store.list_repositories():
        print("database already contains repositories; refusing to duplicate demo data")
        return
    catalog = CatalogService(store, LocalSourceReader())
    repo, snapshot = catalog.create_repository("Fulfillment 样例", str(catalog.sample_root()))
    store.save_preferences("本机工作区", "map", "markdown")
    assistant = AssistantService(store, SecretBox(settings.secret_key, settings.data_dir),
                                 build_model(settings.model_mode), model_mode=settings.model_mode)
    base_url = os.environ.get("REPO_ATLAS_DEMO_BASE_URL", "https://mock.local/v1")
    assistant.save_config(base_url, "demo-decision", "demo-key-not-real")
    files = store.list_files(snapshot.id)
    confirmation = assistant.create_confirmation(snapshot.id, "我要改订单取消，先看哪些文件", [item.id for item in files])
    task = assistant.confirm(confirmation.id)
    assistant.run(task.id)
    task = store.get_task(task.id)
    guide = store.get_guide(task.result_guide_id)
    manual = GuideService(store).create_manual(snapshot.id, "模块阅读顺序备忘", "接手订单服务时先读哪些模块")
    payload = {
        "repo_id": repo.id,
        "snapshot_id": snapshot.id,
        "file_id": next(item.id for item in files if item.path.endswith("orders.py")),
        "task_id": task.id,
        "guide_id": guide.id if guide else "",
        "manual_guide_id": manual.id,
        "status": task.status,
    }
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/ui-ids.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
