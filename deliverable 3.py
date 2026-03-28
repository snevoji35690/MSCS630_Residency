"""
Advanced Shell Simulation - Deliverable 3
Memory Management (Paging + FIFO/LRU Page Replacement)
and Process Synchronization (Producer-Consumer with Semaphores)
"""

import os
import sys
import time
import threading
import random
import collections
import shlex
import signal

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


def _enable_ansi():
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleMode(
            ctypes.windll.kernel32.GetStdHandle(-11), 7)
    except Exception:
        pass


def col(text, *codes):
    return "".join(codes) + str(text) + C.RESET


def err(msg):
    print(col(f"  Error: {msg}", C.RED), file=sys.stderr)


class PageFrame:
    """One physical frame in RAM."""

    def __init__(self, fid: int):
        self.fid = fid
        self.proc = None
        self.page_num = None
        self.load_time = None
        self.last_used = None

    def __repr__(self):
        if self.proc is None:
            return col(f"[Frame {self.fid:>2}: FREE          ]", C.DIM)
        return (
            col(f"[Frame {self.fid:>2}: ", C.WHITE)
            + col(f"{self.proc:<8}", C.CYAN)
            + col(f" pg={self.page_num:>3}", C.YELLOW)
            + col("]", C.WHITE)
        )


class MemoryManager:
    """
    Simulates a paging system with configurable frame count, page size,
    and a choice of FIFO or LRU page replacement.
    """
    ALGOS = ("fifo", "lru")

    def __init__(self, num_frames: int = 8, page_size: int = 256):
        self.num_frames = num_frames
        self.page_size = page_size
        self.algo = "fifo"
        self.frames = [PageFrame(i) for i in range(num_frames)]
        self.page_table: dict[str, dict[int, int | None]] = {}
        self.faults = 0
        self.hits = 0
        self._clock = 0
        self._lock = threading.Lock()

    def reconfigure(self, num_frames: int, page_size: int):
        with self._lock:
            self.num_frames = num_frames
            self.page_size = page_size
            self.frames = [PageFrame(i) for i in range(num_frames)]
            self.page_table.clear()
            self.faults = self.hits = 0
            self._clock = 0
        print(col(f"  Memory configured: {num_frames} frames × {page_size}B pages "
                  f"= {num_frames * page_size}B total RAM", C.GREEN))

    def set_algo(self, algo: str):
        algo = algo.lower()
        if algo not in self.ALGOS:
            err(f"Unknown algorithm '{algo}'. Choose 'fifo' or 'lru'.")
            return
        self.algo = algo
        print(
            col(f"  Page replacement algorithm set to: {algo.upper()}", C.CYAN))

    def allocate(self, proc: str, num_pages: int):
        """Register a process and assign it `num_pages` virtual page slots."""
        with self._lock:
            if proc in self.page_table:
                err(f"Process '{proc}' already exists. Free it first.")
                return
            self.page_table[proc] = {pg: None for pg in range(num_pages)}
        print(col(f"  Process '{proc}' allocated {num_pages} virtual pages "
                  f"({num_pages * self.page_size}B virtual space).", C.GREEN))

    def free(self, proc: str):
        with self._lock:
            if proc not in self.page_table:
                err(f"No such process: '{proc}'")
                return
            freed = 0
            for frame in self.frames:
                if frame.proc == proc:
                    frame.proc = frame.page_num = frame.load_time = frame.last_used = None
                    freed += 1
            del self.page_table[proc]
        print(col(f"  Freed {freed} frame(s) for process '{proc}'.", C.YELLOW))

    def access(self, proc: str, page_num: int) -> bool:
        """
        Simulate accessing virtual page `page_num` of `proc`.
        Returns True on hit, False on fault.
        """
        with self._lock:
            if proc not in self.page_table:
                err(f"No such process: '{proc}'. Allocate it first.")
                return False
            if page_num not in self.page_table[proc]:
                err(f"Page {page_num} is out of range for process '{proc}'.")
                return False

            self._clock += 1
            vaddr = page_num * self.page_size
            fid = self.page_table[proc][page_num]

            if fid is not None:

                self.hits += 1
                self.frames[fid].last_used = self._clock
                print(
                    col("  ✔ HIT    ", C.GREEN, C.BOLD)
                    + col(f"proc={proc}  page={page_num}  "
                          f"vaddr=0x{vaddr:04X}  frame={fid}", C.WHITE)
                )
                return True

            self.faults += 1

            free_frame = next((f for f in self.frames if f.proc is None), None)

            if free_frame is not None:
                target = free_frame
                victim_info = "free frame"
            else:

                target, victim_info = self._replace()

            old_proc = target.proc
            old_page = target.page_num
            target.proc = proc
            target.page_num = page_num
            target.load_time = self._clock
            target.last_used = self._clock
            self.page_table[proc][page_num] = target.fid
            if old_proc and old_proc in self.page_table and old_page is not None:
                self.page_table[old_proc][old_page] = None

            print(
                col("  ✘ FAULT  ", C.RED, C.BOLD)
                + col(f"proc={proc}  page={page_num}  "
                      f"vaddr=0x{vaddr:04X}  → frame={target.fid}", C.WHITE)
                + col(f"  [{self.algo.upper()} replaced: {victim_info}]", C.YELLOW)
            )
            return False

    def _replace(self) -> tuple:
        """Select a victim frame using the configured algorithm."""
        occupied = [f for f in self.frames if f.proc is not None]
        if self.algo == "fifo":
            victim = min(occupied, key=lambda f: f.load_time)
            info = f"{victim.proc}/pg{victim.page_num} (loaded at t={victim.load_time})"
        else:  # lru
            victim = min(occupied, key=lambda f: f.last_used)
            info = f"{victim.proc}/pg{victim.page_num} (last used t={victim.last_used})"
        return victim, info

    def status(self):
        print(col(f"\n  ═══  Memory Map  ({self.algo.upper()} | "
                  f"{self.num_frames} frames × {self.page_size}B)  ═══", C.CYAN, C.BOLD))
        cols = 4
        for i, frame in enumerate(self.frames):
            print(f"  {frame}", end="  ")
            if (i + 1) % cols == 0:
                print()
        if self.num_frames % cols:
            print()

        print(col("\n  Page Tables:", C.CYAN, C.BOLD))
        if not self.page_table:
            print(col("  (no processes allocated)", C.DIM))
        for proc, pt in self.page_table.items():
            pages_in = sum(1 for v in pt.values() if v is not None)
            print(f"  {col(proc, C.CYAN, C.BOLD):<30} {len(pt)} virtual pages, "
                  f"{col(pages_in, C.GREEN)} in RAM, "
                  f"{col(len(pt)-pages_in, C.RED)} swapped out")
            for pg, fid in pt.items():
                status = col(f"frame {fid}", C.GREEN) if fid is not None else col(
                    "—", C.RED)
                print(f"    Page {pg:>3} → {status}")
        print()

    def stats(self):
        total = self.hits + self.faults
        rate = f"{self.hits/total*100:.1f}%" if total else "N/A"
        fault_r = f"{self.faults/total*100:.1f}%" if total else "N/A"
        print(col("\n  ═══  Page Fault Statistics  ═══", C.MAGENTA, C.BOLD))
        print(f"  Total accesses : {col(total, C.WHITE, C.BOLD)}")
        print(
            f"  Page hits      : {col(self.hits, C.GREEN, C.BOLD)}  ({rate})")
        print(
            f"  Page faults    : {col(self.faults, C.RED, C.BOLD)}  ({fault_r})")
        print(f"  Algorithm      : {col(self.algo.upper(), C.CYAN, C.BOLD)}")
        print()


