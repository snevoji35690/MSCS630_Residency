#!/usr/bin/env python3
"""
Advanced Shell Simulation - Deliverable 2
Process Scheduling: Round-Robin and Priority-Based Scheduling
Windows-compatible (Python 3.13+)

Commands added to the shell:
  schedule rr  <quantum>               – run the ready queue with Round-Robin
  schedule pb                          – run the ready queue with Priority-Based
  addprocess <name> <burst> <priority> – add a simulated process to the queue
  showqueue                            – display the current ready queue
  clearqueue                           – clear the ready queue
  metrics                              – show last-run performance metrics
"""

import os
import sys
import time
import heapq
import threading
import shlex
import signal
import collections
from dataclasses import dataclass, field
from typing import List, Optional

try:
    import readline  # noqa: F401
except ImportError:
    pass

IS_WINDOWS = sys.platform == "win32"


# ──────────────────────────────────────────────────────────────────────────────
# ANSI colour helpers
# ──────────────────────────────────────────────────────────────────────────────
class Color:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    DIM = "\033[2m"


def _enable_windows_ansi():
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleMode(
            ctypes.windll.kernel32.GetStdHandle(-11), 7)
    except Exception:
        pass


def c(text, *codes):
    return "".join(codes) + str(text) + Color.RESET


def bar(filled: int, total: int, width: int = 20) -> str:
    """ASCII progress bar."""
    n = int(width * filled / total) if total else 0
    return c("█" * n, Color.GREEN) + c("░" * (width - n), Color.DIM)


# ──────────────────────────────────────────────────────────────────────────────
# Process model
# ──────────────────────────────────────────────────────────────────────────────
_pid_counter = 1


def _next_pid() -> int:
    global _pid_counter
    p = _pid_counter
    _pid_counter += 1
    return p


@dataclass
class SimProcess:
    """A simulated process (no real OS process is created)."""
    name:          str
    burst_time:    float          # total CPU time needed (seconds, simulated)
    priority:      int            # lower number = higher priority
    pid:           int = field(default_factory=_next_pid)
    arrival_time:  float = field(default_factory=time.time)

    # Filled in by the scheduler
    start_time:    Optional[float] = None
    finish_time:   Optional[float] = None
    waiting_time:  float = 0.0
    remaining:     float = 0.0    # remaining burst time
    response_time: Optional[float] = None

    def __post_init__(self):
        self.remaining = self.burst_time

    # Needed for heapq (priority queue) comparison in Priority-Based scheduler
    def __lt__(self, other):
        if self.priority != other.priority:
            return self.priority < other.priority
        return self.arrival_time < other.arrival_time   # FCFS tiebreak


@dataclass
class Metrics:
    """Performance metrics collected after a scheduling run."""
    algorithm:         str
    processes:         list
    total_time:        float

    @property
    def avg_waiting_time(self) -> float:
        return sum(p.waiting_time for p in self.processes) / len(self.processes) if self.processes else 0

    @property
    def avg_turnaround_time(self) -> float:
        return sum((p.finish_time - p.arrival_time) for p in self.processes) / len(self.processes) if self.processes else 0

    @property
    def avg_response_time(self) -> float:
        return sum(p.response_time for p in self.processes if p.response_time is not None) / len(self.processes) if self.processes else 0


