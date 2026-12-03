# 207 · JavaScript / TypeScript and the two npm workspaces — evidence matrix

Read-only research slice. No repository file was modified, no package installed into the repository
tree, no build written into the repository. All experiments ran in throw-away copies under
`C:\Users\Om\AppData\Local\Temp\opencode\207-lock\`.

| Item | Value |
| --- | --- |
| Repository | `C:\py_dev\mkobi`, branch `feat/react`, HEAD `01829821` |
| Verification date | **2026-12-03** (all registry reads on this date; publish timestamps are UTC from the registry) |
| Host runtime used for every probe | `node v24.15.0`, `npm 11.12.1` (`npm --version` / `node --version`) |
| Registry source | `https://registry.npmjs.org/<name>` via `npm view` (the CLI reads that same document); per-package human link `https://www.npmjs.com/package/<name>` |
| Manifests read | root `package.json` (7 dev deps, **no `scripts` key**), `frontend/package.json` (20 deps + 20 dev deps) |
| Locks read | root `package-lock.json` `lockfileVersion: 3`, 65 `packages` keys (64 dependency entries); `frontend/package-lock.json` `lockfileVersion: 2`, 659 keys (658 entries) |

Confidence tags used below: **VERIFIED** = read from a registry response, a repository file, or an
observed command result; **INFERENCE** = derived from verified facts, not directly observed;
**UNVERIFIED** = no evidence obtained here.

**Line-number caveat.** `Makefile.ps1` was already dirty in this shared worktree when read
(`git diff --stat Makefile.ps1` → `22 insertions(+)`, the concurrent task-208 `scan` target). Line
references in this file are therefore *working-copy* numbers and sit about 22 lines higher than in
HEAD `01829821`; the function names (`Invoke-FeLint`, `Invoke-FeTest`, `Invoke-Lint`,
`Invoke-Typecheck`) are stable across the change. No tracked file was touched by this slice — the
only file written is this one.

---

## (a) Dependency matrix

### a.1 Root workspace (`C:\py_dev\mkobi\package.json`)

Contains **only** `devDependencies`; there is no `name`, no `version`, no `scripts`, no `engines`,
no `packageManager`, no `workspaces` field. `npm ci --dry-run` in a copy resolves it to
**38 packages** (VERIFIED).

| Package | Declared range | Resolved in lock | Latest stable | Latest within declared major | Latest published (UTC) | Gap class |
| --- | --- | --- | --- | --- | --- | --- |
| `@types/js-yaml` | `^4.0.9` | 4.0.9 | **4.0.9** | 4.0.9 | 2023-11-07 | current |
| `@types/node` | `^25.7.0` | 25.7.0 | 26.6.11 | **25.9.12** | 2026-11-25 | major available (26) |
| `js-yaml` | `^4.1.1` | 4.1.1 | 5.5.0 | **4.3.2** | 2026-08-26 | major available (5), minor refresh in range |
| `ts-morph` | `^28.0.0` | 28.0.0 | **28.0.0** | 28.0.0 | 2026-04-12 | current |
| `ts-node` | `^10.9.2` | 10.9.2 | **10.9.2** | 10.9.2 | 2023-12-08 | current (project dormant since 2023-12) |
| `tsx` | `^4.21.0` | 4.21.0 | **4.23.15** | 4.23.15 | 2026-09-20 | minor refresh in range |
| `typescript` | `^6.0.3` | 6.0.3 | 7.0.2 | **6.0.3** | 2026-07-08 (7.0.2) / 2026-04-16 (6.0.3) | major available (7); 6.0.3 is the last 6.x |

Sources: `https://registry.npmjs.org/typescript`, `.../@types%2Fnode`, `.../js-yaml`, `.../ts-morph`, `.../ts-node`, `.../tsx`, `.../@types%2Fjs-yaml`.

`npm view typescript versions` contains `6.0.0-beta … 6.0.2, 6.0.3, 7.0.1-rc, 7.0.2, 7.1.0-beta,
7.1.0-dev.*` — **there is no 6.1.x**; `dist-tags` are `latest=7.0.2`, `rc=7.0.1-rc`,
`beta=7.1.0-beta`, `next=7.1.0-dev.20261202.1` (VERIFIED).

**Nothing in this repository consumes these seven packages.** Evidence:

- root `package.json` has no `scripts` block at all (file read, 11 lines).
- `Select-String -Path Makefile.ps1 -Pattern 'ts-morph|ts-node|tsx'` → **no matches**; the only npm
  calls in `Makefile.ps1` are `npm --prefix frontend …` (`:1083`, `:1087`, `:1100…`) and
  `npm --prefix frontend ci` (`:1884`).
- Repo-wide search for `require('ts-morph')`, `from 'ts-morph'`, `'ts-node'`, `js-yaml` in
  `.mjs/.js/.cjs/.ts` outside `node_modules` and `frontend/src` → **no matches**.
- `docker/Dockerfile:18-28` copies **`frontend/package*.json` only** into `WORKDIR /app/frontend`;
  `docker/Dockerfile.frontend.dev:7-18` does the same. Root `package.json` never enters an image.

Consequence (INFERENCE, but tightly bounded by the above): the root npm tree is a *declared but
unexercised* toolchain. Its `typescript`/`ts-node`/`ts-morph`/`js-yaml`/`tsx` versions cannot break
`check`, the Docker build, lint or tests, because no script, task or image reaches them. This matters
for the TypeScript 7 question (section b): the *root* compiler is free to move; the *frontend* one is
not.

### a.2 Frontend workspace (`frontend/package.json`)

