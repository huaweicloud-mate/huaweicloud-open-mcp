## Overview

Implement Issue #15: inline Content-Type no longer blocks validate_params, and auth plus gateway-supplied headers share one common source used by conversion and execution.

## Reproduction

Input is the original Explorer payload stored in tests/fixtures/lts_create_access_config_detail.json.

Observed before the fix:

- raw inline Content-Type is required=true
- composed Content-Type remains required=true
- validation rejects with the missing Content-Type header error

Observed after the fix:

- raw inline Content-Type is required=true
- composed Content-Type is required=false
- validation with the independently required body and no caller Content-Type returns None
- validation with body omitted returns the normal required-body error and no Content-Type error

Note: the Spec literal acc-1 call omitted the payload independently required body. The implementation keeps body required and tests both the valid-body pass and the missing-body rejection. See Issue comment 7833226726.

## Changes

- Add src/common/supplied_headers.py as the single auth plus gateway supplied-header list.
- Use the supplied-header union in validate_params with case-insensitive matching.
- Keep ref-form Content-Type dropping unchanged in parameter resolution.
- Demote inline Content-Type to required=false at doc, path, and operation levels.
- Re-export AUTH_HEADER_NAMES from conversion to preserve imports.

## Tests

- pytest targeted suites: 242 passed, 3 skipped
- pytest full suite: 1600 passed, 22 skipped
- ruff check src tests: passed
- mypy src: passed, 67 files
- Test environment: CPython 3.14.9 via uv; socksio 1.0.0 installed locally because the inherited SOCKS proxy otherwise fails the HTTP session tests. No repository dependency or requirements change.

## Regression Review

- Ref-form Content-Type still drops through the existing path and gold tests.
- AuthDemotePolicy, auth demote switch, and pass-list tests still pass.
- Non-supplied required headers still reject.
- Declared query default and denylist tests still pass.
- Real-lane default Content-Type and signing behavior are unchanged.

## Compatibility Case Candidate

Status: pending staging because no staging write channel is available in this runtime.

- Symptom: inline Content-Type required=true causes a valid call to be rejected before network dispatch.
- Category: adapter-layer defect, with secondary validation and display inconsistency.
- Independent truth: original Explorer detail payload in tests/fixtures/lts_create_access_config_detail.json.
- Fix path: validation supplied-header exemption plus inline conversion demotion, both using the common supplied-header list.
- Red lines: no per-API corrections, no broad header deletion, no broad catch, no validation bypass, ref semantics unchanged.
- Source pointers: Issue 15, Issue 9 Spec, src/mcp_openapi/execute.py, src/apie/convert_openapi2.py, src/common/supplied_headers.py.

## Competition Gate

Step 5b found open same-base PR 12 with file-level intersection in src/mcp_openapi/execute.py and tests/test_service.py; the actual line ranges are disjoint. The skill gate returned defer=yes, so this branch is pushed but the PR is intentionally deferred until PR 12 is merged or closed.

## Environment Note

Branch push completed with branch guard fail-open (dependency-not-assembled). Feedback submitted as 45706.