# ──────────────────────────────────────────────────────────────────────────────
# Scheduler base
# ──────────────────────────────────────────────────────────────────────────────
class Scheduler:
    """Base class – subclasses implement _run()."""

    SPEED = 0.3   # seconds of wall-clock time per 1 unit of simulated burst

    def run(self, processes: List[SimProcess]) -> Metrics:
        raise NotImplementedError

    @staticmethod
    def _tick(duration: float):
        """Sleep for `duration` simulated units."""
        time.sleep(duration * Scheduler.SPEED)

    @staticmethod
    def _print_running(proc: SimProcess, quantum_used: float = None,
                       elapsed: float = None, total: float = None):
        qstr = f"  slice={c(f'{quantum_used:.1f}s', Color.YELLOW)}" if quantum_used else ""
        pbar = f"  [{bar(int(elapsed or 0), int(total or 1))}]" if elapsed is not None else ""
        print(
            f"  {c('▶ Running', Color.GREEN, Color.BOLD)}"
            f"  PID={c(proc.pid, Color.CYAN)}"
            f"  {c(proc.name, Color.WHITE, Color.BOLD)}"
            f"  burst={c(f'{proc.burst_time:.1f}s', Color.MAGENTA)}"
            f"  pri={c(proc.priority, Color.BLUE)}"
            f"  rem={c(f'{proc.remaining:.1f}s', Color.YELLOW)}"
            f"{qstr}{pbar}"
        )

    @staticmethod
    def _print_done(proc: SimProcess):
        ta = proc.finish_time - proc.arrival_time
        print(
            f"  {c('✔ Done', Color.GREEN, Color.BOLD)}"
            f"  PID={c(proc.pid, Color.CYAN)}"
            f"  {c(proc.name, Color.WHITE, Color.BOLD)}"
            f"  wait={c(f'{proc.waiting_time:.2f}s', Color.YELLOW)}"
            f"  turnaround={c(f'{ta:.2f}s', Color.MAGENTA)}"
            f"  response={c(f'{proc.response_time:.2f}s', Color.BLUE)}"
        )

    @staticmethod
    def _print_preempt(running: SimProcess, incoming: SimProcess):
        print(
            f"  {c('⚡ Preempted', Color.RED, Color.BOLD)}"
            f"  {c(running.name, Color.WHITE)} (pri={running.priority})"
            f"  → {c(incoming.name, Color.CYAN, Color.BOLD)} (pri={incoming.priority})"
        )


# ──────────────────────────────────────────────────────────────────────────────
# Round-Robin Scheduler
# ──────────────────────────────────────────────────────────────────────────────
class RoundRobinScheduler(Scheduler):
    def __init__(self, quantum: float):
        self.quantum = quantum

    def run(self, processes: List[SimProcess]) -> Metrics:
        queue = collections.deque(processes)
        clock = 0.0
        done = []
        total = len(queue)

        # Normalise arrival times relative to the first process (all = 0 here)
        base = processes[0].arrival_time if processes else 0.0
        for p in processes:
            p.arrival_time = p.arrival_time - base   # relative arrival = 0

        print(
            c(f"\n  ┌─── Round-Robin Scheduler  quantum={self.quantum:.1f}s  processes={total} ───┐", Color.CYAN, Color.BOLD))

        while queue:
            proc = queue.popleft()

            # Record first-response time
            if proc.response_time is None:
                proc.response_time = clock - proc.arrival_time

            if proc.start_time is None:
                proc.start_time = clock

            slice_time = min(self.quantum, proc.remaining)
            self._print_running(proc, quantum_used=slice_time,
                                elapsed=proc.burst_time - proc.remaining,
                                total=proc.burst_time)

            # Simulate execution
            self._tick(slice_time)
            proc.remaining -= slice_time
            clock += slice_time

            # Update waiting time for all other queued processes
            for p in queue:
                p.waiting_time += slice_time

            if proc.remaining <= 1e-9:
                proc.finish_time = clock
                proc.remaining = 0.0
                done.append(proc)
                self._print_done(proc)
            else:
                print(
                    f"  {c('↩ Re-queued', Color.YELLOW)}  {proc.name}  remaining={c(f'{proc.remaining:.1f}s', Color.YELLOW)}")
                queue.append(proc)

        print(c("  └─────────────────────────────────────────────────────┘\n",
              Color.CYAN, Color.BOLD))
        return Metrics("Round-Robin", done, clock)


