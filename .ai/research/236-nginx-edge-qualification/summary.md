# Dependency and image scan: findings

- Verdict: `findings` (exit 1)
- Generated: 2026-12-03T23:03:52Z
- Git revision: `592194d8`
- Working tree at scan: dirty
- Daemon storage: overlayfs (io.containerd.snapshotter.v1)
- Scanner: `ghcr.io/aquasecurity/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36` (Trivy unknown)
- Severity threshold: HIGH, CRITICAL
- Mode: offline
- Baseline policy: exit 1 is a completed scan with findings and does not block adoption; exit 2 is unavailable and is never a clean result.

## Advisory database

- Status: `fresh`
- Version: 2
- Updated at: 2026-12-03T13:06:23.121645681Z
- Next update: 2026-12-04T13:06:23.121645441Z
- Downloaded at: 2026-12-03T14:38:32.798667337Z

## Targets

| Target | Kind | Status | Findings | Identity |
| --- | --- | --- | --- | --- |
| `uv.lock` | lockfile | findings | 22 | `9d77ddada3fe45a65829e05a64cfebc99feedc7962467884ae5c2162651c616b` |
| `package-lock.json` | lockfile | findings | 8 | `4834790f0c73d2837067477844bdfbafc6808bd9574fb9241a12feecffc2f298` |
| `frontend/package-lock.json` | lockfile | findings | 25 | `254fe00fde6851454245b98a869e47333d7739be47270f9650d8a13bb0b6296e` |
| `mkobi/nginx:edge-baseline-1.27.5` | image | findings | 80 | `sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1` |
| `mkobi/nginx:candidate-1.30.8` | image | findings | 13 | `sha256:adc35767432a01cfadd5d0587acb557532f0c30c90ca5a5799c693ab4c4fddc4` |

## Image identities

| Reference | Image ID | Repo digests | Digest-pinned |
| --- | --- | --- | --- |
| `mkobi/nginx:edge-baseline-1.27.5` | `sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1` | mkobi/nginx@sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1 | False |
| `mkobi/nginx:candidate-1.30.8` | `sha256:adc35767432a01cfadd5d0587acb557532f0c30c90ca5a5799c693ab4c4fddc4` | mkobi/nginx@sha256:adc35767432a01cfadd5d0587acb557532f0c30c90ca5a5799c693ab4c4fddc4 | False |

- `mkobi/nginx:edge-baseline-1.27.5`: local build: the observed repo digest (when present) repeats the image ID and is not a registry-promoted manifest digest; identity is the image ID at git revision 592194d8 (worktree at scan: dirty); this does not satisfy a release handoff based on exact qualified image digests
- `mkobi/nginx:candidate-1.30.8`: local build: the observed repo digest (when present) repeats the image ID and is not a registry-promoted manifest digest; identity is the image ID at git revision 592194d8 (worktree at scan: dirty); this does not satisfy a release handoff based on exact qualified image digests

## Development-dependency coverage

| Lockfile | Manifest | Candidate | Detected |
| --- | --- | --- | --- |
| `uv.lock` | `pyproject.toml` | `mypy` | True |
| `package-lock.json` | `package.json` | `@types/js-yaml` | True |
| `frontend/package-lock.json` | `frontend/package.json` | `@eslint/js` | True |

## Findings at or above threshold

