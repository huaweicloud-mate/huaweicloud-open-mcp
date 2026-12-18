## 概述

实现 Issue #15：消除 inline 形 `Content-Type`（`required=true`）导致的 `validate_params` 本地误拒，并按 #9 方案将认证头与网关供给头收敛为单一真值源（`src/common/supplied_headers.py`），convert 与 execute 同源消费；get_api 展示与 validate 校验口径一致。

## 复现命令与期望/实际对比

独立真值：`tests/fixtures/lts_create_access_config_detail.json`（SHA-256 `068b2daa060e0f16adbf21432bbd936fc644b604ac4b69dfb15937e1c69976ef`），取自原始 API Explorer detail 载荷：`https://apiexplorer.cn-north-4.myhuaweicloud.com/v3/apis/detail?productshort=LTS&name=CreateAccessConfig&region_id=cn-north-4`。

复现命令（仓库根执行）：

```bash
PYTHONPATH=src:. python3 - <<'PY'
import copy, json
from apie.doc_compose import compose_doc
from apie.metadata_corrections import MetadataCorrections
from apie.api_location import ApiLocation
from mcp_openapi import execute

raw = json.load(open("tests/fixtures/lts_create_access_config_detail.json"))
op = raw["paths"]["/v3/{project_id}/lts/access-config"]["post"]
raw_ct = next(p for p in op["parameters"] if p["name"] == "Content-Type")
print("raw required:", raw_ct["required"])

doc = compose_doc(raw, product="LTS", api="CreateAccessConfig",
                  auth_demote=None, corrections=MetadataCorrections.empty())
loc = ApiLocation.find(doc, "CreateAccessConfig")
composed_ct = next(p for p in loc.op["parameters"] if p["name"] == "Content-Type")
print("composed required:", composed_ct["required"])

body = copy.deepcopy(loc.op["x-request-examples-2"])
d = body["access_config_detail"]
d["stdout"] = False
d["stderr"] = False
body["binary_collect"] = False
body["log_split"] = False
print("valid body no CT:", execute.validate_params(
    loc.doc, loc.path, loc.op, {"project_id": "p", "body": body}, None))
print("project_id only:", execute.validate_params(
    loc.doc, loc.path, loc.op, {"project_id": "p"}, None))
PY
```

修复前实际 → 修复后期望/实际：

| 步骤 | 修复前实际 | 期望 / 修复后实际 |
| --- | --- | --- |
| 原始 Explorer inline `Content-Type` | `required=True` | `required=True`（原始真值不改） |
| `compose_doc` 后 `Content-Type` | `required=True` | `required=False`（仅降级不删除，展示与校验同源） |
| 携带合法 body、不传 `Content-Type` | `缺少必填 header 参数 Content-Type（get_api 可查参数定义）` | `None`（validate 放行） |
| 仅传 `project_id` | 误报缺少 `Content-Type` | `缺少必填 body 参数（get_api 可查请求体定义）`，不再出现 Content-Type 错误 |

说明：Spec 字面 acc-1 仅传 `project_id` 时原始载荷同时声明 `CreateAccessConfigRequestBody` 为 required；按 Issue 评论 7833226726 的验收口径校正，保留既有 body 必填门禁，不为了字面调用放宽校验。回归同时覆盖有合法 body 放行与缺 body 正确拒绝两条断言。

## 改动

- 新增 `src/common/supplied_headers.py`：认证头与网关供给头（`content-type`）的 canonical casefold 唯一清单及大小写不敏感匹配 helper。
- `src/mcp_openapi/execute.py`：`validate_params` header 豁免改用 `SUPPLIED_HEADER_NAMES` 并集（auth + gateway-supplied），覆盖 `Content-Type`/`content-type`/混合大小写。
- `src/apie/convert_openapi2.py`：ref 形参数解析仍按历史语义丢网关供给头（行为逐字节不变）；新增 inline 形网关供给头在 doc-global / path / operation 三处 required 降级为 false，独立于 `AuthDemotePolicy`；再导出 `AUTH_HEADER_NAMES` 防导入断裂。
- 测试与 fixture：`tests/fixtures/lts_create_access_config_detail.json`、`tests/test_convert_openapi2.py`、`tests/test_tools_execute.py`、`tests/test_service.py`。
- 文档：`docs/issue-15/spec.md`、`plan.md`、`task.md`、`pr-body.md`。

## 测试

测试环境留痕：解释器 `CPython 3.12.13`（`python3 -V`）；本运行环境 `uv sync` 下载超时，沿用系统 pytest 并把缺失三方依赖装到临时目录 `/tmp/opencode/pydeps`（`jsonpath-ng 1.7.0`、`tantivy 0.26.0`、`datafusion`、`sqlparse`、`ruff`、`mypy`、`mcp 2.0.0` 对齐 `uv.lock`），来源华为云 PyPI 镜像；**未修改仓库依赖或 requirements**。未跑项：e2e 默认跳过（22 skipped）。

