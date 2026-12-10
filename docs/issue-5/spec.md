# Issue #5 — 控制键（`_` 前缀参数）单一 seam

> 需求文档（PRD 摘要）。Issue Agent 已发布完整 Spec（Issue #5 评论 7577466759），本文记录实现口径与偏差裁定。
> 实现沿用 Issue #3 既有分支 `feat/issue-3` @ `0586f84`/`98d9096` 的同一设计并逐文件复核（Spec 复用线索确认）；#3 与 #5 需求同构（PR #4 closed 未合并），本文档随 #5 重编号。

## 背景

`execute_api` 的 7 个控制键（`_spill` / `_jsonpath` / `_presign` / `_presign_expires` /
`_presign_content_type` / `_status_code` / `_number`）是响应塑形与 lane 控制参数，不是华为云
API 业务参数。但「控制键不得进入出网请求」这条不变量此前没有 module 拥有——靠散落在
`service.py` / `execute.py` / `execute_obs.py` / `apie/mock.py` 的逐键纪律维持，漏 pop 即泄漏：

| 实测泄漏 | 路径 |
| --- | --- |
| `_presign` | `service` 只读不 pop → `build_obs_request` 未声明键落 query → GetObject 预签发前的 HEAD 预检请求 `?_presign=true` 真实出网 |
| `_status_code` / `_number` | real lane `build_request` 把未声明键放进 query → 进真实签名请求 |
| `_presign_expires` / `_presign_content_type` | real 非 presign lane 同样出网 |
| `_status_code` / `_number` | OBS lane（含对象数据面自动 presign）同样出网 |

## 目标

把「控制键不得进入出网请求」从逐键纪律升级为**结构不变量**：

- 控制键注册表 = 单一真值源（键清单 × lane 消费矩阵）；
- 入口 fail-closed 拒绝未登记 `_` 键；
- 两个 sink（`build_request` / `build_obs_request`）统一剥离，一处覆盖 real / obs / presign 三条出网路径；
- 新增控制键 = 登记一行，不再触多个 module。

## 用户与收益

MCP 网关调用方（agent）与仓库维护者：泄漏类缺陷一处拦截；拼错的键得到可自纠的错误而非静默默认值。

## 验收标准

1. `_presign=true` 不出现在任何出网 query（含 HEAD 预检）；
2. real lane 的 `_status_code` / `_number` 不进签名 query；
3. `_presign_expires` / `_presign_content_type` 在 real 非 presign lane、`_status_code` / `_number` 在 OBS lane 同样不出网；
4. 未登记 `_foo` → `{ok:false}`（reason 含键名与已登记清单），`client.calls == []`；
5. 注册表覆盖源码中全部 `_` 控制键字面量（单一真值源测试）；
6. deletion test：删掉 sink 的剥离，任一出网断言必须失败；
7. `_spill` / `_jsonpath` / `_presign_expires` / `_presign_content_type` 既有信封与 URL 逐字节不变；`pytest` 全绿；`AGENTS.md` 校验规则 § 更新。

## 偏差裁定

**模块位置从 `src/mcp_openapi/controls.py` 调整为 `src/common/controls.py`。**

Spec 的依赖声明为「service → execute / execute_obs → controls；mock 编码层 → controls」，而
`apie/mock.py` 属于第 2 层、`mcp_openapi` 属于第 3 层（AGENTS.md「模块依赖关系」：依赖严格单向、
无环，`apie` 只依赖 `common`）。注册表若放 `mcp_openapi`，`apie.mock` 将反向依赖上层，破坏分层。
故按既有先例（`common.audit` 因第二消费方从 `mcp_openapi.service` 下沉）下沉至 `common`：
接口与语义与 Spec 完全一致，仅 import 路径不同。