# 0059: Uploaded exports are read in a separate, locked-down worker process

Status: accepted, 2026-12-05

## Context

An import hands a file someone uploaded to C code. SQLite opens the Shearwater Cloud
export, zlib inflates each log, and libdivecomputer parses it. Until now that ran inside
the web process, which holds:

- every account's data, through the database;
- the app's secrets, in its environment (aisstream, RapidAPI, Copernicus);
- the network.

A crafted file that found a bug in any of those libraries would have all of that.

ADR 0025 asked for uploads to be parsed "in a separate, restricted process, not inside the
web process". ADR 0054 made that required before go-live. On 2026-12-04 Frank chose to
build it before the first deploy rather than before the first invitation, when he would
still be the only account.

## Decision

- **A worker process reads each export.** `thermocline.importers.worker` is started fresh
  for every import (`sandbox.WorkerReader`). It is the only place SQLite, zlib or
  libdivecomputer see an uploaded file. The web process and `flask import-shearwater`
  both go through it. The app never loads libdivecomputer.
- **What the worker is given:**
  - the upload, as a read-only file descriptor, and the file's name, never its folder;
  - the fingerprints already in the importer's log, so known dives are not parsed again
    (ADR 0005);
  - where libdivecomputer is, and its limits.

  It is not given the database or its path. Its environment is empty except for `PATH`,
  so no secrets. Its working folder is `/`.
- **Locked down before it reads.** The worker reads its input, loads libdivecomputer, and
  does once what would otherwise open a file later (libffi's trampolines, the time zone).
  Then it calls `sandbox.lock_down`:
  - no core files;
  - no writing to files (`RLIMIT_FSIZE` 0);
  - on Linux, a memory ceiling (`RLIMIT_AS`, `IMPORT_MEMORY_MB`);
  - on Linux, a seccomp filter. It refuses opening or creating files, sockets, running
    programs, io_uring, and inspecting, signalling or re-limiting other processes.
    Refused calls fail with `EPERM`. A call from another ABI (32-bit compatibility, x32)
    ends the process.

  Only then does it open the export, from memory (`sqlite3.deserialize`), with SQLite in
  defensive mode and `trusted_schema` off. An export saved in WAL mode is read as the
  rollback-journal file it is once on its own.
- **Limits from both sides:**
  - CPU time inside the worker (`IMPORT_CPU_S`);
  - a wall-clock timeout from the app (`IMPORT_TIMEOUT_S`);
  - a cap on how much of the worker's answer the app reads (`IMPORT_OUTPUT_MB`);
  - a cap on uploads (`MAX_CONTENT_LENGTH`, 128 MB, answered `413`).
- **The answer is checked, not trusted.** The worker answers one JSON document.
  `reading.reading_from_json` checks every field's type and size before anything is
  written. A worker that a crafted file took over can only send back dive data for the
  uploader's own log, which the file could have held anyway.
- **What a failure looks like:**
  - crash, timeout, oversized or malformed answer: `422`, "The file could not be read…
    Nothing was imported.", the detail (signal, stderr tail) in the log;
  - a Linux system that can't install the filter: `503`, imports off;
  - not an export: `400`, as before;
  - libdivecomputer missing: `503`, as before.

  The database is untouched in every case: the app writes only after a good answer, in
  one transaction.
- **macOS, for development only, has no seccomp.** There the worker runs with the limits
  alone. Linux, where the app is served (ADR 0054), refuses to read without the filter.

## Alternatives

- **A parser sidecar container** with no network, no data volume and its own user,
  working through a shared spool folder. It isolates more (a separate filesystem view),
  but adds a long-running service, a queue and a second deploy unit. Kept as the next
  step if the worker's limits ever prove too weak.
- **A container per import:** the app would need the Docker socket, which is root on the
  host.
- **bubblewrap, nsjail or user namespaces:** they need privileges or unprivileged user
  namespaces, which Docker's default seccomp profile refuses inside a container.
- **Landlock:** filesystem rules without privileges, but no network rules on Amazon
  Linux 2023's default 6.1 kernel. It is also more code than a filter that refuses
  `openat` outright, which a worker holding its input in memory can afford.
- **An allowlist seccomp filter:** stricter, but CPython's and glibc's system calls change
  between versions, so it would break on an image update. The denylist refuses what
  reaching data, the network or other processes needs.
- **Leave it in-process until the first invitation:** offered 2026-12-04; Frank chose
  before go-live.

## Evidence

All on 2026-12-04.

- **Tests:** `tests/test_import_sandbox.py`. The lock-down tests run on Linux, so in CI
  and the image.
  - **On the Mac:** 1265 passed, 7 skipped (the Linux-only tests).
  - **On Linux arm64,** under Docker's default seccomp profile: 1265 passed, 7 skipped
    (the serve-script tests, which need `lsof`).
- **Mutation checks,** on Linux arm64. Each protection was removed in turn, and a test
  failed every time:
  - the filter, `socket`, `execve`, the memory ceiling, the clean environment and the
    bare file name;
  - the answer check, the timeout, the output cap, the upload limit, and reading inside
    the app.

  Removing the file-write limit is caught on macOS. On Linux the filter refuses the open
  first.
- **The syscall numbers** in `sandbox.SYSCALLS` match the kernel's headers exactly, with
  no refused call left out:
  - arm64, 66 entries: `asm-generic/unistd.h` from the image's build stage;
  - x86_64, 79 entries: Debian trixie's `linux-libc-dev` `unistd_64.h`.

  `test_the_filter_refuses_the_calls_it_names` repeats the check wherever the headers are
  installed, which includes CI.
- **The image** (`scripts/smoke-image.sh`): `lock_down` holds under Docker's own filter,
  and the fixture imports through the worker ("added 2, already had 0").
- **Cost per import:** the fixture took 1 ms in-process, against 76 ms (macOS) and 91 ms
  (Linux arm64) through the worker. That is the median of 5, mostly Python starting. The
  worker's peak RSS was 39–41 MB.

## Consequences

- **Every new importer reads through the same worker.** Garmin `.fit` is next.
- **Each import costs one Python start,** about 0.1 s.
- **The filter is per architecture.** A new one (not arm64 or x86_64) is refused until its
  table is added and checked against its headers.
- **The answer is now a protocol** (`reading.reading_to_json` / `reading_from_json`). A
  field added to `ParsedDive` or `Sample` is added there too.
