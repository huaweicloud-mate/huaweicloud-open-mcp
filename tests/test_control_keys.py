"""控制键注册表（common.controls）：单一真值源 + 「控制键不得进入出网请求」不变量。

两类断言：
- 注册表机制：源码里被读/pop 的 `_` 键必须全部登记（漏登记即漏剥离）；
- 出网不变量：real / OBS（含 GetObject 预签发 HEAD 预检）三条路径的 wire query
  不含任何控制键；未登记 `_` 键在入口结构化拒绝且不触网、不烧 once 授权。
deletion test：删掉 sink 的 drop_controls，泄漏必须复现（结构不变量承重）。
"""

import json
import re
from pathlib import Path

from apie.api_location import ApiLocation
from apie.memory_store import MemoryStore
from common.auth import Credentials
from common.controls import CONTROL_KEYS, drop_controls, unknown_controls
from mcp_openapi.service import ServiceConfig, ToolService
from safety import policy

SRC = Path(__file__).resolve().parents[1] / "src"

# 源码中读取控制键的两种形态：params/control.get|pop("_x") 与 params/control["_x"]
_READ_RE = re.compile(
    r"""(?:params|control)\.(?:get|pop)\(\s*["'](_[A-Za-z0-9_]+)["']""")
_INDEX_RE = re.compile(
    r"""(?:params|control)\s*\[\s*["'](_[A-Za-z0-9_]+)["']\s*\]""")


# ---------- 注册表机制 ----------

def test_registry_covers_all_control_key_literals():
    """单一真值源：源码中一切被读的控制键字面量 ⊆ 注册表（漏登记即漏剥离）。"""
    found: set[str] = set()
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        found |= set(_READ_RE.findall(text)) | set(_INDEX_RE.findall(text))
    assert found == set(CONTROL_KEYS)


def test_no_ad_hoc_prefix_stripping_left():
    """`_` 前缀通杀已退役：剥离/判定一律走注册表（防第二套机制回潮）。

    唯一允许的 `_` 前缀判定在注册表本体（common/controls.py 的 unknown_controls）。
    """
    hits = [p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py")
            if 'startswith("_")' in p.read_text(encoding="utf-8")]
    assert hits == ["common/controls.py"]


def test_registry_matrix_shape():
    assert set(CONTROL_KEYS) == {
        "_spill", "_jsonpath", "_presign", "_presign_expires",
        "_presign_content_type", "_status_code", "_number"}
    assert all(consumers and consumers <= {"service", "mock", "presign"}
               for consumers in CONTROL_KEYS.values())


def test_unknown_controls_reports_only_unregistered_prefix_keys():
    assert unknown_controls({"_foo": 1, "_spill": False, "limit": 1}) == ["_foo"]
    assert unknown_controls({"_presign_expire": True}) == ["_presign_expire"]
    assert unknown_controls({}) == []
    assert unknown_controls(None) == []


def test_drop_controls_strips_registered_keys_copy_on_write():
    params: dict[str, object] = {key: True for key in CONTROL_KEYS}
    params["limit"] = 5
    dropped = drop_controls(params)
    assert dropped == {"limit": 5}
    assert set(params) == {*CONTROL_KEYS, "limit"}      # 入参不被改写


def test_drop_controls_identity_without_control_keys():
    business = {"limit": 1, "name": "vm"}
    assert drop_controls(business) is business
    assert drop_controls(None) == {}
    assert drop_controls({}) == {}


# ---------- 测试夹具（迷你 store/doc，不联网） ----------

ECS_DOC = {
    "swagger": "2.0",
    "host": "ecs.cn-north-4.myhuaweicloud.com",
    "basePath": "/",
    "paths": {
        "/v1/{project_id}/cloudservers/detail": {
            "get": {
                "operationId": "ListServersDetails",
                "parameters": [
                    {"name": "project_id", "in": "path", "type": "string", "required": True},
                    {"name": "limit", "in": "query", "type": "integer"},
                ],
                "responses": {"200": {"description": "OK"}},
            }
        }
    },
    "definitions": {},
}

OBS_DOC = {
    "swagger": "2.0", "host": "obs.cn-north-4.myhuaweicloud.com", "basePath": "/",
    "paths": {
        "/": {"get": {
            "operationId": "ListObjects",
            "parameters": [{"name": "bucket_name", "in": "query", "required": True}],
            "responses": {"200": {"description": "OK"}}}},
        "/{object_key}": {"get": {
            "operationId": "GetObject",
            "parameters": [
                {"name": "bucket_name", "in": "query", "required": True},
                {"name": "object_key", "in": "path", "required": True}],
            "responses": {"200": {"description": "OK"}}}},
    },
    "definitions": {},
}


def _ecs_store():
    store = MemoryStore()
    store.set_api_cache(
        ("ecs", "ListServersDetails", "cn-north-4"),
        ApiLocation(ECS_DOC, "/v1/{project_id}/cloudservers/detail", "get",
                    ECS_DOC["paths"]["/v1/{project_id}/cloudservers/detail"]["get"]))
    return store


def _obs_store():
    store = MemoryStore()
    store.set_api_cache(("obs", "ListObjects", "cn-north-4"),
                        ApiLocation(OBS_DOC, "/", "get", OBS_DOC["paths"]["/"]["get"]))
    store.set_api_cache(("obs", "GetObject", "cn-north-4"),
                        ApiLocation(OBS_DOC, "/{object_key}", "get",
                                    OBS_DOC["paths"]["/{object_key}"]["get"]))
    return store


class StubHttp:
    def __init__(self):
        self.calls = []

    def request(self, method, host, path, query=None, body=None, headers=None):
        self.calls.append((method, host, path, query, body, headers))
        return {"status": 200, "headers": {}, "body": {"real": True}}


