"""
Advanced Shell Simulation - Deliverable 4
Full Integration: All Deliverables + Piping + Security (Auth + File Permissions)
"""
import os
import sys
import subprocess
import shlex
import signal
import time
import hashlib
import copy
import threading
import heapq
import collections
import random
import json
import socket
from dataclasses import dataclass, field
from typing import Optional, List

try:
    import readline
except ImportError:
    pass

IS_WINDOWS = sys.platform == "win32"


class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"


def _ansi():
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleMode(
            ctypes.windll.kernel32.GetStdHandle(-11), 7)
    except Exception:
        pass


def col(t, *codes): return "".join(codes) + str(t) + C.RESET
def err(m): print(col(f"  Error: {m}", C.RED), file=sys.stderr)


def _hash(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


ROLES = ("admin", "user", "guest")

# Built-in user database  {username: {password_hash, role}}
DEFAULT_USERS = {
    "admin":  {"hash": _hash("admin123"),  "role": "admin"},
    "muneeb": {"hash": _hash("pass123"),   "role": "user"},
    "guest":  {"hash": _hash("guest"),     "role": "guest"},
}

ROLE_SLOT = {"admin": slice(0, 3), "user": slice(3, 6), "guest": slice(6, 9)}


class FileRecord:
    """Simulated file metadata (not a real file)."""

    def __init__(self, name: str, owner: str, content: str = "",
                 perms: str = "rwxrw-r--"):
        self.name = name
        self.owner = owner
        self.content = content
        self.perms = perms

    def check(self, role: str, op: str) -> bool:
        """op: 'r' | 'w' | 'x'"""
        slot = ROLE_SLOT[role]
        chunk = self.perms[slot]
        idx = {"r": 0, "w": 1, "x": 2}[op]
        return chunk[idx] == op

    def perm_str(self) -> str:
        """Coloured permission string."""
        result = ""
        for ch in self.perms:
            if ch == "-":
                result += col(ch, C.DIM)
            elif ch == "r":
                result += col(ch, C.YELLOW)
            elif ch == "w":
                result += col(ch, C.GREEN)
            elif ch == "x":
                result += col(ch, C.RED)
        return result


class SecurityManager:
    def __init__(self):
        self.users = dict(DEFAULT_USERS)
        self.current = None
        self.role = None
        # Simulated file registry {name: FileRecord}
        self.files: dict[str, FileRecord] = {}
        self._seed_files()

    def _seed_files(self):
        """Pre-populate some virtual files for demonstration."""
        entries = [
            ("readme.txt",     "admin", "rwxr--r--", "Welcome to ShellOS v4.\n"),
            ("config.cfg",     "admin", "rw-------",
             "SECRET_KEY=abc123\nMAX_PROCS=64\n"),
            ("userdata.csv",   "admin", "rw-rw-r--",
             "name,age\nAlice,30\nBob,25\n"),
            ("run_script.sh",  "admin", "rwxr-xr-x", "#!/bin/bash\necho hello\n"),
            ("shared_doc.txt", "muneeb", "rw-rw-r--", "Shared document content.\n"),
            ("public.txt",     "guest", "rw-r--r--", "Anyone can read this.\n"),
        ]
        for name, owner, perms, content in entries:
            self.files[name] = FileRecord(name, owner, content, perms)

    def login(self) -> bool:
        """Interactive login prompt. Returns True on success."""
        print(col("\n  ╔══════════════════════════════╗", C.CYAN, C.BOLD))
        print(col("  ║    ShellOS Authentication    ║", C.CYAN, C.BOLD))
        print(col("  ╚══════════════════════════════╝\n", C.CYAN, C.BOLD))
        print(col("  Default accounts:", C.DIM))
        print(col("    admin  / admin123  (admin role)", C.DIM))
        print(col("    muneeb / pass123   (user role)", C.DIM))
        print(col("    guest  / guest     (guest role)\n", C.DIM))
        for attempt in range(3):
            try:
                uname = input(col("  Username: ", C.WHITE)).strip()
                pw = input(col("  Password: ", C.WHITE)).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return False
            rec = self.users.get(uname)
            if rec and rec["hash"] == _hash(pw):
                self.current = uname
                self.role = rec["role"]
                print(
                    col(f"\n  ✔ Logged in as {uname} [{self.role}]\n", C.GREEN, C.BOLD))
                return True
            remaining = 2 - attempt
            print(
                col(f"  ✘ Invalid credentials. {remaining} attempt(s) left.\n", C.RED))
        print(col("  Access denied. Exiting.\n", C.RED, C.BOLD))
        return False

    def logout(self):
        print(col(f"  Logged out: {self.current}", C.YELLOW))
        self.current = self.role = None

    def require_role(self, *roles) -> bool:
        if self.role in roles:
            return True
        err(
            f"Permission denied. Required role: {' or '.join(roles)}. You are: {self.role}")
        return False

    def ls_files(self):
        """List virtual files with permissions."""
        print(col(
            f"\n  Virtual Filesystem  (logged in as: {self.current} [{self.role}])", C.CYAN, C.BOLD))
        print(f"  {'Permissions':<14} {'Owner':<10} {'Name':<22} {'Access for you'}")
        print(f"  {'─'*14} {'─'*10} {'─'*22} {'─'*20}")
        for f in self.files.values():
            can_r = col("r", C.YELLOW) if f.check(
                self.role, "r") else col("-", C.DIM)
            can_w = col("w", C.GREEN) if f.check(
                self.role, "w") else col("-", C.DIM)
            can_x = col("x", C.RED) if f.check(
                self.role, "x") else col("-", C.DIM)
            your_access = can_r + can_w + can_x
            print(
                f"  {f.perm_str()}   {col(f.owner, C.CYAN):<20} {f.name:<22} {your_access}")
        print()

    def read_file(self, name: str):
        f = self.files.get(name)
        if not f:
            err(f"'{name}': file not found in virtual filesystem")
            return
        if not f.check(self.role, "r"):
            err(f"'{name}': permission denied (read) — your role '{self.role}' lacks 'r'")
            return
        print(col(f"\n  ── {name} ──", C.CYAN))
        print(f.content)

    def write_file(self, name: str, content: str):
        if name not in self.files:
            # Create new file owned by current user
            self.files[name] = FileRecord(name, self.current, "", "rw-rw-r--")
        f = self.files[name]
        if not f.check(self.role, "w"):
            err(f"'{name}': permission denied (write) — your role '{self.role}' lacks 'w'")
            return
        f.content = content
        print(col(f"  ✔ Written to '{name}'.", C.GREEN))

    def chmod(self, name: str, perms: str):
        """Only admin can change permissions."""
        if not self.require_role("admin"):
            return
        if name not in self.files:
            err(f"'{name}': file not found")
            return
        if len(perms) != 9:
            err("Permission string must be 9 characters (e.g. rwxr--r--)")
            return
        self.files[name].perms = perms
        print(col(f"  ✔ Permissions for '{name}' set to {perms}", C.GREEN))

    def whoami(self):
        print(
            f"  {col(self.current, C.CYAN, C.BOLD)}  role={col(self.role, C.YELLOW, C.BOLD)}")

    def useradd(self, username: str, password: str, role: str):
        if not self.require_role("admin"):
            return
        if role not in ROLES:
            err(f"Invalid role '{role}'. Choose from: {', '.join(ROLES)}")
            return
        if username in self.users:
            err(f"User '{username}' already exists.")
            return
        self.users[username] = {"hash": _hash(password), "role": role}
        print(
            col(f"  ✔ User '{username}' created with role '{role}'.", C.GREEN))

    def listusers(self):
        if not self.require_role("admin"):
            return
        print(col("\n  Registered Users:", C.CYAN, C.BOLD))
        for uname, rec in self.users.items():
            marker = col(" ◀ you", C.GREEN) if uname == self.current else ""
            print(
                f"  {col(uname, C.WHITE, C.BOLD):<30} role={col(rec['role'], C.YELLOW)}{marker}")
        print()


_pid_ctr = 1


def _npid():
    global _pid_ctr
    p = _pid_ctr
    _pid_ctr += 1
    return p


@dataclass
class SimProc:
    name: str
    burst_time: float
    priority: int
    pid: int = field(default_factory=_npid)
    arrival_time: float = field(default_factory=time.time)
    start_time: Optional[float] = None
    finish_time: Optional[float] = None
    waiting_time: float = 0.0
    remaining: float = 0.0
    response_time: Optional[float] = None
    def __post_init__(self): self.remaining = self.burst_time
    def __lt__(self, o): return (self.priority, self.arrival_time) < (
        o.priority, o.arrival_time)


SCHED_SPEED = 0.15


def _rrq(procs, quantum):
    q = collections.deque(procs)
    clock = 0.0
    done = []
    base = procs[0].arrival_time
    for p in procs:
        p.arrival_time -= base
    print(
        col(f"\n  ┌── Round-Robin  q={quantum}s  n={len(procs)} ──┐", C.CYAN, C.BOLD))
    while q:
        p = q.popleft()
        if p.response_time is None:
            p.response_time = clock - p.arrival_time
        if p.start_time is None:
            p.start_time = clock
        sl = min(quantum, p.remaining)
        print(
            f"  {col('▶', C.GREEN)} {p.name:<10} rem={col(f'{p.remaining:.1f}',C.YELLOW)}  slice={sl:.1f}")
        time.sleep(sl * SCHED_SPEED)
        p.remaining -= sl
        clock += sl
        for x in q:
            x.waiting_time += sl
        if p.remaining <= 1e-9:
            p.finish_time = clock
            done.append(p)
            print(
                f"  {col('✔', C.GREEN)} {p.name} done  wait={p.waiting_time:.2f}s")
        else:
            print(
                f"  {col('↩', C.YELLOW)} {p.name} re-queued  rem={p.remaining:.1f}s")
            q.append(p)
    print(col("  └───────────────────────────┘\n", C.CYAN, C.BOLD))
    return done


def _pbq(procs):
    heap = list(procs)
    heapq.heapify(heap)
    clock = 0.0
    done = []
    TICK = 0.5
    current = None
    base = procs[0].arrival_time
    for p in procs:
        p.arrival_time -= base
    print(col(
        f"\n  ┌── Priority-Based (Preemptive)  n={len(procs)} ──┐", C.MAGENTA, C.BOLD))
    while heap or current:
        if heap:
            top = heap[0]
            if current is None:
                current = heapq.heappop(heap)
                if current.response_time is None:
                    current.response_time = clock
                if current.start_time is None:
                    current.start_time = clock
                print(
                    f"  {col('▶', C.GREEN)} {current.name}  pri={current.priority}  rem={current.remaining:.1f}s")
            elif top.priority < current.priority:
                print(f"  {col('⚡', C.RED)} Preempt {current.name}→{top.name}")
                heapq.heappush(heap, current)
                current = heapq.heappop(heap)
                if current.response_time is None:
                    current.response_time = clock
                if current.start_time is None:
                    current.start_time = clock
                print(
                    f"  {col('▶', C.GREEN)} {current.name}  pri={current.priority}  rem={current.remaining:.1f}s")
        if current is None:
            break
        tk = min(TICK, current.remaining)
        time.sleep(tk * SCHED_SPEED)
        current.remaining -= tk
        clock += tk
        for p in heap:
            p.waiting_time += tk
        if current.remaining <= 1e-9:
            current.finish_time = clock
            done.append(current)
            print(
                f"  {col('✔', C.GREEN)} {current.name} done  wait={current.waiting_time:.2f}s")
            current = None
    print(col("  └───────────────────────────────────┘\n", C.MAGENTA, C.BOLD))
    return done


def _sched_metrics(done, algo):
    print(col(f"\n  Metrics — {algo}", C.CYAN, C.BOLD))
    print(
        f"  {'Process':<12} {'Burst':>6} {'Wait':>8} {'Turnaround':>12} {'Response':>10}")
    for p in done:
        ta = p.finish_time - p.arrival_time
        print(f"  {col(p.name,C.WHITE):<22} {p.burst_time:>6.1f}s {p.waiting_time:>7.2f}s {ta:>11.2f}s {p.response_time:>9.2f}s")
    if done:
        avgw = sum(p.waiting_time for p in done)/len(done)
        avgta = sum(p.finish_time-p.arrival_time for p in done)/len(done)
        avgr = sum(p.response_time for p in done)/len(done)
        print(f"  {'─'*55}")
        print(
            f"  Avg Wait={col(f'{avgw:.2f}s',C.YELLOW)}  Avg TA={col(f'{avgta:.2f}s',C.MAGENTA)}  Avg RT={col(f'{avgr:.2f}s',C.GREEN)}")
    print()


class PFrame:
    def __init__(self, fid):
        self.fid = fid
        self.proc = None
        self.page = None
        self.load_t = None
        self.used_t = None

    def __repr__(self):
        if self.proc is None:
            return col(f"[F{self.fid:>2}:FREE     ]", C.DIM)
        return col(f"[F{self.fid:>2}:", C.WHITE)+col(f"{self.proc:<6}", C.CYAN)+col(f"pg{self.page:>2}]", C.YELLOW)


class MemMgr:
    def __init__(self, nf=8, ps=256):
        self.nf = nf
        self.ps = ps
        self.algo = "fifo"
        self.frames = [PFrame(i) for i in range(nf)]
        self.pt: dict[str, dict[int, Optional[int]]] = {}
        self.faults = 0
        self.hits = 0
        self._clk = 0
        self._lk = threading.Lock()

    def reconf(self, nf, ps):
        with self._lk:
            self.nf = nf
            self.ps = ps
            self.frames = [PFrame(i) for i in range(nf)]
            self.pt.clear()
            self.faults = self.hits = self._clk = 0
        print(col(f"  Memory: {nf} frames × {ps}B = {nf*ps}B", C.GREEN))

    def set_algo(self, a):
        a = a.lower()
        if a not in ("fifo", "lru"):
            err(f"Unknown algo '{a}'")
            return
        self.algo = a
        print(col(f"  Page replacement: {a.upper()}", C.CYAN))

    def alloc(self, proc, n):
        with self._lk:
            if proc in self.pt:
                err(f"'{proc}' exists")
                return
            self.pt[proc] = {i: None for i in range(n)}
        print(col(f"  Allocated {n} pages for '{proc}'", C.GREEN))

    def free(self, proc):
        with self._lk:
            if proc not in self.pt:
                err(f"No proc '{proc}'")
                return
            freed = 0
            for f in self.frames:
                if f.proc == proc:
                    f.proc = f.page = f.load_t = f.used_t = None
                    freed += 1
            del self.pt[proc]
        print(col(f"  Freed {freed} frames for '{proc}'", C.YELLOW))

    def access(self, proc, pg):
        with self._lk:
            if proc not in self.pt:
                err(f"No proc '{proc}'")
                return
            if pg not in self.pt[proc]:
                err(f"Page {pg} out of range for '{proc}'")
                return
            self._clk += 1
            fid = self.pt[proc][pg]
            if fid is not None:
                self.hits += 1
                self.frames[fid].used_t = self._clk
                print(col(f"  ✔ HIT    {proc}/pg{pg} → frame {fid}", C.GREEN))
                return
            self.faults += 1
            free_f = next((f for f in self.frames if f.proc is None), None)
            if free_f:
                target = free_f
                vi = "free"
            else:
                target, vi = self._replace()
            op, opg = target.proc, target.page
            target.proc = proc
            target.page = pg
            target.load_t = self._clk
            target.used_t = self._clk
            self.pt[proc][pg] = target.fid
            if op and op in self.pt and opg is not None:
                self.pt[op][opg] = None
            print(col(
                f"  ✘ FAULT  {proc}/pg{pg} → frame {target.fid}  [{self.algo.upper()} evicted: {vi}]", C.RED))

    def _replace(self):
        occ = [f for f in self.frames if f.proc is not None]
        if self.algo == "fifo":
            v = min(occ, key=lambda f: f.load_t)
            return v, f"{v.proc}/pg{v.page}"
        else:
            v = min(occ, key=lambda f: f.used_t)
            return v, f"{v.proc}/pg{v.page}"

    def status(self):
        print(col(
            f"\n  Memory Map [{self.algo.upper()} | {self.nf}×{self.ps}B]", C.CYAN, C.BOLD))
        for i, f in enumerate(self.frames):
            print(f"  {f}", end="  ")
            if (i+1) % 4 == 0:
                print()
        if self.nf % 4:
            print()
        for proc, pt in self.pt.items():
            inn = sum(1 for v in pt.values() if v is not None)
            print(f"\n  {col(proc,C.CYAN,C.BOLD)}: {inn}/{len(pt)} pages in RAM")
        print()

    def stats(self):
        tot = self.hits+self.faults
        print(col("\n  Page Fault Stats", C.MAGENTA, C.BOLD))
        print(f"  Hits={col(self.hits,C.GREEN)}  Faults={col(self.faults,C.RED)}  "
              f"Total={tot}  Hit%={col(f'{self.hits/tot*100:.1f}%' if tot else 'N/A',C.CYAN)}")
        print()


class _PC:
    def __init__(self, bs):
        self.bs = bs
        self.buf = collections.deque()
        self.empty = threading.Semaphore(bs)
        self.full = threading.Semaphore(0)
        self.mutex = threading.Semaphore(1)
        self._lk = threading.Lock()
        self._iid = 0
        self._prod = 0
        self._cons = 0
        self._target = 0

    def _log(self, role, tid, msg, color):
        with self._lk:
            print(f"  {col(f'[{role}-{tid}]',color,C.BOLD):<30} {msg}")

    def producer(self, tid, n):
        for _ in range(n):
            time.sleep(random.uniform(0.03, 0.15))
            item = self._iid
            self._iid += 1
            self.empty.acquire()
            self.mutex.acquire()
            self.buf.append(item)
            self._prod += 1
            self._log("PROD", tid, col(
                f"produced {item}  buf={list(self.buf)}", C.GREEN), C.GREEN)
            self.mutex.release()
            self.full.release()

    def consumer(self, tid):
        while True:
            self.full.acquire()
            self.mutex.acquire()
            if not self.buf:
                self.mutex.release()
                break
            item = self.buf.popleft()
            self._cons += 1
            self._log("CONS", tid, col(
                f"consumed {item}  buf={list(self.buf)}", C.MAGENTA), C.MAGENTA)
            self.mutex.release()
            self.empty.release()
            time.sleep(random.uniform(0.03, 0.2))
            if self._cons >= self._target:
                break

    def run(self, np, nc, ni):
        self._target = ni
        print(col(
            f"\n  ┌── Producer-Consumer  prod={np} cons={nc} items={ni} buf={self.bs} ──┐", C.CYAN, C.BOLD))
        each = ni//np
        rem = ni % np
        threads = []
        for i in range(np):
            threads.append(threading.Thread(target=self.producer, args=(
                i+1, each+(1 if i < rem else 0)), daemon=True))
        for i in range(nc):
            threads.append(threading.Thread(
                target=self.consumer, args=(i+1,), daemon=True))
        t0 = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        print(col(
            f"\n  └── Done {time.monotonic()-t0:.2f}s  produced={self._prod} consumed={self._cons} ──┘\n", C.CYAN, C.BOLD))


class _DP:
    def __init__(self, n):
        self.n = n
        self.forks = [threading.Semaphore(1) for _ in range(n)]
        self.state = ["thinking"]*n
        self._meals = [0]*n
        self._lk = threading.Lock()

    def _log(self, pid, msg, c):
        with self._lk:
            print(
                f"  {col(f'[P-{pid}]',c,C.BOLD):<28} ({self.state[pid]:<10}) {msg}")

    def philosopher(self, pid, meals):
        l, r = pid, (pid+1) % self.n
        for _ in range(meals):
            self.state[pid] = "thinking"
            self._log(pid, "thinking...", C.BLUE)
            time.sleep(random.uniform(0.05, 0.2))
            self.state[pid] = "hungry"
            self._log(pid, "hungry", C.YELLOW)
            first, second = (l, r) if pid % 2 == 0 else (r, l)
            self.forks[first].acquire()
            self.forks[second].acquire()
            self.state[pid] = "eating"
            self._meals[pid] += 1
            self._log(
                pid, col(f"EATING meal #{self._meals[pid]}", C.GREEN), C.GREEN)
            time.sleep(random.uniform(0.05, 0.2))
            self.forks[second].release()
            self.forks[first].release()
            self._log(pid, "put down forks", C.DIM)
        self.state[pid] = "done"
        self._log(pid, col("finished", C.CYAN), C.CYAN)

    def run(self, meals=3):
        print(col(
            f"\n  ┌── Dining Philosophers  n={self.n}  meals={meals} ──┐", C.MAGENTA, C.BOLD))
        print(col("  Deadlock prevention: asymmetric fork acquisition", C.DIM))
        threads = [threading.Thread(target=self.philosopher, args=(
            i, meals), daemon=True) for i in range(self.n)]
        t0 = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        print(col(f"\n  Meals: " +
              "  ".join(f"P{i}={m}" for i, m in enumerate(self._meals)), C.WHITE))
        print(
            col(f"  └── Done {time.monotonic()-t0:.2f}s ──┘\n", C.MAGENTA, C.BOLD))


class Job:
    def __init__(self, jid, pid, cmd, proc):
        self.jid = jid
        self.pid = pid
        self.cmd = cmd
        self.proc = proc
        self.status = "Running"


class JobMgr:
    def __init__(self):
        self._jobs = {}
        self._nxt = 1

    def add(self, pid, cmd, proc):
        j = Job(self._nxt, pid, cmd, proc)
        self._jobs[self._nxt] = j
        self._nxt += 1
        return j

    def remove(self, jid): self._jobs.pop(jid, None)
    def get(self, jid): return self._jobs.get(jid)
    def all(self): return list(self._jobs.values())

    def poll(self):
        done = []
        for jid, j in self._jobs.items():
            if j.proc.poll() is not None:
                j.status = "Done"
                done.append(jid)
        return done


class IntegratedShell:

    BUILTINS = {
        "cd", "pwd", "exit", "echo", "clear", "cls", "ls", "lsfiles", "cat", "mkdir", "rmdir",
        "rm", "touch", "kill", "jobs", "fg", "bg", "help",
        # D2
        "addprocess", "showqueue", "clearqueue", "schedule", "metrics",
        # D3
        "memsetup", "memalloc", "memfree", "memaccess", "memstatus", "setalgo", "memstats",
        "runpc", "rundp",
        # D4 security
        "whoami", "listusers", "useradd", "vcat", "vwrite", "chmod", "vls",
        "logout", "switchuser",
    }

    def __init__(self):
        self.running = True
        self.sec = SecurityManager()
        self.mem = MemMgr()
        self.jobs = JobMgr()
        self.ready_q: list[SimProc] = []
        self._last_met = None
        signal.signal(signal.SIGINT, self._sigint)
        if hasattr(signal, "SIGTSTP"):
            signal.signal(signal.SIGTSTP, signal.SIG_IGN)

    def _sigint(self, *_): print()

    def _prompt(self) -> str:
        cwd = os.getcwd().replace(os.path.expanduser("~"), "~", 1)
        user = col(self.sec.current, C.GREEN, C.BOLD)
        role = col(f"[{self.sec.role}]", C.YELLOW)
        path = col(cwd, C.BLUE, C.BOLD)
        return f"  {user}{role}:{path}{col('$ ',C.WHITE)}"

    def run(self):
        _ansi()
        self._banner()
        if not self.sec.login():
            return
        while self.running:
            for jid in self.jobs.poll():
                j = self.jobs.get(jid)
                if j:
                    print(col(f"\n  [{jid}] Done  {j.cmd}", C.GREEN))
                self.jobs.remove(jid)
            try:
                line = input(self._prompt()).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            self._execute(line)

    def _execute(self, line: str):
        """Split on | and wire stdout→stdin through a chain."""
        # Check for pipe character outside of quotes
        segments = self._split_pipes(line)
        if len(segments) == 1:
            self._run_segment(segments[0].strip(),
                              stdin_data=None, capture=False)
        else:
            # Pipeline
            data = None
            for i, seg in enumerate(segments):
                seg = seg.strip()
                is_last = (i == len(segments) - 1)
                data = self._run_segment(
                    seg, stdin_data=data, capture=not is_last)
            # Print final output
            if data:
                print(data, end="" if data.endswith("\n") else "\n")

    def _split_pipes(self, line: str) -> list:
        """Split line on | respecting quoted strings."""
        parts = []
        current = ""
        in_q = False
        q_ch = None
        for ch in line:
            if ch in ('"', "'") and not in_q:
                in_q = True
                q_ch = ch
            elif ch == q_ch and in_q:
                in_q = False
                q_ch = None
            elif ch == "|" and not in_q:
                parts.append(current)
                current = ""
                continue
            current += ch
        parts.append(current)
        return parts

    def _run_segment(self, seg: str, stdin_data: Optional[str], capture: bool) -> Optional[str]:
        """
        Run one pipeline segment.
        stdin_data: text to feed as stdin (from previous pipe stage).
        capture: if True, return stdout as string instead of printing.
        Returns captured stdout or None.
        """
        background = False
        if seg.endswith("&"):
            background = True
            seg = seg[:-1].strip()
        try:
            tokens = shlex.split(seg, posix=not IS_WINDOWS)
        except ValueError as e:
            err(f"Parse error: {e}")
            return None
        if not tokens:
            return None
        cmd = tokens[0].lower() if IS_WINDOWS else tokens[0]

        if cmd in self.BUILTINS:
            return self._run_builtin_captured(cmd, tokens[1:], capture, stdin_data)
        else:
            return self._run_external(tokens, background, seg, capture, stdin_data)

    def _run_builtin_captured(self, cmd, args, capture, stdin_data):
        """Run a built-in, optionally capturing its stdout."""
        import io
        if capture:
            old_stdout = sys.stdout
            sys.stdout = buf = io.StringIO()
        try:
            self._dispatch_builtin(cmd, args, stdin_data)
        finally:
            if capture:
                sys.stdout = old_stdout
                return buf.getvalue()
        return None

    def _run_external(self, tokens, background, original, capture, stdin_data):
        """Launch an external process, handling piping."""
        try:
            kwargs = {
                "stdin":  subprocess.PIPE if stdin_data else None,
                "stdout": subprocess.PIPE if (capture or stdin_data is not None) else None,
                "stderr": sys.stderr,
            }
            if background:
                kwargs["stdin"] = subprocess.DEVNULL
                kwargs["stdout"] = sys.stdout
                if IS_WINDOWS:
                    kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                else:
                    kwargs["preexec_fn"] = os.setpgrp
                proc = subprocess.Popen(tokens, **kwargs)
                j = self.jobs.add(proc.pid, original, proc)
                print(col(f"  [{j.jid}] PID={proc.pid}  {original}", C.CYAN))
                return None

            proc = subprocess.Popen(tokens, **kwargs)
            stdin_bytes = stdin_data.encode() if stdin_data else None
            try:
                stdout_bytes, _ = proc.communicate(
                    input=stdin_bytes, timeout=30)
            except KeyboardInterrupt:
                proc.terminate()
                proc.wait()
                return None
            if capture and stdout_bytes:
                return stdout_bytes.decode(errors="replace")
            if stdout_bytes:
                print(stdout_bytes.decode(errors="replace"), end="")
        except FileNotFoundError:
            err(f"'{tokens[0]}': command not found")
        except Exception as e:
            err(f"'{tokens[0]}': {e}")
        return None

    def _dispatch_builtin(self, cmd, args, stdin_data=None):
        h = {
            # D1
            "cd":          self._cd,
            "pwd": lambda a, _: print(os.getcwd()),
            "exit":        self._exit,
            "echo": lambda a, s: print(s.strip() if s else " ".join(a)),
            "clear": lambda a, _: os.system("cls" if IS_WINDOWS else "clear"),
            "cls": lambda a, _: os.system("cls" if IS_WINDOWS else "clear"),
            "ls":          self._ls,
            "cat":         self._cat,
            "mkdir": lambda a, _: [os.makedirs(d, exist_ok=True) or print(col(f"  Created '{d}'", C.GREEN)) for d in a],
            "rmdir":       self._rmdir,
            "rm":          self._rm,
            "touch":       self._touch,
            "kill":        self._kill,
            "jobs":        self._jobs_cmd,
            "fg":          self._fg,
            "bg":          self._bg,
            "help":        self._help,
            # D2
            "addprocess":  self._addprocess,
            "showqueue":   self._showqueue,
            "clearqueue":  self._clearqueue,
            "schedule":    self._schedule,
            "metrics":     self._metrics,
            # D3
            "memsetup":    self._memsetup,
            "memalloc":    self._memalloc,
            "memfree":     self._memfree,
            "memaccess":   self._memaccess,
            "memstatus": lambda a, _: self.mem.status(),
            "setalgo":     self._setalgo,
            "memstats": lambda a, _: self.mem.stats(),
            "runpc":       self._runpc,
            "rundp":       self._rundp,
            # D4 security
            "whoami": lambda a, _: self.sec.whoami(),
            "listusers": lambda a, _: self.sec.listusers(),
            "useradd":     self._useradd,
            "vls": lambda a, _: self.sec.ls_files(),
            "vcat":        self._vcat,
            "vwrite":      self._vwrite,
            "chmod":       self._chmod,
            "logout":      self._logout,
            "switchuser":  self._switchuser,
            "lsfiles": lambda a, _: self.sec.ls_files(),
        }
        fn = h.get(cmd)
        if fn:
            try:
                fn(args, stdin_data)
            except TypeError:
                try:
                    fn(args)
                except TypeError:
                    fn()
            except Exception as e:
                err(f"{cmd}: {e}")
        else:
            err(f"'{cmd}': unknown built-in")

    def _cd(self, args, _=None):
        t = args[0] if args else os.path.expanduser("~")
        try:
            os.chdir(t)
        except FileNotFoundError:
            err(f"cd: no such directory: {t}")
        except PermissionError:
            err(f"cd: permission denied: {t}")

    def _exit(self, args, _=None):
        print(col("  Goodbye!", C.CYAN))
        self.running = False
        sys.exit(0)

    def _ls(self, args, stdin_data=None):
        target = args[0] if args else "."
        try:
            entries = sorted(os.listdir(target))
        except (FileNotFoundError, PermissionError) as e:
            err(f"ls: {e}")
            return
        for e_ in entries:
            full = os.path.join(target, e_)
            if os.path.isdir(full):
                print(col(e_+"/", C.BLUE, C.BOLD), end="  ")
            else:
                print(e_, end="  ")
        if entries:
            print()

    def _cat(self, args, stdin_data=None):
        if stdin_data:
            print(stdin_data, end="")
            return
        if not args:
            err("cat: missing file operand")
            return
        for fname in args:
            try:
                with open(fname, "r", errors="replace") as f:
                    print(f.read(), end="")
            except FileNotFoundError:
                err(f"cat: {fname}: no such file")
            except PermissionError:
                err(f"cat: {fname}: permission denied")

    def _rmdir(self, args, _=None):
        for d in args:
            try:
                os.rmdir(d)
                print(col(f"  Removed '{d}'", C.YELLOW))
            except Exception as e:
                err(f"rmdir: {d}: {e}")

    def _rm(self, args, _=None):
        if not args:
            err("rm: missing operand")
            return
        for f in args:
            try:
                os.remove(f)
                print(col(f"  Removed '{f}'", C.YELLOW))
            except Exception as e:
                err(f"rm: {f}: {e}")

    def _touch(self, args, _=None):
        for f in args:
            try:
                with open(f, "a"):
                    os.utime(f, None)
                print(col(f"  Touched '{f}'", C.GREEN))
            except Exception as e:
                err(f"touch: {f}: {e}")

    def _kill(self, args, _=None):
        if not args:
            err("kill: missing pid")
            return
        sig = signal.SIGTERM
        pids = []
        for a in args:
            if a.startswith("-"):
                try:
                    sig = int(a[1:])
                except:
                    err(f"kill: invalid signal {a}")
                    return
            else:
                try:
                    pids.append(int(a))
                except:
                    err(f"kill: invalid pid {a}")
                    return
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM if IS_WINDOWS else sig)
                print(col(f"  Signal {sig}→PID {pid}", C.YELLOW))
            except ProcessLookupError:
                err(f"kill: {pid}: no such process")
            except PermissionError:
                err(f"kill: {pid}: permission denied")

    def _jobs_cmd(self, args, _=None):
        jl = self.jobs.all()
        if not jl:
            print(col("  No active jobs.", C.CYAN))
            return
        for j in jl:
            if j.proc.poll() is not None:
                j.status = "Done"
            sc = C.GREEN if j.status == "Running" else C.MAGENTA
            print(
                f"  {col(f'[{j.jid}]',C.CYAN,C.BOLD)} {col(j.status,sc):<20} PID={col(j.pid,C.YELLOW)}  {j.cmd}")

    def _fg(self, args, _=None):
        jl = self.jobs.all()
        if not args:
            if not jl:
                err("fg: no current job")
                return
            j = jl[-1]
        else:
            try:
                jid = int(args[0].lstrip("%"))
            except:
                err("fg: invalid job id")
                return
            j = self.jobs.get(jid)
            if not j:
                err(f"fg: no such job")
                return
        print(col(f"  Foreground: {j.cmd}", C.CYAN))
        try:
            j.proc.wait()
        except KeyboardInterrupt:
            j.proc.terminate()
            j.proc.wait()
        self.jobs.remove(j.jid)

    def _bg(self, args, _=None):
        jl = self.jobs.all()
        if not args:
            if not jl:
                err("bg: no current job")
                return
            j = jl[-1]
        else:
            try:
                jid = int(args[0].lstrip("%"))
            except:
                err("bg: invalid job id")
                return
            j = self.jobs.get(jid)
            if not j:
                err(f"bg: no such job")
                return
        if not IS_WINDOWS:
            try:
                os.kill(j.pid, signal.SIGCONT)
                j.status = "Running"
                print(col(f"  [{j.jid}] Resumed: {j.cmd}", C.GREEN))
            except:
                err(f"bg: process not found")
        else:
            print(col(f"  [{j.jid}] Running in background: {j.cmd}", C.GREEN))

    def _addprocess(self, args, _=None):
        if len(args) < 3:
            err("Usage: addprocess <name> <burst> <priority>")
            return
        try:
            burst = float(args[1])
            pri = int(args[2])
        except:
            err("burst must be number, priority must be int")
            return
        p = SimProc(name=args[0], burst_time=burst, priority=pri)
        self.ready_q.append(p)
        print(
            col(f"  ✚ Added {p.name} PID={p.pid} burst={burst}s pri={pri}", C.GREEN))

    def _showqueue(self, args, _=None):
        if not self.ready_q:
            print(col("  Queue empty.", C.CYAN))
            return
        print(
            col(f"\n  Ready Queue ({len(self.ready_q)} processes):", C.CYAN, C.BOLD))
        for p in self.ready_q:
            print(
                f"  PID={col(p.pid,C.CYAN)}  {col(p.name,C.WHITE):<15} burst={col(f'{p.burst_time:.1f}s',C.MAGENTA)}  pri={col(p.priority,C.BLUE)}")
        print()

    def _clearqueue(self, args, _=None):
        n = len(self.ready_q)
        self.ready_q.clear()
        print(col(f"  Cleared {n} process(es).", C.YELLOW))

    def _schedule(self, args, _=None):
        if not args:
            err("Usage: schedule rr <quantum> | schedule pb")
            return
        if not self.ready_q:
            err("Queue is empty.")
            return
        snap = copy.deepcopy(self.ready_q)
        algo = args[0].lower()
        if algo in ("rr", "roundrobin"):
            if len(args) < 2:
                err("schedule rr <quantum>")
                return
            try:
                q = float(args[1])
            except:
                err("quantum must be a number")
                return
            self._last_met = ("Round-Robin", _rrq(snap, q))
        elif algo in ("pb", "priority"):
            self._last_met = ("Priority-Based", _pbq(snap))
        else:
            err(f"Unknown algorithm '{algo}'. Use rr or pb.")
            return
        if self._last_met:
            _sched_metrics(self._last_met[1], self._last_met[0])

    def _metrics(self, args, _=None):
        if not self._last_met:
            err("No scheduling run yet.")
            return
        _sched_metrics(self._last_met[1], self._last_met[0])

    def _memsetup(self, args, _=None):
        if len(args) < 2:
            err("Usage: memsetup <frames> <page_size>")
            return
        try:
            self.mem.reconf(int(args[0]), int(args[1]))
        except:
            err("Both args must be integers")

    def _memalloc(self, args, _=None):
        if len(args) < 2:
            err("Usage: memalloc <proc> <pages>")
            return
        try:
            self.mem.alloc(args[0], int(args[1]))
        except:
            err("pages must be integer")

    def _memfree(self, args, _=None):
        if not args:
            err("Usage: memfree <proc>")
            return
        self.mem.free(args[0])

    def _memaccess(self, args, _=None):
        if len(args) < 2:
            err("Usage: memaccess <proc> <page>")
            return
        try:
            self.mem.access(args[0], int(args[1]))
        except:
            err("page must be integer")

    def _setalgo(self, args, _=None):
        if not args:
            err("Usage: setalgo fifo|lru")
            return
        self.mem.set_algo(args[0])

    def _runpc(self, args, _=None):
        if len(args) < 4:
            err("Usage: runpc <prod> <cons> <items> <buf>")
            return
        try:
            np, nc, ni, bs = int(args[0]), int(
                args[1]), int(args[2]), int(args[3])
        except:
            err("All args must be integers")
            return
        _PC(bs).run(np, nc, ni)

    def _rundp(self, args, _=None):
        if not args:
            err("Usage: rundp <n> [meals]")
            return
        try:
            n = int(args[0])
            m = int(args[1]) if len(args) > 1 else 3
        except:
            err("Arguments must be integers")
            return
        _DP(n).run(m)

    def _useradd(self, args, _=None):
        if len(args) < 3:
            err("Usage: useradd <username> <password> <role>")
            return
        self.sec.useradd(args[0], args[1], args[2])

    def _vcat(self, args, _=None):
        if not args:
            err("Usage: vcat <filename>")
            return
        self.sec.read_file(args[0])

    def _vwrite(self, args, _=None):
        if len(args) < 2:
            err("Usage: vwrite <filename> <content...>")
            return
        self.sec.write_file(args[0], " ".join(args[1:]))

    def _chmod(self, args, _=None):
        if len(args) < 2:
            err("Usage: chmod <filename> <permissions>")
            return
        self.sec.chmod(args[0], args[1])

    def _logout(self, args, _=None):
        self.sec.logout()
        print(col("  Re-login required.", C.YELLOW))
        if not self.sec.login():
            self.running = False
            sys.exit(0)

    def _switchuser(self, args, _=None):
        """Switch to another user account."""
        self.sec.logout()
        if not self.sec.login():
            self.running = False
            sys.exit(0)

    def _help(self, args, _=None):
        print(col("\n  ══════════  SHELLOS v4 — HELP  ══════════", C.CYAN, C.BOLD))
        sections = [
            ("── D1: Basic Shell ─────────────────────────────────────", [
                ("cd [dir]",                 "Change directory"),
                ("pwd",                      "Print working directory"),
                ("ls [dir]",                 "List directory contents"),
                ("cat [file]",               "Show file contents"),
                ("mkdir/rmdir/rm/touch",     "File & directory operations"),
                ("echo [text]",              "Print text"),
                ("kill [-sig] <pid>",        "Send signal to process"),
                ("jobs / fg / bg",           "Job control"),
                ("command &",               "Run in background"),
                ("cmd1 | cmd2 | cmd3",       "Pipe output between commands"),
            ]),
            ("── D2: Scheduling ──────────────────────────────────────", [
                ("addprocess <n> <burst> <pri>", "Add process to scheduler queue"),
                ("showqueue",                "Show ready queue"),
                ("clearqueue",              "Clear ready queue"),
                ("schedule rr <quantum>",   "Run Round-Robin scheduling"),
                ("schedule pb",             "Run Priority-Based scheduling"),
                ("metrics",                 "Re-display last scheduling metrics"),
            ]),
            ("── D3: Memory & Sync ───────────────────────────────────", [
                ("memsetup <frames> <size>", "Configure paging system"),
                ("setalgo fifo|lru",        "Set page replacement algorithm"),
                ("memalloc <proc> <pages>", "Allocate virtual pages"),
                ("memaccess <proc> <pg>",   "Access a page (may fault)"),
                ("memfree <proc>",          "Free a process's pages"),
                ("memstatus / memstats",    "Show memory map / statistics"),
                ("runpc <p> <c> <n> <buf>", "Producer-Consumer demo"),
                ("rundp <n> [meals]",       "Dining Philosophers demo"),
            ]),
            ("── D4: Security ────────────────────────────────────────", [
                ("whoami",                  "Show current user and role"),
                ("listusers",               "List all users (admin only)"),
                ("useradd <u> <pw> <role>", "Create user (admin only)"),
                ("vls",                     "List virtual files + permissions"),
                ("vcat <file>",             "Read a virtual file (checks perms)"),
                ("vwrite <file> <content>", "Write a virtual file (checks perms)"),
                ("chmod <file> <perms>",    "Change file permissions (admin only)"),
                ("switchuser / logout",     "Switch to another account"),
            ]),
        ]
        for section, cmds in sections:
            print(col(f"\n  {section}", C.DIM))
            for cmd, desc in cmds:
                print(f"    {col(cmd, C.YELLOW, C.BOLD):<45} {desc}")
        print()

    def _banner(self):
        banner = r"""
   ____  _          _ _    ___  ____    __   ___  _  _
  / ___|| |__   ___| | |  / _ \/ ___|  \ \ / / || || |
  \___ \| '_ \ / _ \ | | | | | \___ \   \ V /| || || |
   ___) | | | |  __/ | | | |_| |___) |   | | |__   _|
  |____/|_| |_|\___|_|_|  \___/|____/    |_|    |_|
"""
        print(col(banner, C.CYAN, C.BOLD))
        print(col("  Advanced Shell Simulation  —  Deliverable 4: Full Integration", C.WHITE, C.BOLD))
        print(col(
            "  Piping  |  Authentication  |  File Permissions  |  All Subsystems", C.CYAN))
        print(col("  Type 'help' after login for all commands.\n", C.YELLOW))


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    IntegratedShell().run()
