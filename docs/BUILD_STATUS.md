# Build status

版本：`0.2.0`。状态：**可运行的商用交付候选，等待 Codex 第一轮架构与界面核对**。不是商业验收通过。

实现代码提交：`26bbbf582d32448be1ac3b90e0df309f5447f9b6`；证据提交以本文件所在提交为准。CI workflow 为 [quality.yml](../.github/workflows/quality.yml)。

## 已实现

| 模块 | 实现 |
| --- | --- |
| 持久化 | Repository → Snapshot → FileVersion → Edge；源码原文、SHA-256、符号、导入和行号写入 SQLite；Alembic `0001` 显式建表，可升降级 |
| Web 工作台 | 项目库、新建、详情、模块地图、源码阅读、定义与导入证据、列表等价视图、手机默认列表 |
| 指南 | 手工或模型生成；章节编辑、revision 冲突检查、草稿/发布、Markdown/JSON 导出、引用快照与 SHA 定位 |
| 本机设置 | 显示名、默认视图、导出偏好；本机单人模式，不放假登录 |
| BYOK | Fernet 服务端加密；页面只显示掩码；保存、替换、删除、主动连接测试；配置指纹绑定确认 |
| 四项能力 | 判断、解释、生成、规划；模型只能调用登记工具，观察结果进入检查点 |
| 可恢复任务 | 确认凭据单次使用、独立租约、attempt 预扣、取消、失败恢复、幂等最终化、模型调用记录 |
| CI | Python 3.10/3.12；Ruff、空库迁移升降级、pytest、CLI 样例、真实 Uvicorn 健康检查；独立 `ui-evidence` 用 Playwright 截真实页面 |

模型工具：`list_modules`、`module_neighbors`、`read_excerpt`、`find_symbols`、`resolve_reference`、`finish`。模型不能执行 shell/SQL、导入目标仓库代码或读取任意路径。

## 最近一次全绿证据

- GitHub Actions run `47266034102`，提交 `26bbbf5`，`source-map (3.10)`、`source-map (3.12)`、`ui-evidence` 均 success。
- pytest 每个 Python 版本 31 个用例，0 失败。
- 证据截图 10 张，来自 `scripts/capture_ui.py` 启动的真实 Uvicorn 与播种 mock 任务，不是设计稿。
- 截图覆盖：落地页、工作台（地图与列表）、源码、指南、任务、模型设置，桌面与手机。

```bash
uv sync --locked
uv run repo-atlas serve --port 8041
# http://127.0.0.1:8041
```

## 明确边界

- 没有真实第三方模型 Key、真实模型质量评测或真实用户试用；CI 使用确定性 `MockModel`，模拟数据不冒充真实模型效果。
- 只做 Python AST 静态事实；不执行目标仓库、不证明运行时调用链、不解析动态导入。
- 本机单人、无认证；不适合直接暴露公网多用户。
- 本机没有 Docker，容器与浏览器证据只在 CI 跑。
- 迁移和测试只在 CI 与本机一次性空库校验中执行；本机不跑项目 pytest。

## 下一步

1. Codex 按既定样板核对架构、页面、四项能力、任务恢复与证据；发现问题回到本仓修复。
2. 通过后进入下一项 Change Guard，不回头追加旧批材料。
3. 真实模型 Key、真实仓库试用由用户提供后再补，不用模拟结果替代。
