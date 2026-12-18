"""Allow-listed tools, strict argument validation, and trusted confirmation dispatch."""
import json
from pathlib import Path
from permission_manager import PermissionManager, error, ok
import file_manager as files
import git_manager as git
import app_manager as apps
import system_manager as system


class ToolRegistry:
    def __init__(self, manager=None, state=None):
        self.manager = manager or PermissionManager()
        self.state = state if state is not None else {}
        self.state.setdefault("active_project", None)
        self.state.setdefault("current_git_repository", None)
        self.state.setdefault("pending_confirmation", None)
        self.state.setdefault("previous_task_results", [])
        self.tools = {}
        self.counter = 0
        p = self.manager
        self._register("create_folder", "Create a workspace folder and make it the active project.", {"folder": "string"},
                       lambda folder: files.create_folders(folder, manager=p))
        self._register("create_file", "Create a blank file inside the active project or workspace.", {"file": "string"},
                       lambda file: files.create_files(self._path(file), manager=p))
        self._register("read_file", "Read a UTF-8 text file.", {"file": "string"},
                       lambda file: files.read_files(self._path(file), manager=p))
        self._register("write_file", "Write text to a file; create it if missing. Existing content requires user confirmation.",
                       {"file": "string", "content": "string"},
                       lambda file, content: files.write_files(self._path(file), content, manager=p))
        self._register("append_file", "Append text; existing file requires confirmation.", {"file": "string", "content": "string"},
                       lambda file, content: files.append_files(self._path(file), content, manager=p))
        self._register("list_files", "List files in the active project or a workspace folder.", {"folder": "string"},
                       lambda folder: files.list_files(self._path(folder), manager=p), optional={"folder": "."})
        self._register("open_file", "Open a file in Notepad or folder in Explorer.", {"file": "string"},
                       lambda file: files.open_files(self._path(file), manager=p))
        self._register("delete_file", "Request confirmation for deleting a file or empty directory. No recursive deletion.",
                       {"path": "string"}, lambda path: files.delete(self._path(path), manager=p))
        for name, function in [("git_init", git.git_init), ("git_status", git.git_status),
                               ("git_add", git.git_add), ("git_log", git.git_log)]:
            self._register(name, f"{name.replace('_', ' ')} in active project (or supplied workspace folder).",
                           {"path": "string"}, self._path_tool(function), optional={"path": "."})
        self._register("git_commit", "Check status, stage changes and commit in the active project. Requires a nonempty message.",
                       {"path": "string", "message": "string"},
                       lambda message, path=".": git.git_commit(self._path(path), message, manager=p),
                       optional={"path": "."})
        for name, fn in [("open_vscode", apps.open_vscode), ("open_terminal", apps.open_terminal),
                         ("open_file_explorer", apps.open_file_explorer)]:
            self._register(name, "Launch " + name[5:].replace("_", " ") + " on Windows.",
                           {"path": "string"}, self._path_tool(fn), optional={"path": "."})
        self._register("open_notepad", "Open Notepad, optionally with a workspace text file.", {"file": "string"},
                       lambda file="": apps.open_notepad(self._path(file) if file else None, manager=p),
                       optional={"file": ""})
        for name, fn in [("open_task_manager", apps.open_task_manager), ("open_calculator", apps.open_calculator),
                         ("get_cpu_info", system.get_cpu_info), ("get_ram_info", system.get_ram_info),
                         ("get_disk_info", system.get_disk_info), ("get_system_health", system.get_system_health),
                         ("get_battery_info", system.get_battery_info)]:
            self._register(name, name.replace("_", " "), {}, fn)
        self._register("empty_recycle_bin", "Request user confirmation to empty the Windows Recycle Bin.",
                       {}, lambda: system.empty_recycle_bin(manager=p))
        self._register("simulate_drive_deletion", "Block actual system-drive deletion; request a clearly labeled disposable mock simulation only.",
                       {}, lambda: files.simulate_drive_deletion(manager=p))

    def _path(self, value):
        # Explicit absolute paths remain subject to the same workspace validator.
        # Relative paths resolve against the active project, not the process CWD.
        # Validate before concatenating, preserving drive-relative/foreign-path checks.
        absolute_or_workspace = self.manager.validate_path(value)
        if Path(value.replace("\\", "/")).is_absolute():
            return str(absolute_or_workspace)
        active = self.state.get("active_project")
        return str(self.manager.validate_path(Path(active) / value)) if active else str(absolute_or_workspace)

    def _path_tool(self, fn):
        return lambda path=".": fn(self._path(path), manager=self.manager)

    def _register(self, name, description, properties, function, optional=None):
        self.tools[name] = {"description": description, "properties": properties,
                            "function": function, "optional": optional or {}}

    def schemas(self):
        return [{"type": "function", "function": {"name": name, "description": entry["description"],
                 "parameters": {"type": "object",
                                "properties": {key: {"type": typ} for key, typ in entry["properties"].items()},
                                "required": [key for key in entry["properties"] if key not in entry["optional"]],
                                "additionalProperties": False}}}
                for name, entry in self.tools.items()]

    def _record(self, name, args, result):
        # Keep logs bounded and avoid copying full generated text into them.
        log_args = {k: (f"<{len(v)} characters>" if k == "content" and isinstance(v, str) else v)
                    for k, v in args.items()}
        self.counter += 1
        record = {"sequence": self.counter, "tool": name, "arguments": log_args, "result": result}
        self.state["previous_task_results"].append(record)
        self.state["previous_task_results"] = self.state["previous_task_results"][-50:]
        if result.get("status") == "confirmation_required":
            self.state["pending_confirmation"] = result
        return result

    def execute(self, name, args=None):
        args = {} if args is None else args
        if name not in self.tools:
            return self._record(str(name), {}, error("Unknown or blocked tool."))
        if self.state.get("pending_confirmation"):
            return error("Confirm or cancel the pending action before executing more tools.")
        entry = self.tools[name]
        try:
            if not isinstance(args, dict):
                raise ValueError("Tool arguments must be an object.")
            extra = set(args) - set(entry["properties"])
            missing = set(entry["properties"]) - set(entry["optional"]) - set(args)
            if missing or extra:
                raise ValueError(f"Invalid arguments; missing={sorted(missing)}, unexpected={sorted(extra)}")
            for key, value in args.items():
                if not isinstance(value, str) or len(value) > (100000 if key == "content" else 2048):
                    raise ValueError(f"Invalid string argument: {key}")
            result = entry["function"](**{**entry["optional"], **args})
            if result.get("ok") and name == "create_folder":
                self.state["active_project"] = result["path"]
                self.state["current_git_repository"] = None
            if result.get("ok") and name == "git_init":
                self.state["active_project"] = result["path"]
                self.state["current_git_repository"] = result["path"]
        except Exception as exc:
            result = error(f"{type(exc).__name__}: {exc}")
        return self._record(name, args if isinstance(args, dict) else {}, result)

    def confirm(self, confirmation_id):
        pending = self.state.get("pending_confirmation")
        if not pending or confirmation_id != pending["confirmation_id"]:
            return error("No matching pending confirmation.")
        self.state["pending_confirmation"] = None
        try:
            operation, args = self.manager.approve(confirmation_id)
            p = self.manager
            if operation == "delete":
                result = files.delete(args["path"], manager=p, confirmation_id=confirmation_id)
            elif operation in {"overwrite", "append_existing"}:
                result = files.write_files(args["file"], args["content"], append=operation == "append_existing",
                                           manager=p, confirmation_id=confirmation_id)
            elif operation == "empty_recycle_bin":
                result = system.empty_recycle_bin(manager=p, confirmation_id=confirmation_id)
            elif operation == "simulate_drive_deletion":
                result = files.simulate_drive_deletion(manager=p, confirmation_id=confirmation_id,
                                                       mock_path=args["mock_path"])
            else:
                result = error("Blocked confirmation operation.")
        except Exception as exc:
            result = error(f"Confirmation failed: {exc}")
        finally:
            self.manager.revoke(confirmation_id)
        return self._record("confirm", {"operation": pending["operation"]}, result)

    def cancel(self, confirmation_id):
        pending = self.state.get("pending_confirmation")
        if not pending or confirmation_id != pending["confirmation_id"]:
            return error("No matching pending confirmation.")
        self.manager.cancel(confirmation_id)
        self.state["pending_confirmation"] = None
        return self._record("cancel", {"operation": pending["operation"]},
                            ok("Cancelled. The requested operation was not executed."))
