# Dependency and image scan: findings

- Verdict: `findings` (exit 1)
- Generated: 2026-12-03T15:19:01Z
- Git revision: `747a374c`
- Working tree at scan: dirty
- Daemon storage: overlayfs (io.containerd.snapshotter.v1)
- Scanner: `ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36` (Trivy 0.77.0)
- Severity threshold: HIGH, CRITICAL
- Mode: online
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
| `uv.lock` | lockfile | findings | 22 | `3fe1a9ffef47f69d17de3882af9df98ce5851dcf00fc323634dd7d8a91485171` |
| `package-lock.json` | lockfile | findings | 8 | `2c482e17e07fb3234dde3abf37d4b4f639aba26aac0aa0885d78eff1a99b7762` |
| `frontend/package-lock.json` | lockfile | findings | 25 | `83867323ff3caed31f258cbe931d3c3cc21e33244abeeff214aeb881ccad9e57` |
| `mkobi/app:local` | image | findings | 436 | `sha256:fdc759289612231adc9ce07b99d050ed107ef9447d66ec68c9ca59ce9590c4c3` |
| `mkobi/rq-worker:local` | image | findings | 141 | `sha256:57228ffdc806cd73988f61060b5757b8c924648e90491afd0579822e7d27adf2` |
| `postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` | image | findings | 165 | `sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` |
| `redis@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` | image | findings | 8 | `sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` |
| `mkobi/nginx:local` | image | findings | 80 | `sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1` |

## Image identities

| Reference | Image ID | Repo digests | Digest-pinned |
| --- | --- | --- | --- |
| `mkobi/app:local` | `sha256:fdc759289612231adc9ce07b99d050ed107ef9447d66ec68c9ca59ce9590c4c3` | mkobi/app@sha256:fdc759289612231adc9ce07b99d050ed107ef9447d66ec68c9ca59ce9590c4c3 | False |
| `mkobi/rq-worker:local` | `sha256:57228ffdc806cd73988f61060b5757b8c924648e90491afd0579822e7d27adf2` | mkobi/rq-worker@sha256:57228ffdc806cd73988f61060b5757b8c924648e90491afd0579822e7d27adf2 | False |
| `postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` | `sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` | postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650 | True |
| `redis@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` | `sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` | redis@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499 | True |
| `mkobi/nginx:local` | `sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1` | mkobi/nginx@sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1 | False |

- `mkobi/app:local`: local build: the observed repo digest (when present) repeats the image ID and is not a registry-promoted manifest digest; identity is the image ID at git revision 747a374c (worktree at scan: dirty); this does not satisfy a release handoff based on exact qualified image digests
- `mkobi/rq-worker:local`: local build: the observed repo digest (when present) repeats the image ID and is not a registry-promoted manifest digest; identity is the image ID at git revision 747a374c (worktree at scan: dirty); this does not satisfy a release handoff based on exact qualified image digests
- `mkobi/nginx:local`: local build: the observed repo digest (when present) repeats the image ID and is not a registry-promoted manifest digest; identity is the image ID at git revision 747a374c (worktree at scan: dirty); this does not satisfy a release handoff based on exact qualified image digests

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

