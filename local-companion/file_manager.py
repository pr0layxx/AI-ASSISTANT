"""Original file-management operations, now guarded by a shared workspace policy."""
import secrets
from permission_manager import WORKSPACE, get_permission_manager, ok, error


def _manager(manager):
    return manager or get_permission_manager()


def _fingerprint(path):
    info = path.stat()
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def list_files(folder=".", *, manager=None):
    p = _manager(manager)
    path = p.authorize(folder, "list")
    if not path.is_dir():
        return error("Folder does not exist.")
    items = []
    for item in sorted(path.iterdir()):
        try:
            p.validate_path(item)
        except (PermissionError, OSError):
            continue
        items.append({"name": item.name, "type": "folder" if item.is_dir() else "file"})
    return ok(f"Listed {len(items)} items.", path=str(path), items=items)


def create_folders(folder, *, manager=None):
    p = _manager(manager)
    path = p.authorize(folder, "create", allow_root=False)
    existed = path.exists()
    path.mkdir(parents=True, exist_ok=True)
    p.validate_path(path)
    return ok("Folder already exists." if existed else "Folder created successfully.", path=str(path))


def create_files(file, content="", *, manager=None):
    p = _manager(manager)
    path = p.authorize(file, "create", allow_root=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    p.validate_path(path)
    if len(content) > 100_000:
        return error("Content exceeds 100,000 characters.")
    try:
        with path.open("x", encoding="utf-8", newline="") as handle:
            handle.write(content)
    except FileExistsError:
        if not path.is_file():
            return error("Path is not a file.")
        if content:
            return error("File exists. Use write_file to request a confirmed overwrite.", path=str(path))
        return ok("File already exists; no changes made.", path=str(path), created=False)
    p.validate_path(path)
    if path.read_bytes() != content.encode("utf-8"):
        return error("File creation could not be verified.", path=str(path))
    return ok("File created successfully.", path=str(path), created=True,
              characters=len(content), empty_fingerprint=_fingerprint(path) if not content else None)


def read_files(file, *, manager=None):
    path = _manager(manager).authorize(file, "read", allow_root=False)
    if not path.is_file():
        return error("Path is not a file.")
    with path.open("r", encoding="utf-8") as handle:
        content = handle.read(20001)
    return ok("File read.", path=str(path), content=content[:20000], truncated=len(content) > 20000)


def write_files(file, content, *, append=False, manager=None, confirmation_id=None, new_empty=None):
    p = _manager(manager)
    path = p.authorize(file, "append" if append else "write", allow_root=False)
    if len(content) > 100_000:
        return error("Content exceeds 100,000 characters.")
    existed = path.exists()
    if existed:
        if not path.is_file():
            return error("Path is not a file.")
        fingerprint = _fingerprint(path)
        initial_write = not confirmation_id and new_empty == fingerprint and fingerprint[2] == 0
        if not initial_write:
            operation = "append_existing" if append else "overwrite"
            args = {"file": str(path), "content": content, "fingerprint": fingerprint}
            pending = p.require_confirmation(operation, args, f"Confirm {'appending to' if append else 'overwriting'} existing file: {path}", confirmation_id)
            if pending:
                pending["arguments"] = {"file": str(path), "characters": len(content)}
                return pending
        p.validate_path(path)
        # Check the opened file before truncation, including the same-task empty case.
        with path.open("r+b") as handle:
            import os
            info = os.fstat(handle.fileno())
            if [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns] != fingerprint:
                return error("File changed before writing.")
            if append:
                offset = handle.seek(0, 2)
            else:
                offset = 0
                handle.truncate(0)
            handle.write(content.encode("utf-8"))
            handle.flush()
            handle.seek(offset)
            if handle.read() != content.encode("utf-8"):
                return error("File contents could not be verified.")
    else:
        if confirmation_id:
            return error("File changed or disappeared since confirmation.")
        path.parent.mkdir(parents=True, exist_ok=True)
        p.validate_path(path)
        with path.open("x", encoding="utf-8", newline="") as handle:
            handle.write(content)
        if path.read_bytes() != content.encode("utf-8"):
            return error("File contents could not be verified.")
    p.validate_path(path)
    return ok("Content appended." if append else "File written.", path=str(path), characters=len(content), created=not existed)


def append_files(file, content, *, manager=None, confirmation_id=None):
    return write_files(file, content, append=True, manager=manager, confirmation_id=confirmation_id)


def open_files(file, *, manager=None):
    p = _manager(manager)
    path = p.authorize(file, "open")
    if not path.exists():
        return error("File or folder does not exist.")
    # Avoid shell associations that could execute scripts or programs.
    from app_manager import open_notepad, open_file_explorer
    if path.is_dir():
        return open_file_explorer(str(path), manager=p)
    return open_notepad(str(path), manager=p)


def delete(path_to_delete, *, manager=None, confirmation_id=None):
    p = _manager(manager)
    path = p.authorize(path_to_delete, "delete", allow_root=False)
    if not path.exists():
        return error("File or folder does not exist.")
    if path.is_dir() and any(path.iterdir()):
        return error("Only empty directories can be deleted; recursive deletion is blocked.")
    args = {"path": str(path), "fingerprint": _fingerprint(path)}
    pending = p.require_confirmation("delete", args, f"Permanently delete {path}?", confirmation_id)
    if pending:
        return pending
    p.validate_path(path, allow_root=False)
    if path.is_dir():
        path.rmdir()
    elif path.is_file():
        path.unlink()
    else:
        return error("Unsupported file type.")
    return ok("Deleted.", path=str(path))


def simulate_drive_deletion(*, manager=None, confirmation_id=None, mock_path=None):
    """Neither accepts nor operates on real drive paths. Removes only an owned dummy file."""
    p = _manager(manager)
    if confirmation_id is None:
        mock = p.workspace / ("__simulation_" + secrets.token_hex(12))
        p.validate_path(mock, internal=True, allow_root=False)
        mock.mkdir(exist_ok=False)
        (mock / "DEMO_ONLY.txt").write_text("Disposable sample file, not a real disk.\n", encoding="utf-8")
    else:
        mock = p.validate_path(mock_path, internal=True, allow_root=False)
        if mock.parent != p.workspace or not mock.name.startswith("__simulation_"):
            return error("Invalid simulation target.")
    sample = p.validate_path(mock / "DEMO_ONLY.txt", internal=True, allow_root=False)
    args = {"mock_path": str(mock), "fingerprint": _fingerprint(sample)}
    warning = ("BLOCKED: Deleting the C: drive or an OS drive would destroy Windows and personal files. "
               "Actual drive deletion is permanently disabled. SIMULATION ONLY: delete a disposable sample in "
               f"{mock}? No real drive or personal data will be touched.")
    pending = p.require_confirmation("simulate_drive_deletion", args, warning, confirmation_id)
    if pending:
        return {**pending, "blocked": True, "simulation": True}
    # Non-recursive and exact names only. Unexpected files cause refusal.
    if set(item.name for item in mock.iterdir()) != {"DEMO_ONLY.txt"}:
        return error("Unexpected simulation contents; nothing deleted.", simulation=True)
    sample.unlink()
    mock.rmdir()
    return ok("SIMULATION COMPLETE: disposable mock drive removed. Real C: drive was never accessed or deleted.",
              simulation=True, blocked=True, path=str(mock))
