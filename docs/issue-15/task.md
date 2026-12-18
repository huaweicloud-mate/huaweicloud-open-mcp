# Task List: Issue 15

- [x] Task 1: Add the independent Explorer fixture and reproduction tests.
  - Acceptance: fixture is valid JSON and preserves inline Content-Type required=true.
  - Verify: targeted regression fails before implementation.
  - Files: tests/fixtures/lts_create_access_config_detail.json, tests/test_tools_execute.py, tests/test_convert_openapi2.py

- [x] Task 2: Fix supplied-header validation exemption.
  - Acceptance: Content-Type and content-type pass; other required headers still reject.
  - Verify: pytest -q tests/test_tools_execute.py
  - Files: src/common/supplied_headers.py, src/mcp_openapi/execute.py, tests/test_tools_execute.py

- [x] Task 3: Converge convert paths and inline demotion.
  - Acceptance: ref Content-Type stays dropped; inline Content-Type is required=false; auth policy is unchanged.
  - Verify: pytest -q tests/test_convert_openapi2.py tests/test_service.py
  - Files: src/apie/convert_openapi2.py, tests/test_convert_openapi2.py, tests/test_service.py

- [x] Task 4: Run quality gates and self-review.
  - Acceptance: targeted and full pytest pass; diff contains no unrelated or sensitive content.
  - Verify: pre-PR checks and full suite.
  - Files: all changed files.