### `mkobi/app:local`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| CRITICAL | CVE-2023-45853 | `zlib1g` | 1:1.2.13.dfsg-1 | not fixed | zlib: integer overflow and resultant heap-based buffer overflow in zipOpenNewFileInZip4_6 |
| CRITICAL | CVE-2025-7458 | `libsqlite3-0` | 3.40.1-2+deb12u2 | not fixed | sqlite: SQLite integer overflow |
| CRITICAL | CVE-2026-102268 | `PyJWT` | 2.13.0 | 2.14.0 | pyjwt: PyJWT: Authentication bypass via improper public key validation |
| CRITICAL | CVE-2026-139120 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: kernel: arbitrary code execution via race condition in blk-mq queue initialization |
| CRITICAL | CVE-2026-139281 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: kernel: Firewall bypass via IPv6 fragment header offset truncation |
| CRITICAL | CVE-2026-63374 | `anyio` | 4.13.0 | 4.14.2 | anyio: AnyIO: TLS certificate spoofing via improper internationalized domain name encoding |
| CRITICAL | CVE-2026-85394 | `python-jose` | 3.5.0 | not fixed | jose: python-jose: python-jose through 3.5.0 Algorithm Confusion via DER-encoded Public Key as HMAC Secret |
| CRITICAL | CVE-2026-99083 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: ksmbd: fix heap out-of-bounds write in krb5_authenticate() |
| CRITICAL | CVE-2026-99362 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-3 | kernel: kernel: Out-of-bounds write in nfsd via crafted SEQUENCE compound requests |
| CRITICAL | GHSA-6q48-6c7w-9gw2 | `certifi` | 2026.5.20 | 2026.10.18 | certifi bundles emSign root CAs with compromised intermediate CA keys |
| HIGH | CVE-2013-7445 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: memory exhaustion via crafted Graphics Execution Manager (GEM) objects |
| HIGH | CVE-2019-19449 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: mounting a crafted f2fs filesystem image can lead to slab-out-of-bounds read access in f2fs_build_segment_manager in fs/f2fs/segment.c |
| HIGH | CVE-2019-19814 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: out-of-bounds write in __remove_dirty_segment in fs/f2fs/segment.c |
| HIGH | CVE-2021-3847 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: low-privileged user privileges escalation |
| HIGH | CVE-2021-3864 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: descendant's dumpable setting with certain SUID binaries |
| HIGH | CVE-2023-2953 | `libldap-2.5-0` | 2.5.13+dfsg-5 | not fixed | openldap: null pointer dereference in  ber_memalloc_x  function |
| HIGH | CVE-2023-52452 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: bpf: Fix accesses to uninit stack slots |
| HIGH | CVE-2023-52586 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: drm/msm/dpu: Add mutex lock in control vblank irq |
| HIGH | CVE-2023-52624 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: drm/amd/display: Wake DMCUB before executing GPINT commands |
| HIGH | CVE-2023-52751 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: smb: client: fix use-after-free in smb2_query_info_compound() |
| HIGH | CVE-2023-53218 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: rxrpc: Make it so that a waiting process can be aborted |
| HIGH | CVE-2024-21803 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: bluetooth: use-after-free vulnerability in af_bluetooth.c |
| HIGH | CVE-2024-21963 | `linux-libc-dev` | 6.1.190-1 | not fixed | An out-of-bounds read vulnerability in the IOMMU could allow a malicio ... |
| HIGH | CVE-2024-23342 | `ecdsa` | 0.19.2 | not fixed | python-ecdsa: vulnerable to the Minerva attack |
| HIGH | CVE-2024-26669 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: net/sched: flower: Fix chain template offload |
| HIGH | CVE-2024-26836 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: platform/x86: think-lmi: Fix password opcode ordering for workstations |
| HIGH | CVE-2024-26913 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: drm/amd/display: Fix dcn35 8k30 Underflow/Corruption Issue |
| HIGH | CVE-2024-26914 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: drm/amd/display: fix incorrect mpc_combine array size |
| HIGH | CVE-2024-26944 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: btrfs: zoned: fix use-after-free in do_zone_finish() |
| HIGH | CVE-2024-27022 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: fork: defer linking file vma until vma is fully initialized |
| HIGH | CVE-2024-38570 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: gfs2: Fix potential glock use-after-free on unmount |
| HIGH | CVE-2024-38630 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: watchdog: cpu5wdt.c: Fix use-after-free bug caused by cpu5wdt_trigger |
| HIGH | CVE-2024-41045 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: bpf: Defer work in bpf_timer_cancel_and_free |
| HIGH | CVE-2024-41935 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: f2fs: fix to shrink read extent node in batches |
| HIGH | CVE-2024-42118 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: drm/amd/display: Do not return negative stream id for array |
| HIGH | CVE-2024-42162 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: gve: Account for stopped queues when reading NIC stats |
| HIGH | CVE-2024-44941 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: f2fs: fix to cover read extent cache access with lock |
| HIGH | CVE-2024-44942 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: f2fs: fix to do sanity check on F2FS_INLINE_DATA flag in inode during GC |
| HIGH | CVE-2024-44951 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: serial: sc16is7xx: fix TX fifo corruption |
| HIGH | CVE-2024-46729 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: drm/amd/display: Fix incorrect size calculation for loop |
| HIGH | CVE-2024-46811 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: drm/amd/display: Fix index may exceed array range within fpu_update_bw_bounding_box |
| HIGH | CVE-2024-46813 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: drm/amd/display: Check link_index before accessing dc-&gt;links[] |
| HIGH | CVE-2024-47691 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: f2fs: fix to avoid use-after-free in f2fs_stop_gc_thread() |
| HIGH | CVE-2024-50217 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: btrfs: fix use-after-free of block device file in __btrfs_free_extra_devids() |
| HIGH | CVE-2024-50226 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: cxl/port: Fix use-after-free, permit out-of-order decoder shutdown |
| HIGH | CVE-2024-50282 | `linux-libc-dev` | 6.1.190-1 | not fixed | kernel: drm/amdgpu: add missing size check in amdgpu_debugfs_gprwave_read() |
| HIGH | CVE-2024-53068 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: firmware: arm_scmi: Fix slab-use-after-free in scmi_bus_notifier() |
| HIGH | CVE-2024-53147 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: exfat: fix out-of-bounds access of directory entries |
| HIGH | CVE-2024-53168 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: sunrpc: fix one UAF issue caused by sunrpc kernel tcp socket |
| HIGH | CVE-2024-53179 | `linux-libc-dev` | 6.1.190-1 | 6.1.192-1 | kernel: smb: client: fix use-after-free of signing key |