### `uv.lock`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| CRITICAL | CVE-2026-102268 | `pyjwt` | 2.13.0 | 2.14.0 | pyjwt: PyJWT: Authentication bypass via improper public key validation |
| CRITICAL | CVE-2026-63374 | `anyio` | 4.13.0 | 4.14.2 | anyio: AnyIO: TLS certificate spoofing via improper internationalized domain name encoding |
| CRITICAL | CVE-2026-85394 | `python-jose` | 3.5.0 | not fixed | jose: python-jose: python-jose through 3.5.0 Algorithm Confusion via DER-encoded Public Key as HMAC Secret |
| CRITICAL | GHSA-6q48-6c7w-9gw2 | `certifi` | 2026.5.20 | 2026.10.18 | certifi bundles emSign root CAs with compromised intermediate CA keys |
| HIGH | CVE-2024-23342 | `ecdsa` | 0.19.2 | not fixed | python-ecdsa: vulnerable to the Minerva attack |
| HIGH | CVE-2026-102266 | `pyjwt` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Authentication bypass via empty HMAC key acceptance |
| HIGH | CVE-2026-102267 | `pyjwt` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Verification key substitution via unvalidated JWKS redirects |
| HIGH | CVE-2026-102271 | `pyjwt` | 2.13.0 | 2.14.0 | pyjwt: PyJWT: Authentication bypass via acceptance of DER public keys as HMAC secrets |
| HIGH | CVE-2026-102272 | `pyjwt` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Token forgery via improper Unicode byte-order mark handling |
| HIGH | CVE-2026-102273 | `pyjwt` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Token forgery via acceptance of public JWK containers as HMAC secrets |
| HIGH | CVE-2026-114605 | `dnspython` | 2.8.0 | 2.9.0 | dnspython: dnspython: Denial of Service via excessive DNS compression pointer traversal |
| HIGH | CVE-2026-119194 | `pyasn1` | 0.6.3 | 0.6.5 | pyasn1: pyasn1: Denial of Service via hash collisions in schemaless decoding |
| HIGH | CVE-2026-119195 | `pyasn1` | 0.6.3 | 0.6.5 | pyasn1: pyasn1: Denial of Service via quadratic processing of fragmented ASN.1 data |
| HIGH | CVE-2026-119196 | `pyasn1` | 0.6.3 | 0.6.5 | pyasn1: pyasn1: Denial of Service via constructed bit string decoding |
| HIGH | CVE-2026-119197 | `pyasn1` | 0.6.3 | 0.6.5 | pyasn1: pyasn1: Denial of Service via quadratic complexity in binary REAL decoding |
| HIGH | CVE-2026-128089 | `dnspython` | 2.8.0 | 2.9.2 | dnspython is a DNS toolkit for Python. Prior to version 2.9.2, the fro ... |
| HIGH | CVE-2026-59884 | `pyasn1` | 0.6.3 | 0.6.4 | python-pyasn1: pyasn1: Denial of Service via crafted BER input |
| HIGH | CVE-2026-59885 | `pyasn1` | 0.6.3 | 0.6.4 | pyasn1: python-pyasn1: pyasn1: Denial of Service via crafted ASN.1 OBJECT IDENTIFIER |
| HIGH | CVE-2026-59886 | `pyasn1` | 0.6.3 | 0.6.4 | pyasn1: pyasn1: Denial of Service via crafted ASN.1 REAL values |
| HIGH | CVE-2026-97687 | `urllib3` | 2.7.0 | 2.8.0 | urllib3: urllib3: Traffic interception via HTTPS proxy TLS configuration override |
| HIGH | CVE-2026-97689 | `urllib3` | 2.7.0 | 2.8.0 | urllib3: urllib3: Denial of Service via unbounded memory allocation in chunk parser |
| HIGH | GHSA-pxh4-856f-4h89 | `pyjwt` | 2.13.0 | 2.14.0 | PyJWT: HS256/384/512 verify accepts empty HMAC key via oct JWK (PyJWK/PyJWKClient) enabling token forgery |

### `package-lock.json`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| HIGH | CVE-2026-102276 | `brace-expansion` | 5.0.6 | 5.0.10, 3.0.7, 2.1.5, 1.1.19 | brace-expansion: brace-expansion: Denial of Service via stack exhaustion from crafted brace patterns |
| HIGH | CVE-2026-102278 | `brace-expansion` | 5.0.6 | 5.0.11, 3.0.8, 2.1.6, 1.1.20 | brace-expansion: brace-expansion: Denial of Service via uncontrolled recursion in nested brace patterns |
| HIGH | CVE-2026-13149 | `brace-expansion` | 5.0.6 | 5.0.7, 1.1.16, 2.1.2 | brace-expansion: Brace-expansion: Denial of Service due to exponential-time complexity |
| HIGH | CVE-2026-14257 | `brace-expansion` | 5.0.6 | 5.0.8, 3.0.3, 2.1.3, 1.1.17 | brace-expansion: Brace-expansion: Denial of Service via memory exhaustion in expand() function |
| HIGH | CVE-2026-59869 | `js-yaml` | 4.1.1 | 3.15.0, 4.3.0 | js-yaml: js-yaml: Denial of Service via crafted YAML documents |
| HIGH | CVE-2026-69152 | `brace-expansion` | 5.0.6 | 1.1.18, 2.1.4, 3.0.6, 5.0.9 | brace-expansion: DoS via unbounded intermediate arrays, bypassing the CVE-2026-14257 mitigation |
| HIGH | CVE-2026-84375 | `js-yaml` | 4.1.1 | 4.3.2, 3.15.2 | js-yaml: js-yaml: Denial of Service vulnerability in YAML parsing |
| HIGH | GHSA-5p4m-2wfm-xmqj | `js-yaml` | 4.1.1 | 4.3.1, 3.15.1 | JS-YAML: Quadratic CPU consumption in !!omap resolution (3.x and 4.x) — CVE-2026-59870 fix not backported |

