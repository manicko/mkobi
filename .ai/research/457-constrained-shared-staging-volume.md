# Research — a real size-constrained shared staging volume (task 457)

| Field | Value |
| --- | --- |
| Task | `457-research-constrained-shared-staging-volume` (`type: research`, gate for `458`) |
| Renumbered | task `398` -> `457` and its dependent `399` -> `458` in the 2026-12-14 integration remap; the experiment identifiers `mkobi-398`, `.ai/tmp/398` and `com.mkobi.research=398` stay as recorded |
| Roadmap milestone | PA-ING-06 |
| Source findings | audit-282 §8 **F8**, §10 **R4** (plan 90 R4 requirements, verbatim in task 458) |
| Host | Windows 11, Docker Desktop server **29.9.2**, Compose **v5.6.1**, VM kernel `6.6.87.2-microsoft-standard-WSL2`, 8 CPU, `MemTotal = 4 106 452 992` B (3.83 GiB), storage driver `overlayfs` |
| Worktree | `C:\py_dev\mkobi\.worktrees\cosmic-eagle`, branch `worktree/mkobi-cosmic-eagle-97a59c66`, HEAD `a5094139` |
| Executor | DeepSeek V4.1 Flash (implementation subagent) |
| Date | 2026-12-11 |
| Scope of writes | this report only. No tracked compose file, `Makefile.ps1`, task file or service definition was edited. No image was pulled or built. |

---

## 0. Verdict

**`go-with-changes`.**

The mechanism is sound and demonstrated: a genuinely size-bounded filesystem can be created on this Docker Desktop host and mounted into two containers, and both containers observe one shared filesystem that refuses writes with a real `ENOSPC` once the declared bound is reached. Two variants were executed and measured — a loopback ext4 image (disk-backed) and a size-capped `tmpfs` named volume (RAM-backed) — and both satisfy the shared-visibility and real-enforcement requirements. Task 458 proceeds with the seven named adjustments in §8, the load-bearing ones being the mount point (the bucket `UPLOAD__TEMP_DIR`, not the data volume root), the bound-versus-reserve relationship, and the identity of the writer that produces the filesystem refusal (a positive reserve necessarily refuses before the filesystem can).

A `no-go` was **not** warranted: no constraint was violated, the host was not filled, and nothing outside the throwaway project was touched.

---

## 1. The question, and why it has no in-tree answer today

> Which mechanism provides a genuinely size-bounded filesystem shared by two containers on this host, so the staging reserve can be exercised by a real free-space refusal rather than by raising the reserve or by a mocked `shutil.disk_usage`?

Audit-282 establishes that nothing in `docs/` or `.ai/plans/` creates a size-constrained *shared* staging volume (F8), and that the only shipped proof of the capacity guard replaces `shutil.disk_usage` with a constant (F1b), so it proves arithmetic, not a constrained filesystem. R4 asks for a repeatable procedure.

Two facts about the current code define what the mechanism must satisfy:

1. **The measured path is the bucket, not the volume root.** `staging_capacity.available_bytes()` (`src/mkobi/utils/staging_capacity.py:174-193`) measures `shutil.disk_usage(path)` on the configured staging root; the root is `UploadSettings.temp_dir`, fed from `UPLOAD__TEMP_DIR` (`docker/docker-compose.yml:228` for `app`, `:495` for `rq-worker`, both the `x-upload-temp-dir` anchor `:19` = `/app/data/tmp_uploads`). On Linux `shutil.disk_usage().free` is `statvfs` `f_bavail`, i.e. exactly the `Available` column of `df` for the filesystem that holds that path.
2. **A positive reserve refuses before the filesystem can.** `require_capacity` (`:394-520`) refuses when `available - reserve < required`; `_write_admitted_block` (`src/mkobi/api/routes/upload.py:225-290`) re-admits every block against that same guard. So for any write the application preflights, the *application* refusal necessarily precedes `ENOSPC` whenever `reserve > 0`. A real `ENOSPC` is therefore only reachable for a writer that does not go through the preflight — the application's own `is_storage_exhausted` mapping (`upload.py:284-290`, `ingestion_batch_service.py:332`, `file_processing.py:265`, `package_batch.py:575`, `ingestion_batch_worker.py:913`) exists precisely because such writers do exist.

Both facts shape the demonstration and the integration statement below.

---

## 2. Premises, verified before relying on them

Reacting to the dispatch audit's three facts (no pull; loop devices and `CAP_SYS_ADMIN` are available but must be re-verified; only a throwaway compose under `.ai/tmp` may be written), every premise was re-measured here. All probes used the already-cached images `postgres:19-bookworm` and `alpine:latest`; **no image was pulled or built**.