class ProducerConsumer:
    """
    Classic bounded-buffer problem solved with semaphores.
      - empty_slots : counts free slots (initially = buffer_size)
      - filled_slots: counts items available (initially = 0)
      - mutex       : binary semaphore for mutual exclusion on the buffer
    """

    def __init__(self, buf_size: int):
        self.buf_size = buf_size
        self.buffer = collections.deque()
        self.empty_slots = threading.Semaphore(
            buf_size)   # producer waits here
        self.filled_slots = threading.Semaphore(
            0)          # consumer waits here
        self.mutex = threading.Semaphore(1)          # mutual exclusion
        self._print_lock = threading.Lock()
        self._item_id = 0
        self._produced = 0
        self._consumed = 0
        self._target = 0

    def _log(self, role: str, tid: int, msg: str, color: str):
        with self._print_lock:
            ts = col(f"[t={time.monotonic():.2f}]", C.DIM)
            who = col(f"[{role}-{tid}]", color, C.BOLD)
            print(f"  {ts} {who:<28} {msg}")

    def producer(self, tid: int, items_to_produce: int):
        for _ in range(items_to_produce):
            time.sleep(random.uniform(0.05, 0.2))          # simulate work
            item = self._item_id
            self._item_id += 1

            self._log("PRODUCER", tid,
                      col(
                          f"waiting for empty slot  (buffer={len(self.buffer)}/{self.buf_size})", C.DIM),
                      C.GREEN)
            self.empty_slots.acquire()
            self.mutex.acquire()
            self.buffer.append(item)
            self._produced += 1
            self._log("PRODUCER", tid,
                      col(f"produced item={item:>3}  buffer={list(self.buffer)}", C.GREEN),
                      C.GREEN)
            self.mutex.release()
            self.filled_slots.release()

    def consumer(self, tid: int):
        while True:
            self.filled_slots.acquire()
            self.mutex.acquire()
            if not self.buffer:
                self.mutex.release()
                break
            item = self.buffer.popleft()
            self._consumed += 1
            self._log("CONSUMER", tid,
                      col(f"consumed item={item:>3}  buffer={list(self.buffer)}", C.MAGENTA),
                      C.MAGENTA)
            self.mutex.release()
            self.empty_slots.release()
            time.sleep(random.uniform(0.05, 0.25))
            if self._consumed >= self._target:
                break

    def run(self, num_producers: int, num_consumers: int, total_items: int):
        self._target = total_items
        print(col(f"\n  ┌─── Producer-Consumer  "
                  f"producers={num_producers}  consumers={num_consumers}  "
                  f"items={total_items}  buffer={self.buf_size} ───┐", C.CYAN, C.BOLD))
        print(col(
            "  Semaphores: empty_slots (mutex guard), filled_slots, mutex (binary)", C.DIM))
        print()

        items_each = total_items // num_producers
        remainder = total_items % num_producers

        threads = []
        for i in range(num_producers):
            cnt = items_each + (1 if i < remainder else 0)
            t = threading.Thread(target=self.producer,
                                 args=(i+1, cnt), daemon=True)
            threads.append(t)
        for i in range(num_consumers):
            t = threading.Thread(target=self.consumer,
                                 args=(i+1,), daemon=True)
            threads.append(t)

        t0 = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        elapsed = time.monotonic() - t0
        print()
        print(col(f"  └─── Done in {elapsed:.2f}s  "
                  f"produced={self._produced}  consumed={self._consumed} ───┘", C.CYAN, C.BOLD))
        print()