### `frontend/package-lock.json`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| CRITICAL | CVE-2026-137199 | `cross-spawn` | 7.0.6 | 7.1.0, 6.0.7 | cross-spawn: cross-spawn: Command injection on Windows when spawning batch files |
| CRITICAL | CVE-2026-85061 | `maplibre-gl` | 4.7.1 | 6.4.1, 5.24.1 | MapLibre GL JS: XSS Sanitizer Bypass in DOM.sanitize() via Live NamedNodeMap Removal Skip |
| HIGH | CVE-2026-102276 | `brace-expansion` | 5.0.5 | 5.0.10, 3.0.7, 2.1.5, 1.1.19 | brace-expansion: brace-expansion: Denial of Service via stack exhaustion from crafted brace patterns |
| HIGH | CVE-2026-102278 | `brace-expansion` | 5.0.5 | 5.0.11, 3.0.8, 2.1.6, 1.1.20 | brace-expansion: brace-expansion: Denial of Service via uncontrolled recursion in nested brace patterns |
| HIGH | CVE-2026-104861 | `probe-image-size` | 7.3.0 | 7.4.0 | probe-image-size: probe-image-size: Denial of Service via crafted SVG input |
| HIGH | CVE-2026-109383 | `undici` | 7.25.0 | 6.29.1, 7.30.1, 8.12.2 | undici: undici: Certificate validation bypass via dropped TLS options in Agent |
| HIGH | CVE-2026-109829 | `undici` | 7.25.0 | 7.30.1, 8.12.2 | undici: undici: Cache poisoning and information disclosure via improper cross-origin redirect caching |
| HIGH | CVE-2026-109869 | `undici` | 7.25.0 | 6.29.1, 7.30.1, 8.12.2 | undici: undici: Denial of Service via unhandled stream error on excessive content encodings |
| HIGH | CVE-2026-112942 | `vite` | 8.0.10 | 8.3.3, 8.2.4, 8.1.6, 7.3.7, 6.4.4 | launch-editor: launch-editor: Command injection via improper file path validation |
| HIGH | CVE-2026-12151 | `undici` | 7.25.0 | 6.27.0, 7.28.0, 8.5.0 | undici: undici: Denial of Service due to unbounded memory growth via WebSocket frames |
| HIGH | CVE-2026-13149 | `brace-expansion` | 5.0.5 | 5.0.7, 1.1.16, 2.1.2 | brace-expansion: Brace-expansion: Denial of Service due to exponential-time complexity |
| HIGH | CVE-2026-13697 | `undici` | 7.25.0 | 7.29.0, 8.9.0 | undici: undici: Information disclosure and Denial of Service via malformed Cache-Control directives |
| HIGH | CVE-2026-14257 | `brace-expansion` | 5.0.5 | 5.0.8, 3.0.3, 2.1.3, 1.1.17 | brace-expansion: Brace-expansion: Denial of Service via memory exhaustion in expand() function |
| HIGH | CVE-2026-19534 | `undici` | 7.25.0 | 6.28.1, 7.29.1, 8.10.2 | undici: undici: Denial of Service via unrequested WebSocket subprotocol |
| HIGH | CVE-2026-67213 | `nanoid` | 3.3.12 | 3.3.18, 5.1.6 | nanoid: nanoid: Denial of Service via infinite loop in random ID generation |
| HIGH | CVE-2026-67214 | `nanoid` | 3.3.12 | 3.3.16, 5.1.16 | nanoid: nanoid: Denial of Service via negative size input in non-secure module functions |
| HIGH | CVE-2026-6734 | `undici` | 7.25.0 | 7.28.0, 8.2.0 | undici: undici: Information disclosure and data integrity issues due to incorrect Socks5ProxyAgent connection routing |
| HIGH | CVE-2026-69152 | `brace-expansion` | 5.0.5 | 1.1.18, 2.1.4, 3.0.6, 5.0.9 | brace-expansion: DoS via unbounded intermediate arrays, bypassing the CVE-2026-14257 mitigation |
| HIGH | CVE-2026-73088 | `browserslist` | 4.28.2 | 4.28.7 | browserslist: Browserslist: Prototype pollution leading to denial of service |
| HIGH | CVE-2026-73089 | `browserslist` | 4.28.2 | 4.28.7 | browserslist: Browserslist: Denial of Service via unbounded memory growth from distinct query results |
| HIGH | CVE-2026-73646 | `postcss` | 8.5.14 | 8.5.18 | postcss: PostCSS: Information disclosure via path traversal in source map auto-loading |
| HIGH | CVE-2026-84961 | `undici` | 7.25.0 | 7.29.1, 8.10.2 | undici: undici: TLS certificate validation bypass in BalancedPool via dropped connect options |
| HIGH | CVE-2026-87018 | `undici` | 7.25.0 | 6.29.1, 7.30.1, 8.12.2 | undici: undici: Denial of Service via TLS renegotiation with mismatched certificate |
| HIGH | CVE-2026-93749 | `source-map-js` | 1.2.1 | 1.2.2 | source-map-js: source-map-js: Denial of Service via malformed indexed source maps |
| HIGH | CVE-2026-9697 | `undici` | 7.25.0 | 7.28.0, 8.5.0 | undici: undici: Man-in-the-Middle attack via ignored TLS options with SOCKS5 proxy |