# ──────────────────────────────────────────────────────────────────────────────
# Priority-Based (Preemptive) Scheduler
# ──────────────────────────────────────────────────────────────────────────────
class PriorityScheduler(Scheduler):
    """
    Preemptive Priority Scheduling.
    Uses a min-heap (lower number = higher priority).
    Simulates preemption by slicing execution into small ticks.
    """
    TICK = 0.5   # simulated time unit per check (seconds of simulated time)

    def run(self, processes: List[SimProcess]) -> Metrics:
        heap:  List[SimProcess] = []
        clock = 0.0
        done = []

        # Normalise arrival times to simulation start (all = 0)
        base = processes[0].arrival_time if processes else 0.0
        for p in processes:
            p.arrival_time = p.arrival_time - base

        # Push all to heap (they all "arrive" at simulation start)
        for p in processes:
            heapq.heappush(heap, p)

        print(
            c(f"\n  ┌─── Priority-Based Scheduler (Preemptive)  processes={len(processes)} ───┐", Color.MAGENTA, Color.BOLD))

        current: Optional[SimProcess] = None

        while heap or current:
            # Pick highest priority (lowest number)
            if heap:
                top = heap[0]
                if current is None:
                    current = heapq.heappop(heap)
                    if current.response_time is None:
                        current.response_time = clock
                    if current.start_time is None:
                        current.start_time = clock
                    self._print_running(current, elapsed=current.burst_time - current.remaining,
                                        total=current.burst_time)
                elif top.priority < current.priority:
                    # Preempt!
                    self._print_preempt(current, top)
                    heapq.heappush(heap, current)
                    current = heapq.heappop(heap)
                    if current.response_time is None:
                        current.response_time = clock
                    if current.start_time is None:
                        current.start_time = clock
                    self._print_running(current, elapsed=current.burst_time - current.remaining,
                                        total=current.burst_time)

            if current is None:
                break

            # Execute one tick
            tick = min(self.TICK, current.remaining)
            self._tick(tick)
            current.remaining -= tick
            clock += tick

            # Update waiting time for all queued processes
            for p in heap:
                p.waiting_time += tick

            if current.remaining <= 1e-9:
                current.finish_time = clock
                current.remaining = 0.0
                done.append(current)
                self._print_done(current)
                current = None

        print(c("  └─────────────────────────────────────────────────────┘\n",
              Color.MAGENTA, Color.BOLD))
        return Metrics("Priority-Based", done, clock)


# ──────────────────────────────────────────────────────────────────────────────
# Metrics display
# ──────────────────────────────────────────────────────────────────────────────
def display_metrics(m: Metrics):
    algo_color = Color.CYAN if "Round" in m.algorithm else Color.MAGENTA
    print(
        c(f"\n  ═══════  Performance Metrics — {m.algorithm}  ═══════", algo_color, Color.BOLD))
    print(
        f"  {'Process':<20} {'Burst':>7} {'Wait':>8} {'Turnaround':>12} {'Response':>10}")
    print(f"  {'-'*20} {'-'*7} {'-'*8} {'-'*12} {'-'*10}")
    for p in m.processes:
        ta = p.finish_time - p.arrival_time
        print(
            f"  {c(p.name, Color.WHITE):<30}"
            f"  {c(f'{p.burst_time:.2f}s', Color.BLUE):>15}"
            f"  {c(f'{p.waiting_time:.2f}s', Color.YELLOW):>16}"
            f"  {c(f'{ta:.2f}s', Color.MAGENTA):>20}"
            f"  {c(f'{p.response_time:.2f}s', Color.GREEN):>18}"
        )
    print(f"  {'─'*60}")
    print(
        f"  Avg Waiting Time   : {c(f'{m.avg_waiting_time:.3f}s', Color.YELLOW, Color.BOLD)}")
    print(
        f"  Avg Turnaround Time: {c(f'{m.avg_turnaround_time:.3f}s', Color.MAGENTA, Color.BOLD)}")
    print(
        f"  Avg Response Time  : {c(f'{m.avg_response_time:.3f}s', Color.GREEN, Color.BOLD)}")
    print(
        f"  Total CPU Time     : {c(f'{m.total_time:.3f}s', Color.CYAN, Color.BOLD)}")
    print()


