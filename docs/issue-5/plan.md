# Issue #5 — 方案设计

## 结构

```text
common/controls.py                 控制键注册表（零内部依赖，第 1 层）
  CONTROL_KEYS: dict[key, frozenset[lane]]   7 键 × lane 消费矩阵（service/mock/presign）
  unknown_controls(params) -> list[str]      未登记 `_` 键（保持入参顺序）
  drop_controls(params) -> Mapping           剔除已登记键（copy-on-write）

mcp_openapi/service.py    execute_api 入口：params 拷贝后立即 unknown_controls → 结构化拒绝
                                          _presign 读值即 pop
mcp_openapi/execute.py    build_request 首行 params = dict(drop_controls(params))
mcp_openapi/execute_obs.py build_obs_request 首行同上（覆盖 obs + presign，含 HEAD 预检）
apie/mock.py              split_passthrough_params：`_` 前缀通杀 → CONTROL_KEYS 判定
```

依赖方向：`service`/`execute`/`execute_obs`/`apie.mock` → `common.controls`（第 1 层），无环。

## 关键决策

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| 未登记 `_` 键 | 入口结构化拒绝（不静默剥离） | 拼错 `_presign_expire` 静默剥离会退化为 900s 默认值，静默错结果比报错贵；reason 附已登记清单可自纠 |
| 入口门位置 | 参数拷贝后、控制键消费前 | 拒绝不触网、不烧 once 授权；审计 input 快照（装饰器调用时绑定）仍在 pop 前，含控制键原值，契约不变 |
| sink 剥离粒度 | 仅注册表键（不做 `_` 前缀通杀） | 未登记键已在入口拒绝；前缀通杀可能误伤假想中的 `_` 业务参数 |
| brute-force 覆盖对象 | 全部已登记键，不按 lane 分流 | 「本 lane 不消费即剥」白名单语义：一处实现即覆盖 real / obs / presign，无需逐 lane 维护矩阵判定 |
| 模块位置 | `common`（偏差见 spec.md） | 第二消费方 `apie.mock` 在第 2 层，放在 `mcp_openapi` 会造成反向依赖 |
| mock 编码层 | 注册表判定取代前缀通杀 | 单一真值源；已登记键集合与旧 `_` 前缀语义等价（入口已拒绝未登记键），编码行为逐字节不变 |

## 测试策略

`tests/test_control_keys.py`：

1. 注册表机制——源码扫描 `params|control .get/.pop("_x")` 与 `["_x"]` 字面量集合 == `CONTROL_KEYS`；
   `startswith("_")` 仅允许存在于注册表本体；`unknown_controls` / `drop_controls` 矩阵（copy-on-write、None、入参不变）。
2. 入口门——未登记键拒绝 + `client.calls == []`；拒绝不烧 once 授权（once 规则调用后仍可用）。
3. 出网不变量——real lane query 无控制键（含 `_status_code`/`_number`/`_presign_*`）；OBS lane query 无 mock 键；presign 路径 HEAD 预检 query 与签发 URL 无 `_presign`。
4. deletion test——monkeypatch sink 的 `drop_controls` 为恒等，泄漏必须复现（证明剥离承重）。

扩展既有红线：`tests/test_obs_execute.py::test_presign_head_precheck_query_excludes_control_keys`、
`tests/test_service.py::test_execute_real_strips_every_control_key_from_query`；既有
`test_service:994/1071`（`_spill`/`_jsonpath` 不进 query）原样保留。

## 已执行的真实运行

- 前置 RED：暂存源码改动后运行新测试 → 10 failed（含两条既有文件红线），确认测试确实锚定泄漏。
- 恢复实现后：`tests/test_control_keys.py` + 相关 7 个测试文件 275 passed。
- 全量：1604 passed / 22 skipped / 1 failed —— 唯一失败 `test_composite.py::test_openapi_data_policy_roundtrip_and_data_isolation` 在未改动的基线上同样失败（本机 mcp/pydantic 版本较新，SDK 对可选字段 null-fill 与仓库锁定版本不同），与本项无关。
- `ruff check src tests` 通过；`mypy src` 通过（67 source files）。

## 风险

| 风险 | 缓解 |
| --- | --- |
| 入口拒绝改变既有调用行为 | 只影响未登记 `_` 键（拼写错误），已登记 7 键行为不变；AGENTS.md 披露 |
| 与候选 3（派发脊柱收敛）撞行 | 本项只动两个 sink 首行 + 入口一段，候选 3 可复用剥离点 |
| `apie.mock` 反向依赖 | 注册表下沉 `common`（第 1 层） |