### `mkobi/nginx:edge-baseline-1.27.5`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| CRITICAL | CVE-2026-111497 | `brotli-libs` | 1.1.0-r2 | 1.1.1-r0 | brotli: Out-of-Bounds Write in Google Brotli Decoder |
| CRITICAL | CVE-2026-31789 | `libcrypto3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Heap buffer overflow on 32-bit systems from large X.509 certificate processing |
| CRITICAL | CVE-2026-31789 | `libssl3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Heap buffer overflow on 32-bit systems from large X.509 certificate processing |
| HIGH | CVE-2025-15467 | `libcrypto3` | 3.3.3-r0 | 3.3.6-r0 | openssl: OpenSSL: Remote code execution or Denial of Service via oversized Initialization Vector in CMS parsing |
| HIGH | CVE-2025-15467 | `libssl3` | 3.3.3-r0 | 3.3.6-r0 | openssl: OpenSSL: Remote code execution or Denial of Service via oversized Initialization Vector in CMS parsing |
| HIGH | CVE-2025-32414 | `libxml2` | 2.13.4-r5 | 2.13.4-r6 | libxml2: Out-of-Bounds Read in libxml2 |
| HIGH | CVE-2025-32415 | `libxml2` | 2.13.4-r5 | 2.13.4-r6 | libxml2: Out-of-bounds Read in xmlSchemaIDCFillNodeTables |
| HIGH | CVE-2025-49794 | `libxml2` | 2.13.4-r5 | 2.13.9-r0 | libxml: Heap use after free (UAF) leads to Denial of service (DoS) |
| HIGH | CVE-2025-49795 | `libxml2` | 2.13.4-r5 | 2.13.9-r0 | libxml: Null pointer dereference leads to Denial of service (DoS) |
| HIGH | CVE-2025-49796 | `libxml2` | 2.13.4-r5 | 2.13.9-r0 | libxml: Type confusion leads to Denial of service (DoS) |
| HIGH | CVE-2025-59375 | `libexpat` | 2.7.0-r0 | 2.7.2-r0 | firefox: thunderbird: expat: libexpat in Expat allows attackers to trigger large dynamic memory allocations via a small document that is submitted for parsing |
| HIGH | CVE-2025-64720 | `libpng` | 1.6.47-r0 | 1.6.53-r0 | libpng: LIBPNG buffer overflow |
| HIGH | CVE-2025-65018 | `libpng` | 1.6.47-r0 | 1.6.53-r0 | libpng: LIBPNG heap buffer overflow |
| HIGH | CVE-2025-66293 | `libpng` | 1.6.47-r0 | 1.6.53-r0 | libpng: LIBPNG out-of-bounds read in png_image_read_composite |
| HIGH | CVE-2025-69421 | `libcrypto3` | 3.3.3-r0 | 3.3.6-r0 | openssl: OpenSSL: Denial of Service via malformed PKCS#12 file processing |
| HIGH | CVE-2025-69421 | `libssl3` | 3.3.3-r0 | 3.3.6-r0 | openssl: OpenSSL: Denial of Service via malformed PKCS#12 file processing |
| HIGH | CVE-2026-103111 | `pcre2` | 10.43-r0 | 10.43-r1 | pcre2: pcre2: Out-of-bounds write via crafted regular expression |
| HIGH | CVE-2026-107891 | `musl` | 1.2.5-r9 | 1.2.5-r12 | musl: musl: Arbitrary code execution via integer overflow in regcomp |
| HIGH | CVE-2026-107891 | `musl-utils` | 1.2.5-r9 | 1.2.5-r12 | musl: musl: Arbitrary code execution via integer overflow in regcomp |
| HIGH | CVE-2026-113351 | `libexpat` | 2.7.0-r0 | 2.10.0-r0 | expat: expat: Denial of Service via improper memory tracking in XML_ParserReset |
| HIGH | CVE-2026-115506 | `libexpat` | 2.7.0-r0 | 2.10.0-r0 | expat: expat: Denial of Service via delayed entity amplification detection |
| HIGH | CVE-2026-117610 | `libexpat` | 2.7.0-r0 | 2.10.0-r0 | expat: expat: Denial of Service via NULL pointer dereference in external entity parsing |
| HIGH | CVE-2026-118370 | `libexpat` | 2.7.0-r0 | 2.10.0-r0 | expat: expat: Denial of Service via integer overflow during XML attribute parsing |
| HIGH | CVE-2026-11979 | `libxml2` | 2.13.4-r5 | 2.13.9-r2 | libxml2: libxml2: Arbitrary code execution in xmlcatalog utility via buffer overflow |
| HIGH | CVE-2026-125350 | `libxslt` | 1.1.42-r2 | 1.1.42-r3 | chromium-browser: Use after free in XML |
| HIGH | CVE-2026-140044 | `busybox` | 1.37.0-r12 | 1.37.0-r15 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-140044 | `busybox-binsh` | 1.37.0-r12 | 1.37.0-r15 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-140044 | `ssl_client` | 1.37.0-r12 | 1.37.0-r15 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-22184 | `zlib` | 1.3.1-r2 | 1.3.2-r0 | zlib: zlib: Arbitrary code execution via buffer overflow in untgz utility |
| HIGH | CVE-2026-22695 | `libpng` | 1.6.47-r0 | 1.6.54-r0 | libpng: libpng: Denial of service and information disclosure via heap buffer over-read in png_image_finish_read |
| HIGH | CVE-2026-22801 | `libpng` | 1.6.47-r0 | 1.6.54-r0 | libpng: libpng: Information disclosure and denial of service via integer truncation in simplified write API |
| HIGH | CVE-2026-25210 | `libexpat` | 2.7.0-r0 | 2.7.4-r0 | libexpat: libexpat: Information disclosure and data integrity issues due to integer overflow in buffer reallocation |
| HIGH | CVE-2026-25646 | `libpng` | 1.6.47-r0 | 1.6.55-r0 | libpng: LIBPNG has a heap buffer overflow in png_set_quantize |
| HIGH | CVE-2026-27135 | `nghttp2-libs` | 1.64.0-r0 | 1.68.1 | nghttp2: nghttp2: Denial of Service via malformed HTTP/2 frames after session termination |
| HIGH | CVE-2026-28387 | `libcrypto3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Arbitrary code execution due to use-after-free in DANE TLSA authentication |
| HIGH | CVE-2026-28387 | `libssl3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Arbitrary code execution due to use-after-free in DANE TLSA authentication |
| HIGH | CVE-2026-28388 | `libcrypto3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Denial of Service due to NULL pointer dereference in delta CRL processing |
| HIGH | CVE-2026-28388 | `libssl3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Denial of Service due to NULL pointer dereference in delta CRL processing |
| HIGH | CVE-2026-28389 | `libcrypto3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Denial of Service vulnerability in CMS processing |
| HIGH | CVE-2026-28389 | `libssl3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Denial of Service vulnerability in CMS processing |
| HIGH | CVE-2026-28390 | `libcrypto3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Denial of Service due to NULL pointer dereference in CMS EnvelopedData processing |
| HIGH | CVE-2026-28390 | `libssl3` | 3.3.3-r0 | 3.3.7-r0 | openssl: OpenSSL: Denial of Service due to NULL pointer dereference in CMS EnvelopedData processing |
| HIGH | CVE-2026-33630 | `c-ares` | 1.34.5-r0 | 1.34.8-r0 | c-ares: c-ares: Use-after-free / double-free in query-completion handling |
| HIGH | CVE-2026-40200 | `musl` | 1.2.5-r9 | 1.2.5-r11 | musl: musl libc: Arbitrary code execution and denial of service via stack-based memory corruption in qsort |
| HIGH | CVE-2026-40200 | `musl-utils` | 1.2.5-r9 | 1.2.5-r11 | musl: musl libc: Arbitrary code execution and denial of service via stack-based memory corruption in qsort |
| HIGH | CVE-2026-45186 | `libexpat` | 2.7.0-r0 | 2.8.1-r0 | libexpat: denial of service via crafted XML input |
| HIGH | CVE-2026-45447 | `libcrypto3` | 3.3.3-r0 | 3.3.7-r1 | openssl: Heap Use-After-Free in OpenSSL PKCS7_verify() |
| HIGH | CVE-2026-45447 | `libssl3` | 3.3.3-r0 | 3.3.7-r1 | openssl: Heap Use-After-Free in OpenSSL PKCS7_verify() |
| HIGH | CVE-2026-4775 | `tiff` | 4.7.0-r0 | 4.7.2-r0 | libtiff: libtiff: Arbitrary code execution or denial of service via signed integer overflow in TIFF file processing |
| HIGH | CVE-2026-5773 | `curl` | 8.12.1-r1 | 8.14.1-r3 | curl: libcurl: Wrong file transfer due to incorrect SMB connection reuse |

Showing 50 of 80 findings; see `image-mkobi-nginx-edge-baseline-1-27-5.json` for the complete report.

### `mkobi/nginx:candidate-1.30.8`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| HIGH | CVE-2026-107494 | `libcrypto3` | 3.5.9-r1 | 3.5.10-r0 | openssl: OpenSSL: Denial of Service via unbounded QUIC frame queueing |
| HIGH | CVE-2026-107494 | `libssl3` | 3.5.9-r1 | 3.5.10-r0 | openssl: OpenSSL: Denial of Service via unbounded QUIC frame queueing |
| HIGH | CVE-2026-11979 | `libxml2` | 2.13.9-r3 | 2.13.9-r5 | libxml2: libxml2: Arbitrary code execution in xmlcatalog utility via buffer overflow |
| HIGH | CVE-2026-124709 | `libcrypto3` | 3.5.9-r1 | 3.5.9-r2 | openssl: openssl: Denial of Service via memory leak in QUIC stream handling |
| HIGH | CVE-2026-124709 | `libssl3` | 3.5.9-r1 | 3.5.9-r2 | openssl: openssl: Denial of Service via memory leak in QUIC stream handling |
| HIGH | CVE-2026-140044 | `busybox` | 1.37.0-r31 | 1.37.0-r32 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-140044 | `busybox-binsh` | 1.37.0-r31 | 1.37.0-r32 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-140044 | `ssl_client` | 1.37.0-r31 | 1.37.0-r32 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-86138 | `libxml2` | 2.13.9-r3 | 2.13.9-r4 | libxml2: libxml2: Arbitrary code execution via heap-based buffer overflow |
| HIGH | CVE-2026-86139 | `libxml2` | 2.13.9-r3 | 2.13.9-r4 | libxml2: libxml2: Integer overflow in xmlURIEscapeStr may lead to arbitrary code execution |
| HIGH | CVE-2026-86140 | `libxml2` | 2.13.9-r3 | 2.13.9-r4 | libxml2: libxml2: Arbitrary code execution via stack-based buffer overflow in xmlSnprintfElements |
| HIGH | CVE-2026-86142 | `libxml2` | 2.13.9-r3 | 2.13.9-r4 | libxml2: libxml2: Heap-based buffer overflow in xmlXPtrEval due to xpointer length saturation |
| HIGH | CVE-2026-86143 | `libxml2` | 2.13.9-r3 | 2.13.9-r4 | libxml2: libxml2: Data integrity issues due to integer overflow in write callbacks |
