# 07 External boundary remediation plan

## Source and coverage

Source [07 External boundary validated findings](../../../audit/99-validation/07-external-boundary-validated-findings.md).

| Finding | Disposition and scope |
| --- | --- |
| EXT-011 | Fix here. Redis admission must make one atomic decision for both limiter implementations. |
| EXT-012 | Fix here with EXT-011. Set one expiry per fixed window and derive the retry delay from that deadline. |
| EXT-013 | Fix here. Bound the selected request bodies before application parsing and retain downstream validation. |
| EXT-014 | Fix here. Remove six stale runtime declarations and preserve the test dependencies. This implements the carryover recorded as HO-7. |
| EXT-015 | [Plan 08](../quality-verification/08-code-quality-remediation-plan.md) owns explicit per-model policies for write request envelopes. It may start independently of this plan. |
| VAL-07-006 | Resolved in this handoff. Plan 08 adopts EXT-015 under its original ID, with this row preserving provenance. |
| VAL-07-007 | [Plan 01](../deployment-runtime/01-process-architecture-remediation-plan.md) owns template/taxonomy links, zone policy, and the anchor path base before the next audit cycle. |
| VAL-07-008 | Deferred to the audit owner if the underlying phase report is reused as executable evidence. Replace synthetic output with original output and exit status or mark it static, and scope the namespace claim to the scan or expand the scan. The remediation depends on the validated anchors and fresh acceptance checks. |
| VAL-07-009 | Fix here with EXT-013. Update the inaccurate source comment in `src/mkobi/models/data.py` and its matching documentation when the admission behavior changes. |

## Decision and rationale

The synchronous and asynchronous implementations in `src/mkobi/core/security.py` split admission across separate Redis operations and refresh the deadline after every allowed request. Use one shared Redis server-side operation, called by the two adapters, to read the bucket state, enforce the configured limit, increment an allowed request, and establish expiry on creation. Return the decision and remaining window from that same operation. The centralized operation adds a small Redis-specific surface and keeps the two adapters aligned. Retain key namespaces, limits, identifier policy, allowed/refused tuple shape, response mappings and the per-caller fail-open or fail-closed behavior. Existing counters should age out at their existing deadlines. Give any legacy counter without an expiry a bounded lifetime in the same operation while retaining its count.

Application inspection confirms the client-error size check is a FastAPI dependency and the form login uses a separate body parser. Add one scoped pure ASGI admission middleware registered in `create_app`, with an explicit method/path table for client errors, JSON login, form login, and registration request. Use the existing 256 KiB telemetry ceiling and a separate 256 KiB auth-envelope ceiling for initial rollout, both expressed as typed limits. Within this scope check a declared size early and bound actual bytes independently; deliver the accepted body through the existing parser only once the receive-side gate has approved it. Keep the middleware inside the established CORS and security-header layers and render 413 through the shared RFC 9457 response builder. Exact route scoping protects authenticated and managed upload limits and avoids content-type dispatch gaps. Keep the upload-related nginx ceiling and managed admission route intact. At the DTO level, use the auth-envelope ceiling as a UTF-8 byte bound for submitted current passwords in JSON and form verification. Match that bound in the authenticated change-password DTO for the current field. Keep bcrypt verification and the distinct new-password policy for existing account compatibility.

## Implementation sequence

1. Update `RateLimiter` and `AsyncRateLimiter` in `src/mkobi/core/security.py` together. Keep expiry, increment and decisions in one operation. Exercise existing limit call sites including auth, telemetry and both upload namespaces. Coordinate with [plan 09](../quality-verification/09-test-coverage-remediation-plan.md) on shared test Redis expiration; plan 07 owns the product limiter regressions and plan 09 owns reusable fixture semantics. [Plan 15](../identity-access/15-security-baseline-remediation-plan.md) can enroll change-password against the final interface without creating a separate limiter. [Plan 04](../identity-access/04-authentication-remediation-plan.md) owns session-specific Redis failure responses.
2. Add the body admission middleware and central error rendering in `src/mkobi/core/` and `src/mkobi/app.py`, using the actual mounted API prefix and testing router aliases if supported. Share route dispatch and problem-response machinery with [plan 10](../deployment-runtime/10-production-ops-remediation-plan.md). That plan owns streaming multipart limits and parser slots. The small auth and telemetry envelope can ship independently. Remove `enforce_declared_content_length` from `src/mkobi/api/routes/client_errors.py` once the new guard covers its route. Keep client error value truncation and existing handler rate limiting. Update request DTOs in `models/auth.py` and, where relevant, the form-login credential extraction. Update `models/data.py` and `docs/08-security/client-error-reporting.md` to describe early byte admission and later field-value validation. Roll out after the limiter so both boundary controls have distinct acceptance evidence.
3. In parallel, remove direct runtime entries for `httpx`, `requests`, `asgiref`, `pyjwt`, `plotly`, and `tenacity` in `pyproject.toml`. Add `httpx` to the dev group, retain `python-jose`, regenerate `uv.lock`, and confirm the dev `testcontainers`/Docker dependency still supplies `requests`. Keep dependency inventory and production build verification with this change. Coordinate lock changes with plan 10 if they land in the same window.

## Acceptance criteria

- A bounded integration test against the project's isolated test Redis deliberately starts concurrent limit decisions and observes exactly the configured number of allowed decisions. Exercise both adapters, a surviving existing bucket, and refusal with a positive retry delay. Under continuing traffic the original window expires and the next allowed decision starts a fresh one. Prove expiry is retained for existing keys and rollback needs no Redis reset.
- Regression tests cover the documented fail-open and fail-closed outcomes, unchanged caller key scopes, and status/header contracts. An outage produces the configured behavior without extending a successful window.
- A finite ASGI test fixture checks the selected routes with both a declared body size and a sequence of receive messages. Over-limit requests get one RFC 9457 413: the declared-size arm is refused before parsing, while the streamed (undeclared-length) arm enters the route and is aborted mid-read by the bounded reader (`RequestBodyAdmissionMiddleware`; `tests/test_request_body_admission.py`). [Corrected 2026-12-08 under task 300 / plan 87: the original "the parser/handler is never entered" held only for the declared-size arm, so the criterion asserted behaviour the streamed arm does not have.] In-limit JSON and form payloads retain their existing validation and endpoint behavior. Cover a malformed in-limit body, disconnect handling, and unchanged telemetry field truncation. Check uploads and managed admission continue using their own limits.
- On a frozen production install the direct dependency inventory excludes the six entries, the startup dependency gate and smoke test pass, and the dependency scan reports the actual remaining runtime graph. On a frozen dev install the HTTP-client tests and testcontainer imports still run.

## Open decisions

None.
