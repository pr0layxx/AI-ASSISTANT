"""Launch only named Windows executables with explicit argument lists."""
import os
import shutil
import subprocess
from pathlib import Path
from permission_manager import get_permission_manager, error, ok


def _launch(executable, args=(), *, label, cwd=None, new_console=False):
    if os.name != "nt":
        return error(f"{label} requires Windows. No app was launched.")
    try:
        # CMD needs its own interactive console; redirecting all handles to
        # DEVNULL can cause it to disappear immediately instead of opening.
        options = {"creationflags": subprocess.CREATE_NEW_CONSOLE} if new_console else {
            "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        process = subprocess.Popen([str(executable), *map(str, args)], cwd=cwd,
                                   shell=False, **options)
        return ok(f"Launch requested for {label}.", pid=process.pid, executable=str(executable))
    except OSError as exc:
        return error(f"Could not launch {label}: {exc}")


def _windows_exe(name):
    return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name


def open_vscode(path=".", *, manager=None):
    p = manager or get_permission_manager()
    target = p.authorize(path, "open")
    if not target.exists():
        return error("VS Code target does not exist.")
    if os.name != "nt":
        return error("VS Code launch requires Windows.")
    candidates = [shutil.which("Code.exe")]
    for key in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(key)
        if base:
            candidates.extend([Path(base) / "Programs" / "Microsoft VS Code" / "Code.exe",
                               Path(base) / "Microsoft VS Code" / "Code.exe"])
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return {**_launch(candidate, ["--new-window", str(target)], label="VS Code"), "path": str(target)}
    return error("VS Code was not found. Install VS Code or add Code.exe to PATH.")


def open_terminal(path=".", *, manager=None):
    target = (manager or get_permission_manager()).authorize(path, "open")
    if not target.is_dir():
        return error("Terminal working directory does not exist.")
    if os.name != "nt":
        return error("Windows Terminal/CMD requires Windows.")
    terminal = shutil.which("wt.exe")
    if terminal and ";" not in str(target):
        result = _launch(terminal, ["-d", str(target)], label="Windows Terminal", cwd=target)
        if result["ok"]:
            return {**result, "path": str(target)}
    # /D disables cmd AutoRun commands; no user text is parsed as shell commands.
    return {**_launch(_windows_exe("cmd.exe"), ["/D"], label="Command Prompt", cwd=target, new_console=True), "path": str(target)}


def open_task_manager():
    return _launch(_windows_exe("Taskmgr.exe"), label="Task Manager")


def open_notepad(file=None, *, manager=None):
    args = []
    if file:
        target = (manager or get_permission_manager()).authorize(file, "open", allow_root=False)
        if not target.is_file():
            return error("File does not exist.")
        args = [str(target)]
    result = _launch(_windows_exe("notepad.exe"), args, label="Notepad")
    return {**result, "path": str(target)} if file else result


def open_file_explorer(path=".", *, manager=None):
    target = (manager or get_permission_manager()).authorize(path, "open")
    if not target.is_dir():
        return error("Folder does not exist.")
    explorer = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe"
    return {**_launch(explorer, [str(target)], label="File Explorer"), "path": str(target)}


def open_calculator():
    return _launch(_windows_exe("calc.exe"), label="Calculator")
