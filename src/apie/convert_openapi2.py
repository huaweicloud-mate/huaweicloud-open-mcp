"""API Explorer 原始接口详情 → OpenAPI 2.0 规范化转换。

独立实现，转换规则与参考项目保持一致（见 AGENTS.md 校验规则章节）。
"""

import copy
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, cast

from common.supplied_headers import AUTH_HEADER_NAMES as AUTH_HEADER_NAMES
from common.supplied_headers import is_auth_header, is_gateway_supplied_header

from .schema_normalize import normalize_doc

logger = logging.getLogger("apie.convert_openapi2")

PARAM_ALLOWED = {
    "name", "in", "description", "required", "type", "format", "items",
    "collectionFormat", "default", "maximum", "exclusiveMaximum", "minimum",
    "exclusiveMinimum", "maxLength", "minLength", "pattern", "maxItems",
    "minItems", "uniqueItems", "enum", "multipleOf", "schema",
}

HEADER_ALLOWED = {
    "type", "format", "description", "default", "maximum", "exclusiveMaximum",
    "minimum", "exclusiveMinimum", "maxLength", "minLength", "pattern",
    "maxItems", "minItems", "uniqueItems", "enum", "multipleOf", "items",
    "collectionFormat", "required",
}

def convert_ref(doc: dict[str, Any], obj: Any) -> Any:
    if isinstance(obj, dict):
        if "$ref" in obj and isinstance(obj["$ref"], str):
            ref = obj["$ref"]
            ref = re.sub(r"#/components/schemas/", "#/definitions/", ref)
            ref = re.sub(r"#/components/parameters/", "#/parameters/", ref)
            ref = re.sub(r"#/components/responses/", "#/responses/", ref)
            ref = re.sub(r"#/components/headers/", "#/headers/", ref)
            ref = re.sub(r"#/components/examples/", "#/examples/", ref)
            obj["$ref"] = ref
        for v in obj.values():
            convert_ref(doc, v)
    elif isinstance(obj, list):
        for item in obj:
            convert_ref(doc, item)
    return obj


def oas2_parameter(param: Any) -> Any:
    if not isinstance(param, dict) or "in" not in param:
        return param
    p = dict(param)
    if p.get("in") == "body":
        if "schema" not in p:
            schema = {"type": p.pop("type", "string")}
            if "format" in p:
                schema["format"] = p.pop("format")
            p["schema"] = schema
    elif "schema" in p:
        p["type"] = p["schema"].get("type", "string")
        fmt = p["schema"].get("format")
        if fmt is not None:
            p["format"] = fmt
        elif "format" in p:
            p.pop("format", None)
        for f in ("schema", "content"):
            p.pop(f, None)
    if p.get("in") == "path":
        p["required"] = True
    if p.get("in") in ("query", "header") and p.get("type") == "object":
        p["type"] = "string"
    return {k: v for k, v in p.items() if k in PARAM_ALLOWED or k.startswith("x-")}


# 网关供给头（2026-09 起）：real lane 对全部请求 setdefault Content-Type。
# ref 形态维持历史语义（去重时代被吞掉、不可见不校验）——解析期直接丢弃；
# inline 形态不删除，只由 demote_gateway_supplied_headers 降级 required。
# 认证头不在该名单：ref 解析后由 demote_auth_headers 统一降级。


def _resolve_param_ref(param: Any, doc_params: dict[str, Any]) -> Any:
    """参数 $ref 解析（finalize 内缝，三值契约）。

    ref 指向存在的 doc-global 参数 → 返回目标深拷贝（防 demote in-place 互染）；
    指向缺失/非 dict → 返回原 ref dict（容错，validate_params 天然跳过无 name
    参数）；目标为网关供给头（Content-Type，casefold）→ 返回 None（丢弃）。
    非 ref 参数原样返回。
    """
    if not isinstance(param, dict):
        return param
    ref = param.get("$ref")
    if not (isinstance(ref, str) and ref.startswith("#/parameters/")):
        return param
    target = doc_params.get(ref.split("/")[-1])
    if not isinstance(target, dict):
        return param
    resolved = copy.deepcopy(target)
    if (resolved.get("in") == "header"
            and is_gateway_supplied_header(resolved.get("name"))):
        return None
    return resolved