| Premise | Result | Evidence |
| --- | --- | --- |
| `CAP_SYS_ADMIN` and full capability set in a privileged container | **present** | `CapEff: 000001ffffffffff`, `Seccomp: 2` in `postgres:19-bookworm` (`--privileged`) |
| Loop devices exist and are usable | **present** | `/dev/loop-control` (c, 10,237) and `/dev/loop0` (b, 7,0); `losetup -f --show` returned **`/dev/loop2`**. `loop0`/`loop1` are Docker Desktop's own `isocache` ISO devices and were left untouched |
| `ext4` is a supported filesystem in the VM | **present** | `/proc/filesystems` contains `ext4`; `mkfs.ext4` is at `/usr/sbin/mkfs.ext4` |
| The toolkit is absent from `alpine` but present in the Debian-based cached image | **confirmed** | `postgres:19-bookworm` carries `losetup`, `mkfs.ext4`, `mke2fs`, `truncate`, `mount`, `umount`, `findmnt`, `nsenter` |
| A container can mount into the **Docker VM's** mount namespace (needed so the daemon can bind the filesystem into other containers) | **works** | `docker run --privileged --pid=host … nsenter -t 1 -m -- mount …` → `mount rc=0`; the mount was then visible to unrelated containers |
| Two containers can mount the same bounded filesystem | **works, twice** | Demo A: both containers report the same device `/dev/loop2`; Demo B: both report one `tmpfs`, and a file written in one is read by the other (§4, §5) |
| Docker VM memory | **3.83 GiB** | `MemTotal=4106452992`, `NCPU=8` |
| Storage backing the named volumes | `/dev/sdd`, **1006.9 GiB total, 830.6 GiB free** at measurement | `df -h /v` inside a container bound to a plain volume. The VM init root `/` is a separate 2.0 GiB overlay and does **not** hold volumes |
| Host free space | **54.64–54.67 GiB** across the whole session | `[System.IO.DriveInfo]::new('C').AvailableFreeSpace`; exact readings in §6 |

A predecessor claim had to be corrected by measurement, and it matters:

> Audit F8 says "a `tmpfs` cannot be shared between `app` and `rq-worker`". That is true of the compose `tmpfs:` **key** (the pattern the base file uses for the multipart spool at `:379-380`: each container gets its own instance). It is **not** true of a `tmpfs` **volume**: a `local`-driver volume is mounted once by the daemon and reference-counted across consumers, so all consumers share one mount. Measured in §5.

---

## 3. Alternatives matrix

Six axes as the task names them. Every cell carries its source: **M** = measured on this host during this task; **D** = mechanism/documentation fact; **U** = unverified. One row per credible mechanism found.

