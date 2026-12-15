"""The import worker's sandbox (ADR 0059).

An uploaded export is read by a separate Python process, ``thermocline.importers.worker``:
SQLite, zipfile, zlib and libdivecomputer (C) only ever see the file there. ``WorkerReader`` (the
app's side) starts the worker and checks what comes back; ``lock_down`` (the worker's
side) takes away what the worker no longer needs once it holds its input.

The worker is given:

- the upload, as a read-only file descriptor, and the file's name, never its folder;
- the fingerprints already in the importer's log, and where libdivecomputer is;
- an environment with nothing in it but ``PATH`` (no secrets), and ``/`` as its folder.

It runs with:

- a CPU-time limit, and from this side a wall-clock timeout;
- after reading its input (``lock_down``): no core files, no writing to files, and on
  Linux a memory ceiling and a seccomp filter. The filter refuses opening or creating
  files, sockets, running programs, io_uring, signalling or inspecting other processes,
  and changing their limits or priority. On Linux, a worker that cannot install the
  filter reads nothing and says so (``503``). macOS, for development only, has no
  seccomp: there the worker runs with the limits alone.

Its answer is one JSON document on stdout, read up to a size cap and checked field by field
(``reading.reading_from_json``) before the app writes anything.
"""

from __future__ import annotations

import ctypes
import errno
import json
import os
import platform
import resource
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .. import libdc
from .errors import NotAnExport
from .reading import BadReading, ExportReading, reading_from_json

# Config keys and their defaults (docs/api.md "Import").
DEFAULTS = {
    "IMPORT_TIMEOUT_S": 120,  # wall clock, from this side
    "IMPORT_CPU_S": 60,  # CPU time, inside the worker
    "IMPORT_MEMORY_MB": 1024,  # address space after the lock-down (Linux)
    "IMPORT_OUTPUT_MB": 256,  # the most this side reads back
}
WORKER = ("-I", "-B", "-X", "utf8", "-m", "thermocline.importers.worker")
WORKER_ENV = {"PATH": os.defpath}
STDERR_KEPT = 16 * 1024  # the tail of the worker's stderr, for the log
MESSAGE_LIMIT = 2000  # characters of a worker's message shown to a person
NOTHING_IMPORTED = "Nothing was imported."


class ImportWorkerFailed(Exception):
    """The worker did not produce a reading. ``str()`` is for people; ``detail`` for logs."""

    def __init__(self, message: str, detail: str = "", status: int = 422):
        super().__init__(message)
        self.detail = detail
        self.status = status


class SandboxUnavailable(OSError):
    """This system can't lock the worker down (Linux only; see the module docstring)."""


# --- the app's side ---------------------------------------------------------------------