class DiningPhilosophers:
    """
    Dijkstra's Dining Philosophers solved with semaphores.
    Deadlock is prevented by the asymmetric fork-pickup rule:
      - Even-numbered philosophers pick up LEFT fork first, then RIGHT.
      - Odd-numbered philosophers pick up RIGHT fork first, then LEFT.
    This breaks the circular wait condition.
    """
    THINK_TIME = (0.1, 0.3)
    EAT_TIME = (0.1, 0.3)

    def __init__(self, n: int):
        self.n = n
        self.forks = [threading.Semaphore(1) for _ in range(n)]
        self.state = ["thinking"] * n          # thinking | hungry | eating
        self._lock = threading.Lock()
        self._meals = [0] * n
        self._deadlock = threading.Event()

    def _log(self, pid: int, msg: str, color: str):
        with self._lock:
            ts = col(f"[t={time.monotonic():.2f}]", C.DIM)
            who = col(f"[Philosopher-{pid}]", color, C.BOLD)
            state = col(f"({self.state[pid]})", C.DIM)
            print(f"  {ts} {who:<30} {state:<20} {msg}")

    def philosopher(self, pid: int, meals: int):
        left = pid
        right = (pid + 1) % self.n

        for _ in range(meals):
            # ── THINKING ──
            self.state[pid] = "thinking"
            self._log(pid, "is thinking...", C.BLUE)
            time.sleep(random.uniform(*self.THINK_TIME))
            self.state[pid] = "hungry"
            self._log(pid, "is hungry, picking up forks...", C.YELLOW)

            if pid % 2 == 0:
                first, second = left, right
                first_name, second_name = "LEFT", "RIGHT"
            else:
                first, second = right, left
                first_name, second_name = "RIGHT", "LEFT"

            self._log(
                pid, col(f"acquiring {first_name} fork (fork {first})", C.DIM), C.YELLOW)
            self.forks[first].acquire()
            self._log(
                pid, col(f"acquiring {second_name} fork (fork {second})", C.DIM), C.YELLOW)
            self.forks[second].acquire()

            # ── EATING ──
            self.state[pid] = "eating"
            self._meals[pid] += 1
            self._log(pid,
                      col(f"is EATING  (meal #{self._meals[pid]})", C.GREEN),
                      C.GREEN)
            time.sleep(random.uniform(*self.EAT_TIME))
            self.forks[second].release()
            self.forks[first].release()
            self._log(pid, "put down forks.", C.DIM)

        self.state[pid] = "done"
        self._log(
            pid, col(f"finished eating {meals} meal(s).", C.CYAN), C.CYAN)

    def run(self, meals_each: int = 3):
        print(col(f"\n  ┌─── Dining Philosophers  "
                  f"n={self.n}  meals_each={meals_each} ───┐", C.MAGENTA, C.BOLD))
        print(col(
            "  Deadlock prevention: asymmetric fork acquisition (even=L→R, odd=R→L)", C.DIM))
        print()

        threads = [
            threading.Thread(target=self.philosopher,
                             args=(i, meals_each), daemon=True)
            for i in range(self.n)
        ]
        t0 = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)

        elapsed = time.monotonic() - t0
        print()
        print(col(f"  Meals eaten per philosopher: "
                  + "  ".join(f"P{i}={m}" for i, m in enumerate(self._meals)), C.WHITE))
        print(col(f"  └─── Done in {elapsed:.2f}s ───┘\n", C.MAGENTA, C.BOLD))


