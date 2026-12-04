# Repo Atlas

把陌生 Python 仓库变成可定位的模块地图，帮助接手代码的人找到改动入口，并把理解写成可编辑、可回访的指南。

当前版本 **0.3.1**：在 0.2.0 的 SQLite 快照、多页工作台、指南版本、加密 BYOK 与可恢复任务之上，补齐真实模型提示词映射、表单参数、配置指纹逐请求校验、过期 running 恢复、每请求预算与总截止、引用已读区间校验、工具错误观察和四档真实表单证据。0.3.1 进一步把一次模型调用绑定到同一份配置快照，并在指南编辑、发布和导出时保留待核实引用及原因。仓库仍以 `static_import` 为事实边界，不执行目标代码，也不把导入边说成运行时调用链。

## 一条完整流程

1. 选择本机 Python 目录，建立 Repository 与 Snapshot；只读受限源码，保存文件 SHA-256。
2. 在模块地图选中节点，查看定义、导入、相邻边与源码片段，再进入完整源码页定位行号。
3. 在 AI 探索页填写目标、勾选范围，预览将发送的文件和模型配置，确认后创建任务。
4. 模型先判断候选入口，再规划工具、读取真实源码、解释依据与缺口，最后生成指南。
5. 编辑、保存为新的 revision，发布或导出 Markdown / JSON；关闭后可从指南库回访。

## 功能

- **持久化地图**：Repository → Snapshot → FileVersion → Edge；源码原文、哈希与行号随快照保存。
- **专属工作台**：模块树、有向静态导入图、节点检查器、源码定位与等价列表视图；手机按模块/地图/依据分区。
- **指南**：手工创建或模型生成，章节编辑、revision 冲突检查、发布、Markdown/JSON 导出。
- **四项模型能力**：判断入口、解释依据、生成指南、根据工具返回规划下一步；不是一次提示词套壳。
- **BYOK**：兼容 Chat Completions 的自定义地址与模型；Key 使用 Fernet 服务端加密，页面只显示掩码。
- **任务状态**：确认凭据绑定目标/快照/范围/配置指纹；任务持久化确认配置，逐请求比对；数据库租约 + 每次请求预扣预算 + 总截止；取消、过期 running 恢复、幂等最终化。
- **本机身份**：个人主页、偏好、帮助与数据范围；没有假登录注册。

## 快速开始

```bash
uv sync --locked
uv run repo-atlas serve
# 打开 http://127.0.0.1:8041
```

也可以只用 CLI 导出事实地图：

```bash
uv run repo-atlas scan ./examples/fulfillment --format markdown --output repository-map.md
uv run repo-atlas scan /path/to/repository --format json
```

扫描不会导入或执行目标仓库。Web 入口默认绑定 `127.0.0.1`，数据写入 `data/`；可用 `REPO_ATLAS_DB_URL`、`REPO_ATLAS_DATA_DIR`、`REPO_ATLAS_SECRET_KEY`、`REPO_ATLAS_MODEL_MODE` 调整。

## 模型配置与数据边界

模型未配置时，地图、源码、手工指南和导出照常工作。保存自己的 API 地址、模型名和 Key 后，才能创建 AI 探索任务。每次发送前必须确认快照、文件和配置指纹；配置变化后旧确认返回 409。

模型只能调用登记工具：模块清单、相邻模块、源码摘录、符号查找和结束。它不能执行 shell/SQL、导入仓库模块、读取任意路径或改写源码。源码注释按不可信数据处理。

## 工程与验证

- 分层：`domain` 事实与不变量；`app` 用例与任务；`ports` 存储/模型契约；`adapters` SQLite、文件读取、加密与模型；`iface` FastAPI/Jinja/CLI。
- 迁移：Alembic 从空库建到当前 schema。
- CI：Python 3.10 / 3.12，ruff、迁移、pytest、CLI 样例、真实 Web 健康检查；独立 `ui-evidence` 启动本地 OpenAI-compatible stub，用真实 HTTP 适配器走浏览器表单完成创建、确认、任务、指南编辑与导出，再截 1280/768/390/360 四档截图。
- 不使用真实模型 Key，不执行目标仓库；stub 与模拟适配器只验证行为与异常路径，真实质量由用户自己的配置验证。

## 作者

罗之之 · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 15071889700

## 许可

MIT。参考项目只用于研究任务结构与工程边界，未复制其源码或历史，见 [参考记录](docs/REFERENCES.md)。