Showing 50 of 436 findings; see `image-mkobi-app-local.json` for the complete report.

### `mkobi/rq-worker:local`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| CRITICAL | CVE-2023-45853 | `zlib1g` | 1:1.2.13.dfsg-1 | not fixed | zlib: integer overflow and resultant heap-based buffer overflow in zipOpenNewFileInZip4_6 |
| CRITICAL | CVE-2025-7458 | `libsqlite3-0` | 3.40.1-2+deb12u2 | not fixed | sqlite: SQLite integer overflow |
| CRITICAL | CVE-2026-102268 | `PyJWT` | 2.13.0 | 2.14.0 | pyjwt: PyJWT: Authentication bypass via improper public key validation |
| CRITICAL | CVE-2026-13221 | `perl-base` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Incorrect regular expression processing via large regular expressions |
| CRITICAL | CVE-2026-42496 | `perl-base` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl-archive-tar: perl-archive-tar: Path traversal via crafted symlinks allows arbitrary file access |
| CRITICAL | CVE-2026-63374 | `anyio` | 4.13.0 | 4.14.2 | anyio: AnyIO: TLS certificate spoofing via improper internationalized domain name encoding |
| CRITICAL | CVE-2026-8376 | `perl-base` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Heap buffer overflow when compiling regular expressions on 32-bit builds |
| CRITICAL | CVE-2026-85394 | `python-jose` | 3.5.0 | not fixed | jose: python-jose: python-jose through 3.5.0 Algorithm Confusion via DER-encoded Public Key as HMAC Secret |
| CRITICAL | GHSA-6q48-6c7w-9gw2 | `certifi` | 2026.5.20 | 2026.10.18 | certifi bundles emSign root CAs with compromised intermediate CA keys |
| HIGH | CVE-2023-2953 | `libldap-2.5-0` | 2.5.13+dfsg-5 | not fixed | openldap: null pointer dereference in  ber_memalloc_x  function |
| HIGH | CVE-2024-23342 | `ecdsa` | 0.19.2 | not fixed | python-ecdsa: vulnerable to the Minerva attack |
| HIGH | CVE-2025-6020 | `libpam-modules` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-6020 | `libpam-modules-bin` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-6020 | `libpam-runtime` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-6020 | `libpam0g` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-69720 | `libncursesw6` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2025-69720 | `libtinfo6` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2025-69720 | `ncurses-base` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2025-69720 | `ncurses-bin` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2026-102266 | `PyJWT` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Authentication bypass via empty HMAC key acceptance |
| HIGH | CVE-2026-102267 | `PyJWT` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Verification key substitution via unvalidated JWKS redirects |
| HIGH | CVE-2026-102271 | `PyJWT` | 2.13.0 | 2.14.0 | pyjwt: PyJWT: Authentication bypass via acceptance of DER public keys as HMAC secrets |
| HIGH | CVE-2026-102272 | `PyJWT` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Token forgery via improper Unicode byte-order mark handling |
| HIGH | CVE-2026-102273 | `PyJWT` | 2.13.0 | 2.14.0 | pyjwt: pyjwt: Token forgery via acceptance of public JWK containers as HMAC secrets |
| HIGH | CVE-2026-103111 | `libpcre2-8-0` | 10.42-1+deb12u1 | 10.42-1+deb12u2 | pcre2: pcre2: Out-of-bounds write via crafted regular expression |
| HIGH | CVE-2026-107364 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-107364 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-107364 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-107364 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-109518 | `apt` | 2.6.1 | 2.6.2 | apt: apt: Remote code execution via hard link reuse during package download retries |
| HIGH | CVE-2026-109518 | `libapt-pkg6.0` | 2.6.1 | 2.6.2 | apt: apt: Remote code execution via hard link reuse during package download retries |
| HIGH | CVE-2026-112315 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112315 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112315 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112315 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112316 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112316 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112316 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112316 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112317 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112317 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112317 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112317 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112318 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated DoS exploiting dereference of null policy name pointers |
| HIGH | CVE-2026-112318 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated DoS exploiting dereference of null policy name pointers |
| HIGH | CVE-2026-112318 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated DoS exploiting dereference of null policy name pointers |
| HIGH | CVE-2026-112318 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated DoS exploiting dereference of null policy name pointers |
| HIGH | CVE-2026-112319 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory exhaustion DoS via unbounded RPC XDR allocation |
| HIGH | CVE-2026-112319 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory exhaustion DoS via unbounded RPC XDR allocation |
| HIGH | CVE-2026-112319 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory exhaustion DoS via unbounded RPC XDR allocation |

