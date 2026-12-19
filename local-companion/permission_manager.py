"""Workspace policy and short-lived, single-use operation approvals."""
import json
import os
import secrets
import stat
import threading
import time
from pathlib import Path, PureWindowsPath

BASE_DIR = Path(__file__).resolve().parent
WORKSPACE = BASE_DIR / "workspace"
SAFE = {"list", "read", "create", "write", "append", "open", "git", "system", "app"}
CONFIRMATION_REQUIRED = {"delete", "overwrite", "append_existing", "empty_recycle_bin", "simulate_drive_deletion"}
BLOCKED = {"delete_drive", "format_disk", "delete_windows", "disable_security"}


def ok(message, **data):
    return {"ok": True, "message": message, **data}


def error(message, **data):
    return {"ok": False, "message": message, **data}


def is_link(path):
    """Reject symlinks, Windows junctions, and other reparse points."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, "st_file_attributes", 0) & 0x400))


class PermissionManager:
    def __init__(self, workspace=WORKSPACE, ttl=120):
        self.workspace = Path(workspace).absolute()
        # Do not accept a reparse point even in the root's ancestry.
        for part in reversed((self.workspace, *self.workspace.parents)):
            if is_link(part):
                raise PermissionError(f"Workspace contains a link/reparse point: {part}")
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.workspace = self.workspace.resolve(strict=True)
        self.ttl = ttl
        self._pending = {}
        self._approved = {}
        self._lock = threading.RLock()

    def check_operation(self, operation):
        if operation in SAFE:
            return "SAFE"
        if operation in CONFIRMATION_REQUIRED:
            return "CONFIRMATION_REQUIRED"
        raise PermissionError(f"BLOCKED: {operation}. No permission can override this.")

    def validate_path(self, user_path, *, allow_root=True, internal=False, base=None):
        if not isinstance(user_path, (str, Path)) or not str(user_path).strip():
            raise ValueError("Path cannot be empty.")
        raw = str(user_path)
        win = PureWindowsPath(raw)
        # Reject device paths, UNC paths and alternate data streams. Accept absolute
        # paths only when they really are inside the workspace on this OS.
        if raw.startswith(("\\\\", "//", "\\?\\", "\\.\\")) or "\x00" in raw:
            raise PermissionError("Device and network paths are blocked.")
        # Windows separators are recognized even on the test host.
        path = Path(raw.replace("\\", os.sep))
        if win.drive and not path.is_absolute():
            raise PermissionError("Drive-relative or foreign drive paths are blocked.")
        if win.root and not win.drive and os.name == "nt":
            raise PermissionError("Drive-root-relative paths are blocked.")
        if ".." in path.parts or ".." in win.parts:
            raise PermissionError("Path traversal is blocked.")
        candidate = path if path.is_absolute() else (Path(base) if base else self.workspace) / path
        try:
            relative = candidate.relative_to(self.workspace)
        except ValueError:
            raise PermissionError("Access outside the approved workspace is blocked.") from None
        if not relative.parts and not allow_root:
            raise PermissionError("The workspace root is protected.")
        current = self.workspace
        if any(is_link(part) for part in (current, *current.parents)) or not current.is_dir():
            raise PermissionError("Workspace root changed or is unavailable.")
        for part in relative.parts:
            if (":" in part or part.endswith((" ", ".")) or
                    PureWindowsPath(part).is_reserved() or
                    any(ch in part for ch in '<>"|?*') or
                    any(ord(ch) < 32 for ch in part)):
                raise PermissionError(f"Unsafe path component: {part}")
            normalized = part.casefold()
            if not internal and (normalized in {".git", ".env", ".gitmodules", ".gitattributes"}
                                 or normalized.startswith("__simulation_")
                                 or normalized.startswith(".env.")):
                raise PermissionError(f"Protected workspace metadata: {part}")
            current /= part
            if is_link(current):
                raise PermissionError("Symbolic links, junctions and reparse points are blocked.")
            try:
                info = current.stat()
                if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
                    raise PermissionError("Hard-linked files are blocked.")
            except FileNotFoundError:
                pass
        if not current.resolve(strict=False).is_relative_to(self.workspace):
            raise PermissionError("Resolved path escapes the workspace.")
        return current

    def authorize(self, user_path, operation, *, allow_root=True, internal=False):
        self.check_operation(operation)
        return self.validate_path(user_path, allow_root=allow_root, internal=internal)

    @staticmethod
    def _key(operation, arguments):
        return json.dumps([operation, arguments], sort_keys=True, ensure_ascii=False)

    def require_confirmation(self, operation, arguments, warning, confirmation_id=None):
        if self.check_operation(operation) != "CONFIRMATION_REQUIRED":
            raise PermissionError("This operation cannot use confirmation.")
        key = self._key(operation, arguments)
        with self._lock:
            now = time.monotonic()
            self._pending = {k: v for k, v in self._pending.items() if v["deadline"] > now}
            self._approved = {k: v for k, v in self._approved.items() if v[1] > now}
            if confirmation_id:
                approved = self._approved.pop(confirmation_id, None)
                if approved and approved[0] == key:
                    return None
                raise PermissionError("Confirmation is invalid, expired, used or does not match the operation.")
            cid = secrets.token_urlsafe(24)
            self._pending[cid] = {"operation": operation, "arguments": json.loads(json.dumps(arguments)),
                                  "key": key, "deadline": now + self.ttl}
            return error(warning, status="confirmation_required", confirmation_id=cid,
                         operation=operation, arguments=arguments, expires_in_seconds=self.ttl)

    def approve(self, confirmation_id):
        """Only trusted UI/API/CLI confirmation handlers call this; never an LLM tool."""
        with self._lock:
            item = self._pending.pop(confirmation_id, None)
            if not item or item["deadline"] <= time.monotonic():
                raise PermissionError("Confirmation expired, invalid or already used.")
            self._approved[confirmation_id] = (item["key"], item["deadline"])
            return item["operation"], item["arguments"]

    def cancel(self, confirmation_id):
        with self._lock:
            return self._pending.pop(confirmation_id, None) is not None

    def revoke(self, confirmation_id):
        with self._lock:
            self._approved.pop(confirmation_id, None)


# Lazy singleton avoids import-time file operations.
_default = None


def get_permission_manager():
    global _default
    if _default is None:
        _default = PermissionManager()
    return _default