@dataclass(frozen=True)
class WorkerReader:
    """A ``reading.Reader`` that reads each export in a fresh, locked-down worker."""

    libdc_path: str | None
    repo_root: str | None
    timeout_s: float = DEFAULTS["IMPORT_TIMEOUT_S"]
    cpu_s: int = DEFAULTS["IMPORT_CPU_S"]
    memory_mb: int = DEFAULTS["IMPORT_MEMORY_MB"]
    output_mb: int = DEFAULTS["IMPORT_OUTPUT_MB"]
    command: Sequence[str] | None = None  # tests only: a stand-in for the worker program

    def __call__(self, path: Path, known: frozenset[str], name: str | None = None) -> ExportReading:
        path = Path(path)
        request = {
            "name": name or path.name,
            "known": sorted(known),
            "libdc_path": self.libdc_path,
            "repo_root": self.repo_root,
            "cpu_s": int(self.cpu_s),
            "memory_mb": int(self.memory_mb),
        }
        program = list(self.command) if self.command else [sys.executable, *WORKER]
        with path.open("rb") as upload, tempfile.TemporaryFile() as asked:
            asked.write(json.dumps(request).encode())
            asked.flush()
            asked.seek(0)
            fds = (asked.fileno(), upload.fileno())
            argv = [*program, "--request-fd", str(fds[0]), "--upload-fd", str(fds[1])]
            returncode, out, err = self._run(argv, fds)
        return self._reading(returncode, out, err)

    def _run(self, argv: list[str], fds: tuple[int, ...]) -> tuple[int, bytes, bytes]:
        deadline = time.monotonic() + self.timeout_s
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=fds,
            env=WORKER_ENV,
            cwd="/",
        )
        try:
            out, err = self._collect(proc, deadline)
            try:
                returncode = proc.wait(timeout=max(0.05, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                raise self._too_long(err) from None
            return returncode, out, err
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stdout.close()
            proc.stderr.close()

    def _collect(self, proc: subprocess.Popen, deadline: float) -> tuple[bytes, bytes]:
        out, err = bytearray(), bytearray()
        cap = self.output_mb * 2**20
        with selectors.DefaultSelector() as waiting:
            waiting.register(proc.stdout, selectors.EVENT_READ, out)
            waiting.register(proc.stderr, selectors.EVENT_READ, err)
            while waiting.get_map():
                left = deadline - time.monotonic()
                if left <= 0:
                    raise self._too_long(err)
                for key, _ in waiting.select(left):
                    chunk = os.read(key.fd, 1 << 16)
                    if not chunk:
                        waiting.unregister(key.fileobj)
                        continue
                    key.data.extend(chunk)
                    if len(out) > cap:
                        raise ImportWorkerFailed(
                            f"The file could not be read: the reader's answer was over "
                            f"{self.output_mb} MB. {NOTHING_IMPORTED}",
                            detail=_tail(err),
                        )
                    del err[:-STDERR_KEPT]
        return bytes(out), bytes(err)

    def _too_long(self, err: bytes | bytearray) -> ImportWorkerFailed:
        return ImportWorkerFailed(
            f"The file could not be read: it took too long (over {self.timeout_s:g} s). "
            f"{NOTHING_IMPORTED}",
            detail=_tail(err),
        )

    def _reading(self, returncode: int, out: bytes, err: bytes) -> ExportReading:
        if returncode < 0 and -returncode == signal.SIGXCPU:
            raise ImportWorkerFailed(
                f"The file could not be read: it took too long (over {self.cpu_s} s of "
                f"processing). {NOTHING_IMPORTED}",
                detail=_tail(err),
            )
        if returncode != 0:
            raise ImportWorkerFailed(
                f"The file could not be read: the reader stopped unexpectedly "
                f"({_how(returncode)}). {NOTHING_IMPORTED}",
                detail=_tail(err),
            )
        try:
            answer = json.loads(out, parse_constant=_no_constants)
            if type(answer) is not dict:
                raise BadReading("the answer is not an object")
            if answer.get("ok") is True:
                return reading_from_json(answer.get("reading"))
            error, message = answer.get("error"), answer.get("message")
            if type(message) is not str:
                raise BadReading("an error without a message")
        except (ValueError, RecursionError) as exc:  # BadReading and JSON errors
            raise ImportWorkerFailed(
                f"The file could not be read: the reader's answer did not make sense. "
                f"{NOTHING_IMPORTED}",
                detail=f"{exc}; {_tail(err)}",
            ) from None
        shown = message[:MESSAGE_LIMIT]
        if error == "not_an_export":
            raise NotAnExport(shown)
        if error == "libdc_unavailable":
            raise libdc.LibDCUnavailable(shown)
        if error == "sandbox_unavailable":
            raise ImportWorkerFailed(
                f"Imports are off: this server cannot lock the file reader down ({shown}).",
                detail=message,
                status=503,
            )
        if error == "failed":
            raise ImportWorkerFailed(
                f"The file could not be read: the reader failed. {NOTHING_IMPORTED}",
                detail=message,
            )
        raise ImportWorkerFailed(
            f"The file could not be read: the reader's answer did not make sense. "
            f"{NOTHING_IMPORTED}",
            detail=f"unknown error {error!r}: {message}",
        )


def reader_from_config(config: Mapping) -> WorkerReader:
    def setting(key: str):
        return config.get(key, DEFAULTS[key])

    command = config.get("IMPORT_WORKER_COMMAND")
    return WorkerReader(
        libdc_path=config.get("LIBDC_PATH"),
        repo_root=config.get("REPO_ROOT"),
        timeout_s=setting("IMPORT_TIMEOUT_S"),
        cpu_s=setting("IMPORT_CPU_S"),
        memory_mb=setting("IMPORT_MEMORY_MB"),
        output_mb=setting("IMPORT_OUTPUT_MB"),
        command=tuple(command) if command else None,
    )


def _no_constants(name: str):
    raise ValueError(f"{name} is not a number this reader sends")


def _how(returncode: int) -> str:
    if returncode < 0:
        try:
            return signal.Signals(-returncode).name
        except ValueError:
            return f"signal {-returncode}"
    return f"exit status {returncode}"


def _tail(err: bytes | bytearray) -> str:
    return bytes(err[-STDERR_KEPT:]).decode("utf-8", "replace")


# --- the worker's side ------------------------------------------------------------------


def limit_cpu(seconds: int) -> None:
    """At most ``seconds`` of CPU time: SIGXCPU then, SIGKILL a little later."""
    _lower(resource.RLIMIT_CPU, seconds, seconds + 5)


def lock_down(memory_mb: int) -> None:
    """Take away what the worker no longer needs once it holds its input.

    Raises ``SandboxUnavailable`` on Linux if the seccomp filter can't be installed.
    """
    _lower(resource.RLIMIT_CORE, 0)
    _lower(resource.RLIMIT_FSIZE, 0)  # writes to files fail (CPython ignores SIGXFSZ)
    if not sys.platform.startswith("linux"):
        return  # development on macOS: no seccomp (module docstring)
    _lower(resource.RLIMIT_AS, memory_mb * 2**20)
    _install_seccomp()


def _lower(which: int, soft: int, hard: int | None = None) -> None:
    hard = soft if hard is None else hard
    _, current = resource.getrlimit(which)
    if current != resource.RLIM_INFINITY:
        soft, hard = min(soft, current), min(hard, current)
    resource.setrlimit(which, (soft, hard))


# Refused system calls, by name; each architecture maps the names it has to numbers.
REFUSED = {
    # opening, creating, renaming or removing files and folders
    "open", "openat", "openat2", "creat", "open_by_handle_at", "name_to_handle_at",
    "open_tree", "uselib", "mknod", "mknodat", "mkdir", "mkdirat", "rmdir", "rename",
    "renameat", "renameat2", "link", "linkat", "symlink", "symlinkat", "unlink",
    "unlinkat", "truncate", "chmod", "fchmodat", "fchmodat2", "chown", "lchown",
    "fchownat",
    # the network
    "socket", "socketpair", "connect", "bind", "listen", "accept", "accept4",
    # running programs, kernel interfaces a parser has no use for
    "execve", "execveat", "io_uring_setup", "io_uring_enter", "io_uring_register", "bpf",
    "perf_event_open", "userfaultfd", "keyctl", "add_key", "request_key", "mount",
    "umount2", "pivot_root", "chroot", "unshare", "setns", "kexec_load", "init_module",
    "finit_module", "fanotify_init",
    # other processes: inspecting, signalling, or changing their limits and priority
    "ptrace", "process_vm_readv", "process_vm_writev", "process_madvise", "kcmp",
    "pidfd_open", "pidfd_getfd", "pidfd_send_signal", "kill", "tkill", "tgkill",
    "rt_sigqueueinfo", "rt_tgsigqueueinfo", "prlimit64", "setpriority", "ioprio_set",
    "sched_setparam", "sched_setscheduler", "sched_setaffinity", "sched_setattr",
    "migrate_pages", "move_pages",
}  # fmt: skip

# From the kernel's syscall tables: asm-generic/unistd.h (arm64) and syscall_64.tbl.
SYSCALLS = {
    "aarch64": {
        "ioprio_set": 30, "mknodat": 33, "mkdirat": 34, "unlinkat": 35, "symlinkat": 36,
        "linkat": 37, "renameat": 38, "umount2": 39, "mount": 40, "pivot_root": 41,
        "truncate": 45, "chroot": 51, "fchmodat": 53, "fchownat": 54, "openat": 56,
        "unshare": 97, "kexec_load": 104, "init_module": 105, "ptrace": 117,
        "sched_setparam": 118, "sched_setscheduler": 119, "sched_setaffinity": 122,
        "kill": 129, "tkill": 130, "tgkill": 131, "rt_sigqueueinfo": 138,
        "setpriority": 140, "socket": 198, "socketpair": 199, "bind": 200, "listen": 201,
        "accept": 202, "connect": 203, "add_key": 217, "request_key": 218, "keyctl": 219,
        "execve": 221, "migrate_pages": 238, "move_pages": 239, "rt_tgsigqueueinfo": 240,
        "perf_event_open": 241, "accept4": 242, "prlimit64": 261, "fanotify_init": 262,
        "name_to_handle_at": 264, "open_by_handle_at": 265, "setns": 268,
        "process_vm_readv": 270, "process_vm_writev": 271, "kcmp": 272,
        "finit_module": 273, "sched_setattr": 274, "renameat2": 276, "bpf": 280,
        "execveat": 281, "userfaultfd": 282, "pidfd_send_signal": 424,
        "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427,
        "open_tree": 428, "pidfd_open": 434, "openat2": 437, "pidfd_getfd": 438,
        "process_madvise": 440, "fchmodat2": 452,
    },
    "x86_64": {
        "open": 2, "socket": 41, "connect": 42, "accept": 43, "bind": 49, "listen": 50,
        "socketpair": 53, "execve": 59, "kill": 62, "truncate": 76, "rename": 82,
        "mkdir": 83, "rmdir": 84, "creat": 85, "link": 86, "unlink": 87, "symlink": 88,
        "chmod": 90, "chown": 92, "lchown": 94, "ptrace": 101, "rt_sigqueueinfo": 129,
        "mknod": 133, "uselib": 134, "setpriority": 141, "sched_setparam": 142,
        "sched_setscheduler": 144, "pivot_root": 155, "chroot": 161, "mount": 165,
        "umount2": 166, "init_module": 175, "tkill": 200, "sched_setaffinity": 203,
        "tgkill": 234, "kexec_load": 246, "add_key": 248, "request_key": 249,
        "keyctl": 250, "ioprio_set": 251, "migrate_pages": 256, "openat": 257,
        "mkdirat": 258, "mknodat": 259, "fchownat": 260, "unlinkat": 263, "renameat": 264,
        "linkat": 265, "symlinkat": 266, "fchmodat": 268, "unshare": 272,
        "move_pages": 279, "accept4": 288, "rt_tgsigqueueinfo": 297,
        "perf_event_open": 298, "fanotify_init": 300, "prlimit64": 302,
        "name_to_handle_at": 303, "open_by_handle_at": 304, "setns": 308,
        "process_vm_readv": 310, "process_vm_writev": 311, "kcmp": 312,
        "finit_module": 313, "sched_setattr": 314, "renameat2": 316, "bpf": 321,
        "execveat": 322, "userfaultfd": 323, "pidfd_send_signal": 424,
        "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427,
        "open_tree": 428, "pidfd_open": 434, "openat2": 437, "pidfd_getfd": 438,
        "process_madvise": 440, "fchmodat2": 452,
    },
}  # fmt: skip
AUDIT_ARCH = {"aarch64": 0xC00000B7, "x86_64": 0xC000003E}
X32_SYSCALL_BIT = 0x40000000

PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2
SECCOMP_RET_KILL_PROCESS = 0x80000000
SECCOMP_RET_ERRNO = 0x00050000
SECCOMP_RET_ALLOW = 0x7FFF0000
BPF_LD_W_ABS = 0x00 | 0x00 | 0x20
BPF_JEQ_K = 0x05 | 0x10 | 0x00
BPF_JGE_K = 0x05 | 0x30 | 0x00
BPF_RET_K = 0x06 | 0x00
SECCOMP_DATA_NR = 0  # offsetof(struct seccomp_data, nr)
SECCOMP_DATA_ARCH = 4  # offsetof(struct seccomp_data, arch)


class _SockFilter(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_ushort),
        ("jt", ctypes.c_ubyte),
        ("jf", ctypes.c_ubyte),
        ("k", ctypes.c_uint32),
    ]


class _SockFprog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(_SockFilter))]


