---
id: adr-005-session-lifetime-and-withdrawal
domain: adr
tags:
  - authentication
  - security
  - session-lifetime
  - refresh-tokens
  - token-revocation
  - jwt
  - withdrawal
related:
  - auth-api
  - security-overview
  - adr-004-cookie-refresh-tokens
  - frontend-auth-flow
---

# ADR-005: Session Lifetime and Withdrawal

## Status

Accepted

## Date

2026-12-07

## Context

Refresh rotation had no upper bound. Every successful refresh minted a new refresh token with a
fresh configured lifetime (7 days), so an actively used session could be extended indefinitely, even
though the absolute lifetime of that session family should have been fixed at sign-in.

Withdrawal had a related weakness. The user-wide revocation marker compares a credential against its
`iat` (the token's issuance time). Once refresh re-mints tokens, every rotation advances `iat`, so a
rotation that races a withdrawal can produce a token whose `iat` is newer than the marker. That
token would be admitted even though the family authenticated before the withdrawal. The marker must
be compared against the **authentication time of the family**, not the time of the latest token.

ADR-004 introduced the httpOnly cookie and the rotating refresh token. It deliberately left rotation
semantics and reuse detection out of scope. This ADR fixes the missing lifetime bound and the
comparison input; it does not change the cookie attributes or add reuse detection.

## Decision

### One signed origin, minted by the token factories

Every access token and refresh token carries a signed `session_started_at` claim in **epoch
milliseconds**, the same unit as `iat`. The claim is minted inside `create_access_token` and
`create_refresh_token` and defaults to the issuance time, so hand-built tokens remain valid and no
caller has to thread a timestamp. `iat` remains the issuance time on every token and is never
rewritten to the origin.

### Rotation carries the origin unchanged

`POST /api/v1/auth/refresh` resolves the family origin from the presented token, refuses a
malformed, non-integer or future-dated claim as `INVALID_TOKEN`, and mints both replacement tokens
with that same origin. An access token produced by refresh therefore inherits the family's
authentication time rather than the rotation time.

### Absolute deadline equals the configured refresh lifetime

```text
absolute_deadline = session_started_at + jwt.refresh_token_expire_minutes * 60_000
```

The configured refresh lifetime is the absolute lifetime of the family. Rotation caps all three
artifacts at the deadline:

| Artifact | Cap |
| --- | --- |
| New refresh token `exp` | `min(now + configured refresh lifetime, absolute_deadline)` |
| Cookie `Max-Age` | remaining seconds until `absolute_deadline` (at least one second) |
| Refreshed access token `exp` | `min(now + configured access lifetime, absolute_deadline)` |

The durations therefore shrink with the remaining lifetime. Login is the only place that starts a
new family and writes the full configured lifetime.

### Boundary convention: exclusive at the deadline

A family is usable while `now < absolute_deadline` and is refused once
`now >= absolute_deadline`. One millisecond before the deadline is inside the window; the deadline
instant itself is refused as `401 AUTHENTICATION_FAILED` with detail
`Session lifetime has expired; sign in again`. The minted token `exp` is capped at the same instant,
so a token cannot outlive the deadline.

### Withdrawal compares the origin, with one release of `iat` as fallback

The user-wide revocation marker is compared against the `session_started_at` claim when present and
against the signed `iat` otherwise. A legacy access or refresh token without the claim therefore
keeps its documented behaviour until it expires. A legacy **refresh** token that rotates uses its
signed `iat` as origin **once**; the replacement token carries the new claim. The refresh request
time is never used as an origin, because that would let a legacy token extend the family
indefinitely.

### Transition timeline

There is no flag day. Tokens are self-describing and both readers accept the legacy shape:

1. **Release 1 (this change):** minting adds the claim; readers accept the claim and fall back to
   `iat`. Every legacy access token keeps comparing `iat` until its own short expiry; every legacy
   refresh token rotates once into a token that carries the claim.
2. **One full refresh lifetime after the last old issuer has stopped:** all refresh tokens that
   could have been issued without the claim have expired or rotated. Only then may the `iat`
   fallback be removed and the claim required.

Because the two shapes coexist, a rolling deploy is safe in either direction during that window.

## Consequences

- **Positive:** an activity loop can no longer extend a session indefinitely. A family has one fixed
  upper bound, enforced on the refresh token, the cookie and refreshed access tokens.
- **Positive:** a refresh that races an administrative withdrawal cannot mint a usable access
  credential for the withdrawn family, because the replacement inherits the withdrawn origin.
- **Positive:** one claim and one epoch-millisecond convention serve both lifetime and withdrawal,
  so the two decisions cannot drift.
- **Neutral:** sessions that legitimately run longer than the configured refresh lifetime now
  require a fresh sign-in. Supporting a longer, separately configurable absolute window is a
  product decision and is not part of this ADR.
- **Neutral:** `session_started_at` and `iat` differ on every refreshed token. Code must compare the
  origin; `iat` describes issuance.
- **Negative:** the origin reader uses the application clock. A verifier whose clock is behind the
  issuer can refuse a just-issued token as future-dated; deployments must keep their clocks
  synchronised. The check is strict by design, because accepting a future origin would move every
  descendant's deadline forward.
- **Unchanged:** cookie attributes, `SameSite`/`HttpOnly` policy, reuse detection (still absent) and
  the per-`jti` logout blacklist.

## Related

- [Authentication API](../01-auth/auth-api.md) — login, refresh and logout endpoint contracts
- [Security Overview](../08-security/security-overview.md) — token revocation and cookie security
- [ADR-004: Cookie-Based Refresh Tokens](./adr-004-cookie-refresh-tokens.md) — the rotating refresh cookie this ADR bounds
- [Frontend Auth Flow](../07-frontend/auth-flow.md) — silent refresh and sign-out flow