class MemSyncShell:

    def __init__(self):
        self.running = True
        self.mem = MemoryManager(num_frames=8, page_size=256)
        signal.signal(signal.SIGINT, self._sigint)
        if hasattr(signal, "SIGTSTP"):
            signal.signal(signal.SIGTSTP, signal.SIG_IGN)

    def _sigint(self, *_):
        print()

    def _prompt(self) -> str:
        used = sum(1 for f in self.mem.frames if f.proc is not None)
        total = self.mem.num_frames
        faults = self.mem.faults
        return (
            col("memsync", C.GREEN, C.BOLD)
            + col(":", C.WHITE)
            + col(f"[mem:{used}/{total}]", C.CYAN, C.BOLD)
            + col(f"[faults:{faults}]", C.RED if faults else C.DIM)
            + col("$ ", C.WHITE)
        )

    def run(self):
        _enable_ansi()
        self._banner()
        while self.running:
            try:
                line = input(self._prompt()).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            self._dispatch(line)

    def _dispatch(self, line: str):
        try:
            tokens = shlex.split(line, posix=not IS_WINDOWS)
        except ValueError as e:
            err(f"Parse error: {e}")
            return
        if not tokens:
            return
        cmd = tokens[0].lower()
        args = tokens[1:]

        handlers = {
            "memsetup":  self._cmd_memsetup,
            "memalloc":  self._cmd_memalloc,
            "memfree":   self._cmd_memfree,
            "memaccess": self._cmd_memaccess,
            "memstatus": self._cmd_memstatus,
            "setalgo":   self._cmd_setalgo,
            "memstats":  self._cmd_memstats,
            "runpc":     self._cmd_runpc,
            "rundp":     self._cmd_rundp,
            "help":      self._cmd_help,
            "exit":      self._cmd_exit,
            "clear": lambda _: os.system("cls" if IS_WINDOWS else "clear"),
            "cls": lambda _: os.system("cls" if IS_WINDOWS else "clear"),
        }
        fn = handlers.get(cmd)
        if fn:
            try:
                fn(args)
            except Exception as e:
                err(f"{cmd}: {e}")
        else:
            err(f"'{cmd}': unknown command  (type 'help')")

    def _cmd_memsetup(self, args):
        """memsetup <num_frames> <page_size>"""
        if len(args) < 2:
            err("Usage: memsetup <num_frames> <page_size>")
            return
        try:
            nf = int(args[0])
            ps = int(args[1])
        except ValueError:
            err("Both arguments must be integers.")
            return
        if nf < 1 or ps < 1:
            err("num_frames and page_size must be >= 1.")
            return
        self.mem.reconfigure(nf, ps)

    def _cmd_memalloc(self, args):
        """memalloc <proc_name> <num_pages>"""
        if len(args) < 2:
            err("Usage: memalloc <proc_name> <num_pages>")
            return
        try:
            pages = int(args[1])
        except ValueError:
            err("num_pages must be an integer.")
            return
        if pages < 1:
            err("num_pages must be >= 1.")
            return
        self.mem.allocate(args[0], pages)

    def _cmd_memfree(self, args):
        """memfree <proc_name>"""
        if not args:
            err("Usage: memfree <proc_name>")
            return
        self.mem.free(args[0])

    def _cmd_memaccess(self, args):
        """memaccess <proc_name> <page_num>"""
        if len(args) < 2:
            err("Usage: memaccess <proc_name> <page_num>")
            return
        try:
            pg = int(args[1])
        except ValueError:
            err("page_num must be an integer.")
            return
        self.mem.access(args[0], pg)

    def _cmd_memstatus(self, args):
        self.mem.status()

    def _cmd_setalgo(self, args):
        if not args:
            err("Usage: setalgo fifo | lru")
            return
        self.mem.set_algo(args[0])

    def _cmd_memstats(self, args):
        self.mem.stats()

    def _cmd_runpc(self, args):
        """runpc <producers> <consumers> <total_items> <buf_size>"""
        if len(args) < 4:
            err("Usage: runpc <producers> <consumers> <total_items> <buf_size>")
            return
        try:
            np, nc, ni, bs = int(args[0]), int(
                args[1]), int(args[2]), int(args[3])
        except ValueError:
            err("All arguments must be integers.")
            return
        if any(x < 1 for x in [np, nc, ni, bs]):
            err("All arguments must be >= 1.")
            return
        pc = ProducerConsumer(buf_size=bs)
        pc.run(np, nc, ni)

    def _cmd_rundp(self, args):
        """rundp <num_philosophers> [meals_each]"""
        if not args:
            err("Usage: rundp <num_philosophers> [meals_each]")
            return
        try:
            n = int(args[0])
            m = int(args[1]) if len(args) > 1 else 3
        except ValueError:
            err("Arguments must be integers.")
            return
        if n < 2:
            err("Need at least 2 philosophers.")
            return
        dp = DiningPhilosophers(n)
        dp.run(m)

    def _cmd_help(self, args):
        print(col("\n  ══════════  MEM-SYNC SHELL HELP  ══════════", C.CYAN, C.BOLD))
        cmds = [
            ("── Memory Management ──────────────────────────────────────", ""),
            ("memsetup <frames> <page_size>",
             "Configure paging system (clears memory)"),
            ("setalgo  fifo | lru",            "Set page replacement algorithm"),
            ("memalloc <proc> <pages>",
             "Allocate virtual pages for a process"),
            ("memaccess <proc> <page_num>",    "Access a page (may trigger fault)"),
            ("memfree  <proc>",                "Free all pages for a process"),
            ("memstatus",                      "Show frame map and page tables"),
            ("memstats",                       "Show page fault / hit statistics"),
            ("── Synchronization ────────────────────────────────────────", ""),
            ("runpc <prod> <cons> <items> <buf>",
             "Run Producer-Consumer simulation"),
            ("rundp <n> [meals]",
             "Run Dining Philosophers simulation"),
            ("── General ─────────────────────────────────────────────────", ""),
            ("clear / cls",                    "Clear the screen"),
            ("help",                           "Show this help"),
            ("exit",                           "Quit the shell"),
        ]
        for cmd, desc in cmds:
            if not desc:
                print(col(f"\n  {cmd}", C.DIM))
            else:
                print(f"  {col(cmd, C.YELLOW, C.BOLD):<60} {desc}")
        print()
        print(col("  Quick demo:", C.DIM))
        print(col("    memsetup 4 128", C.DIM))
        print(col("    memalloc P1 6", C.DIM))
        print(col("    memaccess P1 0    ← fault (first access)", C.DIM))
        print(col("    memaccess P1 0    ← hit", C.DIM))
        print(col("    memaccess P1 1", C.DIM))
        print(col("    memstatus", C.DIM))
        print(col("    memstats", C.DIM))
        print(col("    runpc 2 2 10 4", C.DIM))
        print(col("    rundp 5 3", C.DIM))
        print()

    def _cmd_exit(self, args):
        print(col("  Goodbye!", C.CYAN))
        self.running = False
        sys.exit(0)

    def _banner(self):
        banner = r"""
  __  __                 ____
 |  \/  | ___ _ __ ___ / ___| _   _ _ __   ___
 | |\/| |/ _ \ '_ ` _ \\___ \| | | | '_ \ / __|
 | |  | |  __/ | | | | |___) | |_| | | | | (__
 |_|  |_|\___|_| |_| |_|____/ \__, |_| |_|\___|
                                |___/
"""
        print(col(banner, C.CYAN, C.BOLD))
        print(col("  Advanced Shell Simulation  –  Deliverable 3", C.WHITE, C.BOLD))
        print(
            col("  Memory Management (Paging, FIFO/LRU) + Process Synchronization", C.CYAN))
        print(col("  Type 'help' for available commands.\n", C.YELLOW))


if __name__ == "__main__":
    MemSyncShell().run()