| Package | Declared | Resolved | Latest stable | Latest within declared major | Latest published (UTC) | Gap class |
| --- | --- | --- | --- | --- | --- | --- |
| `@emotion/react` | `^11.14.0` | 11.14.0 | **11.14.0** | 11.14.0 | 2024-12-09 | current |
| `@emotion/styled` | `^11.14.1` | 11.14.1 | **11.14.1** | 11.14.1 | 2025-06-26 | current |
| `@hookform/resolvers` | `^5.2.2` | 5.2.2 | 7.0.10 | **5.9.2** | 2026-11-30 | major available (7), minor in range |
| `@mui/icons-material` | `^9.0.0` | 9.0.0 | **9.6.0** | 9.6.0 | 2026-11-23 | minor in range |
| `@mui/material` | `^9.0.0` | 9.0.0 | **9.6.0** | 9.6.0 | 2026-11-23 | minor in range |
| `@mui/x-data-grid` | `^9.0.4` | 9.0.4 | **9.19.0** | 9.19.0 | 2026-12-03 | minor in range |
| `@mui/x-date-pickers` | `^9.0.4` | 9.0.4 | **9.19.0** | 9.19.0 | 2026-12-03 | minor in range |
| `@tanstack/react-query` | `^5.100.9` | 5.101.0 | **5.108.4** | 5.108.4 | 2026-11-23 | patch/minor in range |
| `axios` | `^1.20.0` | 1.21.1 | **1.22.0** | 1.22.0 | 2026-12-02 | patch in range |
| `date-fns` | `^4.1.0` | 4.1.0 | **4.4.0** | 4.4.0 | 2026-05-29 | minor in range |
| `pdfmake` | `0.3.13` (**exact pin**) | 0.3.13 | **0.3.15** | 0.3.15 | 2026-11-20 | exact pin, patch behind |
| `plotly.js-dist-min` | `^3.5.1` | 3.5.1 | 4.3.1 | **3.7.0** | 2026-11-27 | major available (4), minor in range |
| `react` | `^19.2.5` | 19.2.5 | **19.3.1** | 19.3.1 | 2026-10-14 | minor in range |
| `react-dom` | `^19.2.5` | 19.2.5 | **19.3.1** | 19.3.1 | 2026-10-14 | minor in range |
| `react-dropzone` | `^15.0.0` | 15.0.0 | 20.2.1 | **15.0.0** (no 15.x refresh) | 2026-11-19 | major available (20) |
| `react-hook-form` | `^7.75.0` | 7.75.0 | **7.92.0** | 7.92.0 | 2026-11-11 | minor in range |
| `react-hot-toast` | `^2.6.0` | 2.6.0 | **2.6.1** | 2.6.1 | 2026-09-16 | patch in range |
| `react-plotly.js` | `^2.6.0` | 2.6.0 | 4.1.0 | **2.6.0** (2.x line closed) | 2026-07-29 | major available (4) |
| `react-router-dom` | `^7.18.2` | 7.18.7 | **7.18.7** | 7.18.7 | 2026-11-24 | current |
| `zod` | `^4.6.6` | 4.6.7 | **4.6.7** | 4.6.7 | 2026-10-12 | current |
| `@eslint/js` | `^10.0.1` | 10.0.1 | **10.0.1** | 10.0.1 | 2026-02-06 | current (10.0.1 is the last 10.x publish) |
| `@testing-library/jest-dom` | `^6.9.1` | 6.9.1 | 8.0.0 | **6.10.0** | 2026-11-19 | major available (8) |
| `@testing-library/react` | `^16.3.2` | 16.3.2 | **16.3.3** | 16.3.3 | 2026-08-27 | patch in range |
| `@testing-library/user-event` | `^14.6.1` | 14.6.1 | **14.6.14** | 14.6.14 | 2026-12-02 | patch in range |
| `@types/node` | `^24.12.2` | 24.12.2 | 26.6.11 | **24.19.4** | 2026-11-25 | major available (26), patch in range |
| `@types/plotly.js` | `^3.0.10` | 3.0.10 | **3.0.15** | 3.0.15 | 2026-10-07 | patch in range |
| `@types/react` | `^19.2.14` | 19.2.14 | **19.3.3** | 19.3.3 | 2026-11-25 | minor in range |
| `@types/react-dom` | `^19.2.3` | 19.2.3 | **19.3.0** | 19.3.0 | 2026-09-09 | minor in range |
| `@tanstack/react-query-devtools` | `^5.100.9` | 5.101.0 | **5.108.4** | 5.108.4 | 2026-11-23 | must track `react-query` |
| `@vitejs/plugin-react` | `^6.0.1` | 6.0.1 | **6.3.1** | 6.3.1 | 2026-12-02 | minor in range |
| `@vitest/coverage-v8` | `^4.1.7` | 4.1.7 | 5.1.2 | **4.1.12** | 2026-11-25 | major available (5), patch in range |
| `eslint` | `^10.2.1` | 10.3.0 | **10.16.0** | 10.16.0 | 2026-11-27 | minor in range |
| `eslint-plugin-react-hooks` | `^7.1.1` | 7.1.1 | **7.1.1** | 7.1.1 | 2026-04-17 | current |
| `eslint-plugin-react-refresh` | `^0.5.2` | 0.5.2 | **0.5.8** | 0.5.8 | 2026-11-15 | 0.x minor (treat as potentially breaking) |
| `globals` | `^17.5.0` | 17.6.0 | **17.15.0** | 17.15.0 | 2026-12-01 | minor in range |
| `jsdom` | `^29.1.1` | 29.1.1 | 31.0.1 | **29.1.1** (29.x closed) | 2026-11-13 | major available (31), no in-range refresh |
| `typescript` | `~6.0.2` (**tilde**) | 6.0.3 | 7.0.2 | **6.0.3** | 2026-07-08 | major available (7); tilde blocks 6.1+ |
| `typescript-eslint` | `^8.58.2` | 8.59.2 | **8.74.0** | 8.74.0 | 2026-11-23 | minor in range |
| `vite` | `^8.0.10` | 8.0.10 | **8.4.1** | 8.4.1 | 2026-12-02 | patch/minor in range |
| `vitest` | `^4.1.6` | 4.1.7 | 5.1.2 | **4.1.12** | 2026-11-25 | major available (5), patch in range |

Sources: one `https://registry.npmjs.org/<name>` read per row on 2026-12-03; e.g.
`https://registry.npmjs.org/vite`, `.../vitest`, `.../jsdom`, `.../@vitest%2Fcoverage-v8`,
`.../react`, `.../plotly.js-dist-min`, `.../react-plotly.js`, `.../@mui%2Fmaterial`.

**In-range refreshes already proven to resolve** (a scratch lock built from the same manifests
without a lock resolved exactly these, VERIFIED): `vite 8.4.1`, `vitest 4.1.12`,
`@vitest/coverage-v8 4.1.12`, `eslint 10.16.0`, `typescript-eslint 8.74.0`, `@vitejs/plugin-react
6.3.1`, `@mui/material 9.6.0`, `react 19.3.1`, `react-dom 19.3.1`, `plotly.js-dist-min 3.7.0`,
`axios 1.22.0`, `jsdom 29.1.1`, `typescript 6.0.3` (`~6.0.2`), `pdfmake 0.3.13` (exact pin).

