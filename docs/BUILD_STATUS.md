# Build status

版本：`0.3.1`。状态：**B1/B2 已修复并推送，等待 Codex 定向复验**。不是商业验收通过。

修复提交：`86e1b801731311bb63e5741fc6e4ffc323de31b3`。CI workflow 为 [quality.yml](../.github/workflows/quality.yml)。

## 最近一次全绿证据

GitHub Actions run [`47280563743`](https://github.com/wushiyi105-jpg/repo-atlas/actions/runs/47280563743)，提交 `86e1b80`：

| Job | 结果 | 内容 |
| --- | --- | --- |
| `source-map (3.10)` | success | Ruff、空库迁移升降级、`48 passed`、CLI 样例、真实 Uvicorn 健康检查 |
| `source-map (3.12)` | success | 同上，`48 passed` |
| `ui-evidence` | success | 本地 OpenAI-compatible stub + 真实 HTTP 适配器 + 真实浏览器表单流程；19 张截图，1280/768/390/360 四档；每次导航检查 HTTP 状态；指南保存与 Markdown 导出校验 |

pytest JUnit：Python 3.10 `48 tests / 0 failures`，Python 3.12 `48 tests / 0 failures`（0.3.0 为每版 46 个）。同 run 证据 artifact 已下载到 `artifacts/ci9/`。

中间失败 run [`47279695374`](https://github.com/wushiyi105-jpg/repo-atlas/actions/runs/47279695374) 的 `source-map (3.10)` 在新增 B2 测试上报 `指南至少需要一个有内容的章节`；原因是测试把重复表单字段写成元组列表，服务端未收到 `heading`。改为列表值编码后，`54db32e` 与版本提交 `86e1b80` 均全绿；不是产品保存链失败。

真实浏览器流程（`ui-flow.json`）：表单创建项目 `repo_32bdc3e026f0492b`、唯一文件 `browser_only.py`、任务 `task_8491f0ffd0fe4299` 完成、指南 `guide_79eabe1613ba416e` revision 2、导出 1068 bytes / SHA-256 `0af88b19265e5bf734d3ee11aee4f65b61744745132f591fc863425a85ba22c5`。

## A1–A9 对照

| 项 | 修复 | 证据 |
| --- | --- | --- |
| A1 提示词映射 | 四种能力显式映射到 `planner/judge/explain/generate.md`；未知能力 HTTP 前失败 | `tests/test_model_client.py`；`ui-evidence` 经真实适配器发出 HTTP |
| A2 表单参数 | `Form(...)` 接收 name/root_path；空目录 422；不再扫描服务工作目录 | `tests/test_web.py` 真实表单与空目录 422 |
| A3 配置指纹 | 任务持久化确认指纹；每次模型调用只读一次配置快照，用同一记录完成指纹、解密和请求；变化转 `awaiting_confirmation` 且不扣调用；重新确认页三因子校验 | `tests/test_tasks.py` 配置切换、失败后切换、凭据重放、同调用内配置切换仍打到已确认 A |
| A4 恢复与最终化 | 过期 running 可恢复；先查 `result_guide_id` 再按 task_id 查指南；已有指南幂等完成；done 无指南明确失败 | `tests/test_tasks.py` 过期租约、指南已写未回填、done 缺指南 |
| A5 预算与截止 | 每次请求前原子预扣 attempt；失败保留计数；成功数独立；总截止在外部请求前检查 | `tests/test_tasks.py` 预算耗尽、截止、失败请求计数 |
| A6 引用范围 | 引用必须属于已确认范围且落在实际 read_excerpt 区间；越界转 `unverified` 并保留原因；编辑、重排、发布、回访和 Markdown/JSON 导出都保留未核实项 | `tests/test_tasks.py` 未选文件、未读文件、越界行、缺失路径；`tests/test_web.py` 重排保存、发布与双导出 |
| A7 工具错误 | 错误写入 observation 并保存检查点；同一规划器可改选或停止；空结果标记 | `tests/test_tasks.py` 工具拒绝后改选；任务页显示原因 |
| A8 ports 分层 | `ports/models.py`、`ports/secrets.py`；app/domain 禁止 import adapters；装配在 iface | `tests/test_architecture.py` |
| A9 四档证据 | 真实表单创建→确认→任务→编辑保存→导出；1280/768/390/360 截图；检查 HTTP 状态 | `ui-flow.json`、`guide-export.md`、`artifacts/ci6/ui/*.png` |

## 已实现

| 模块 | 实现 |
| --- | --- |
| 持久化 | Repository → Snapshot → FileVersion → Edge；源码、SHA-256、符号、导入和行号入 SQLite；Alembic `0001`→`0002_confirm_budget` 可升降级 |
| Web 工作台 | 项目库、新建（真实表单）、详情、模块地图、源码阅读、定义与导入证据、列表等价视图、手机默认列表 |
| 指南 | 手工或模型生成；revision 冲突检查、草稿/发布、Markdown/JSON 导出；AI 引用按任务范围与已读窗口校验；章节 key 与待核实项跨编辑保存 |
| BYOK | Fernet 服务端加密；页面只显示掩码；保存、替换、删除、主动连接测试；配置指纹逐请求比对；一次请求使用同一配置快照 |
| 四项能力 | 判断、解释、生成、规划；显式提示词映射；模型只能调用登记工具 |
| 可恢复任务 | 确认凭据单次使用、独立租约、每请求 attempt 预扣、总截止、取消、过期 running 恢复、幂等最终化、模型调用成功/错误记录 |
| CI | Python 3.10/3.12；Ruff、迁移、48 tests、CLI 样例、真实 Uvicorn 健康检查；`ui-evidence` 用 stub + 真实适配器 + Playwright |

模型工具：`list_modules`、`module_neighbors`、`read_excerpt`、`find_symbols`、`resolve_reference`、`finish`。模型不能执行 shell/SQL、导入目标仓库代码或读取任意路径。

## 明确边界

- 没有真实第三方模型 Key、真实模型质量评测或真实用户试用；`ui-evidence` 的 stub 与 `source-map` 的确定性模型只证明协议、表单、状态机与异常路径，不冒充真实模型效果。
- 只做 Python AST 静态事实；不执行目标仓库、不证明运行时调用链、不解析动态导入。
- 本机单人、无认证；不适合直接暴露公网多用户。
- 本机没有 Docker，浏览器证据只在 CI 跑。
- 本机不跑项目 pytest；本地只做 compileall、Ruff、Alembic 空库升降级与手工 smoke，正式测试以 GitHub Actions 为准。

## 下一步

1. Codex 按 B1/B2 定向复验 `86e1b80` 与 run `47280563743`；A1–A9 已关闭路径不重做。
2. 本补丁先不重发完整 Release/ZIP；Repo Atlas 最终通过后再按可交付节点集中整理本组三仓的 tag、Release 与证据。
3. 共享模型配置机制在 B1 行为 CI 通过后才可复制到后续仓；Change Guard 已可独立开工。
4. 真实模型 Key、真实仓库试用由用户提供后再补，不用 stub 结果替代。
