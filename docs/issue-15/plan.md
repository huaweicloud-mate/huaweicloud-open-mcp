# Implementation Plan: Issue 15

## Overview

Create one common list for auth and gateway-supplied headers, then consume it in conversion and validation. Delivery stays in two logical commits: first close the validate rejection, then converge list ownership and inline Content-Type display semantics.

## Architecture Decisions

- Add src/common/supplied_headers.py so apie and mcp_openapi depend downward without cycles.
- Keep ref-form Content-Type dropping in parameter resolution. Inline form is only demoted to required=false, not deleted.
- Keep auth demotion policy unchanged. Gateway header demotion is independent of the auth demote switch.

## Task List

### Phase 1: Reproduce and fix validation

- Add the original Explorer fixture and failing compose/validate regression tests.
- Exempt the supplied-header union in validate_params with casefold matching.

### Checkpoint: Validation

- The LTS regression fails before the fix and passes after it.
- Existing non-supplied header rejection stays green.

### Phase 2: Converge supplied-header truth

- Add the common supplied-header module and re-export auth names from convert.
- Route ref dropping and inline gateway demotion through the shared names.
- Route execute validation exemption through the shared union.

### Checkpoint: Compatibility

- Service auth-demote and cache tests stay green.
- Targeted and full suites pass.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Ref Content-Type semantics drift | High | Keep the ref branch as a None return and retain existing gold tests |
| Auth demote settings broaden | High | Leave the auth policy path untouched and add regression checks |
| Inline Content-Type remains required in display | Medium | Demote all parameter levels and verify service output |

## Open Questions

None.
