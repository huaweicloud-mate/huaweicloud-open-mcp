# Issue #5 — 任务拆解

| # | 任务 | 产物 | 状态 |
| --- | --- | --- | --- |
| 1 | 控制键注册表深模块（注册表 + `unknown_controls` + `drop_controls`） | `src/common/controls.py` | ✅ |
| 2 | service 入口门：未登记 `_` 键结构化拒绝；`_presign` 读值即 pop | `src/mcp_openapi/service.py` | ✅ |
| 3 | real sink 剥离 | `src/mcp_openapi/execute.py`（`build_request` 首行） | ✅ |
| 4 | OBS sink 剥离（覆盖 obs + presign + HEAD 预检） | `src/mcp_openapi/execute_obs.py`（`build_obs_request` 首行） | ✅ |
| 5 | mock 编码层注册表判定（行为不变） | `src/apie/mock.py`（`split_passthrough_params`） | ✅ |
| 6 | 新测试：注册表机制 / 入口门 / 三条出网路径 / deletion test | `tests/test_control_keys.py` | ✅ |
| 7 | 既有红线扩展 | `tests/test_obs_execute.py`、`tests/test_service.py` | ✅ |
| 8 | 文档同步 | `AGENTS.md` 校验规则 §、目录表、依赖表 | ✅ |
| 9 | 全量校验 | `pytest`（除基线既有失败）、`ruff`、`mypy` | ✅ |

## 验证记录

- RED（暂存源码改动）：`tests/test_control_keys.py` + 两条既有红线 10 failed。
- GREEN：相关 7 个测试文件 275 passed；全量 1604 passed / 22 skipped / 1 pre-existing failure。
- `ruff check src tests`：All checks passed；`mypy src`：Success（67 files）。

## 后续（本项范围外）

- 候选 3（`execute_api` 派发脊柱收敛）复用本项两个 sink 剥离点与入口门。
- 上游若实证未知 query 参数返回 400，本项从「卫生」升为「正确性」并复核 `priority/medium`。