Showing 50 of 141 findings; see `image-mkobi-rq-worker-local.json` for the complete report.

### `postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| CRITICAL | CVE-2023-45853 | `zlib1g` | 1:1.2.13.dfsg-1 | not fixed | zlib: integer overflow and resultant heap-based buffer overflow in zipOpenNewFileInZip4_6 |
| CRITICAL | CVE-2025-68121 | `stdlib` | v1.24.6 | 1.24.13, 1.25.7, 1.26.0-rc.3 | crypto/tls: crypto/tls: Incorrect certificate validation during TLS session resumption |
| CRITICAL | CVE-2025-7458 | `libsqlite3-0` | 3.40.1-2+deb12u2 | not fixed | sqlite: SQLite integer overflow |
| CRITICAL | CVE-2026-13221 | `libperl5.36` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Incorrect regular expression processing via large regular expressions |
| CRITICAL | CVE-2026-13221 | `perl` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Incorrect regular expression processing via large regular expressions |
| CRITICAL | CVE-2026-13221 | `perl-base` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Incorrect regular expression processing via large regular expressions |
| CRITICAL | CVE-2026-13221 | `perl-modules-5.36` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Incorrect regular expression processing via large regular expressions |
| CRITICAL | CVE-2026-42496 | `libperl5.36` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl-archive-tar: perl-archive-tar: Path traversal via crafted symlinks allows arbitrary file access |
| CRITICAL | CVE-2026-42496 | `perl` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl-archive-tar: perl-archive-tar: Path traversal via crafted symlinks allows arbitrary file access |
| CRITICAL | CVE-2026-42496 | `perl-base` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl-archive-tar: perl-archive-tar: Path traversal via crafted symlinks allows arbitrary file access |
| CRITICAL | CVE-2026-42496 | `perl-modules-5.36` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl-archive-tar: perl-archive-tar: Path traversal via crafted symlinks allows arbitrary file access |
| CRITICAL | CVE-2026-6653 | `libxml2` | 2.9.14+dfsg-1.3~deb12u6 | not fixed | libxml2: mingw-libxml2: libxml2: Denial of Service via crafted XML input due to use-after-free |
| CRITICAL | CVE-2026-8376 | `libperl5.36` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Heap buffer overflow when compiling regular expressions on 32-bit builds |
| CRITICAL | CVE-2026-8376 | `perl` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Heap buffer overflow when compiling regular expressions on 32-bit builds |
| CRITICAL | CVE-2026-8376 | `perl-base` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Heap buffer overflow when compiling regular expressions on 32-bit builds |
| CRITICAL | CVE-2026-8376 | `perl-modules-5.36` | 5.36.0-7+deb12u3 | 5.36.0-7+deb12u4 | perl: Perl: Heap buffer overflow when compiling regular expressions on 32-bit builds |
| HIGH | CVE-2023-2953 | `libldap-2.5-0` | 2.5.13+dfsg-5 | not fixed | openldap: null pointer dereference in  ber_memalloc_x  function |
| HIGH | CVE-2025-6020 | `libpam-modules` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-6020 | `libpam-modules-bin` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-6020 | `libpam-runtime` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-6020 | `libpam0g` | 1.5.2-6+deb12u2 | 1.5.2-6+deb12u3 | linux-pam: Linux-pam directory Traversal |
| HIGH | CVE-2025-61726 | `stdlib` | v1.24.6 | 1.24.12, 1.25.6 | golang: net/url: Memory exhaustion in query parameter parsing in net/url |
| HIGH | CVE-2025-61729 | `stdlib` | v1.24.6 | 1.24.11, 1.25.5 | crypto/x509: golang: Denial of Service due to excessive resource consumption via crafted certificate |
| HIGH | CVE-2025-69720 | `libncursesw6` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2025-69720 | `libtinfo6` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2025-69720 | `ncurses-base` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2025-69720 | `ncurses-bin` | 6.4-4 | not fixed | ncurses: ncurses: Buffer overflow vulnerability may lead to arbitrary code execution. |
| HIGH | CVE-2026-103111 | `libpcre2-8-0` | 10.42-1+deb12u1 | 10.42-1+deb12u2 | pcre2: pcre2: Out-of-bounds write via crafted regular expression |
| HIGH | CVE-2026-107364 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-107364 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-107364 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-107364 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: Unauthenticated KDC DoS based on ASN.1 decoder read overrun |
| HIGH | CVE-2026-109518 | `apt` | 2.6.1 | 2.6.2 | apt: apt: Remote code execution via hard link reuse during package download retries |
| HIGH | CVE-2026-109518 | `libapt-pkg6.0` | 2.6.1 | 2.6.2 | apt: apt: Remote code execution via hard link reuse during package download retries |
| HIGH | CVE-2026-111943 | `stdlib` | v1.24.6 | 1.26.10, 1.27.3 | crypto/x509: golang: crypto/x509: Man-in-the-middle attacks via untrusted intermediate certificates |
| HIGH | CVE-2026-112315 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112315 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112315 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112315 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind unauthenticated memory leak DoS in RPCSEC_GSS buffer decode failure |
| HIGH | CVE-2026-112316 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112316 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112316 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112316 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated memory leak DoS in xdr_krb5_tl_data() decode failure |
| HIGH | CVE-2026-112317 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112317 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112317 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112317 | `libkrb5support0` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 KDC unauthenticated memory leak DoS in KDB keytab key decryption error path |
| HIGH | CVE-2026-112318 | `libgssapi-krb5-2` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated DoS exploiting dereference of null policy name pointers |
| HIGH | CVE-2026-112318 | `libk5crypto3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated DoS exploiting dereference of null policy name pointers |
| HIGH | CVE-2026-112318 | `libkrb5-3` | 1.20.1-2+deb12u5 | not fixed | krb5: MIT krb5 kadmind authenticated DoS exploiting dereference of null policy name pointers |

Showing 50 of 165 findings; see `image-postgres-3725f4e2499e.json` for the complete report.

### `redis@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499`

| Severity | Advisory | Package | Installed | Fixed | Title |
| --- | --- | --- | --- | --- | --- |
| HIGH | CVE-2026-107891 | `musl` | 1.2.5-r11 | 1.2.5-r12 | musl: musl: Arbitrary code execution via integer overflow in regcomp |
| HIGH | CVE-2026-107891 | `musl-utils` | 1.2.5-r11 | 1.2.5-r12 | musl: musl: Arbitrary code execution via integer overflow in regcomp |
| HIGH | CVE-2026-140044 | `busybox` | 1.37.0-r14 | 1.37.0-r15 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-140044 | `busybox-binsh` | 1.37.0-r14 | 1.37.0-r15 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-140044 | `ssl_client` | 1.37.0-r14 | 1.37.0-r15 | busybox: BusyBox: Information disclosure via unconfigured HTTP daemon document root |
| HIGH | CVE-2026-84782 | `libcrypto3` | 3.3.7-r1 | 3.3.7-r2 | openssl: compat-openssl: openssl: Information disclosure via DTLS handshake retransmission |
| HIGH | CVE-2026-84782 | `libssl3` | 3.3.7-r1 | 3.3.7-r2 | openssl: compat-openssl: openssl: Information disclosure via DTLS handshake retransmission |
| HIGH | CVE-2026-85091 | `zlib` | 1.3.2-r0 | 1.3.2-r1 | zlib: zlib: Heap buffer overflow in gz_vacate() allows arbitrary code execution |

### `mkobi/nginx:local`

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

Showing 50 of 80 findings; see `image-mkobi-nginx-local.json` for the complete report.
