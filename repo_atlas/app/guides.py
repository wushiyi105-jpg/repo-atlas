"""Guide creation, revision validation and export."""

from __future__ import annotations

import json
import uuid

from repo_atlas.domain.errors import NotFound, ValidationFailure
from repo_atlas.domain.records import GuideRecord
from repo_atlas.ports.store import Store


class GuideService:
    def __init__(self, store: Store) -> None:
        self.store = store

    @staticmethod
    def _new_section_key() -> str:
        return f"sec_{uuid.uuid4().hex[:16]}"

    @staticmethod
    def _merge_unverified(prior: list[dict], current: list[dict], refs: list[dict]) -> list[dict]:
        """Keep unresolved references across an edit without promoting them to refs."""
        verified = {(ref.get("path"), ref.get("start_line"), ref.get("end_line")) for ref in refs}
        merged: list[dict] = []
        seen: set[tuple] = set()
        for item in [*prior, *current]:
            if not isinstance(item, dict):
                continue
            key = (item.get("path", ""), item.get("start_line", 0), item.get("end_line", 0),
                   item.get("reason", ""))
            if key in seen or (key[0], key[1], key[2]) in verified:
                continue
            seen.add(key)
            merged.append({
                "path": str(item.get("path", "")),
                "start_line": item.get("start_line", 0),
                "end_line": item.get("end_line", 0),
                "reason": str(item.get("reason", "尚未核实")),
            })
        return merged

    def normalize_sections(self, snapshot_id: str, sections: list[dict], *,
                           scope: set[str] | None = None,
                           read_windows: list[dict] | None = None,
                           require_read: bool = False) -> list[dict]:
        files = {item.path: item for item in self.store.list_files(snapshot_id)}
        allowed_reads = list(read_windows or [])
        cleaned: list[dict] = []
        for raw in sections:
            heading = str(raw.get("heading", "")).strip()[:120]
            body = str(raw.get("body", "")).strip()
            if not heading and not body:
                continue
            key = str(raw.get("key", "")).strip() or self._new_section_key()
            refs: list[dict] = []
            unverified: list[dict] = []
            for ref in raw.get("refs", []) if isinstance(raw.get("refs", []), list) else []:
                path = str(ref.get("path", ""))
                source = files.get(path)
                if not source:
                    unverified.append({"path": path, "start_line": ref.get("start_line", 0),
                                       "end_line": ref.get("end_line", 0), "reason": "文件不在当前快照"})
                    continue
                if scope is not None and source.id not in scope:
                    unverified.append({"path": path, "start_line": ref.get("start_line", 0),
                                       "end_line": ref.get("end_line", 0), "reason": "文件不在本任务已确认范围"})
                    continue
                try:
                    start = max(1, int(ref.get("start_line", 1)))
                    end = min(source.line_count, int(ref.get("end_line", start)))
                except (TypeError, ValueError):
                    unverified.append({"path": path, "start_line": ref.get("start_line", 0),
                                       "end_line": ref.get("end_line", 0), "reason": "行号无法解析"})
                    continue
                if end < start:
                    unverified.append({"path": path, "start_line": start, "end_line": end,
                                       "reason": "结束行小于开始行"})
                    continue
                if require_read and not any(
                    item.get("file_id") == source.id
                    and start >= int(item.get("start_line", 1))
                    and end <= int(item.get("end_line", start))
                    for item in allowed_reads
                ):
                    unverified.append({"path": path, "start_line": start, "end_line": end,
                                       "reason": "本任务没有实际读取该区间，不能作为已核对源码依据"})
                    continue
                refs.append({"file_id": source.id, "path": path, "start_line": start, "end_line": end,
                             "sha256": source.sha256})
            cleaned.append({"key": key, "heading": heading or "未命名章节", "body": body, "refs": refs,
                            "unverified": unverified})
        if not cleaned:
            raise ValidationFailure("指南至少需要一个有内容的章节")
        return cleaned

    def create_manual(self, snapshot_id: str, title: str, goal: str) -> GuideRecord:
        if not title.strip():
            raise ValidationFailure("请填写指南标题")
        sections = self.normalize_sections(snapshot_id, [
            {"heading": "目标与范围", "body": goal or "手动记录当前改动目标。", "refs": []},
            {"heading": "建议先读", "body": "从左侧模块地图选择入口，并在源码页核对行号。", "refs": []},
            {"heading": "验证建议", "body": "补充失败用例，运行目标仓库自己的测试。", "refs": []},
            {"heading": "未知项", "body": "尚未读取的模块和运行时路径需继续核实。", "refs": []},
        ])
        return self.store.create_guide(snapshot_id, "", title.strip(), goal.strip(), sections)

    def save(self, guide_id: str, sections: list[dict], expected_revision: int, title: str,
             status: str = "draft") -> GuideRecord:
        guide = self.store.get_guide(guide_id)
        if not guide:
            raise NotFound("指南不存在")
        old = list(guide.sections)
        old_by_key = {str(item.get("key", "")): index for index, item in enumerate(old) if item.get("key")}
        used: set[int] = set()
        prepared: list[dict] = []
        carry: dict[str, list[dict]] = {}
        for index, raw in enumerate(sections):
            key = str(raw.get("key", "")).strip()
            prior_index: int | None = None
            if key and key in old_by_key:
                prior_index = old_by_key[key]
            elif not key:
                heading = str(raw.get("heading", "")).strip()[:120]
                for candidate_index, candidate in enumerate(old):
                    if candidate_index in used or candidate.get("key"):
                        continue
                    if str(candidate.get("heading", "")).strip()[:120] == heading:
                        prior_index = candidate_index
                        break
                if prior_index is None and index < len(old) and index not in used and not old[index].get("key"):
                    prior_index = index
            prior = old[prior_index] if prior_index is not None else None
            if prior_index is not None:
                used.add(prior_index)
            if prior and not key:
                key = str(prior.get("key", "")).strip()
            key = key or self._new_section_key()
            item = {**raw, "key": key}
            if prior and not item.get("refs"):
                item["refs"] = prior.get("refs", [])
            prepared.append(item)
            if prior:
                carry[key] = list(prior.get("unverified", []))
        cleaned = self.normalize_sections(guide.snapshot_id, prepared)
        for section in cleaned:
            section["unverified"] = self._merge_unverified(
                carry.get(section["key"], []), section.get("unverified", []), section.get("refs", []))
        if status not in {"draft", "published"}:
            status = "draft"
        return self.store.save_guide_revision(guide_id, cleaned, expected_revision, title.strip() or guide.title, status)

    def export(self, guide: GuideRecord, kind: str) -> tuple[str, str, str]:
        if kind == "json":
            payload = {
                "id": guide.id,
                "title": guide.title,
                "goal": guide.goal,
                "snapshot_id": guide.snapshot_id,
                "revision": guide.current_revision,
                "sections": list(guide.sections),
            }
            return json.dumps(payload, ensure_ascii=False, indent=2), "application/json", f"{guide.id}.json"
        lines = [f"# {guide.title}", "", f"目标：{guide.goal}", "", f"快照：`{guide.snapshot_id}` · revision {guide.current_revision}", ""]
        for section in guide.sections:
            lines += [f"## {section.get('heading', '')}", "", str(section.get("body", "")), ""]
            for ref in section.get("refs", []):
                lines.append(f"- 依据：`{ref['path']}:{ref['start_line']}-{ref['end_line']}` · `{ref.get('sha256', '')[:12]}`")
            for item in section.get("unverified", []):
                lines.append(f"- 待核实：`{item.get('path', '')}:{item.get('start_line', 0)}-{item.get('end_line', 0)}` · {item.get('reason', '')}")
            if section.get("refs") or section.get("unverified"):
                lines.append("")
        lines += ["---", "由 Repo Atlas 生成；静态导入关系不等于运行时调用路径。"]
        return "\n".join(lines), "text/markdown", f"{guide.id}.md"
