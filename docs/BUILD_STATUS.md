# Build status

版本：`0.3.0`。状态：**A1–A9 修复完成，等待 Codex 复验**。不是商业验收通过。

修复提交：`91a57be337611d7998fc431d9cbbae7ff70a4cf4`。CI workflow 为 [quality.yml](../.github/workflows/quality.yml)。

## 最近一次全绿证据

GitHub Actions run [`47275194067`](https://github.com/wushiyi105-jpg/repo-atlas/actions/runs/47275194067)，提交 `91a57be`：

| Job | 结果 | 内容 |
| --- | --- | --- |
| `source-map (3.10)` | success | Ruff、空库迁移升降级、`46 passed`、CLI 样例、真实 Uvicorn 健康检查 |
| `source-map (3.12)` | success | 同上，`46 passed` |
| `ui-evidence` | success | 本地 OpenAI-compatible stub + 真实 HTTP 适配器 + 真实浏览器表单流程；19 张截图，1280/768/390/360 四档；每次导航检查 HTTP 状态；指南保存与 Markdown 导出校验 |

pytest JUnit：Python 3.10 `46 tests / 0 failures`，Python 3.12 `46 tests / 0 failures`（0.2.0 为每版 32 个）。同 run 证据 artifact 已下载到 `artifacts/ci6/`。

真实浏览器流程（`ui-flow.json`）：表单创建项目 `repo_909570a4b9554cec`、唯一文件 `browser_only.py`、任务 `task_fc9cf84998f0421c` 完成、指南 `guide_48c5669c6f7848a2` revision 2、导出 1068 bytes / SHA-256 `14958d98ecb2333fd4f2680d075273ce51b9356243b628256c1c51025d5958c1`。

## A1–A9 对照

| 项 | 修复 | 证据 |
| --- | --- | --- |
| A1 提示词映射 | 四种能力显式映射到 `planner/judge/explain/generate.md`；未知能力 HTTP 前失败 | `tests/test_model_client.py`；`ui-evidence` 经真实适配器发出 HTTP |
| A2 表单参数 | `Form(...)` 接收 name/root_path；空目录 422；不再扫描服务工作目录 | `tests/test_web.py` 真实表单与空目录 422 |
| A3 配置指纹 | 任务持久化确认指纹；每次请求前比对；变化转 `awaiting_confirmation` 且不扣调用；重新确认页三因子校验 | `tests/test_tasks.py` 配置切换、失败后切换、凭据重放 |
| A4 恢复与最终化 | 过期 running 可恢复；先查 `result_guide_id` 再按 task_id 查指南；已有指南幂等完成；done 无指南明确失败 | `tests/test_tasks.py` 过期租约、指南已写未回填、done 缺指南 |
| A5 预算与截止 | 每次请求前原子预扣 attempt；失败保留计数；成功数独立；总截止在外部请求前检查 | `tests/test_tasks.py` 预算耗尽、截止、失败请求计数 |
| A6 引用范围 | 引用必须属于已确认范围且落在实际 read_excerpt 区间；越界转 `unverified` 并保留原因 | `tests/test_tasks.py` 未选文件、未读文件、越界行、缺失路径 |
| A7 工具错误 | 错误写入 observation 并保存检查点；同一规划器可改选或停止；空结果标记 | `tests/test_tasks.py` 工具拒绝后改选；任务页显示原因 |
| A8 ports 分层 | `ports/models.py`、`ports/secrets.py`；app/domain 禁止 import adapters；装配在 iface | `tests/test_architecture.py` |
| A9 四档证据 | 真实表单创建→确认→任务→编辑保存→导出；1280/768/390/360 截图；检查 HTTP 状态 | `ui-flow.json`、`guide-export.md`、`artifacts/ci6/ui/*.png` |

## 已实现

| 模块 | 实现 |
| --- | --- |
| 持久化 | Repository → Snapshot → FileVersion → Edge；源码、SHA-256、符号、导入和行号入 SQLite；Alembic `0001`→`0002_confirm_budget` 可升降级 |
| Web 工作台 | 项目库、新建（真实表单）、详情、模块地图、源码阅读、定义与导入证据、列表等价视图、手机默认列表 |
| 指南 | 手工或模型生成；revision 冲突检查、草稿/发布、Markdown/JSON 导出；AI 引用按任务范围与已读窗口校验 |
| BYOK | Fernet 服务端加密；页面只显示掩码；保存、替换、删除、主动连接测试；配置指纹逐请求比对 |
| 四项能力 | 判断、解释、生成、规划；显式提示词映射；模型只能调用登记工具 |
| 可恢复任务 | 确认凭据单次使用、独立租约、每请求 attempt 预扣、总截止、取消、过期 running 恢复、幂等最终化、模型调用成功/错误记录 |
| CI | Python 3.10/3.12；Ruff、迁移、46 tests、CLI 样例、真实 Uvicorn 健康检查；`ui-evidence` 用 stub + 真实适配器 + Playwright |

模型工具：`list_modules`、`module_neighbors`、`read_excerpt`、`find_symbols`、`resolve_reference`、`finish`。模型不能执行 shell/SQL、导入目标仓库代码或读取任意路径。

## 明确边界

- 没有真实第三方模型 Key、真实模型质量评测或真实用户试用；`ui-evidence` 的 stub 与 `source-map` 的确定性模型只证明协议、表单、状态机与异常路径，不冒充真实模型效果。
- 只做 Python AST 静态事实；不执行目标仓库、不证明运行时调用链、不解析动态导入。
- 本机单人、无认证；不适合直接暴露公网多用户。
- 本机没有 Docker，浏览器证据只在 CI 跑。
- 本机不跑项目 pytest；本地只做 compileall、Ruff、Alembic 空库升降级与手工 smoke，正式测试以 GitHub Actions 为准。

## 下一步

1. Codex 按 A1–A9 复验本版本；未通过则继续在本仓修复。
2. 复验通过后才进入下一项 Change Guard，不回头追加旧批材料。
3. 真实模型 Key、真实仓库试用由用户提供后再补，不用 stub 结果替代。