def _clean_params(params: list[Any], doc_params: dict[str, Any]) -> list[Any]:
    """参数列表清洗（finalize 内缝）：$ref 解析 → oas2_parameter 归一 → 去重。

    去重键：已解析参数按 name|in（恢复被 ref 折叠破坏的去重语义——
    oas2_parameter 对 $ref 形参数原样透传，旧键恒为 None|None，每个 op
    仅第一个 ref 幸存）；容错保留的 ref 参数按 $ref 指针本身。
    """
    cleaned: list[Any] = []
    seen: set[str] = set()
    for p in params:
        pr = _resolve_param_ref(p, doc_params)
        if pr is None:
            continue
        pc = oas2_parameter(pr)
        ref = pc.get("$ref") if isinstance(pc, dict) else None
        key = ref if isinstance(ref, str) else f"{pc.get('name')}|{pc.get('in')}"
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(pc)
    return cleaned


_PATH_PLACEHOLDER = re.compile(r"\{([^}]+)\}")


def _complete_path_params(doc: dict[str, Any]) -> dict[str, Any]:
    """路径占位符声明补全（内缝，幂等 in-place，convert_api 于 demote 后调用）。

    API Explorer 元数据有系统性缺口：path 模板占位符在 doc-global/path 级/
    op 级任何层级都无声明（2026-09 全语料实测 1,132 op，其中非 project_id
    1,023 op / 25 产品）。对这类占位符注入合成声明（in=path/required/
    type=string，description 标注网关自动补全；project_id 附凭证自动填充
    提示），使 get_api 呈现与 execute 校验对路径契约同源完整。运行时语义
    不变：build_request 的路径替换从 path 模板提取占位符，不依赖声明。
    """
    doc_params = doc.get("parameters") or {}
    declared_global = {p.get("name") for p in doc_params.values()
                       if isinstance(p, dict) and p.get("in") == "path"}
    for path, path_item in (doc.get("paths") or {}).items():
        if not isinstance(path_item, dict):
            continue
        placeholders = set(_PATH_PLACEHOLDER.findall(path))
        if not placeholders:
            continue
        declared_path = declared_global | {
            p.get("name") for p in (path_item.get("parameters") or [])
            if isinstance(p, dict)}
        for op in path_item.values():
            if not isinstance(op, dict):
                continue
            raw_params = op.get("parameters")
            declared = set(declared_path)
            if isinstance(raw_params, list):
                declared |= {p.get("name") for p in raw_params
                             if isinstance(p, dict)}
            missing = placeholders - declared
            if not missing:
                continue
            params = raw_params if isinstance(raw_params, list) else []
            op["parameters"] = params
            for name in sorted(missing):
                hint = ("路径参数（元数据未声明，网关自动补全；可由凭证自动填充）"
                        if name == "project_id" else
                        "路径参数（元数据未声明，网关自动补全）")
                params.append({"name": name, "in": "path", "required": True,
                               "type": "string", "description": hint})
    return doc


def convert_3_to_2(api: dict[str, Any]) -> dict[str, Any]:
    doc = {k: v for k, v in api.items() if k in (
        "swagger", "openapi", "info", "host", "basePath", "schemes", "consumes",
        "produces", "paths", "definitions", "parameters", "responses",
        "securityDefinitions", "security", "tags", "externalDocs", "version")}
    doc["swagger"] = "2.0"
    doc.pop("openapi", None)

    comps = api.get("components") or {}
    defs = dict(api.get("definitions") or {})
    if isinstance(comps.get("schemas"), dict):
        defs.update(comps["schemas"])
    doc["definitions"] = defs

    params = dict(api.get("parameters") or {})
    if isinstance(comps.get("parameters"), dict):
        params.update(comps["parameters"])
    doc["parameters"] = params

    responses = dict(api.get("responses") or {})
    if isinstance(comps.get("responses"), dict):
        responses.update(comps["responses"])
    doc["responses"] = responses

    doc["headers"] = dict(comps.get("headers") or {})

    paths = api.get("paths") or {}
    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            if not isinstance(op, dict):
                continue
            params_list = [oas2_parameter(p) for p in (op.get("parameters") or [])]
            if "requestBody" in op:
                rb = op.pop("requestBody")
                content = rb.get("content") or {}
                media = content.get("application/json") or next(iter(content.values()), None)
                schema = media.get("schema") if media else None
                params_list.append({
                    "in": "body",
                    "name": f"{op.get('operationId', 'Body')}RequestBody",
                    "required": bool(rb.get("required", False)),
                    "schema": schema or {"type": "object"},
                })
            op["parameters"] = params_list

            responses2 = {}
            for code, resp in (op.get("responses") or {}).items():
                if not isinstance(resp, dict):
                    continue
                r2 = {"description": resp.get("description", "")}
                content = resp.get("content") or {}
                media = content.get("application/json") or next(iter(content.values()), None)
                if media:
                    schema = media.get("schema")
                    if schema:
                        r2["schema"] = schema
                    if media.get("example") is not None:
                        r2["examples"] = {"application/json": media["example"]}
                if isinstance(resp.get("headers"), dict):
                    r2["headers"] = resp["headers"]
                responses2[code] = r2
            op["responses"] = responses2

    doc["paths"] = paths
    return doc


