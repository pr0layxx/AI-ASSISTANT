"""Allow-listed tools, strict argument validation, and trusted confirmation dispatch."""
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
        self.state.setdefault("last_file", None)
        self.state.setdefault("last_folder", None)
        self.state.setdefault("last_created_file", None)
        self.state.setdefault("running_tool", None)
        self.new_empty = {}
        self.tools = {}
        self.counter = 0
        p = self.manager
        self._register("create_folder", "Create a folder and parents. A new top-level folder becomes the active project; a nested folder keeps the project active. Use an absolute workspace path for a new independent project.", {"folder": "string"},
                       lambda folder: files.create_folders(self._path(folder), manager=p))
        self._register("create_file", "Create a new file and parent directories, optionally with initial UTF-8 content. Never overwrites an existing file.", {"file": "string", "content": "string"},
                       lambda file, content="": files.create_files(self._path(file), content, manager=p), optional={"content": ""})
        self._register("read_file", "Read a UTF-8 text file.", {"file": "string"},
                       lambda file: files.read_files(self._path(file), manager=p))
        self._register("write_file", "Write text to a file; create it if missing. Existing content requires user confirmation.",
                       {"file": "string", "content": "string"},
                       lambda file, content: self._write(file, content))
        self._register("append_file", "Append text; existing file requires confirmation.", {"file": "string", "content": "string"},
                       lambda file, content: self._write(file, content, append=True))
        self._register("list_files", "List files in the active project or a workspace folder.", {"folder": "string"},
                       lambda folder: files.list_files(self._path(folder), manager=p), optional={"folder": "."})
        self._register("open_file", "Open a file in Notepad or folder in Explorer.", {"file": "string"},
                       lambda file: files.open_files(self._path(file), manager=p))
        self._register("delete_file", "Request confirmation for deleting a file or empty directory. No recursive deletion.",
                       {"path": "string"}, lambda path: files.delete(self._path(path), manager=p))
        for name, function in [("git_init", git.git_init), ("git_status", git.git_status),
                               ("git_add", git.git_add), ("git_log", git.git_log)]:
            self._register(name, f"{name.replace('_', ' ')} in the active repository or supplied workspace folder. Git init defaults to the active project.",
                           {"path": "string"}, self._path_tool(function, git_default=name != "git_init"), optional={"path": "."})
        self._register("git_commit", "Check status, stage changes and commit in the active project. Requires a nonempty message.",
                       {"path": "string", "message": "string"},
                       lambda message, path=".": git.git_commit(self._path(path, git_default=True), message, manager=p),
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

    def _path(self, value, *, git_default=False):
        aliases = {"@last_file": "last_file", "@last_folder": "last_folder", "@project": "active_project",
                   "@repository": "current_git_repository", "@last_created_file": "last_created_file"}
        if value in aliases:
            value = self.state.get(aliases[value])
            if not value:
                raise ValueError("Referenced path is not known. Ask for clarification.")
        if git_default and value == "." and self.state.get("current_git_repository"):
            value = self.state["current_git_repository"]
        return str(self.manager.validate_path(value, base=self.state.get("active_project")))

    def _write(self, file, content, append=False):
        path = self._path(file)
        return files.write_files(path, content, append=append, manager=self.manager,
                                 new_empty=self.new_empty.pop(path, None))

    def _path_tool(self, fn, git_default=False):
        return lambda path=".": fn(self._path(path, git_default=git_default), manager=self.manager)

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

    def _record(self, name, args, result, call_id=None):
        # Keep logs bounded and avoid copying full generated text into them.
        log_args = {k: (f"<{len(v)} characters>" if k == "content" and isinstance(v, str) else v)
                    for k, v in args.items()}
        self.counter += 1
        status = ("Awaiting confirmation" if result.get("status") == "confirmation_required" else
                  "Skipped" if result.get("status") == "skipped" else "Completed" if result["ok"] else "Failed")
        record = {"sequence": self.counter, "tool": name, "arguments": log_args, "result": result,
                  "status": status, "call_id": call_id}
        self.state["previous_task_results"].append(record)
        self.state["previous_task_results"] = self.state["previous_task_results"][-50:]
        if result.get("status") == "confirmation_required":
            self.state["pending_confirmation"] = result
        return result

    def execute(self, name, args=None, *, call_id=None):
        args = {} if args is None else args
        if name not in self.tools:
            return self._record(str(name), {}, error("Unknown or blocked tool."), call_id)
        if self.state.get("pending_confirmation"):
            return self._record(name, {}, error("Confirm or cancel the pending action before executing more tools."), call_id)
        entry = self.tools[name]
        self.state["running_tool"] = {"tool": name, "call_id": call_id, "status": "Running"}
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
            self._remember_result(name, result)
        except Exception as exc:
            result = error(f"{type(exc).__name__}: {exc}")
        finally:
            self.state["running_tool"] = None
        return self._record(name, args if isinstance(args, dict) else {}, result, call_id)

    def _remember_result(self, name, result):
        if not result.get("ok") or not result.get("path"):
            return
        path = result["path"]
        if name == "create_folder":
            active = self.state["active_project"]
            if not active or not Path(path).is_relative_to(active):
                self.state["active_project"] = path
                self.state["current_git_repository"] = None
        if name == "git_init":
            self.state["active_project"] = path
        if name.startswith("git_"):
            self.state["current_git_repository"] = path
        if name == "delete_file":
            for key in ("last_file", "last_created_file", "last_folder", "active_project", "current_git_repository"):
                if self.state.get(key) == path:
                    self.state[key] = None
        elif Path(path).is_file():
            self.state["last_file"] = path
            if result.get("created"):
                self.state["last_created_file"] = path
                if result.get("empty_fingerprint"):
                    self.new_empty[path] = result.pop("empty_fingerprint")
        elif Path(path).is_dir():
            self.state["last_folder"] = path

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
            if operation == "delete":
                self._remember_result("delete_file", result)
            elif operation in {"overwrite", "append_existing"}:
                self._remember_result("write_file", result)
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
