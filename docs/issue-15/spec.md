# Spec: Issue 15 - inline Content-Type false rejection

## Objective

Remove the local validate_params rejection for inline Content-Type with required=true. The real lane supplies a JSON Content-Type by default, so callers need not provide it. Conversion demotes inline Content-Type to required=false so get_api and validation agree.

## Acceptance Criteria

- The raw Explorer payload from Issue 15 is the independent truth; compose_doc followed by validate_params passes without caller Content-Type when the independently declared required body is present.
- Content-Type, content-type, and mixed casing pass through casefold matching.
- ref-form Content-Type remains dropped during parameter resolution with unchanged semantics.
- Auth required demotion remains governed by the existing policy and pass list.
- Non-supplied required headers and declared query default behavior remain unchanged.
- Targeted and full test suites pass.

## Independent Truth

- Fixture: tests/fixtures/lts_create_access_config_detail.json
- Fixture SHA-256: 068b2daa060e0f16adbf21432bbd936fc644b604ac4b69dfb15937e1c69976ef
- Dispatch snapshot baseline: 972c918e9c3654ab58078c0fc7b99391fd7f6c59 on main, resolved from workspace metadata rather than a later tip.

## Commands

- Targeted: pytest -q tests/test_convert_openapi2.py tests/test_tools_execute.py tests/test_service.py
- Full: pytest -q

## Open Questions

None.

## Boundaries

No per-API metadata corrections. No broad header deletion, broad exception swallowing, validation bypass, or fabricated truth. No signing changes and no real-lane default Content-Type changes.