def fix_2_doc(api: dict[str, Any]) -> dict[str, Any]:
    doc = {k: v for k, v in api.items() if k in (
        "swagger", "info", "host", "basePath", "schemes", "consumes",
        "produces", "paths", "definitions", "parameters", "responses",
        "securityDefinitions", "security", "tags", "externalDocs")}
    doc["swagger"] = "2.0"
    doc["info"] = {
        "title": f"{api.get('product_short', '')} API",
        "version": api.get("info_version") or api.get("version") or "1.0",
    }
    if api.get("host"):
        doc["host"] = api["host"]
    doc["basePath"] = api.get("base_path") or "/"

    schemes = api.get("schemes") or ["HTTPS"]
    doc["schemes"] = [s.lower() if isinstance(s, str) else "https" for s in schemes]

    consumes = api.get("consumes")
    if isinstance(consumes, str):
        try:
            parsed = json.loads(consumes)
            if not isinstance(parsed, list):
                parsed = [consumes]
        except Exception:
            parsed = [consumes]
        consumes = parsed
    if not consumes:
        consumes = ["application/json"]
    doc["consumes"] = consumes
    doc["produces"] = api.get("produces") or ["application/json"]

    doc["definitions"] = dict(api.get("definitions") or {})
    doc["parameters"] = dict(api.get("parameters") or {})
    doc["responses"] = dict(api.get("responses") or {})
    if api.get("security_definitions"):
        doc["securityDefinitions"] = api["security_definitions"]
    if api.get("security"):
        doc["security"] = api["security"]
    return doc


def clean_header(h: Any) -> Any:
    if not isinstance(h, dict):
        return h
    if "schema" in h:
        nh = {"type": h["schema"].get("type", "string")}
        for f in ("format", "maxLength", "minLength", "pattern", "enum", "items", "default"):
            if f in h["schema"]:
                nh[f] = h["schema"][f]
        for k, v in h.items():
            if k != "schema":
                nh[k] = v
        h = nh
    if "type" not in h:
        h = dict(h)
        h["type"] = "string"
    return {k: v for k, v in h.items() if k in HEADER_ALLOWED or k.startswith("x-")}


def clean_response(resp: Any, header_defs: dict[str, Any] | None = None) -> Any:
    if not isinstance(resp, dict):
        return resp
    r = {k: v for k, v in resp.items()
         if k in ("description", "schema", "headers", "examples", "default") or k.startswith("x-")}
    if not isinstance(r.get("description"), str) or not r["description"]:
        r["description"] = "Response"
    content = resp.get("content") or {}
    media = content.get("application/json") or next(iter(content.values()), None) if content else None
    if media and isinstance(media, dict):
        if media.get("schema") and "schema" not in r:
            r["schema"] = media["schema"]
        if media.get("example") is not None and "examples" not in r:
            r["examples"] = {"application/json": media["example"]}
    if isinstance(r.get("headers"), dict):
        cleaned = {}
        for name, h in r["headers"].items():
            if isinstance(h, dict) and isinstance(h.get("$ref"), str) and h["$ref"].startswith("#/headers/"):
                hname = h["$ref"].split("/")[-1]
                h = (header_defs or {}).get(hname, {"description": ""})
            cleaned[name] = clean_header(h)
        r["headers"] = cleaned
    schema = r.get("schema")
    if isinstance(schema, dict) and "examples" in schema:
        if "examples" not in r:
            r["examples"] = schema["examples"]
        del schema["examples"]
    return r