### a.3 `engines` / `packageManager` — confirmed absent

`Select-String -Path package.json,frontend\package.json -Pattern 'workspaces|packageManager|engines'`
→ **no matches** (VERIFIED). Neither manifest pins a Node range or an npm version.

Consequences (INFERENCE from documented npm behaviour,
<https://docs.npmjs.com/cli/v11/configuring-npm/package-json#engines>):
`engines` is advisory unless `engine-strict` is set, so a dependency whose `engines.node` excludes the
image's Node still installs and only prints `EBADENGINE` warnings. Nothing in this repository can
therefore *fail* on a Node/toolchain mismatch; the mismatch appears only as a runtime failure later.
With no `packageManager` there is also no corepack pin, which is consistent with the observed fact
that the two locks were produced by different npm generations (root `lockfileVersion 3` = npm ≥ 9;
frontend `2` = npm 7/8, <https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json>).

---

## (b) TypeScript 7 — the highest-value item

### b.1 Registry facts (VERIFIED)

| Fact | Value | Source |
| --- | --- | --- |
| Latest stable | **7.0.2**, published 2026-07-08T15:55:18Z | `https://registry.npmjs.org/typescript` |
| Pre-release lines | `7.1.0-beta` (2026-10-20), `7.1.0-dev.*` (daily) | same |
| Last 6.x | **6.0.3**, 2026-04-16T23:38:27Z; no 6.1 exists | same |
| 7.0.2 package shape | `bin: { tsc }` only; `exports["."] = ./lib/version.cjs`; `exports["./unstable/*"]` = fs/ast/sync/async/proto; **no `main`, no `types`**; 20 `optionalDependencies` `@typescript/typescript-<platform>` | same |
| 6.0.3 package shape | `bin: { tsc, tsserver }`; `main: ./lib/typescript.js` (the classic JS compiler API) | same |
| Compatibility package | `@typescript/typescript6@6.0.2`, `bin: { tsc6 }`, `main: ./lib/typescript.js`, `types: ./lib/typescript.d.ts`, dep `@typescript/old: npm:typescript@^6` | `https://registry.npmjs.org/@typescript%2Ftypescript6` |

Observed at runtime inside a scratch install of 7.0.2 (VERIFIED):

```
node -e "const ts=require('typescript'); console.log(Object.keys(ts), ts.version, ts.Extension)"
→ keys: [ 'version', 'versionMajorMinor' ]   version: 7.0.2   Extension: undefined
```

That is the whole "missing JavaScript compiler API": `require('typescript')` returns two strings.
Consequently `ts.Extension.Cjs`, `ts.createProgram`, `ts.transpileModule` etc. do not exist.

### b.2 Microsoft's stated position (VERIFIED, primary source)

<https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/> (2026-07-08):

- *"While TypeScript 7.0 is here, it does not ship with an API. We expect TypeScript 7.1 to ship with
  a new (and different) API"*.
- *"we have published a new compatibility package, `@typescript/typescript6`. This package provides
  an executable named `tsc6` … The new package also re-exports the TypeScript 6.0 API"*.
- *"Because some tools like typescript-eslint expect to import from `typescript` directly via peer
  dependencies, we recommend achieving this via npm aliases"*, with the documented manifest:

```json
{ "devDependencies": {
    "@typescript/native": "npm:typescript@^7.0.2",
    "typescript": "npm:@typescript/typescript6@^6.0.2"
} }
```

- *"doing this will leave you only with a `tsc6` executable. To get 7.0's `tsc`, you can add another
  alias … and `npx tsc` will just work with 7.0"*.
- Embedded-language workflows (Vue/MDX/Svelte/Angular/Volar…) "will likely not yet be able to
  leverage TypeScript 7".

The 7.1 API work is announced but not shipped as stable: <https://devblogs.microsoft.com/typescript/announcing-typescript-7-1-beta/>
(2026-10-20, referenced by the 7.0 post; not read in this pass — UNVERIFIED content, only the
existence/date is corroborated by `dist-tags`).

### b.3 The real peer constraints in *this* repository (VERIFIED from registry metadata)

| Package | Constraint | Note |
| --- | --- | --- |
| `typescript-eslint` 8.59.2 (installed) and 8.74.0 (latest) | `typescript: ">=4.8.4 <6.1.0"`; `eslint: "^8.57.0 \|\| ^9 \|\| ^10"`; `engines.node: ^18.18 \|\| ^20.9 \|\| >=21.1` | the `<6.1.0` cap is real and unchanged between the installed and the latest 8.x |
| `@typescript-eslint/parser` 8.74.0 | same `typescript >=4.8.4 <6.1.0` | transitive of `typescript-eslint` |
| `@typescript-eslint/eslint-plugin` 8.74.0 | same, plus `@typescript-eslint/parser ^8.74.0` | |
| `@typescript-eslint/typescript-estree` 8.74.0 | `typescript >=4.8.4 <6.1.0` **plus an optional** peer `@typescript/native: npm:typescript@>=7.1.0-dev.20261009.1 \|\| >=7.1.0-beta <7.1.0-dev` (`peerDependenciesMeta.optional = true`) | the native-7 path is gated on **7.1**, not 7.0 |
| `ts-morph` 28.0.0 | **no `typescript` dependency and no peer at all** | see b.4 |
| `ts-node` 10.9.2 | `typescript: ">=2.7"` (open-ended), `@types/node: "*"`, optional `@swc/core`, `@swc/wasm` | the range *accepts* 7.0.2, so it would install silently and then fail at runtime (it calls `transpileModule`, `node_modules/ts-node/dist/index.js:657`) |
| `vite` 8.0.10 / 8.4.1 | peers `tsx ^4.8.1`, `jiti`, `less`, `sass`, `yaml`, `stylus`, `terser`, `esbuild ^0.27 \|\| ^0.28`, `sugarss`, `@types/node ^20.19 \|\| >=22.12`, `sass-embedded`, `@vitejs/devtools`; `engines.node ^20.19 \|\| >=22.12` | no TypeScript API use |
| `vitest` 4.1.7 / 4.1.12 | `vite ^6 \|\| ^7 \|\| ^8`; `engines.node ^20 \|\| ^22 \|\| >=24` | no TypeScript API use |
| `eslint` 10.3.0 / 10.16.0 | peer `jiti *` only; `engines.node ^20.19 \|\| ^22.13 \|\| >=24` | no TypeScript peer; the coupling is entirely through `typescript-eslint` |

`ts-morph` deserves a correction to the roadmap's framing: **it does not read the workspace
compiler** (VERIFIED). `node_modules/@ts-morph/common/dist/typescript.js` is 9,143,384 bytes of
vendored Microsoft compiler with `var version = "6.0.2"; var versionMajorMinor = "6.0";`, and
`ts-morph@28.0.0`'s `devDependencies` pin `typescript: ~6.0.2` for its own development. There is no
`require("typescript")` in `dist/ts-morph.js`; the public types come from
`@ts-morph/common/lib/typescript.d.ts`. So `ts-morph` is version-insulated — but it also means the
repo ships a second, independent 6.0.2 compiler inside `node_modules` (≈9 MB) regardless of what the
manifest says.

### b.4 Which tools in this repository actually consume the TypeScript compiler API

| Consumer | Path | Uses TS API? | Evidence |
| --- | --- | --- | --- |
| `tsc -b` (frontend typecheck / Docker build) | `frontend/package.json:8` `"build": "tsc -b && vite build"` | **Yes**, as CLI only | verified by running it |
| ESLint type-aware rules | `frontend/eslint.config.js:14,29` (`tseslint.configs.recommendedTypeChecked`, `parserOptions.project`) + `Makefile.ps1:1083` (`fe-lint`) | **Yes, in-process** via `@typescript-eslint/typescript-estree` | crash reproduced, b.5 |
| Vitest | `frontend/vite.config.ts:52-92`, `Makefile.ps1:1087` | **No** (esbuild/rolldown transform) | focused test passed under TS 7 present |
| Vite | `frontend/vite.config.ts`, `docker/Dockerfile:28` | **No** | build passed |
| Node fixture scripts | `frontend/scripts/generate-managed-pdf-fixture.mjs:22-31` | **No** — uses Node's own type stripping + `module.registerHooks` | file read |
| `ts-morph`, `ts-node`, `tsx`, `js-yaml` (root) | — | **never invoked by this repository** | a.1 evidence |

`tsconfig` facts that matter for a compiler swap: `frontend/tsconfig.json` is a solution file
(`files: []`, two references); `tsconfig.app.json` and `tsconfig.node.json` both set
`target es2023`, `module esnext`, `moduleResolution bundler`, `noEmit`, `verbatimModuleSyntax`,
`erasableSyntaxOnly`, `skipLibCheck`; `tsconfig.app.json` sets `"types": ["vite/client"]`. None of
those are in the 7.0 hard-error list published in the announcement (which removes `target: es5`,
`downlevelIteration`, `moduleResolution: node/node10/classic`, `module: amd/umd/systemjs/none`,
`baseUrl`, `esModuleInterop:false`, `alwaysStrict:false`).

### b.5 What breaks — observed, not predicted

All of this ran in a copy of `frontend/` with node_modules installed from the repository's own
`package-lock.json` (`npm ci`, 628 packages), on `node v24.15.0` / `npm 11.12.1`.

**Single TS 7 install (frontend workspace)**

1. `npm install --no-save typescript@7.0.2` → **exit 0** but with repeated
   `npm warn ERESOLVE overriding peer dependency` and
   `npm warn peer typescript@">=4.8.4 <6.1.0" from typescript-eslint@8.59.2`.
   The install does not hard-fail in this npm version; the peer violation is only warned. (VERIFIED)
2. `npx tsc --version` → `Version 7.0.2`; `npx tsc -b --force` on the real `tsconfig.json` →
   **exit 0** in 4.6–5.2 s. Negative control (injected
   `export const x: number = 'not a number'` in `src/test/setup.ts`) → `error TS2322` and **exit 1**,
   proving the check really ran. (VERIFIED)
3. `npx eslint .` → **exit 2**, before linting a single file:

```
Oops! Something went wrong! :(
ESLint: 10.3.0
TypeError: Cannot read properties of undefined (reading 'Cjs')
    at Object.<anonymous> (…\typescript-eslint\node_modules\@typescript-eslint\typescript-estree\dist\create-program\shared.js:59:18)
```

   That is `ts.Extension.Cjs` on the two-string 7.0 module. (VERIFIED)

**Consequence by gate** (VERIFIED / INFERENCE mixture, marked):

| Gate | Command | Under a single TS 7.0.2 | Basis |
| --- | --- | --- | --- |
| `Makefile.ps1 check` → `fe-lint` | `npm --prefix frontend run lint` | **fails (exit 2)** | observed crash |
| `Makefile.ps1 check` → `fe-test` | `npm --prefix frontend run test` (vitest + coverage) | passes | focused vitest run passed; vitest never touches `tsc` |
| `npm run build` / Docker `frontend-builder` | `tsc -b && vite build` | **passes** | both halves observed exit 0 |
| Backend lint/typecheck/tests | ruff / mypy / pytest | unaffected | different toolchains |
| Root workspace | nothing | unaffected | a.1 |
| Editor / `tsserver` | — | `tsserver` bin disappears with 7.0.2 (`bin` has only `tsc`) | registry `bin` field |

So a naive `typescript: "^7.0.2"` in `frontend/package.json` produces a **green build and a red
`check`**, which is the worst possible failure shape for a reviewer: the artefact ships and the gate
that would have caught it breaks in a way that looks like an ESLint bug.

**Dual-compiler arrangement (Microsoft's recipe), measured**

Installed in the same scratch copy (VERIFIED):

```
npm install --no-save "typescript@npm:@typescript/typescript6@^6.0.2" "@typescript/native@npm:typescript@^7.0.2"
→ exit 0, 11 added / 9 removed / 2 changed, no ERESOLVE warnings in the tail

node -e require('typescript/package.json').version      → 6.0.2  (main ./lib/typescript.js — the API)
node -e require('@typescript/native/package.json').version → 7.0.2
node_modules/.bin: tsc, tsc6                            (both present)

npx tsc  --version → 7.0.2      (bin "tsc" comes from @typescript/native)
npx tsc6 --version → 6.0.3      (@typescript/typescript6 → @typescript/old → typescript@^6 → 6.0.3)
npx tsc -b --force → exit 0, 5.16 s
npx eslint .       → exit 0     ← lint restored without touching eslint.config.js
npx vitest run --coverage.enabled=false src/features/auth/model/__tests__/errorMessages.test.ts
                   → 1 file / 1 test passed (vitest 4.1.7)
npx vite build     → exit 0, "✓ built in 14.26s" (vite 8.0.10)
```

Conclusion (VERIFIED by execution): the dual arrangement is **simplifying, not complicating**, for
this repo. `npm run build`'s existing `tsc -b` keeps working and silently becomes the fast compiler;
`eslint.config.js`, `tsconfig*.json`, `Makefile.ps1` and the Vitest config need **no edit**. The only
subtlety is naming: after the swap `npx tsc` = 7 and the 6.0 compiler is `tsc6`, so anyone who wants
typecheck-on-6 must write `tsc6 -b`.

Two caveats that are not visible in the happy path:

- `@typescript/typescript6@6.0.2` re-exports **6.0.2**, one patch behind the 6.0.3 the repo builds
  with today; its own `tsc6` binary reports `Version 6.0.3` because it depends on
  `@typescript/old: npm:typescript@^6`. The package's `latest` is still `6.0.2` (2026-07-06).
- `typescript@7.0.2` delivers the compiler through 20 platform `optionalDependencies`; any install
  using `--omit=optional` (a common image-slimming choice) loses the compiler. Nothing in this repo
  passes `--omit=optional` today (`docker/Dockerfile:24`, `docker/Dockerfile.frontend.dev:15` are
  plain `npm ci`).

### b.6 Files that would have to change for each option

| Option | Files touched | Risk |
| --- | --- | --- |
| Keep 6.0.3 (status quo) | none | none |
| Single TS 7 | `frontend/package.json` (`typescript`), `frontend/package-lock.json`; **plus** either dropping type-aware lint or waiting for a `typescript-eslint` major — `frontend/eslint.config.js:5,12-17,27-35` is where the breakage surfaces | `check` fails at `fe-lint` |
| Dual compiler, frontend only | `frontend/package.json` (2 alias entries), `frontend/package-lock.json` | measured green |
| Dual compiler, both workspaces | the above **plus** root `package.json`, root `package-lock.json` | root tree is unexercised, so this buys nothing measurable (a.1) |

Not affected by either option: `frontend/tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`,
`vite.config.ts`, `frontend/eslint.config.js`, `Makefile.ps1` (`fe-lint` :1083, `fe-test` :1087),
`docker/Dockerfile` (the `tsc -b` line is inside `npm run build`), `docker/Dockerfile.frontend.dev`.

---

## (c) Build and test toolchain findings

| Package | Installed → latest in range | Registry constraints that decide the bump | Class |
| --- | --- | --- | --- |
| `vite` | 8.0.10 → **8.4.1** (2026-12-02) | `engines.node ^20.19 \|\| >=22.12`; published peers: `tsx ^4.8.1`, `jiti`, `less`, `sass`, `yaml`, `stylus`, `terser`, `esbuild ^0.27 \|\| ^0.28`, `sugarss`, `@types/node ^20.19 \|\| >=22.12`, `sass-embedded`, `@vitejs/devtools` | **within-range refresh** (declared `^8.0.10`, so `npm install` alone would take it) |
| `@vitejs/plugin-react` | 6.0.1 → **6.3.1** (2026-12-02) | peer `vite ^8.0.0`; optional `oxc-transform-react`, `@rolldown/plugin-babel`, `babel-plugin-react-compiler` (all `optional: true`) | within-range refresh, no new required peer |
| `vitest` | 4.1.7 → **4.1.12** (2026-10-15) | 4.x peer `vite ^6 \|\| ^7 \|\| ^8`, `engines.node ^20 \|\| ^22 \|\| >=24` | within-range refresh |
| `@vitest/coverage-v8` | 4.1.7 → **4.1.12** | peer `vitest: "4.1.7"` **exact** (5.1.2 peers `vitest 5.1.2` exactly) | must move in lockstep with `vitest`; a mismatch is a peer error, not a warning |
| `jsdom` | 29.1.1 (= max of 29.x) | 31.0.1 `engines.node ^22.22.2 \|\| ^24.15.0 \|\| >=26`; published peer `@napi-rs/canvas ^1.0.13` (29.1.1 publishes peer `canvas ^3.0.0`); optionality of either not checked | **major** — no in-range refresh exists |
| `eslint` | 10.3.0 → **10.16.0** | `engines.node ^20.19 \|\| ^22.13 \|\| >=24`, peer `jiti *` | within-range refresh |
| `@eslint/js` | 10.0.1 (= latest) | optional peer `eslint ^10.0.0`; no 10.1+ publish exists (only 10.0.0-alpha/rc/10.0.1 in 10.x) | current; **cannot track eslint 10.16** — they are decoupled |
| `eslint-plugin-react-hooks` | 7.1.1 (= latest) | peer `eslint ^3 … ^10`, `engines.node >=18` | current |
| `eslint-plugin-react-refresh` | 0.5.2 → **0.5.8** | peer `eslint ^9 \|\| ^10` | 0.x minor — per the roadmap's own rule, treat as potentially breaking |
| `typescript-eslint` | 8.59.2 → **8.74.0** | peer `typescript >=4.8.4 <6.1.0`, `eslint ^8.57 \|\| ^9 \|\| ^10` | within-range refresh; **the compiler cap is unchanged** |
| `@testing-library/react` | 16.3.2 → 16.3.3 | peers `react/react-dom ^18 \|\| ^19`, `@testing-library/dom ^10` | patch refresh |
| `@testing-library/user-event` | 14.6.1 → 14.6.14 | — | patch refresh |
| `@testing-library/jest-dom` | 6.9.1 → 6.10.0 in range; **8.0.0 is latest** | 8.0.0: `engines.node >=22`; peers `vitest ">=5 <6"` (optional) and `@testing-library/dom >=10 <11` | **major**, and it drags a Vitest-5 expectation with it |
| `globals` | 17.6.0 → 17.15.0 | — | minor refresh |

Registry sources: `https://registry.npmjs.org/vite`, `.../vitest`, `.../@vitest%2Fcoverage-v8`,
`.../jsdom`, `.../eslint`, `.../@eslint%2Fjs`, `.../eslint-plugin-react-hooks`,
`.../eslint-plugin-react-refresh`, `.../typescript-eslint`, `.../@testing-library%2Fjest-dom`,
`.../@vitejs%2Fplugin-react`, `.../globals`.

Majors that *change configuration or peer expectations* (INFERENCE from the peer/engine data above,
migration guides not exercised here):

- `vitest 5.1.2` — `engines.node ^22.12 || ^24 || >=26`: **drops Node 20 entirely**, which is the
  version both frontend images run today (`docker/Dockerfile:16`, `docker/Dockerfile.frontend.dev:7`).
  Migration guide: <https://vitest.dev/guide/migration>.
- `jsdom 31.0.1` — same Node-20 exclusion; the optional canvas peer also changes name.
- `@testing-library/jest-dom 8.0.0` — `node >=22` and a `vitest >=5 <6` peer, i.e. it is only
  consistent with the `vitest 5` line.
- `eslint 11` does not exist yet (10.16.0 is latest), so ESLint is *not* a major candidate today; the
  earlier "eslint 10" grouping in plan 80 §2 is already the current major.
- `@eslint/js` cannot follow `eslint`'s minors, so a future drift here is expected and benign.

Everything in the "within-range refresh" column is a config-invisible bump: none of them changes a
config file or adds a required peer (`@vitejs/plugin-react 6.3.1`'s three new peers are all
`optional: true`).

---

## (d) Runtime material dependencies

| Package | Resolved → latest in range | Latest | Peer/engine facts that constrain an upgrade | Would application code change? |
| --- | --- | --- | --- | --- |
| `react` / `react-dom` | 19.2.5 → **19.3.1** | 19.3.1 | `react-dom@19.3.1` peer `react: ^19.3.1` → **the pair must move together**; 19.1.x/19.2.x still get backport patches (`19.1.10`, `19.2.9` published 2026-10-14 alongside 19.3.1) | no (minor line, same major) |
| `@types/react` / `@types/react-dom` | 19.2.14 → 19.3.3 / 19.2.3 → 19.3.0 | same | `@types/react` has no peers; it must follow the React minor to stay accurate | no |
| `@mui/material`, `@mui/icons-material` | 9.0.0 → **9.6.0** | 9.6.0 | `@mui/icons-material@9.6.0` peer **`@mui/material ^9.6.0`** → the two are a hard pair; `@mui/material` peers `react ^17\|^18\|^19`, `@emotion/react ^11.5`, `@emotion/styled ^11.3` (emotion peers optional) | no |
| `@mui/x-data-grid`, `@mui/x-date-pickers` | 9.0.4 → **9.19.0** (published *today*, 2026-12-03) | 9.19.0 | peers `@mui/material ^7.3 \|\| ^9`, `@mui/system ^7.3 \|\| ^9`, `react ^17\|^18\|^19`; date-pickers additionally peeks `date-fns ^2.25\|^3.2\|^4` | no |
| `@tanstack/react-query` (+ devtools) | 5.101.0 → **5.108.4** | 5.108.4 | peer `react ^18 \|\| ^19` | no |
| `react-router-dom` | 7.18.7 | 7.18.7 | — | already latest |
| `axios` | 1.21.1 → **1.22.0** | 1.22.0 | **there is no 2.x line**: `dist-tags` = `latest 1.22.0`, `next 1.7.0-beta.2`, `old-version 0.30.0`, `v0x 0.36.0`, and `npm view axios versions` contains no `2.*` | no |
| `zod` | 4.6.7 | 4.6.7 | already latest; `@hookform/resolvers` 7 peers `zod ^3.25 \|\| ^4` | already current |
| `plotly.js-dist-min` | 3.5.1 → **3.7.0** | **4.3.1** (2026-11-27) | no peers/engines declared on `plotly.js-dist-min`; `react-plotly.js@4.1.0` peers `plotly.js >=3.0.0` (so the *wrapper* major is compatible with the *3.x* plotly) | 4.x is the one candidate here that plausibly reaches source: `frontend/vite.config.ts:44` chunk rule matches `node_modules/plotly.js`, and chart code lives under `frontend/src/features/dashboards/**` (`ChartRenderer`, `plotlyChartTheme`) |
| `react-plotly.js` | 2.6.0 | **4.1.0** (2026-07-29) | 2.6.0 peer `plotly.js >1.34.0`; 4.1.0 peer `react ^18\|^19`, `plotly.js >=3.0.0`, `engines.node >=18` | major; the wrapper API is the only surface `ChartRenderer` touches — needs the runtime probe, not a doc claim |
| `@types/plotly.js` | 3.0.10 → 3.0.15 | 3.0.15 | types must match the *plotly.js* major, not the wrapper | if plotly moves to 4.x, the types major changes with it |
| `pdfmake` | 0.3.13 (**exact**) → 0.3.15 | 0.3.15 | `engines.node >=20.19.0`; exact pin is deliberate (comment in `frontend/scripts/generate-managed-pdf-fixture.mjs:10-11` calls it "the pinned `pdfmake` build") | patch only; pin change is a manifest edit, not a range float |
| `date-fns` | 4.1.0 → 4.4.0 | 4.4.0 | no peers/engines | no |
| `react-dropzone` | 15.0.0 | **20.2.1** | 20.2.1: `engines.node >=22`, peer `react >= 18` | major; `useDropzone` call sites must be re-checked — probe, not doc |
| `@hookform/resolvers` | 5.2.2 → 5.9.2 | **7.0.10** | 7.x peers `react-hook-form ^7.55`, `zod ^3.25 \|\| ^4` and ~20 optional validator peers | major; forms under `frontend/src/features/**/ui/**` |
| `react-hook-form` | 7.75.0 → 7.92.0 | 7.92.0 | — | no |
| `react-hot-toast` | 2.6.0 → 2.6.1 | 2.6.1 | — | no |

Sources: `https://registry.npmjs.org/react`, `.../react-dom`, `.../@mui%2Fmaterial`,
`.../@mui%2Ficons-material`, `.../@mui%2Fx-data-grid`, `.../@mui%2Fx-date-pickers`,
`.../@tanstack%2Freact-query`, `.../axios`, `.../plotly.js-dist-min`, `.../react-plotly.js`,
`.../@types%2Fplotly.js`, `.../pdfmake`, `.../date-fns`, `.../react-dropzone`,
`.../@hookform%2Fresolvers`, `.../react-hook-form`, `.../react-hot-toast`, `.../zod`.

Packages whose newest release is a major that would touch application code (INFERENCE; the file
patterns are verified, the amount of change is not):

1. `plotly.js-dist-min 4.x` + `react-plotly.js 4.x` + `@types/plotly.js` — `ChartRenderer`/
   `plotlyChartTheme`/chart layout conversion; `vite.config.ts:44` chunk split assumes the
   `plotly.js` path.
2. `react-dropzone 20.x` — every `useDropzone` consumer (upload lane).
3. `@hookform/resolvers 7.x` — every `zodResolver` wiring in the forms layer.
4. `jsdom 31.x` / `vitest 5.x` / `@testing-library/jest-dom 8.x` — not app code but the whole
   `frontend/vite.config.ts:52-92` test block and the Node 20 image.

---

## (e) Lockfile and workspace hygiene — measured

Everything in this section was executed in throw-away copies (`npm ci` there, nothing here). Host:
`npm 11.12.1`, `node 24.15.0`.

### e.1 What actually happens to a `lockfileVersion: 2` lock under npm 11.12.1

| Command | Result | Lock after (SHA-256) |
| --- | --- | --- |
| `npm ci --dry-run` | exit 0, "added 628 packages in 2s" | **byte-identical** to `frontend/package-lock.json` (`83867323FF3C…9E57`) |
| `npm ci` (real install) | exit 0, "added 628 packages, and audited 629 packages in 3m", `25 vulnerabilities (1 low, 13 moderate, 8 high, 3 critical)` | **byte-identical**, still `lockfileVersion: 2` |
| `npm install --package-lock-only` with the manifest unchanged | exit 0, no change at all | **byte-identical** (`523,719` bytes) |
| `npm install --package-lock-only` after bumping `vite ^8.0.10 → ^8.4.1` | exit 0 | still `lockfileVersion: 2`; **417 insertions / 411 deletions** |
| `npm update --package-lock-only` (full re-resolution) | exit 0, "found 0 vulnerabilities" | **rewritten to `lockfileVersion: 3`**; **2374 insertions / 7092 deletions** |
| `npm install --package-lock-only` with **no lock present** | exit 0 | **`lockfileVersion: 3` immediately**, 8,660 lines, 666 `packages` entries |

So, concretely:

- **`npm ci` does not fail and does not rewrite a v2 lock.** It is the safest path and leaves the
  format alone. This matches the documented contract that npm "will always attempt to get whatever
  data it can out of a lockfile" (<https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json>).
- **A Renovate-style version bump keeps v2.** My single-package experiment (`vite`) stayed on v2 —
  so the claim in `.ai/tmp/audit-207-210.md` §4.6 and plan 80 §2/R6 that the frontend lock "will
  rewrite v2→v3 on first regeneration" is **not reproduced** for `npm ci`, plain `npm install`, or a
  one-package bump. It **is** reproduced for `npm update` / a lock-less resolution. The distinguishing
  trigger is full re-resolution, not any write.
- **Where the 7,000 deleted lines come from**: the v2 file carries a 609-entry legacy top-level
  `dependencies` tree (13,322 lines total) that v3 does not have. The docs state that section is
  "kept up to date in order to support switching between npm v6 and npm v7" — which is also why even
  a one-line `vite` bump rewrote ~830 lines in v2 (it updates both trees).
- **Secondary churn source, independent of format**: the bump also *deleted* ~800 lines of
  win32-irrelevant optional packages (`@emnapi/core`, `@emnapi/runtime`, `@emnapi/wasi-threads`,
  `@napi-rs/wasm-runtime`, …) that the committed lock still carries. Any lock touch therefore both
  prunes platform optionals and (in the fresh lock) grows the entry count from 658 to 666.

### e.2 Consequence for a dependency-update PR review

- A frontend PR that only bumps `vite` in `frontend/package.json` shows **~830 changed lock lines**
  even though only one package moves, and the review cannot distinguish signal from optional-package
  pruning without reading the diff.
- A PR that runs `npm update` (or regenerates the lock from scratch) flips `lockfileVersion` to 3 and
  shows **~9,500 changed lock lines** in one file, plus the format marker. That is exactly the
  "broad unrelated lock churn" the audit warned about — but the trigger to avoid is `npm update`
  / lock deletion, not `npm install`.
- For Renovate (task 209) this is an **INFERENCE that needs its own receipt**: whatever command
  Renovate's npm manager runs decides which of the two shapes appears. The plan's mitigation
  ("demonstrate on a format-3 lock", plan 80 §4) is sufficient only if the demonstration records the
  command used; a frontend demonstration must additionally record the lock size before/after.

### e.3 The two workspaces are genuinely separate installs — confirmed

- No `workspaces` field anywhere (`Select-String` on both manifests → no match).
- Two independent `package-lock.json` files with different `lockfileVersion`s.
- Root install: **38 packages**; frontend install: **628 packages**. No hoisting relationship.
- `Makefile.ps1` reaches npm only with `--prefix frontend` (`:1083`, `:1087`, `:1100…`, `:1884`).
- Both Dockerfiles copy only `frontend/package*.json`.
- `.gitignore` covers `node_modules`; the repo root's own `node_modules/` exists on this host and
  contains residue unrelated to the manifest (`.svelte2tsx-language-server-files`, `.vite`,
  `.vitest-cache`), i.e. the root tree has been used for ad-hoc tooling, not for a repo script.

---

## (f) What still needs a runtime probe (commands and signals)

All of these are for the tester in a disposable worktree. Signals are what I would accept as
pass/fail; where I already observed the result on this host, it is marked **[observed]** so the
tester knows what "same as here" looks like.

### P2 — stock Node 24.15.0 + bundled npm 11.12.1 (baseline)

```powershell
node --version ; npm --version                 # expect v24.15.0 / 11.12.1
git rev-parse --short HEAD                     # record revision
cd <worktree> ; npm ci                         # root: expect exit 0, ~38 packages
cd frontend   ; npm ci                         # expect exit 0, 628 packages  [observed]
git status --porcelain frontend/package-lock.json   # expect EMPTY (v2 preserved)  [observed]
npm run build                                  # tsc -b && vite build → exit 0  [observed in copy]
npm run lint                                   # eslint → exit 0  [observed in copy]
npx vitest run --coverage.enabled=false src/features/auth/model/__tests__/errorMessages.test.ts
                                               # expect 1 passed  [observed in copy]
.\Makefile.ps1 fe-test-fast                    # aggregate frontend signal
```

Pass/fail signals to record verbatim: exit codes; `lockfileVersion` line of
`frontend/package-lock.json` after each step; whether `npm ci` printed `EBADENGINE`; and the
`npm audit` summary line (the copy reported `25 vulnerabilities … 3 critical` from the committed
lock — that is the number 208's baseline should expect, not zero).

### P3 — npm inside the digest-pinned `node:20-alpine`

```powershell
docker run --rm node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 node --version
docker run --rm node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 npm --version
```

Record: node patch (decides whether `vite 8`'s `engines.node ^20.19` is satisfied and whether
`jsdom 31`/`vitest 5` could ever run there) and npm minor (decides whether the image's `npm ci`
behaves like 11.12.1 regarding v2 locks). Not run here: it requires pulling an image.

### P4 — TypeScript 7 in isolation

```powershell
# in a throw-away copy of frontend/ with node_modules from `npm ci`
npm install --no-save typescript@7.0.2
node -e "const ts=require('typescript');console.log(Object.keys(ts))"   # expect ['version','versionMajorMinor']
npx tsc -b --force                                                       # expect exit 0 (typecheck passes)
npx eslint .                                                             # expect exit 2, TypeError …reading 'Cjs'
# negative control for the typecheck: inject `export const x: number = 'x'` into a src/*.ts file,
# expect `error TS2322` + exit 1, then restore the file.

# upstream dual-compiler arrangement (only if checks must stay simple)
npm install --no-save "typescript@npm:@typescript/typescript6@^6.0.2" "@typescript/native@npm:typescript@^7.0.2"
npx tsc  --version      # 7.0.2
npx tsc6 --version      # 6.0.3
npx tsc -b --force      # exit 0
npx eslint .            # exit 0  ← this is the decisive signal
npx vitest run --coverage.enabled=false src/features/auth/model/__tests__/errorMessages.test.ts
npx vite build          # exit 0
```

All six dual-arrangement signals and the single-TS-7 signals above are **[observed]** on this host
(node 24.15.0). The tester should reproduce them under the *image's* Node/npm as well, because the
peer-resolution warning behaviour of `npm install` is npm-version dependent.

### P4b — the root workspace (currently unexercised, cheap to confirm)

```powershell
git rev-parse HEAD ; npm ci        # root, expect exit 0
Select-String -Path Makefile.ps1 -Pattern 'ts-morph|ts-node|tsx'   # expect no matches
```

If the tester wants to prove the root compiler is inert, break it on purpose:
`npm install --no-save typescript@7.0.2` at the root, then re-run `.\Makefile.ps1 check`'s frontend
legs — they must be unaffected (they use `--prefix frontend`).

---

## (g) Gaps, corrections and confidence ledger

**Corrections to the inherited narrative (all evidence-backed):**

1. **§4.6 "the v2 frontend lock rewrites to v3 on first regeneration" is too broad.** Measured: it
   does not rewrite on `npm ci`, on a no-op `npm install --package-lock-only`, or on a one-package
   version bump. It rewrites only on full re-resolution (`npm update`, or a lock-less resolve).
   Plan 80's R6 mitigation should be restated in terms of *which command* is run.
2. **The "ts-morph peer constraint" does not exist.** `ts-morph@28.0.0` declares no `typescript`
   dependency and no peer; it vendors compiler 6.0.2 in
   `@ts-morph/common/dist/typescript.js` (9,143,384 bytes). A TS 7 upgrade cannot break it, and it
   also cannot benefit from one.
3. **`ts-node`'s peer range (`>=2.7`) is not a constraint at all** — it would accept 7.0.2 and then
   fail at runtime. The only real blocker in the repository is `typescript-eslint` (`<6.1.0`) via
   `@typescript-eslint/typescript-estree`, whose load-time failure I reproduced.
4. **Single TS 7 does not break the build; it breaks `check`.** `tsc -b` and `vite build` both pass
   under 7.0.2; `eslint` exits 2 with `TypeError: Cannot read properties of undefined (reading
   'Cjs')`. `tsc -b` is not part of `Makefile.ps1 check` (it only runs in `npm run build`), so the
   aggregate gate would go red while the artifact stays green.
5. **`@eslint/js` is decoupled from `eslint`** (10.0.1 vs 10.16.0, and 10.0.1 is the last 10.x
   publish). Any plan that bumps `eslint` "and `@eslint/js` together" has nothing to move.
6. **`axios` has no 2.x line** — `latest 1.22.0`, with `next` still at `1.7.0-beta.2`.
7. **Root npm workspace is dead weight for the gates** (no `scripts`, no Makefile call, no image
   copy) — the root `typescript`/`ts-node`/`tsx`/`ts-morph`/`js-yaml`/`@types/*` versions cannot
   affect build, lint or tests.

**What this slice could not settle (needs the probes or another owner):**

- Node/npm inside the pinned `node:20-alpine` (P3) — affects whether `vite 8`'s `engines` is even
  satisfied today, and how the image's `npm ci` treats the v2 lock.
- Whether the committed `25 vulnerabilities (3 critical)` audit result is reachable in production
  code or is confined to build tools (that is 208's scan, not this matrix). I only observed that a
  full re-resolution reported `0 vulnerabilities` — strong evidence the advisories are fixed in
  in-range versions, not proof of exploitability either way.
- Migration-guide content for `plotly.js 4`, `react-plotly.js 4`, `react-dropzone 20`,
  `@hookform/resolvers 7`, `jsdom 31`, `vitest 5`, `jest-dom 8` — the peer/engine facts above are
  verified from the registry; the *behavioural* deltas are not, and no migration guide was read.
- Whether Renovate's npm manager uses `npm install` (v2-preserving) or a full re-resolution
  (v2→v3). Plan 80 assigns that receipt to 209; this slice only proves both outcomes are real.
- Real-world timing benefit of TS 7 on this codebase: `tsc -b --force` took 4.6–5.2 s on the copy
  (TS 7) — no TS 6 baseline was measured, so no speedup figure is claimed.

**Environment caveat for whoever re-runs this:** the host is shared and stateful (dev stack running,
foreign `qdrant` container, other worktrees). Every experiment above ran in
`C:\Users\Om\AppData\Local\Temp\opencode\207-lock\{ci-test,install-test,bump-test,fresh-test,update-test,root-ci}`
— separate directories, no repository mutation, no Docker use. `npm ci` there pulled from the
network (≈3 min for 628 packages) and `git diff --no-index` was used only for line counts.
