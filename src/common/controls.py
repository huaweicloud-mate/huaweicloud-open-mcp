"""控制键注册表：`execute_api` 的 `_` 前缀参数单一真值源。

控制键（`_` 前缀）是响应塑形与 lane 控制参数，不是华为云 API 业务参数。
「控制键不得进入出网请求」这条不变量由本模块承载，对外只有两个 interface：

- `unknown_controls(params)`：入口（`service.execute_api`）fail-closed 拒绝未登记
  控制键——拼错的 `_presign_expire` 若静默剥离会退化为默认值，静默错结果比报错贵；
- `drop_controls(params)`：sink（`execute.build_request` / `execute_obs.build_obs_request`）
  统一剥离已登记控制键——「本 lane 不消费即剥」的白名单语义，一处覆盖 real / obs /
  presign 三条出网路径（含 GetObject 预签发 HEAD 预检）。

新增控制键 = 注册表登记一行 + 消费点读取，不再需要改多个 module；漏 pop 不再泄漏
（deletion test：删掉 sink 的剥离调用，任一出网断言即红）。

模块位置说明：注册表同时被 `apie.mock`（passthrough 编码层，第 2 层）与
`mcp_openapi.execute` / `execute_obs` / `service`（第 3 层）消费，故下沉至
`common`（第 1 层，零内部依赖）——与 `common.audit` 因第二消费方从
`mcp_openapi.service` 下沉同例，保持依赖严格单向（apie 不得反向 import mcp_openapi）。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

# 键 → 消费方集合（lane 消费矩阵，文档性事实；剥离语义恒为「全部已登记键」，与具体
# lane 无关，故 sink 无需区分 lane）。
#   service = ToolService 入口分支/装配（spill 配置、extract 预检、presign 分支）
#   mock    = MockApiExecutor（mock 端点 status_code/number）
#   presign = execute_presign_api（有效期/锁定 Content-Type）
CONTROL_KEYS: Final[dict[str, frozenset[str]]] = {
    "_spill": frozenset({"service"}),
    "_jsonpath": frozenset({"service"}),
    "_presign": frozenset({"service", "presign"}),
    "_presign_expires": frozenset({"presign"}),
    "_presign_content_type": frozenset({"presign"}),
    "_status_code": frozenset({"mock"}),
    "_number": frozenset({"mock"}),
}


def unknown_controls(params: Mapping[str, Any] | None) -> list[str]:
    """返回 params 中未登记的 `_` 前缀键（保持入参顺序；无则空列表）。"""
    if not params:
        return []
    return [k for k in params
            if isinstance(k, str) and k.startswith("_") and k not in CONTROL_KEYS]


def drop_controls(params: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """返回剔除全部已登记控制键的映射（copy-on-write：无控制键恒等返回入参）。"""
    if not params:
        return {}
    if not any(k in CONTROL_KEYS for k in params):
        return params
    return {k: v for k, v in params.items() if k not in CONTROL_KEYS}