def finalize(doc: dict[str, Any]) -> dict[str, Any]:
    doc["swagger"] = "2.0"
    if "info" not in doc:
        doc["info"] = {"title": doc.get("host", "API"), "version": "1.0"}
    doc["basePath"] = doc.get("basePath") or "/"
    if not doc.get("paths"):
        doc["paths"] = {}
    doc["definitions"] = dict(doc.get("definitions") or {})
    doc["parameters"] = dict(doc.get("parameters") or {})
    doc["responses"] = dict(doc.get("responses") or {})
    if doc.get("schemes"):
        doc["schemes"] = [s.lower() for s in doc["schemes"] if isinstance(s, str)]
    if isinstance(doc.get("consumes"), str):
        doc["consumes"] = [doc["consumes"]]
    if isinstance(doc.get("tags"), str):
        doc["tags"] = [{"name": doc["tags"]}]
    elif isinstance(doc.get("tags"), list):
        doc["tags"] = [
            {"name": t} if isinstance(t, str) else t
            for t in doc["tags"] if isinstance(t, (str, dict))
        ]
    doc.pop("version", None)
    doc.pop("openapi", None)
    for name, p in list(doc.get("parameters", {}).items()):
        if isinstance(p, dict):
            doc["parameters"][name] = oas2_parameter(p)
    header_defs = doc.get("headers") or {}
    for name, r in list(doc.get("responses", {}).items()):
        doc["responses"][name] = clean_response(r, header_defs)
    doc_params = doc.get("parameters") or {}
    for path, path_item in (doc.get("paths") or {}).items():
        if not isinstance(path_item, dict):
            continue
        path_params = path_item.get("parameters")
        if isinstance(path_params, list):
            path_item["parameters"] = _clean_params(path_params, doc_params)
        for method, op in path_item.items():
            if not isinstance(op, dict):
                continue
            params = op.get("parameters")
            if isinstance(params, list):
                op["parameters"] = _clean_params(params, doc_params)
            for code, resp in (op.get("responses") or {}).items():
                op["responses"][code] = clean_response(resp, header_defs)
    doc.pop("headers", None)
    return doc


@dataclass(frozen=True)
class AuthDemotePolicy:
    """认证头 required 降级策略（启动期常量，随配置线程进 convert_api）。

    enabled=False 完全禁用降级；exempt 为 (product, api) casefold 归一元组，
    api 位 "*" 表示产品级豁免。豁免仅影响元数据归一，不影响校验层
    （校验层恒跳过认证头必填，服务端 401 为真值兜底）。
    """

    enabled: bool = True
    exempt: frozenset[tuple[str, str]] = frozenset()


def _auth_exempt(product: str, api: str, exempt: frozenset[tuple[str, str]]) -> bool:
    p = (product or "").casefold()
    a = (api or "").casefold()
    if not p:
        return False
    return (p, "*") in exempt or (p, a) in exempt


def demote_auth_headers(doc: dict[str, Any], product: str, api: str,
                        policy: AuthDemotePolicy | None = None) -> dict[str, Any]:
    """认证头参数 required 降级（幂等 in-place，finalize 同 idiom）。

    覆盖 doc-global parameters（dict/list 两形）、path 级、op 级三处；
    in=header 且名字 casefold 命中 AUTH_HEADER_NAMES 且 required 真值才改写。
    豁免命中（产品级或精确 API）时整 doc 保持原样。
    """
    policy = policy or AuthDemotePolicy()
    if not policy.enabled or _auth_exempt(product, api, policy.exempt):
        return doc
    groups: list[dict[str, Any]] = []
    params = doc.get("parameters")
    if isinstance(params, dict):
        groups.extend(p for p in params.values() if isinstance(p, dict))
    elif isinstance(params, list):
        groups.extend(p for p in params if isinstance(p, dict))
    for path_item in (doc.get("paths") or {}).values():
        if not isinstance(path_item, dict):
            continue
        groups.extend(p for p in (path_item.get("parameters") or [])
                      if isinstance(p, dict))
        for op in path_item.values():
            if isinstance(op, dict):
                groups.extend(p for p in (op.get("parameters") or [])
                              if isinstance(p, dict))
    for p in groups:
        if p.get("in") != "header":
            continue
        name = p.get("name")
        if is_auth_header(name) and p.get("required"):
            p["required"] = False
    return doc