| # | Mechanism | Shared visibility to both services | Real capacity enforcement | Privilege / setup cost | Blast radius if it fails | Cleanup | Reproducibility |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **C1** | **Loopback ext4 image** on a dedicated backing volume, formatted, and mounted **in the Docker VM mount namespace** over a named volume's `_data` | **Yes — M.** Both containers report `/dev/loop2`, total `241 081 344` B, and read each other's files | **Yes — M.** `dd … conv=fsync` refused at `236 867 584` B written: `No space left on device`, `df` 100 % used, 0 available | **High — M.** Requires a `--privileged --pid=host` helper container and `nsenter -t 1 -m` into the VM namespace; a `bind-propagation=rshared` shortcut is **not** available (`/tmp` is a private 391 MiB tmpfs: *"path /tmp/mkobi-398 is mounted on /tmp but it is not a shared mount"*) | **The VM disk first, then the host.** A mis-sized image is a fixed-size file on `/dev/sdd` (830.6 GiB free); growth beyond the VM disk's allocation would grow the host virtual disk (`C:` has 54.64 GiB free). The image size *is* the bound, so the worst case is the declared number | **Four ordered steps — M.** `compose down` → `umount` → `losetup -d` → `docker volume rm`. The mount **survives `compose down`** (measured) and `docker volume rm` then fails *"volume is in use"* (measured) | **Yes — M.** Deterministic and scriptable; the image is an ordinary file, so staging data **persists** across container stop/start and daemon volume unmount |
| **C2** | **Size-capped `tmpfs` named volume** (`local` driver, `type=tmpfs`, `o=size=…`) | **Yes — M.** Both containers report one `tmpfs` of `268 435 456` B; a file written in `writer-a` was read by `writer-b` | **Yes — M.** Refused at exactly `268 431 360` B: `No space left on device`, 100 % used, 0 available | **None — M.** `docker volume create --driver local --opt type=tmpfs --opt device=tmpfs --opt o=size=…`; no privileged container, no loop device, no VM-namespace entry. Compose-native (`driver_opts`) | **The VM's RAM.** Contents are page-cache pages: a mis-sized volume can take up to `size=` out of 3.83 GiB and starve `db`/`app`/`rq-worker`. The bound is exact, so a 256 MiB volume can only ever cost 256 MiB | **One step — M.** `docker compose down` then `docker volume rm` (the daemon unmounts when the last consumer exits) | **Partly — M.** Reproducible and trivial, but **contents are lost when the last consumer exits** (measured: a file written in one run was absent in the next; the volume definition survived). Also loses staging state on a full stack restart |
| **C3** | Named volume on the **default `local` driver**, with `o=size=…` | Yes (D) | **No — M.** A plain volume exposes the whole VM data disk (`/dev/sdd 1006.9 G`, 830.6 G free) and accepted a 100 MiB write with no bound. A bare `size=` is not a knob: `docker volume create --opt o=size=67108864` fails *"missing required option: device"* — the local driver only passes `mount(8)` options | None | Whole VM disk | One step | Yes | 
| **C4** | Per-container **`--storage-opt size=`** (container writable layer quota) | **No** — a writable-layer quota is per container by definition, so it cannot bound a shared path | **No — M.** Accepted without error on `overlayfs` and **silently ignored**: a container started with `--storage-opt size=10485760` wrote 32 MiB successfully | None | None (no effect) | n/a | n/a — a trap: looks like a bound, is not one on this driver. Also cannot be expressed for a shared volume |
| **C5** | **Docker Desktop / WSL2 disk quota** (VM disk size, WSL `--vhd-size`, project quotas) | n/a | **Not a per-path bound (D).** The Docker Desktop disk-size setting sizes the whole virtual disk; it is global to every stack, worktree and volume on the machine. Whether the VM data filesystem is mounted with `prjquota` (which would allow a per-directory quota) is **U** — not inspected, and no supported Docker CLI/Compose surface exposes a per-volume quota | Requires a Docker Desktop restart to change the disk size; a per-directory quota would need a formatting/remount decision on the whole VM, owned by the maintainer | **Whole machine** — every other stack and worktree | Resizing back is a VM disk operation, not a container operation | **No (D)** for this use case; **U** for the `prjquota` variant |
| **C6** | Named volume **pre-filled with a filler file** leaving a declared headroom (audit R4's first suggestion) | Yes (D) | **No (D).** Free space is not a bound: any writer (or the app's own `cleanup_stale_temp_files` pressure sweep and the `batches/**` accounting walk) can delete or be refused around the filler, and the "bound" moves with the filler's size. It also consumes the full declared headroom on disk *before* the test starts | None | Same as a plain volume | One step, but the filler must be re-created per run and must not be swept | **No.** Rejected on mechanism grounds; **not executed**, because no measurement could turn "free space" into "capacity" |
| **C7** | **FUSE filesystem with a size limit** | Would be (D) if mounted in the VM | Would be (D) | High: `/dev/fuse`, privileged mount, and the same VM-namespace problem as C1; no FUSE tooling exists in the cached images | Same as C1 plus a userspace daemon | Unmount + daemon stop | **U** — not attempted; adds a dependency for no property C1 lacks |
| **C8** | Compose `tmpfs:` key per service (the base file's **spool** pattern, `docker-compose.yml:379-380`) | **No — D.** Each container gets its own instance; that is intentional for the multipart spool and is why F8's sentence is correct for this *shape* | Yes, per instance | None | Per container | With the container | Yes, but it cannot satisfy "shared" |

**Reading of the matrix.** Only **C1** and **C2** satisfy the two mandatory properties (shared *and* enforced), and both are demonstrated end to end in §4 and §5. C1 is the stronger mechanism — persistence, disk-backed so the bound is not capped by 3.83 GiB of RAM — at the price of a privileged helper and a four-step cleanup. C2 is far cheaper and is the right choice when the declared bound is small (well under ~512 MiB) and the staging area does not need to survive a full stop of both services.

---

## 4. Demonstration A — loopback ext4 image shared by two containers

Harness: a throwaway compose file under `.ai/tmp/398` (project `mkobi-research-398`) with two services, `writer-a` and `writer-b`, both mounting one external volume at `/staging`. The volume's `_data` directory is the mountpoint of a 256 MiB ext4 filesystem.

```
# 1. volumes (both labelled com.mkobi.research=398)
docker volume create --label com.mkobi.research=398 mkobi-398-backing     # holds the image
docker volume create --label com.mkobi.research=398 mkobi-398-staging     # becomes the mountpoint

# 2. one privileged helper, then it exits (nothing long-lived, --network none)
docker run --rm --privileged --pid=host --network none \
  -v mkobi-398-backing:/backing --entrypoint sh postgres:19-bookworm -c '
    truncate -s 268435456 /backing/staging.img
    LOOP=$(losetup -f --show /backing/staging.img)
    mkfs.ext4 -q -F -L mkobi369 $LOOP
    nsenter -t 1 -m -- mkdir -p /var/lib/docker/volumes/mkobi-398-staging/_data
    nsenter -t 1 -m -- mount $LOOP /var/lib/docker/volumes/mkobi-398-staging/_data'
```

Setup transcript (verbatim):

```
== create fixed-size image ==
-rw-r--r-- 1 root root 268435456 Dec 11 15:47 /backing/staging.img
== attach loop device ==
loop=/dev/loop2
== format ext4 ==
mkfs.ext4 rc=0
== mount into the Docker VM (PID 1) mount namespace ==
mount rc=0
/dev/loop2 /var/lib/docker/volumes/mkobi-398-staging/_data ext4   229.9M
```

Both containers, created by one compose file:

```
$ docker compose -p mkobi-research-398 -f .ai/tmp/398/compose.yml up -d
 Container mkobi-research-398-writer-a-1 Started
 Container mkobi-research-398-writer-b-1 Started

--- writer-a
39d22f9116aa
Filesystem                Size      Used Available Use% Mounted on
/dev/loop2              229.9M     14.0K    213.1M   0% /staging
/dev/loop2           241081344     14336 223451136   0% /staging

--- writer-b
e9fd4d68fe09
Filesystem                Size      Used Available Use% Mounted on
/dev/loop2              229.9M     14.0K    213.1M   0% /staging
/dev/loop2           241081344     14336 223451136   0% /staging
```

Same device, same byte-for-byte capacity, same used/inode accounting — one filesystem, two mount namespaces. Shared visibility, cross-container:

```
== shared visibility: writer-a writes, writer-b reads ==
writer-a: -rw-r--r--  1 root root  20 Dec 11 15:47 shared-proof.txt
writer-b reads: written-by-writer-a
```

Induced bound and the real refusal:

```
== fill writer-a until the filesystem refuses ==
dd: error writing '/staging/fill-a.bin': No space left on device
226+0 records in
225+0 records out
236867584 bytes (225.9MB) copied, 0.948196 seconds, 238.2MB/s
Filesystem                Size      Used Available Use% Mounted on
/dev/loop2              229.9M    225.9M         0 100% /staging

== the bound holds for the second container too (writer-b) ==
dd-exit=1
dd: error writing '/staging/fill-b.bin': No space left on device
1+0 records in
0+0 records out
0 bytes (0B) copied, 0.000982 seconds, 0B/s
Filesystem           1-blocks       Used Available Use% Mounted on
/dev/loop2           241081344 236884992         0 100% /staging

== writer-a retry with a captured exit status ==
dd-exit=1
dd: error writing '/staging/fill-a2.bin': No space left on device
0+0 records out
0 bytes (0B) copied, 0.000947 seconds, 0B/s
```

Notes that a later reader must not lose:

- The refusal is the **filesystem's**, `ENOSPC` rendered by `dd`/`write(2)`; `dd`'s exit status is **1** when captured without a pipeline (`dd-exit=0` in the first block is `tail`'s status leaking through the pipe, not `dd`'s — the corrected runs show 1).
- Written ceiling: **236 867 584 B (225.9 MiB)** into an image declared at **268 435 456 B (256 MiB)**; the filesystem reported **241 081 344 B (229.9 MiB)** total because ext4 metadata and its 5 % root-reserve are inside the image. Therefore: *the image size bounds the filesystem, and the filesystem reports slightly less than the image.* A criterion that asserts "effective capacity equals the declared bound" must quote the filesystem's reported total, not the image size.
- A 1-byte `printf` as **root** still succeeded after the refusal (ext4 reserved blocks are usable by root) while a 1 MiB write failed. The production services run as **uid 100 / gid 101** (the numbers the base compose uses for the spool, `docker-compose.yml:376-380`), where `f_bavail` — the value `shutil.disk_usage().free` returns — reaches 0 exactly at the point of refusal.
- The mount is host-side visible and unique:

```
== DEMONSTRATION A host-side view (Docker VM mount table) ==
/dev/loop2 /var/lib/docker/volumes/mkobi-398-staging/_data ext4   229.9M
-rw-r--r-- 1 root root 268435456 Dec 11 15:48 staging.img
attached loop devices:
/dev/loop1: … docker-desktop.iso …     # Docker Desktop's own, untouched
/dev/loop2: [2096]:236858 (/staging.img)   # this demonstration
/dev/loop0: … docker-wsl-cli.iso …     # Docker Desktop's own, untouched
```

---

## 5. Demonstration B — size-capped `tmpfs` named volume

```
$ docker volume create --driver local --opt type=tmpfs --opt device=tmpfs \
    --opt o=size=268435456,mode=0777 mkobi-398-tmpfs
options: {"device":"tmpfs","o":"size=268435456,mode=0777","type":"tmpfs"}

--- writer-a
tmpfs                   256.0M         0    256.0M   0% /staging
tmpfs                268435456         0 268435456   0% /staging

--- writer-b
tmpfs                   256.0M         0    256.0M   0% /staging
tmpfs                268435456         0 268435456   0% /staging

writer-a writes /staging/shared-proof.txt; writer-b reads: written-by-writer-a

dd-exit=1
dd: error writing '/staging/fill-b.bin': No space left on device
256+0 records in
255+0 records out
268431360 bytes (256.0MB) copied, 0.409510 seconds, 625.1MB/s
Filesystem                Size      Used Available Use% Mounted on
tmpfs                   256.0M    256.0M         0 100% /staging
```

The reported size equals the declared `size=` exactly (268 435 456 B), and the refusal lands one page short of it. No privileged container, no loop device, no VM-namespace entry.

Its one measured weakness, which decides between C1 and C2:

```
== persistence probe: tmpfs volume across the last consumer exiting ==
run 1: -rw-r--r-- 1 root root 6 a.txt
run 2 (after run 1 exited): total 0
tmpfs                    64.0M         0     64.0M   0% /v
```

The volume **definition** survives; the **contents** do not. With one consumer still up (`rq-worker` running while `app` restarts) the mount stays and data survives; once every consumer is gone the daemon unmounts it and the staging area is empty on the next start.

---

## 6. Host, checkout, sibling-worktree and volume inventories

All four inventories were captured **before** and **after** the demonstrations and the integration check.

### 6.1 Host disk

| Point | Free | Source |
| --- | --- | --- |
| Before | **54.64 GiB** of 419.54 GiB | `DriveInfo('C')` |
| While both 256 MiB bounds were populated (Demo A image + Demo B tmpfs) | **54.64 GiB** | `DriveInfo('C')` |
| After all cleanup | **58 664 923 136 B = 54.64 GiB**, later **58 705 966 048 B = 54.67 GiB** | `DriveInfo('C')` |

The controlled probe that settles "does a VM-internal write consume host space":

```
F0 host free bytes = 58705784832
write 500 MiB into a Docker VM volume: 524288000 bytes copied
F1 host free bytes (during) = 58705383424 ; delta = 0.4 MiB
F2 host free bytes (after removal) = 58705383424 ; delta vs F0 = 0.4 MiB
```

**Conclusion:** a 500 MiB write inside the Docker VM cost the Windows host **0.4 MiB**, and the 256 MiB bounds moved the host counter not at all. The Docker Desktop virtual disk was already allocated for this region, so VM-internal writes do not draw on `C:` until that allocation is exhausted. **Nothing was filled beyond the declared bound, and in fact no measurable host space was consumed at all.** The exact virtual-disk allocation policy was not inspected (the `.vhdx` path is outside this session's read permission) — see §9.

### 6.2 Main checkout

| | Before | After |
| --- | --- | --- |
| `git -C C:\py_dev\mkobi rev-parse HEAD` | `41cd01c4dbd4ae583669b3058f1a3ae80183573f` | `41cd01c4` |
| `git status --porcelain` | *empty* | *empty* |

### 6.3 Sibling worktrees

Identical before and after, all six entries, same revisions:

```
C:/py_dev/mkobi                                41cd01c4 [feat/react]
C:/py_dev/mkobi/.worktrees/cosmic-eagle        a5094139 [worktree/mkobi-cosmic-eagle-97a59c66]
C:/py_dev/mkobi/.worktrees/eager-moon          b1eaf35d [worktree/mkobi-eager-moon-b15a2c2e]
C:/py_dev/mkobi/.worktrees/gentle-planet       41cd01c4 [worktree/mkobi-gentle-planet-f484d788]
C:/py_dev/mkobi/.worktrees/shiny-island        5e924263 [worktree/mkobi-shiny-island-7df7423c]
C:/Users/Om/.local/share/kilo/worktree-pool/mkobi-0ca5e751105b/amusing-teller  b18749bb (detached HEAD)
```

The five live stacks belonging to the main checkout and to `gentle-planet` (`mkobi-app-1` … `mkobi-gentle-planet-f484d788-frontend-1`, `buildx_buildkit_default` and a foreign service) were up throughout and were never addressed.

### 6.4 Docker volumes and containers

| Inventory | Before | After |
| --- | --- | --- |
| Volumes | 10: `buildx_buildkit_default_state`, `code_base_foreign_data`, `mkobi-gentle-planet-f484d788_{app_data,frontend_vite_cache,postgres19_data,redis8_data}`, `mkobi_{app_data,frontend_vite_cache,postgres19_data,redis8_data}` | **the same 10** |
| Containers | 14 (5 `mkobi-*`, 5 `mkobi-gentle-planet-*`, `buildx_buildkit_default`, a foreign service, …) | **the same 14**, same health states |
| Loop devices | `loop0`, `loop1` (Docker Desktop ISO cache) | **`loop0`, `loop1` only** — `loop2` detached |
| Networks matching `research` | — | **none** |
| Mounts containing `398` in the VM | — | **0** |

Created and removed by this task, all verified gone: volumes `mkobi-398-backing`, `mkobi-398-staging`, `mkobi-398-tmpfs`, `mkobi-398-probe2`, `mkobi-398-plain`, `mkobi-398-accounting`, `mkobi-398-nosize` (attempted, never created), `mkobi-398-nested-staging`, `mkobi-research-398-n_app_data`; compose projects `mkobi-research-398`, `mkobi-research-398-b`, `mkobi-research-398-n` with their networks and containers; loop device `/dev/loop2`; the VM directory `/tmp/mkobi-398` and the `/tmp/mkobi-398/staging` mount attempt.

---

## 7. Integration path for task 458 (stated, not implemented)

### 7.1 The exact mount

`app` and `rq-worker` must each receive the bounded filesystem **at the bucket**, nested under the existing `app_data:/app/data` mount, in the task 367 acceptance override (`docker/docker-compose.acceptance.yml`):

```yaml
services:
  app:
    volumes:
      - staging_bounded:/app/data/tmp_uploads      # bounded; same target as UPLOAD__TEMP_DIR
  rq-worker:
    volumes:
      - staging_bounded:/app/data/tmp_uploads

volumes:
  staging_bounded:
    external: true
    name: ${MKOBI_ACCEPTANCE_STAGING_VOLUME:?the bounded staging volume must be provisioned first}
```

Why exactly this path, and not the volume root:

- `UPLOAD__TEMP_DIR` is `/app/data/tmp_uploads` for both services (`docker-compose.yml:19`, `:228`, `:495`), and `staging_capacity.available_bytes()` measures whatever filesystem holds it. Bound the bucket and the reserve guard measures the bound; bound `/app/data` instead and every artefact under `batches/`, `users/` and the log family would compete for the same small filesystem.
- Nested mounts work and are ordered parent-then-child by Docker: measured `/app/data` → `/dev/sdd 1006.9G`, `/app/data/tmp_uploads` → `tmpfs 256.0M`, in **both** services, with a file written by `app` visible to `rq-worker`.
- `external: true` is a **safety guard, not a style choice**: if the provisioning step did not run, compose refuses to start rather than silently mounting an empty unbounded directory —
  `up without provisioning (exit=1): external volume "mkobi-398-nested-staging" not found`.
- The bucket must be writable by the production uid: measured `id; touch /app/data/tmp_uploads/…` as uid `100:101` → `nonroot-writable`, and `rq-worker` sees the same inode owner. Provisioning must therefore `chown 100:101` and `chmod 0700` the filesystem root (for C2 the equivalent is `uid=100,gid=101,mode=0700` in the driver options, which the base file already uses for the spool at `:380`).

### 7.2 Mechanism choice, by declared bound

| Bound | Mechanism | Provisioning | Cleanup |
| --- | --- | --- | --- |
| ≤ ~512 MiB, staging need not survive a full stop | **C2** — `local` volume, `type=tmpfs, device=tmpfs, o=size=<bound>,uid=100,gid=101,mode=0700` | one `docker volume create` | `compose down` then `docker volume rm` |
| > ~512 MiB, or the staging area must survive a restart | **C1** — loopback ext4 image | `truncate` → `losetup` → `mkfs.ext4` → `nsenter -t 1 -m -- mount` over the volume's `_data`, then `chown 100:101`, `chmod 0700` | `compose down` → `umount` → `losetup -d` → `docker volume rm` |

The recommended default for 458 is **C2 at 256 MiB** (the bound used in the demonstrations): no privilege, no loop device, no VM-namespace entry, exactly bounded, and far below the RAM the six-service stack needs. Choose **C1** only if the recorded bound must exceed the RAM the VM can spare or the scenario must survive a full stop of both services.

### 7.3 Worktree-derived identity

The volume must be named from `Get-StackIdentity` (`Makefile.ps1:105-187`) rather than from a literal, because an **external** volume ignores the compose project prefix — its `name:` is exactly what is passed:

- `$Stack.DevProject` = `mkobi-<slug>-<pathHash>` (here `mkobi-cosmic-eagle-97a59c66`), `$Stack.TestProject` = `mkobi-test-…`, `ImageTag` = `local-<devProject>` (`:184`);
- the acceptance volume should be `<project>-acceptance-staging`, e.g. `mkobi-cosmic-eagle-97a59c66-acceptance-staging`, passed as `MKOBI_ACCEPTANCE_STAGING_VOLUME`;
- the backing volume (C1 only) follows the same rule, e.g. `<project>-acceptance-staging-backing`;
- this cannot collide with `mkobi_app_data`/`mkobi_postgres19_data` (the main checkout's live volumes, currently up), with `mkobi-gentle-planet-f484d788_*` (a sibling worktree, currently up), or with any other checkout, because the path hash is unique per worktree root. Note the 63-character project-name truncation at `:139-140` — the derived volume name must be truncated/checked the same way.

The acceptance override is rendered by the lane with its own `-p`/`COMPOSE_PROJECT_NAME` (task 367), so the project-scoped `app_data` and network stay isolated while the bounded volume is addressed by its explicit `name:`.

### 7.4 How it composes with the existing ownership and cleanup guards

| Guard | What it covers today | What 458 must add |
| --- | --- | --- |
| `Assert-ProjectOwnership` (`:957-1011`) / `Assert-StackOwnership` (`:1013-1019`) | Containers only, via `com.docker.compose.project` + `com.docker.compose.project.working_dir` compared to this checkout | Nothing — the bounded volume carries no compose project label. The lane must label it (`com.mkobi.acceptance.worktree=<project>`) and assert that label before removing it. Never `docker volume prune`. |
| `Invoke-FullClean` (`:3934-3966`) | `down -v` for `$DevProject` and `$TestProject` | **An external volume is not removed by `down -v`.** The bounded volume's removal is the acceptance scenario's own cleanup step, in the order in §7.2. Measured hazard: the C1 mount **survives `compose down`**, and `docker volume rm` then fails `volume is in use` — so the order is not cosmetic. |
| `Assert-WorktreeCleanupAllowed` (`:3899-3932`) | Green-tree / integrated-tip gate before `--worktree-only` teardown | Nothing. The acceptance cleanup runs inside the lane; it must not be routed through `fullclean`, which would also require an integrated tip. |
| The positive reserve (`docker-compose.yml:301`, default 4 GiB) | The staging guard's operating value | **Kept positive and never raised.** See §8 A4. |

### 7.5 The reserve-versus-bound arithmetic (a hard coupling)

`require_capacity` refuses when `available - reserve < required`. Therefore the declared bound must **exceed** the positive reserve the run uses, or the very first admission is a reserve refusal on an empty bounded filesystem. On this host the base default reserve (4 GiB) cannot be paired with a small bound: with `reserve = 4 GiB` a 256 MiB filesystem refuses everything immediately, and with C2 the bound would have to exceed the VM's total RAM. Two honest combinations exist:

- **small bound + declared small positive reserve** (recommended: bound 256 MiB, reserve 64 MiB, both recorded in the evidence); or
- **large bound + the 4 GiB reserve** (C1 only: a >4 GiB loop image on the VM data disk, which has 830.6 GiB free — at the cost of filling the filesystem with >4 GiB of writes before any refusal is reachable).

Lowering the reserve in the acceptance environment is **not** the forbidden technique: the forbidden technique (audit R4, plan 90) is *raising* the reserve to fake scarcity. Here scarcity is the filesystem's, and the reserve remains enabled, non-zero and asserted.

---

## 8. Named adjustments for task 458

The verdict is `go-with-changes`; these are the changes, each traceable to a measurement above.

| # | Adjustment | Evidence |
| --- | --- | --- |
| **A1** | Mount the bounded filesystem at the **bucket** `UPLOAD__TEMP_DIR` (`/app/data/tmp_uploads`) in **both** `app` and `rq-worker`, as a nested mount under `app_data:/app/data`. Never at `/app/data`. | `staging_capacity.available_bytes()` measures `UploadSettings.temp_dir`; measured nested mounts in both services (§7.1) |
| **A2** | Declare the volume `external: true` with an identity-derived `name:`, so a missing provisioning step fails loudly instead of mounting an unbounded empty directory. | `external volume "…" not found`, exit 1 (measured) |
| **A3** | Select the mechanism by bound: **C2** (`tmpfs` volume) for bounds ≤ ~512 MiB where staging need not survive a full stop; **C1** (loopback ext4) for larger bounds or when it must. Document both, with the chosen one recorded in the run's evidence. | §3, §4, §5, §5 persistence probe |
| **A4** | Declare and record a **positive** reserve strictly below the declared bound. Do not keep the 4 GiB default with a small bound, and never raise the reserve or set it to 0. | §7.5, `docker-compose.yml:301`, `staging_capacity.py:394-520` |
| **A5** | Produce the real `ENOSPC` with a writer that **does not preflight against the reserve** — the module's own direct write at the staging path inside the app container — and assert the app-level `503 UPLOAD_STORAGE_UNAVAILABLE` + `Retry-After` refusal **separately**. With a positive reserve the application refusal necessarily precedes the filesystem refusal for any app-mediated block write, so a design that expects `ENOSPC` from an ordinary upload cannot pass. | `upload.py:225-290` (`_write_admitted_block`), `staging_capacity.is_storage_exhausted` (`:384-391`), §1 fact 2 |
| **A6** | Provision and clean up in the measured order, with labels: create → `truncate`/`losetup`/`mkfs.ext4`/`nsenter -t 1 -m -- mount` (C1) or `volume create` (C2) → `chown 100:101`/`chmod 0700`; cleanup `compose down` → `umount` → `losetup -d` → `docker volume rm`. Add a label-based ownership assertion for the volume, because `Assert-ProjectOwnership` covers containers only and `down -v` does not remove an external volume. | `volume is in use` after `down`; mount survived `down`; uid 100:101 write proof |
| **A7** | Quote the bound as the **filesystem's reported total**, not the image size, when asserting "effective capacity equals the declared bound": ext4 on a 256 MiB image reports 241 081 344 B; `tmpfs` reports the declared size exactly. | Demo A vs Demo B `df -B1` |

---

## 9. Explicitly unverified

Marked rather than asserted:

1. **Whether the Docker Desktop virtual disk is preallocated** (which is why 500 MiB of VM-internal writes cost the host 0.4 MiB). The `.vhdx` path is outside this session's read permission. What *is* settled: no measurable host free-space was consumed, and the C1 image size bounds the filesystem exactly.
2. **Whether the VM data filesystem supports project quotas (`prjquota`)** — not inspected; this is the only route by which C5 could bound a per-directory tree, and it would be a machine-wide formatting decision, not a lane decision.
3. **Behaviour across a Docker Desktop restart.** Not exercised (it would stop five live stacks owned by other worktrees). By construction the C1 mount lives in the VM mount namespace and would not survive a VM restart, while the image file would — re-mounting is repeatable without reformatting. C2 contents would be lost. Neither claim was measured.
4. **Whether `app`/`rq-worker` — rather than two stand-in containers — accept the mount** with their real `read_only: true`, non-root user and read-only rootfs. Task 457's demonstration stops at the filesystem property by design; mounting the real services is task 458's acceptance through the task 367 lane.
5. **`--storage-opt size=` behaviour on a non-overlayfs driver.** Only `overlayfs` was measured (silently ignored). Irrelevant to this design, recorded because it is a plausible-looking dead end.
6. **FUSE (C7)** — not attempted.

---

## 10. What this settles against the audit

| Finding | Status after this gate |
| --- | --- |
| **F8** — "no documented mechanism creates a genuinely size-constrained *shared* staging volume; the Docker `local` driver has no size option and a tmpfs cannot be shared between app and rq-worker" | **Mechanism exists and is demonstrated.** The `local` driver does have no size option for a disk-backed volume (measured: a plain volume exposes 1006.9 GiB, and a bare `size=` is rejected) — that half of F8 stands. The tmpfs half is correct only for the per-container `tmpfs:` key; a `tmpfs` **volume** is shared (measured). |
| **R4** — "document the constrained-volume procedure … and the reserve value it assumes" | **Addressed for 458** by §7 and the seven adjustments; the procedure and its reserve coupling are now specified with measurements rather than suggested. |
| **F1b** — mocked `shutil.disk_usage` cannot exercise a real refusal | Unchanged in scope (458 resolves it), but this gate supplies the mechanism that makes a real refusal reachable: a genuine `ENOSPC` at the staging path, reproduced twice. |

---

## 11. Reproduction harness

The harness is throwaway and is **not** committed. It consisted of three files under `.ai/tmp/398` (deleted after this report was written; the content is reproduced below so the run is repeatable):

`compose.yml` — two writers, one external bounded volume (C1 and the C2 variant differ only in the volume's name):

```yaml
services:
  writer-a:
    image: alpine:latest
    command: ["sleep", "7200"]
    volumes: [staging:/staging]
  writer-b:
    image: alpine:latest
    command: ["sleep", "7200"]
    volumes: [staging:/staging]
volumes:
  staging:
    external: true
    name: mkobi-398-staging
```

`compose-tmpfs.yml` — identical, `name: mkobi-398-tmpfs`.

`compose-nested.yml` — the integration shape of §7.1: `app_data:/app/data` plus `staging_bounded:/app/data/tmp_uploads` in two services, with the `external: true` guard and the `${MKOBI_ACCEPTANCE_STAGING_VOLUME:?…}` requirement.

Exact command sequence for C1 (C2 is the `docker volume create --driver local --opt type=tmpfs …` line plus the same compose run):

```
docker volume create --label com.mkobi.research=398 mkobi-398-backing
docker volume create --label com.mkobi.research=398 mkobi-398-staging
docker run --rm --privileged --pid=host --network none -v mkobi-398-backing:/backing \
  --entrypoint sh postgres:19-bookworm -c '
    truncate -s 268435456 /backing/staging.img
    LOOP=$(losetup -f --show /backing/staging.img)
    mkfs.ext4 -q -F -L mkobi369 $LOOP
    nsenter -t 1 -m -- mkdir -p /var/lib/docker/volumes/mkobi-398-staging/_data
    nsenter -t 1 -m -- mount $LOOP /var/lib/docker/volumes/mkobi-398-staging/_data'
docker compose -p mkobi-research-398 -f .ai/tmp/398/compose.yml up -d
# … mount checks, cross-container read, fill to ENOSPC …
docker compose -p mkobi-research-398 -f .ai/tmp/398/compose.yml down --remove-orphans
docker run --rm --privileged --pid=host --network none --entrypoint sh postgres:19-bookworm -c '
  nsenter -t 1 -m -- umount /var/lib/docker/volumes/mkobi-398-staging/_data
  losetup -d /dev/loop2'
docker volume rm mkobi-398-staging mkobi-398-backing
```

No image was pulled or built; `postgres:19-bookworm` and `alpine:latest` were already cached. No tracked file was modified by the demonstration.

---

**Verdict: `go-with-changes`** — a genuinely size-bounded shared filesystem is reproducible on this host (two mechanisms, both executed, both refusing with a real `ENOSPC` shared by two containers), and task 458 proceeds with the seven named adjustments above, of which A1 (the bucket mount point), A4 (bound above a positive reserve) and A5 (the non-preflighting writer) are load-bearing.
