"""Trusted bootstrap inside Bubblewrap. No request inputs until syscall filtering is active."""
import base64
import ctypes as c
import json
import os
from pathlib import Path
import re
import sys


def restrict():
    # x86-64 only. libseccomp rejects other ABIs. Allow ordinary compute and
    # file I/O inside the mount namespace. No sockets, signals to peers,
    # ptrace, io_uring, namespaces, mounts, new processes or kernel APIs.
    lib = c.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = c.c_void_p
    ctx = c.c_void_p(lib.seccomp_init(0x50001))  # EPERM
    if not ctx:
        raise RuntimeError("seccomp unavailable")

    def allow(name, action=0x7fff0000, *conditions):
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number == -1 or lib.seccomp_rule_add(ctx, c.c_uint(action), number, len(conditions), *conditions):
            raise RuntimeError(name)

    for syscall in """
        read write readv writev pread64 pwrite64 close close_range dup dup2 dup3
        lseek fcntl ioctl open openat stat lstat fstat newfstatat statx statfs fstatfs
        access faccessat faccessat2 readlink readlinkat getdents64 getcwd chdir fchdir
        rename renameat renameat2 unlink unlinkat mkdir mkdirat rmdir symlink symlinkat
        fsync fdatasync truncate ftruncate umask fchmod chmod utimensat
        mmap mprotect munmap mremap madvise brk mlock munlock
        rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack restart_syscall
        getpid gettid getppid getuid geteuid getgid getegid getgroups getresuid getresgid
        prlimit64 getrlimit getrusage times gettimeofday time clock_gettime clock_getres
        nanosleep clock_nanosleep getrandom arch_prctl set_tid_address set_robust_list rseq
        futex futex_waitv sched_yield sched_getaffinity uname
        pipe pipe2 poll ppoll select pselect6 epoll_create1 epoll_ctl epoll_wait epoll_pwait
        eventfd2 timerfd_create timerfd_settime prctl execve exit exit_group
    """.split():
        allow(syscall)
    # glibc falls back from clone3 on ENOSYS. Permit only pthread creation.
    class Match(c.Structure):
        _fields_ = [("arg", c.c_uint), ("op", c.c_uint), ("mask", c.c_uint64), ("value", c.c_uint64)]

    allow("clone3", 0x50026)
    allow("clone", 0x7fff0000, Match(0, 7, 0xffffffffffc3ffff, 0x10f00))
    if lib.seccomp_load(ctx):
        raise RuntimeError("seccomp load failed")


def main():
    restrict()
    mode, source, draft, files = json.load(sys.stdin)
    Path("draft.json").write_text(json.dumps(draft, ensure_ascii=False))
    Path("scratch").mkdir()
    for name, text in files.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name):
            raise ValueError("Invalid scratch input")
        (Path("scratch") / name).write_text(text)
    if mode in ("python", "node"):
        os.dup2(1, 2)
        if mode == "node":
            Path("main.cjs").write_text("const draft=require('./draft.json');\n" + source)
            os.execv("/usr/bin/node", ["node", "--max-old-space-size=96", "--v8-pool-size=1", "main.cjs"])
        Path("main.py").write_text(source)
        sys.path.append("/usr/lib/python3/dist-packages")
        exec(compile(source, "main.py", "exec"), {"draft": draft, "__name__": "__main__"})
    elif mode == "svg":
        Path("image.svg").write_text(source)
        os.execv("/usr/bin/rsvg-convert", ["rsvg-convert", "-a", "-w", "960", "-h", "720", "image.svg"])
    elif mode == "pdf":
        Path("rules.pdf").write_bytes(base64.b64decode(source, validate=True))
        os.execv("/usr/bin/pdftotext", ["pdftotext", "-f", "1", "-l", "12", "-enc", "UTF-8", "rules.pdf", "-"])
    elif mode == "image":
        import io
        sys.path.append("/usr/lib/python3/dist-packages")
        from PIL import Image
        with Image.open(io.BytesIO(base64.b64decode(source, validate=True)), formats=["JPEG", "PNG", "WEBP"]) as img:
            if img.width * img.height > 8_000_000:
                raise ValueError("Image too large")
            img.thumbnail((960, 720))
            img.convert("RGBA").save(sys.stdout.buffer, format="PNG")


if __name__ == "__main__":
    main()