实际命令与结果：

- 定向：`PYTHONPATH=/tmp/opencode/pydeps:src:. python3 -m pytest -q tests/test_convert_openapi2.py tests/test_tools_execute.py tests/test_service.py` → `242 passed, 3 skipped`
- 全量：`PYTHONPATH=/tmp/opencode/pydeps:src:. python3 -m pytest -q` → `1600 passed, 22 skipped`
- Lint：`ruff check src tests` → `All checks passed!`
- 类型：`PYTHONPATH=/tmp/opencode/pydeps:src python3 -m mypy src` → `Success: no issues found in 67 source files`

## 回归与防误修核对

- ref 形 `Content-Type` 丢弃语义保持不变（既有 gold 测试与新增矩阵覆盖大小写变体）。
- `AuthDemotePolicy` 与 `--auth-demote off` / 豁免名单语义不变；inline CT 降级独立于认证头开关。
- 非网关供给 required header（如 `X-Keep`）仍正常拒绝；声明式 query default 与 `_FILL_DENYLIST` 未改动。
- 未逐 API 写 `configs/metadata-corrections.json`；未泛化删除 header；未加宽 catch；未绕过校验；未改签名算法或 real lane 默认 Content-Type。
- 提交卫生：`git status --porcelain` 仅平台元数据未跟踪目录（未提交）；增量敏感扫描（应急 grep 口径，因当前技能目录未带 `coding-cli/scripts/pre_pr_sensitive_scan.py`）0 命中；本次改动文件均可在 Issue #15 / Spec 中找到出处。

## 兼容案例卡候选（待落 staging，acc-2）

当前 runtime 无 OpenViking 经验区 staging 写通道，标记「待落 staging」；可核对候选与落库指令如下（PR 合并/通道可用后将下方 JSON 以兼容案例卡写入 staging，来源指向本 Issue/PR/commit）：

- 来源指针：Issue #15；Spec 评论 7832996217 + 验收校正 7833226726；fixture `tests/fixtures/lts_create_access_config_detail.json`（sha256 同上）；实现 commit `2ec1562`；回归测试 `tests/test_convert_openapi2.py`、`tests/test_tools_execute.py`、`tests/test_service.py`。
- staging 落库指令：`openviking experience add --section compatibility --source issue:#15 --payload <下方 JSON>`（若平台提供等价 API/CLI，以本指针内容为准）。

```json
{
  "status": "pending-staging",
  "symptom": "inline Content-Type required=true 导致合法调用在触网前被 validate_params 误拒",
  "category": "adapter_layer_defect",
  "secondary_category": "validation_slack_display_inconsistency",
  "independent_truth": "原始 API Explorer detail 载荷 tests/fixtures/lts_create_access_config_detail.json (sha256 068b2daa060e0f16adbf21432bbd936fc644b604ac4b69dfb15937e1c69976ef)",
  "fix_path": "auth+gateway-supplied 共享清单；validate 豁免并集；convert inline CT required 降级，ref 形丢弃语义不变",
  "red_lines": ["no per-API metadata corrections", "no broad header deletion", "no broad catch", "no validation bypass", "ref semantics unchanged"],
  "source_pointers": ["Issue #15", "comment 7832996217", "comment 7833226726", "src/common/supplied_headers.py", "src/apie/convert_openapi2.py", "src/mcp_openapi/execute.py", "tests/fixtures/lts_create_access_config_detail.json"]
}
```

## 竞争门禁

- Step 5b 在途 open PR 全量扫描：`>>> 在途 PR 扫描：pages=1 per_page=100 total_open=1 same_base(main)=1`
- 同基线候选仅 PR #14（feat/issue-13，open），其变更文件仅 `src/safety/policy_store.py`，与本次改动文件无交集；PR #12 已 closed（未合入）。
- 复核结论：`>>> 竞争复核结论：candidates=1 same_seg=0 exempt=0 dropped=0 unresolved=0 defer=no`（脚本 `step5b_competing_review.py` 在当前技能目录缺失，按 pull files 人工核对；无同段竞争）。

## 环境说明

- 交付分支 `feat/issue-15`，基线/main@`972c918e9c3654ab58078c0fc7b99391fd7f6c59`（派发快照锁定基线，不采用后续实时 tip）。
- 历史推送曾遇到 branch guard fail-open（dependency-not-assembled），已按流程上报 feedback #45706；本次推送按实际 stderr 结果留痕。