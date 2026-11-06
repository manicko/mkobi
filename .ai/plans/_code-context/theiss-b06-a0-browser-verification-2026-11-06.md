---
id: theiss-b06-a0-browser-verification-2026-11-06
domain: code-context
tags: [theiss, authentication, verification]
related: [theiss-b06-a0-cookie-handoff-2026-11-05]
---

# A0 browser cookie verification

The production-mode probe imported `useAuth`, shared logout and `authApi.refreshToken` from the exact source accepted in `83ba630e`. It used native XHR, an isolated same-origin loopback relay, and a disposable MKOBI API with two synthetic viewer accounts. The clean browser hostname started without a refresh cookie. The relay forwarded real `Set-Cookie` headers and compared cookies in memory, exposing only match booleans. [A0 task](../../tasks/THEISS-B06.yaml).

| Case | Observed result |
| --- | --- |
| Ordinary sign-out and replacement sign-in | A's logout carried its Bearer and returned HTTP 200 with the cookie deletion. B's login followed the completed logout, sent no prior refresh cookie, and installed a new cookie. |
| Old refresh held before headers | Upstream returned HTTP 200 with a new cookie. Native XHR observed no headers and aborted. The browser still held A's original cookie until the authenticated logout cleared it. The relay discarded the held refresh after B signed in. |
| Old refresh held after headers | Native XHR observed the real headers and the cookie probe matched the held refresh before cancellation. The authenticated logout carried that cookie and cleared it before B signed in. The relay discarded the held remainder. |
| Old sign-in held before headers | The browser had no cookie while the relay held a successful A sign-in. The old XHR aborted before the replacement sign-in. B's request carried no old cookie and the relay discarded A's held response. |
| Old sign-in held after headers | The cookie probe matched the old A sign-in while its body was held. The old XHR aborted. Local logout had no Bearer for a remote request. B signed in, overwrote the cookie, and the relay discarded the held remainder. |

After every case a fresh document restored B through cookie-backed refresh and profile lookup without a new sign-in. The after-headers probe initially flushed headers without any body bytes. Native XHR did not report headers until release in that run. The successful probe streamed one real upstream byte with the headers and held the remaining body, preserving the upstream response.

These observations cover this browser and one document at a time. A failed or aborted remote logout can leave a cookie that a later document can use to restore the old account. After the run, the relay and API stopped and the two owned test databases were removed. [Cookie ordering handoff](theiss-b06-a0-cookie-handoff-2026-11-05.md).