def demote_gateway_supplied_headers(doc: dict[str, Any]) -> dict[str, Any]:
    """网关供给头 required 降级（幂等 in-place）。

    Content-Type 由 real lane 恒供给；inline 形仅降 required，不删除参数。
    ref 形已在 _resolve_param_ref 中按历史语义丢弃。该降级独立于认证头
    策略 AuthDemotePolicy。
    """
    groups: list[dict[str, Any]] = []
    params = doc.get("parameters")
    if isinstance(params, dict):
        groups.extend(p for p in params.values() if isinstance(p, dict))
    elif isinstance(params, list):
        groups.extend(p for p in params if isinstance(p, dict))
    for path_item in (doc.get("paths") or {}).values():
        if not isinstance(path_item, dict):
            continue
        groups.extend(p for p in (path_item.get("parameters") or [])
                      if isinstance(p, dict))
        for op in path_item.values():
            if isinstance(op, dict):
                groups.extend(p for p in (op.get("parameters") or [])
                              if isinstance(p, dict))
    for p in groups:
        if (p.get("in") == "header"
                and is_gateway_supplied_header(p.get("name"))
                and p.get("required")):
            p["required"] = False
    return doc


def convert_api(api: dict[str, Any], *,
                auth_demote: AuthDemotePolicy | None = None) -> dict[str, Any]:
    has3 = bool(api.get("components")) or any(
        (m.get("requestBody") is not None) or any(
            isinstance(c, dict) and c.get("content")
            for c in (m.get("responses") or {}).values())
        for p in (api.get("paths") or {}).values()
        for m in p.values() if isinstance(m, dict))

    if has3:
        doc = convert_3_to_2(api)
    else:
        doc = fix_2_doc(api)

    doc = finalize(doc)
    product = api.get("product_short") or ""
    name = api.get("name") or ""
    doc = demote_auth_headers(doc, product, name, auth_demote)
    doc = demote_gateway_supplied_headers(doc)
    doc = _complete_path_params(doc)
    doc = convert_ref(doc, doc)
    # 终端 schema 归一（单一 owner）：替换旧 clean_schema + fix_schema_type
    doc = normalize_doc(doc)
    return cast(dict[str, Any], doc)


def main() -> None:
    import os
    import shutil

    from . import region_paths
    from .doc_compose import compose_doc
    from .metadata_corrections import load_metadata_corrections

    src = region_paths.by_tag_dir()
    out = region_paths.openapi2_dir()
    shutil.rmtree(out, ignore_errors=True)

    corrections = load_metadata_corrections(None)
    total = 0
    stats = {"total": 0, "converted_3": 0, "converted_2": 0}
    for ps_dir in sorted(os.listdir(src)):
        pdir = os.path.join(src, ps_dir)
        if not os.path.isdir(pdir):
            continue
        for fn in sorted(os.listdir(pdir)):
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(pdir, fn), encoding="utf-8") as f:
                data = json.load(f)
            apis = data.get("apis", {})
            converted = {}
            for key, api in apis.items():
                doc = compose_doc(api, product=api.get("product_short") or "",
                                  api=api.get("name") or "",
                                  corrections=corrections)
                converted[key] = doc
                stats["total"] += 1
                if api.get("components"):
                    stats["converted_3"] += 1
                else:
                    stats["converted_2"] += 1
            total += len(converted)
            out_dir = os.path.join(out, ps_dir)
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, fn), "w", encoding="utf-8") as f:
                json.dump({"product_short": data.get("product_short"), "tag": data.get("tag"),
                           "api_count": len(converted), "apis": converted},
                          f, ensure_ascii=False, indent=2)
    logger.info("total: %d %s", total, stats)


if __name__ == "__main__":
    main()
