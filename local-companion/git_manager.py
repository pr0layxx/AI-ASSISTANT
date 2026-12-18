"""Restricted Git commands for normal workspace repositories with reviewed config."""
import os
import configparser
import shutil
import subprocess
from pathlib import Path
from permission_manager import get_permission_manager, ok, error, is_link

# Only ordinary local Git config is permitted; filters, aliases, includes,
# alternate worktrees, hooks, signing, and remote/helper configs are rejected.
_ALLOWED_CONFIG = {
    "core": {"repositoryformatversion", "filemode", "bare", "logallrefupdates",
             "ignorecase", "symlinks", "precomposeunicode", "autocrlf"},
    "user": {"name", "email"},
}


def _verify_config(config):
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        parser.read_string(config.read_text(encoding="utf-8"))
        if parser.defaults():
            raise ValueError("DEFAULT section is not allowed")
        for section in parser.sections():
            if section not in _ALLOWED_CONFIG or set(parser[section]) - _ALLOWED_CONFIG[section]:
                raise ValueError("custom Git settings are not allowed")
        if parser.get("core", "repositoryformatversion", fallback="0").strip() != "0":
            raise ValueError("only standard Git repositories are supported")
        if parser.get("core", "bare", fallback="false").strip().lower() != "false":
            raise ValueError("bare repositories are not supported")
    except (OSError, ValueError, configparser.Error) as exc:
        raise PermissionError(f"Git configuration is not supported by this prototype: {exc}") from exc
    return parser


def _env():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    return env


def _git(path, args, *, identity=False):
    executable = shutil.which("git")
    if not executable:
        raise RuntimeError("Git was not found. Install Git for Windows and restart the terminal.")
    env = _env()
    if identity:
        env.pop("GIT_CONFIG_GLOBAL", None)
    return subprocess.run([executable, "-c", f"core.hooksPath={os.devnull}",
                           "-c", "core.fsmonitor=false", "-c", "commit.gpgsign=false",
                           "-c", "core.autocrlf=false", *args], cwd=path, env=env,
                          shell=False, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=30)


def _result(result, title, **data):
    if result.returncode:
        return error(f"{title} failed: {(result.stderr or result.stdout).strip()}", returncode=result.returncode)
    return ok(title, output=result.stdout.strip(), **data)


def _checked(path, manager, repo=True):
    p = manager or get_permission_manager()
    target = p.authorize(path, "git", allow_root=False)
    if not target.is_dir():
        raise ValueError("Git project folder does not exist.")
    if repo:
        config = p.validate_path(target / ".git" / "config", internal=True, allow_root=False)
        if not config.is_file() or not (target / ".git").is_dir():
            raise PermissionError("Initialize a normal Git repository in the active project first.")
        _verify_config(config)
        for special in ("objects/info/alternates", "objects/info/http-alternates", "commondir", "gitdir", "config.worktree"):
            if p.validate_path(target / ".git" / special, internal=True).exists():
                raise PermissionError("Linked or nonstandard Git repositories are not supported.")
    # Avoid nested Git repos, links and files that trigger external Git attributes.
    for root, dirs, files in os.walk(target, followlinks=False):
        for name in dirs + files:
            item = Path(root) / name
            p.validate_path(item, internal=True, allow_root=False)
            if name.casefold() in {".gitmodules", ".gitattributes"}:
                raise PermissionError(f"Git metadata is not allowed: {item}")
            if name.casefold() == ".git" and item != target / ".git":
                raise PermissionError("Nested Git repositories are not allowed.")
    return target


def git_init(path, *, manager=None):
    target = _checked(path, manager, repo=False)
    gitdir = target / ".git"
    if gitdir.exists():
        try:
            _checked(path, manager)
        except PermissionError as exc:
            return error(str(exc))
        return ok("A supported Git repository already exists.", path=str(target))
    result = _git(target, ["init", "--template=", "--initial-branch=main"])
    response = _result(result, "Git repository initialized.", path=str(target))
    return response


def git_status(path, *, manager=None):
    target = _checked(path, manager)
    result = _git(target, ["status", "--porcelain=v1", "--untracked-files=all"])
    return _result(result, "Git status checked.", path=str(target), clean=not result.stdout.strip())


def git_add(path, *, manager=None):
    target = _checked(path, manager)
    return _result(_git(target, ["add", "--all", "--", "."]), "Git changes staged.", path=str(target))


def git_commit(path, message, *, manager=None):
    target = _checked(path, manager)
    if not message.strip() or len(message) > 500:
        return error("A commit message of 1–500 characters is required.")
    # Commit always performs the complete status → stage → commit workflow.
    status = git_status(str(target), manager=manager)
    if not status["ok"]:
        return status
    if status["clean"]:
        return error("Nothing to commit. Make a file change first; empty commits are not created.")
    # Use explicitly configured global identity only, without loading global config
    # into execution commands. Never modify global/system config.
    local = _verify_config(target / ".git" / "config")
    name = os.environ.get("ASSISTANT_GIT_NAME") or local.get("user", "name", fallback="") or _git(target, ["config", "--global", "--get", "user.name"], identity=True).stdout.strip()
    email = os.environ.get("ASSISTANT_GIT_EMAIL") or local.get("user", "email", fallback="") or _git(target, ["config", "--global", "--get", "user.email"], identity=True).stdout.strip()
    if not name or not email:
        return error("Git identity is missing. Set ASSISTANT_GIT_NAME and ASSISTANT_GIT_EMAIL in .env or explicitly configure Git identity yourself, then retry (restart only if editing .env). No global configuration was changed.")
    staged = git_add(str(target), manager=manager)
    if not staged["ok"]:
        return staged
    result = _git(target, ["-c", f"user.name={name}", "-c", f"user.email={email}",
                           "commit", "--no-gpg-sign", "-m", message])
    response = _result(result, "Git commit created.", path=str(target), commit_message=message)
    if response["ok"]:
        head = _git(target, ["rev-parse", "HEAD"])
        if head.returncode == 0:
            response["commit_sha"] = head.stdout.strip()
    return response


def git_log(path, *, manager=None):
    target = _checked(path, manager)
    return _result(_git(target, ["log", "-n", "10", "--oneline"]), "Git log read.", path=str(target))