class StubObs:
    def __init__(self):
        self.calls = []

    def request(self, method, host, *, bucket, object_key="",
                query=None, headers=None, body=None):
        self.calls.append((method, host, bucket, object_key, query, headers, body))
        return {"status": 200, "headers": {}, "body": {"obs": True}}


def _real_service(client, rules="ECS:*=allow"):
    return ToolService(store=_ecs_store(), config=ServiceConfig(
        policy_rules=policy.parse_policy([rules]),
        credentials=Credentials(ak="AK", sk="SK", project_id="proj123"),
        http_client_factory=lambda: client))


# ---------- 入口门（未登记 `_` 键结构化拒绝） ----------

def test_unknown_control_key_rejected_before_network():
    client = StubHttp()
    svc = _real_service(client)
    out = svc.execute_api("ECS", "ListServersDetails",
                          params={"limit": 1, "_presign_expire": True})
    assert out["ok"] is False
    assert "_presign_expire" in out["reason"]          # 拼错的键被点名
    assert "_presign_expires" in out["reason"]         # 已登记清单可自纠
    assert client.calls == []                          # 不触网


def test_unknown_control_key_does_not_burn_once_grant(tmp_path, monkeypatch):
    from safety.policy_store import PolicyStore

    monkeypatch.setattr("common.http.fetch_json", lambda *a, **k: None)  # 封死元数据网络
    p = tmp_path / "policy.json"
    p.write_text(json.dumps(["*=deny"]), encoding="utf-8")
    client = StubHttp()
    svc = ToolService(store=_ecs_store(), config=ServiceConfig(
        policy_store=PolicyStore(str(p)),
        credentials=Credentials(ak="AK", sk="SK", project_id="proj123"),
        http_client_factory=lambda: client))
    assert svc.manage_policy("add", "ECS:*=allow", scope="once")["ok"] is True

    rejected = svc.execute_api("ECS", "ListServersDetails", params={"_foo": 1})
    assert rejected["ok"] is False and client.calls == []

    allowed = svc.execute_api("ECS", "ListServersDetails", params={"limit": 1})
    assert allowed["ok"] is True                        # once 仍在：未被入口拒绝烧掉
    assert len(client.calls) == 1


# ---------- 出网不变量（三条路径） ----------

def test_real_lane_query_has_no_control_keys():
    """real sink：mock 专用键与 presign 专用键同样不得进签名 query（验收 ②③）。"""
    client = StubHttp()
    svc = _real_service(client)
    out = svc.execute_api("ECS", "ListServersDetails", params={
        "limit": 1,
        "_status_code": 200,
        "_number": 3,
        "_presign_expires": 300,
        "_presign_content_type": "text/plain",
        "_spill": False,
        "_jsonpath": "$.real",
    })
    assert out["ok"] is True
    assert out["body"] is True                          # _jsonpath 投影仍生效
    assert client.calls[0][3] == {"limit": 1}


def test_obs_lane_query_has_no_mock_control_keys():
    """obs sink：mock 专用键不得进 OBS 控制面 query（验收 ③）。"""
    client = StubObs()
    svc = ToolService(store=_obs_store(), config=ServiceConfig(
        policy_rules=policy.parse_policy(["OBS:*=allow"]),
        credentials=Credentials(ak="AK", sk="SK"),
        obs_client_factory=lambda: client))
    out = svc.execute_api("OBS", "ListObjects",
                          params={"bucket_name": "b", "_status_code": 400, "_number": 2})
    assert out["ok"] is True
    query = client.calls[0][4]
    assert "_status_code" not in query and "_number" not in query


def test_presign_wire_has_no_presign_flag():
    """presign 路径：`_presign` 读后即 pop，签发 URL 与预检 query 均无该键（验收 ①）。"""
    client = StubObs()
    svc = ToolService(store=_obs_store(), config=ServiceConfig(
        policy_rules=policy.parse_policy(["OBS:*=allow"]),
        credentials=Credentials(ak="AK", sk="SK"),
        obs_client_factory=lambda: client))
    out = svc.execute_api("OBS", "GetObject", params={
        "bucket_name": "b", "object_key": "o",
        "_presign": True, "_presign_expires": 600,
        "_presign_content_type": "text/plain"})
    assert out["ok"] is True
    assert "_presign" not in client.calls[0][4]         # HEAD 预检 query
    assert "_presign" not in out["presign"]["url"]


# ---------- deletion test：删掉 sink 的 drop，泄漏必须复现 ----------

def test_deletion_sink_drop_real_lane_red(monkeypatch):
    monkeypatch.setattr("mcp_openapi.execute.drop_controls",
                        lambda params: dict(params or {}))
    client = StubHttp()
    svc = _real_service(client)
    svc.execute_api("ECS", "ListServersDetails",
                    params={"limit": 1, "_status_code": 200, "_number": 3})
    assert "_status_code" in client.calls[0][3]         # 剥离缺失 → 泄漏复现


def test_deletion_sink_drop_obs_lane_red(monkeypatch):
    monkeypatch.setattr("mcp_openapi.execute_obs.drop_controls",
                        lambda params: dict(params or {}))
    client = StubObs()
    svc = ToolService(store=_obs_store(), config=ServiceConfig(
        policy_rules=policy.parse_policy(["OBS:*=allow"]),
        credentials=Credentials(ak="AK", sk="SK"),
        obs_client_factory=lambda: client))
    svc.execute_api("OBS", "ListObjects",
                    params={"bucket_name": "b", "_status_code": 400})
    assert "_status_code" in client.calls[0][4]
