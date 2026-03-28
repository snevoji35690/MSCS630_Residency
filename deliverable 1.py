"""
Advanced Shell Simulation - Deliverable 1
Basic Shell Implementation with Process Management and Job Control
Windows-compatible version (Python 3.13+)
"""

import os
import sys
import subprocess
import shlex
import signal
import time

try:
    import readline
except ImportError:
    pass
IS_WINDOWS = sys.platform == "win32"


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


def _enable_windows_ansi():
    """Enable ANSI escape processing in the Windows console (Windows 10+)."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32

        kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
    except Exception:
        pass


def colorize(text, *codes):
    return "".join(codes) + text + Color.RESET


class Job:
    """Represents a background job."""

    def __init__(self, job_id: int, pid: int, command: str, process: subprocess.Popen):
        self.job_id = job_id
        self.pid = pid
        self.command = command
        self.process = process
        self.status = "Running"

    def __str__(self):
        return f"[{self.job_id}] {self.status:<10} PID={self.pid}  {self.command}"


class JobManager:
    """Keeps track of all background jobs."""

    def __init__(self):
        self._jobs: dict[int, Job] = {}
        self._next_id = 1

    def add(self, pid: int, command: str, process: subprocess.Popen) -> Job:
        job = Job(self._next_id, pid, command, process)
        self._jobs[self._next_id] = job
        self._next_id += 1
        return job

    def remove(self, job_id: int):
        self._jobs.pop(job_id, None)

    def get(self, job_id: int) -> "Job | None":
        return self._jobs.get(job_id)

    def all_jobs(self) -> "list[Job]":
        return list(self._jobs.values())

    def update_statuses(self) -> "list[int]":
        """Poll each background process; return job-ids that just finished."""
        finished = []
        for jid, job in self._jobs.items():
            if job.process.poll() is not None:
                job.status = "Done"
                finished.append(jid)
        return finished


class Shell:
    BUILTINS = {
        "cd", "pwd", "exit", "echo", "clear",
        "ls", "cat", "mkdir", "rmdir", "rm",
        "touch", "kill", "jobs", "fg", "bg", "help",
    }

    def __init__(self):
        self.job_manager = JobManager()
        self.running = True
        signal.signal(signal.SIGINT, self._handle_sigint)
        # SIGTSTP (Ctrl+Z) does not exist on Windows — skip it safely.
        if hasattr(signal, "SIGTSTP"):
            signal.signal(signal.SIGTSTP, signal.SIG_IGN)

    def _handle_sigint(self, signum, frame):
        print()

    def _prompt(self) -> str:
        cwd = os.getcwd()
        home = os.path.expanduser("~")
        cwd = cwd.replace(home, "~", 1)
        user = (
            os.environ.get("USERNAME")
            or os.environ.get("USER")
            or "user"
        )
        try:
            host = os.uname().nodename
        except AttributeError:
            import socket
            host = socket.gethostname()

        return (
            colorize(f"{user}@{host}", Color.GREEN, Color.BOLD)
            + colorize(":", Color.WHITE)
            + colorize(cwd, Color.BLUE, Color.BOLD)
            + colorize("$ ", Color.WHITE)
        )

    def run(self):
        _enable_windows_ansi()
        self._print_banner()

        while self.running:
            for jid in self.job_manager.update_statuses():
                job = self.job_manager.get(jid)
                if job:
                    print(
                        colorize(f"\n[{jid}] Done    {job.command}", Color.GREEN))
                self.job_manager.remove(jid)

            try:
                line = input(self._prompt())
            except EOFError:
                print()
                break
            except KeyboardInterrupt:
                print()
                continue

            line = line.strip()
            if not line:
                continue

            self._execute_line(line)

    def _execute_line(self, line: str):
        """Parse and dispatch one command line.  Supports trailing & for background."""
        background = False
        if line.endswith("&"):
            background = True
            line = line[:-1].strip()

        try:
            tokens = shlex.split(line, posix=not IS_WINDOWS)
        except ValueError as exc:
            self._error(f"Parse error: {exc}")
            return

        if not tokens:
            return

        command = tokens[0].lower() if IS_WINDOWS else tokens[0]

        if command in self.BUILTINS:
            self._run_builtin(command, tokens[1:], background)
        else:
            self._run_external(tokens, background, original_line=line)

    def _run_builtin(self, command: str, args: "list[str]", background: bool):
        handlers = {
            "cd":    self._cmd_cd,
            "pwd":   self._cmd_pwd,
            "exit":  self._cmd_exit,
            "echo":  self._cmd_echo,
            "clear": self._cmd_clear,
            "ls":    self._cmd_ls,
            "cat":   self._cmd_cat,
            "mkdir": self._cmd_mkdir,
            "rmdir": self._cmd_rmdir,
            "rm":    self._cmd_rm,
            "touch": self._cmd_touch,
            "kill":  self._cmd_kill,
            "jobs":  self._cmd_jobs,
            "fg":    self._cmd_fg,
            "bg":    self._cmd_bg,
            "help":  self._cmd_help,
        }
        try:
            handlers[command](args)
        except Exception as exc:
            self._error(f"{command}: {exc}")

    def _cmd_cd(self, args):
        target = args[0] if args else os.path.expanduser("~")
        try:
            os.chdir(target)
        except FileNotFoundError:
            self._error(f"cd: no such file or directory: {target}")
        except NotADirectoryError:
            self._error(f"cd: not a directory: {target}")
        except PermissionError:
            self._error(f"cd: permission denied: {target}")

    def _cmd_pwd(self, args):
        print(os.getcwd())

    def _cmd_exit(self, args):
        code = 0
        if args:
            try:
                code = int(args[0])
            except ValueError:
                self._error(
                    f"exit: numeric argument required, got '{args[0]}'")
                return
        print(colorize("Goodbye!", Color.CYAN))
        self.running = False
        sys.exit(code)

    def _cmd_echo(self, args):
        print(" ".join(args))

    def _cmd_clear(self, args):
        os.system("cls" if IS_WINDOWS else "clear")

    def _cmd_ls(self, args):
        target = args[0] if args else "."
        try:
            entries = sorted(os.listdir(target))
        except FileNotFoundError:
            self._error(
                f"ls: cannot access '{target}': No such file or directory")
            return
        except PermissionError:
            self._error(
                f"ls: cannot open directory '{target}': Permission denied")
            return

        for entry in entries:
            full = os.path.join(target, entry)
            if os.path.isdir(full):
                print(colorize(entry + "/", Color.BLUE, Color.BOLD), end="  ")
            elif os.access(full, os.X_OK):
                print(colorize(entry, Color.GREEN), end="  ")
            else:
                print(entry, end="  ")
        if entries:
            print()

    def _cmd_cat(self, args):
        if not args:
            self._error("cat: missing file operand")
            return
        for filename in args:
            try:
                with open(filename, "r", errors="replace") as fh:
                    print(fh.read(), end="")
            except FileNotFoundError:
                self._error(f"cat: {filename}: No such file or directory")
            except IsADirectoryError:
                self._error(f"cat: {filename}: Is a directory")
            except PermissionError:
                self._error(f"cat: {filename}: Permission denied")

    def _cmd_mkdir(self, args):
        if not args:
            self._error("mkdir: missing operand")
            return
        for d in args:
            try:
                os.mkdir(d)
                print(colorize(f"Directory '{d}' created.", Color.GREEN))
            except FileExistsError:
                self._error(
                    f"mkdir: cannot create directory '{d}': File exists")
            except PermissionError:
                self._error(
                    f"mkdir: cannot create directory '{d}': Permission denied")

    def _cmd_rmdir(self, args):
        if not args:
            self._error("rmdir: missing operand")
            return
        for d in args:
            try:
                os.rmdir(d)
                print(colorize(f"Directory '{d}' removed.", Color.YELLOW))
            except FileNotFoundError:
                self._error(
                    f"rmdir: failed to remove '{d}': No such file or directory")
            except OSError as exc:
                self._error(f"rmdir: failed to remove '{d}': {exc.strerror}")

    def _cmd_rm(self, args):
        if not args:
            self._error("rm: missing operand")
            return
        for f in args:
            try:
                os.remove(f)
                print(colorize(f"File '{f}' removed.", Color.YELLOW))
            except FileNotFoundError:
                self._error(
                    f"rm: cannot remove '{f}': No such file or directory")
            except IsADirectoryError:
                self._error(
                    f"rm: cannot remove '{f}': Is a directory (use rmdir)")
            except PermissionError:
                self._error(f"rm: cannot remove '{f}': Permission denied")

    def _cmd_touch(self, args):
        if not args:
            self._error("touch: missing file operand")
            return
        for f in args:
            try:
                with open(f, "a"):
                    os.utime(f, None)
                print(colorize(f"Touched '{f}'.", Color.GREEN))
            except PermissionError:
                self._error(f"touch: cannot touch '{f}': Permission denied")

    def _cmd_kill(self, args):
        """
        kill [-<signal_number>] <pid> [<pid> ...]
        On Windows only SIGTERM is supported; the child process is terminated.
        """
        if not args:
            self._error("kill: usage: kill [-signal] <pid> [<pid> ...]")
            return

        sig_num = signal.SIGTERM
        pids: list[int] = []
        i = 0
        while i < len(args):
            if args[i].startswith("-"):
                try:
                    sig_num = int(args[i][1:])
                except ValueError:
                    self._error(f"kill: invalid signal: {args[i]}")
                    return
            else:
                try:
                    pids.append(int(args[i]))
                except ValueError:
                    self._error(f"kill: illegal pid: '{args[i]}'")
                    return
            i += 1

        if not pids:
            self._error("kill: no PID specified")
            return

        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM if IS_WINDOWS else sig_num)
                print(
                    colorize(f"Signal {sig_num} sent to PID {pid}.", Color.YELLOW))
            except ProcessLookupError:
                self._error(f"kill: ({pid}) - No such process")
            except PermissionError:
                self._error(f"kill: ({pid}) - Operation not permitted")
            except OSError as exc:
                self._error(f"kill: ({pid}) - {exc.strerror}")

    def _cmd_jobs(self, args):
        jobs = self.job_manager.all_jobs()
        if not jobs:
            print(colorize("No active jobs.", Color.CYAN))
            return
        for job in jobs:
            if job.process.poll() is not None:
                job.status = "Done"
            status_color = {
                "Running": Color.GREEN,
                "Done":    Color.MAGENTA,
            }.get(job.status, Color.WHITE)
            print(
                colorize(f"[{job.job_id}]", Color.CYAN, Color.BOLD)
                + f" {colorize(job.status, status_color):<20}"
                + f" PID={colorize(str(job.pid), Color.YELLOW)}"
                + f"  {job.command}"
            )

    def _cmd_fg(self, args):
        """Bring a background job to the foreground and wait for it to finish."""
        if not args:
            jobs = self.job_manager.all_jobs()
            if not jobs:
                self._error("fg: no current job")
                return
            job = jobs[-1]
        else:
            try:
                jid = int(args[0].lstrip("%"))
            except ValueError:
                self._error(f"fg: '{args[0]}': invalid job id")
                return
            job = self.job_manager.get(jid)
            if job is None:
                self._error(f"fg: {args[0]}: no such job")
                return

        print(colorize(
            f"Bringing job [{job.job_id}] to foreground: {job.command}", Color.CYAN))
        job.status = "Running"
        try:
            job.process.wait()
        except KeyboardInterrupt:
            try:
                job.process.terminate()
            except Exception:
                pass
            job.process.wait()
        self.job_manager.remove(job.job_id)

    def _cmd_bg(self, args):
        """
        Unix: resume a stopped (SIGSTOP'd) process in the background.
        Windows: no SIGSTOP/SIGCONT — just reports the job's current status.
        """
        if not args:
            jobs = self.job_manager.all_jobs()
            if not jobs:
                self._error("bg: no current job")
                return
            job = jobs[-1]
        else:
            try:
                jid = int(args[0].lstrip("%"))
            except ValueError:
                self._error(f"bg: '{args[0]}': invalid job id")
                return
            job = self.job_manager.get(jid)
            if job is None:
                self._error(f"bg: {args[0]}: no such job")
                return

        if IS_WINDOWS:
            if job.process.poll() is None:
                print(colorize(
                    f"[{job.job_id}] Already running in background: {job.command}",
                    Color.GREEN,
                ))
            else:
                self._error(f"bg: job [{job.job_id}] has already finished")
        else:
            try:
                os.kill(job.pid, signal.SIGCONT)
                job.status = "Running"
                print(colorize(
                    f"[{job.job_id}] Resumed in background: {job.command}",
                    Color.GREEN,
                ))
            except ProcessLookupError:
                self._error(f"bg: PID {job.pid} not found")

    def _cmd_help(self, args):
        print(colorize("\n══════════  SHELL HELP  ══════════", Color.CYAN, Color.BOLD))
        cmds = [
            ("cd [dir]",         "Change current directory"),
            ("pwd",              "Print working directory"),
            ("exit [code]",      "Exit the shell"),
            ("echo [text]",      "Print text to stdout"),
            ("clear",            "Clear the screen  (cls on Windows)"),
            ("ls [dir]",         "List directory contents"),
            ("cat [file...]",    "Display file contents"),
            ("mkdir [dir...]",   "Create directory/ies"),
            ("rmdir [dir...]",   "Remove empty directory/ies"),
            ("rm [file...]",     "Remove files"),
            ("touch [file...]",  "Create / update file timestamp"),
            ("kill [-sig] pid",  "Terminate a process by PID"),
            ("jobs",             "List background jobs"),
            ("fg [%id]",         "Bring a background job to foreground"),
            ("bg [%id]",         "Resume a stopped job in background"),
            ("command &",        "Run any command in the background"),
            ("help",             "Show this help message"),
        ]
        for cmd, desc in cmds:
            print(f"  {colorize(cmd, Color.YELLOW, Color.BOLD):<30} {desc}")
        print()

    def _run_external(self, tokens: "list[str]", background: bool, original_line: str):
        """
        Launch an external process.
        • Foreground — shell blocks until the child exits.
        • Background — child runs independently; tracked in JobManager.
        """
        try:
            if background:
                kwargs: dict = {
                    "stdin":  subprocess.DEVNULL,
                    "stdout": sys.stdout,
                    "stderr": sys.stderr,
                }
                if IS_WINDOWS:
                    kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                else:
                    kwargs["preexec_fn"] = os.setpgrp

                proc = subprocess.Popen(tokens, **kwargs)
                job = self.job_manager.add(proc.pid, original_line, proc)
                print(
                    colorize(f"[{job.job_id}] PID={proc.pid}  {original_line}", Color.CYAN))

            else:
                proc = subprocess.Popen(tokens)
                try:
                    proc.wait()
                except KeyboardInterrupt:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    proc.wait()

                if proc.returncode and proc.returncode != 0:
                    print(colorize(
                        f"[Process exited with code {proc.returncode}]",
                        Color.RED,
                    ))
        except FileNotFoundError:
            self._error(f"'{tokens[0]}': command not found")
        except PermissionError:
            self._error(f"'{tokens[0]}': permission denied")
        except Exception as exc:
            self._error(f"'{tokens[0]}': {exc}")

    def _error(self, msg: str):
        print(colorize(f"Error: {msg}", Color.RED), file=sys.stderr)

    def _print_banner(self):
        banner = r"""
  ____  _          _ _    ___  ____
 / ___|| |__   ___| | |  / _ \/ ___|
 \___ \| '_ \ / _ \ | | | | | \___ \
  ___) | | | |  __/ | | | |_| |___) |
 |____/|_| |_|\___|_|_|  \___/|____/
"""
        print(colorize(banner, Color.CYAN, Color.BOLD))
        print(colorize("  Advanced Shell Simulation  –  Deliverable 1",
              Color.WHITE, Color.BOLD))
        platform_note = "Windows" if IS_WINDOWS else sys.platform.capitalize()
        print(colorize(
            f"  Running on {platform_note}  |  Type 'help' for commands.\n", Color.YELLOW))


if __name__ == "__main__":
    shell = Shell()
    shell.run()