def seccomp_program(machine: str) -> list[tuple[int, int, int, int]]:
    """The filter for ``machine`` as (code, jt, jf, k) rows: refuse ``REFUSED`` with EPERM."""
    numbers = SYSCALLS[machine]
    program = [
        (BPF_LD_W_ABS, 0, 0, SECCOMP_DATA_ARCH),
        (BPF_JEQ_K, 1, 0, AUDIT_ARCH[machine]),  # any other ABI (32-bit compat) is killed
        (BPF_RET_K, 0, 0, SECCOMP_RET_KILL_PROCESS),
        (BPF_LD_W_ABS, 0, 0, SECCOMP_DATA_NR),
    ]
    if machine == "x86_64":  # the x32 ABI shares the architecture value
        program += [(BPF_JGE_K, 0, 1, X32_SYSCALL_BIT), (BPF_RET_K, 0, 0, SECCOMP_RET_KILL_PROCESS)]
    for number in sorted(numbers[name] for name in REFUSED if name in numbers):
        program += [(BPF_JEQ_K, 0, 1, number), (BPF_RET_K, 0, 0, SECCOMP_RET_ERRNO | errno.EPERM)]
    program.append((BPF_RET_K, 0, 0, SECCOMP_RET_ALLOW))
    return program


def _install_seccomp() -> None:
    machine = platform.machine()
    if machine not in SYSCALLS:
        raise SandboxUnavailable(f"no seccomp filter for {machine}")
    rows = seccomp_program(machine)
    table = (_SockFilter * len(rows))(*(_SockFilter(*row) for row in rows))
    program = _SockFprog(len(rows), table)
    libc = ctypes.CDLL(None, use_errno=True)
    prctl = libc.prctl
    prctl.restype = ctypes.c_int
    prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    if prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise SandboxUnavailable(f"no_new_privs: {os.strerror(ctypes.get_errno())}")
    if prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.addressof(program), 0, 0) != 0:
        raise SandboxUnavailable(f"seccomp: {os.strerror(ctypes.get_errno())}")