# ──────────────────────────────────────────────────────────────────────────────
# Shell
# ──────────────────────────────────────────────────────────────────────────────
class SchedulerShell:

    BUILTINS = {
        "addprocess", "showqueue", "clearqueue",
        "schedule", "metrics", "help", "exit", "clear", "cls"
    }

    def __init__(self):
        self.running = True
        self.ready_queue: List[SimProcess] = []
        self.last_metrics: Optional[Metrics] = None

        signal.signal(signal.SIGINT, self._sigint)
        if hasattr(signal, "SIGTSTP"):
            signal.signal(signal.SIGTSTP, signal.SIG_IGN)

    def _sigint(self, *_):
        print()

    # ── prompt ────────────────────────────────────────────────────────────────
    def _prompt(self) -> str:
        q = len(self.ready_queue)
        qpart = c(f"[queue:{q}]", Color.YELLOW, Color.BOLD)
        return (
            c("scheduler", Color.GREEN, Color.BOLD)
            + c(":", Color.WHITE)
            + qpart
            + c("$ ", Color.WHITE)
        )

    # ── main loop ─────────────────────────────────────────────────────────────
    def run(self):
        _enable_windows_ansi()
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

    # ── dispatcher ────────────────────────────────────────────────────────────
    def _dispatch(self, line: str):
        try:
            tokens = shlex.split(line, posix=not IS_WINDOWS)
        except ValueError as e:
            self._err(f"Parse error: {e}")
            return
        if not tokens:
            return
        cmd = tokens[0].lower()
        args = tokens[1:]

        dispatch = {
            "addprocess":  self._cmd_addprocess,
            "showqueue":   self._cmd_showqueue,
            "clearqueue":  self._cmd_clearqueue,
            "schedule":    self._cmd_schedule,
            "metrics":     self._cmd_metrics,
            "help":        self._cmd_help,
            "exit":        self._cmd_exit,
            "clear": lambda _: os.system("cls" if IS_WINDOWS else "clear"),
            "cls": lambda _: os.system("cls" if IS_WINDOWS else "clear"),
        }
        fn = dispatch.get(cmd)
        if fn:
            try:
                fn(args)
            except Exception as e:
                self._err(f"{cmd}: {e}")
        else:
            self._err(f"'{cmd}': unknown command  (type 'help' for list)")

    # ── built-ins ─────────────────────────────────────────────────────────────

    def _cmd_addprocess(self, args):
        """addprocess <name> <burst_time> <priority>"""
        if len(args) < 3:
            self._err("Usage: addprocess <name> <burst_time> <priority>")
            return
        name = args[0]
        try:
            burst = float(args[1])
            priority = int(args[2])
        except ValueError:
            self._err("burst_time must be a number; priority must be an integer")
            return
        if burst <= 0:
            self._err("burst_time must be > 0")
            return
        if priority < 1:
            self._err("priority must be >= 1  (1 = highest)")
            return

        proc = SimProcess(name=name, burst_time=burst, priority=priority)
        self.ready_queue.append(proc)
        print(
            c("  ✚ Added", Color.GREEN, Color.BOLD)
            + f"  {c(name, Color.WHITE, Color.BOLD)}"
            + f"  PID={c(proc.pid, Color.CYAN)}"
            + f"  burst={c(f'{burst:.1f}s', Color.MAGENTA)}"
            + f"  priority={c(priority, Color.BLUE)}"
        )

    def _cmd_showqueue(self, args):
        if not self.ready_queue:
            print(
                c("  Ready queue is empty.  Use 'addprocess' to add processes.", Color.YELLOW))
            return
        print(
            c(f"\n  Ready Queue ({len(self.ready_queue)} processes):", Color.CYAN, Color.BOLD))
        print(f"  {'#':<4} {'PID':<6} {'Name':<20} {'Burst':>7} {'Priority':>9}")
        print(f"  {'─'*4} {'─'*6} {'─'*20} {'─'*7} {'─'*9}")
        for i, p in enumerate(self.ready_queue, 1):
            print(
                f"  {c(i, Color.DIM):<12}"
                f"  {c(p.pid, Color.CYAN):<14}"
                f"  {c(p.name, Color.WHITE):<28}"
                f"  {c(f'{p.burst_time:.1f}s', Color.MAGENTA):>15}"
                f"  {c(p.priority, Color.BLUE):>17}"
            )
        print()

    def _cmd_clearqueue(self, args):
        n = len(self.ready_queue)
        self.ready_queue.clear()
        print(
            c(f"  Cleared {n} process(es) from the ready queue.", Color.YELLOW))

    def _cmd_schedule(self, args):
        """schedule rr <quantum>   |   schedule pb"""
        if not args:
            self._err("Usage: schedule rr <quantum>  |  schedule pb")
            return
        algo = args[0].lower()

        if not self.ready_queue:
            self._err(
                "Ready queue is empty. Add processes first with 'addprocess'.")
            return

        import copy
        snapshot = copy.deepcopy(self.ready_queue)

        if algo in ("rr", "roundrobin", "round-robin"):
            if len(args) < 2:
                self._err(
                    "Round-Robin requires a quantum: schedule rr <quantum>")
                return
            try:
                quantum = float(args[1])
            except ValueError:
                self._err("quantum must be a number (e.g. schedule rr 2)")
                return
            if quantum <= 0:
                self._err("quantum must be > 0")
                return
            sched = RoundRobinScheduler(quantum)
            self.last_metrics = sched.run(snapshot)

        elif algo in ("pb", "priority", "priority-based"):
            sched = PriorityScheduler()
            self.last_metrics = sched.run(snapshot)

        else:
            self._err(f"Unknown algorithm '{algo}'. Use 'rr' or 'pb'.")
            return

        display_metrics(self.last_metrics)

    def _cmd_metrics(self, args):
        if self.last_metrics is None:
            self._err(
                "No scheduling run yet. Use 'schedule rr' or 'schedule pb' first.")
            return
        display_metrics(self.last_metrics)

    def _cmd_help(self, args):
        print(c("\n  ══════════  SCHEDULER SHELL HELP  ══════════",
              Color.CYAN, Color.BOLD))
        cmds = [
            ("addprocess <name> <burst> <pri>",
             "Add a process to the ready queue"),
            ("showqueue",                       "Display the current ready queue"),
            ("clearqueue",                      "Clear all processes from the queue"),
            ("schedule rr <quantum>",           "Run Round-Robin scheduling"),
            ("schedule pb",
             "Run Priority-Based (preemptive) scheduling"),
            ("metrics",                         "Re-display last run performance metrics"),
            ("clear / cls",                     "Clear the screen"),
            ("exit",                            "Exit the shell"),
        ]
        for cmd, desc in cmds:
            print(f"  {c(cmd, Color.YELLOW, Color.BOLD):<55} {desc}")
        print()
        print(c("  Notes:", Color.WHITE, Color.BOLD))
        print("  • burst time is in simulated seconds (1 unit ≈ 0.3 wall-clock seconds)")
        print("  • priority: 1 = highest priority, higher numbers = lower priority")
        print(
            "  • Round-Robin is non-preemptive within a slice; Priority-Based is preemptive")
        print()

    def _cmd_exit(self, args):
        print(c("  Goodbye!", Color.CYAN))
        self.running = False
        sys.exit(0)

    # ── helpers ───────────────────────────────────────────────────────────────
    def _err(self, msg: str):
        print(c(f"  Error: {msg}", Color.RED), file=sys.stderr)

    def _banner(self):
        banner = r"""
   ____       _              _       _
  / ___|  ___| |__   ___  __| |_   _| | ___ _ __
  \___ \ / __| '_ \ / _ \/ _` | | | | |/ _ \ '__|
   ___) | (__| | | |  __/ (_| | |_| | |  __/ |
  |____/ \___|_| |_|\___|\__,_|\__,_|_|\___|_|
"""
        print(c(banner, Color.MAGENTA, Color.BOLD))
        print(c("  Advanced Shell Simulation  –  Deliverable 2: Process Scheduling",
              Color.WHITE, Color.BOLD))
        print(c("  Algorithms: Round-Robin (RR)  |  Priority-Based Preemptive (PB)", Color.CYAN))
        print(c("  Type 'help' for available commands.\n", Color.YELLOW))

        # Quick-start demo hint
        print(c("  Quick-start example:", Color.DIM))
        print(c("    addprocess P1 6 2", Color.DIM))
        print(c("    addprocess P2 4 1", Color.DIM))
        print(c("    addprocess P3 8 3", Color.DIM))
        print(c("    schedule rr 2      ← Round-Robin with quantum=2", Color.DIM))
        print(c("    clearqueue", Color.DIM))
        print(c("    addprocess P1 6 2", Color.DIM))
        print(c("    addprocess P2 4 1", Color.DIM))
        print(c("    addprocess P3 8 3", Color.DIM))
        print(c("    schedule pb        ← Priority-Based preemptive", Color.DIM))
        print()


# ──────────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    shell = SchedulerShell()
    shell.run()
