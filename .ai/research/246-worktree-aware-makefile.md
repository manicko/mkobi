# 246 - Worktree-aware Makefile candidate

The candidate is `f231339e16b33828bb289a77d856e85977d54eea` in the
[isolated candidate checkout](../tmp/worktree-evaluation-84/246-candidate).
It is based on `f60425a`, which includes the accepted PostgreSQL 19 and Redis 8.2
development updates. The Makefile and manager settings in the primary checkout
were left as found.

| Entry point | Contract |
| --- | --- |
| `init` | Serialize writes to `.env` and installs of locked dependencies. Preserve developer values. A full run reports readiness only after provisioning and port checks succeed. `--env-only`, `--skip-deps` and `--skip-ports` qualify only the selected steps. |
| `stack-info --json` | Report the checkout path, branch or detached state, dev and test Compose names, ports, image tag, environment key status and dependency directory presence. |
| `fullclean --yes` | Verify project ownership and remove both project stacks. Isolated cleanup uses the committed environment template so it can proceed after a malformed or missing worktree `.env`. |

The Windows regression suite covers concurrent initialization, preserving
local values, linked and detached checkouts, the existing development env
guard, test-shadow and configuration contracts. The run before the final
Docker correction had 403 passes and one skip because the Windows sandbox did
not permit creation of a directory symlink. On `f231339`, 36 focused Windows
tests and Ruff for the two new test files passed. Full `init` installed the
locked Python and Node dependencies in the candidate and reported ready.
`fe-lint`, `fe-build` (TypeScript and Vite), `fe-test-fast` (33 tests), and
`test-fast` (139 tests) passed in that checkout. Vite reported its chunk-size
warning for the Plotly bundle while completing the build.

| Live check on `f231339` | Result |
| --- | --- |
| Native test stack | PostgreSQL on `26183` and Redis on `26184` were healthy. |
| Worktrunk test stack | PostgreSQL on `32567` and Redis on `32568` were healthy while the native stack was running. |
| Repeat provisioning with both stacks live | Each `init --skip-deps` accepted its own Docker-published ports and preserved its environment. |
| Worktrunk cleanup with malformed `.env` | Worktrunk removed its branch and directory after the Makefile removed its containers, volumes and network. The native test stack retained the same containers, volumes and network. |
| Protected and final inventories | The original `mkobi` and `mkobi-test` inventories matched before and after. Both temporary Docker projects were empty at the end. |

See the [integrated evidence](../tmp/worktree-evaluation-84/integrated-20261205-130614-212/evidence.json)
and the [replay instructions](worktree-development/README.md).

Open for independent validation: full development-stack parity, the complete
frontend and backend gates from two manager-created worktrees, narrow shared
fixture access, the Desktop lifecycle matrix, and the THEISS path if needed.
