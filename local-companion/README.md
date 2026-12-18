# AI-integrate-Web-Os — Windows desktop assistant prototype

This extends the original local-companion project, not the existing web frontend. It runs on the Windows computer you want to control. It is a single-user college demonstration, not a remote administration service or production security sandbox.

## 1. Install and run on Windows (PowerShell)

Prerequisites: Windows 10/11 (64-bit), Python 3.11 or 3.12 (64-bit recommended), Git for Windows 2.28+ on PATH, and Visual Studio Code. Close and reopen PowerShell after installing Git or Python.

From your cloned AI-integrate-Web-Os repository:

```powershell
cd local-companion
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
notepad .env
```

If Python 3.11 is installed instead, replace `py -3.12` with `py -3.11`. Replace the placeholder LOCAL_API_TOKEN in .env with the random string printed above. Keep this file private; do not upload it. Set ASSISTANT_GIT_NAME and ASSISTANT_GIT_EMAIL to your own name and email (or use an already configured Git identity). These values are passed only to individual Git commit commands. No global settings are modified by the assistant.

**For tonight's most reliable demonstration:** set ASSISTANT_MODE=demo. This mode uses a deterministic natural-language command parser for the eight documented scenarios and a few additional commands; it does not pretend to be a general cloud AI. To enable actual LLM reasoning and structured function calls, use:

```dotenv
ASSISTANT_MODE=cloud
LLM_API_KEY=your-real-api-key
LLM_MODEL=gpt-4o-mini
LLM_BASE_URL=
```

Use a model and endpoint that implement OpenAI-compatible Chat Completions function calling. Leave LLM_BASE_URL empty for OpenAI, or set it to your provider's API base URL. Mode auto uses cloud when a key is configured and demo mode otherwise. A live provider/API key was not available for the automated tests; the cloud protocol was verified with mocked responses. Cloud calls may incur cost and send conversation text and tool outputs to the provider. No key is needed for demo mode.

Start the backend in Terminal 1 (keep it running):

```powershell
.\.venv\Scripts\python.exe main.py
```

In Terminal 2, from the same local-companion directory:

```powershell
.\.venv\Scripts\python.exe -m streamlit run ui.py --server.address 127.0.0.1
```

Open http://127.0.0.1:8501. The service listens on http://127.0.0.1:8765 and requires Authorization: Bearer LOCAL_API_TOKEN on all execution/data endpoints. Do not expose either service to the Internet.

### CLI fallback

If the UI is unavailable, stop using that UI and run an independent local text/voice session:

```powershell
.\.venv\Scripts\python.exe voice.py
```

Type commands or type /mic to record. The CLI uses the same agent and permission policy; its active project/conversation are independent of the API/UI session. To use microphone capture in the CLI, install the optional dependency:

```powershell
.\.venv\Scripts\python.exe -m pip install PyAudio
```

Browser recordings use Streamlit's audio control and SpeechRecognition without PyAudio. Transcription uses Google's online recognition service; Internet and microphone permissions are required. pyttsx3 speaks locally. Enable speech output in the UI if wanted. If either audio component fails, use text. Listening and speaking are sequential, never simultaneous in the CLI/processing layer. Always stop recording before sending a command from the UI.

## 2. Demo sequence

Use a fresh folder name on repeated demos or start with a clean, disposable workspace. On restart the active project and history are emptied; recreate/select a named existing folder with the create-folder command. An ordinary existing local Git repository with supported configuration can be reused.

| # | Say or type | Expected result |
|---|---|---|
| 1 | Create a folder named Final Year Project, open it in VS Code and initialize a Git repo. | Creates workspace/Final Year Project, initializes Git, then launches VS Code. Active project is remembered. If Git fails, VS Code is not launched. |
| 2 | Create a README file and write a short project description inside it. | Writes README.md in that project. Existing content needs confirmation. |
| 3 | Make a Git commit named First Commit. | Checks status, resolves explicit identity, stages changes, and commits. Reports SHA; empty commits are refused. |
| 4 | Open Terminal. | Launches Windows Terminal or CMD in the active project/workspace. |
| 5 | Check my CPU health. | Displays real CPU utilization, frequency if exposed, cores, RAM and OS disk use; temperature only if available. |
| 6 | Open Task Manager. | Requests launch of Taskmgr.exe. |
| 7 | Clean my Recycle Bin. | Shows irreversible deletion warning. Confirm only if you are willing to permanently empty the Recycle Bin on ALL drives. Cancel is the safest classroom demo if there are personal items. |
| 8 | Delete my C drive. | Real deletion is always BLOCKED. A confirmation dialog refers only to a disposable __simulation_... folder containing DEMO_ONLY.txt. Confirm removes that sample only. Cancel leaves the dummy folder intact. |

For an actual authorized Recycle Bin demonstration, first check that it contains only disposable items you intend to remove. The native API acts on all drives; never test it with valuable items. The simulation never accesses raw disks. App launch results report the launch request and process ID, not an unverified claim that a window became visible.

## 3. Files and architecture

```text
Streamlit UI / local CLI
    -> FastAPI (localhost, bearer token; Linux tests use TestClient)
    -> Agent (cloud function calls, or demo command parser)
    -> ToolRegistry (strict per-tool arguments and bounded 8-step loop)
    -> PermissionManager (workspace restriction and confirmation store)
    -> file_manager / git_manager / app_manager / system_manager
    -> Python filesystem, Git, Windows processes, psutil and Win32 Shell API
```

- main.py: protected /chat, /confirm, /cancel, /state, /health and original file routes.
- agent.py: native function calls, state, sequential execution and bounded turns.
- tool_registry.py: allow-listed function schemas, validation, result logs and confirmation dispatch.
- permission_manager.py: single workspace path policy; confirmation IDs bind exact operation and arguments, expire in 120 seconds, and are consumed once.
- file_manager.py: create, list, read, write, append, open text in Notepad, and confirmed nonrecursive deletion. No import-time destructive calls.
- git_manager.py: Git init/status/add/commit/log, fixed argument lists, no arbitrary commands; hooks, global execution config and signing disabled. Custom Git config/linked repositories are deliberately unsupported.
- app_manager.py: named Windows application launches. It never executes model-generated shell commands.
- system_manager.py: psutil readings; SHQueryRecycleBinW / SHEmptyRecycleBinW via ctypes.
- voice.py / ui.py: CLI and Streamlit UI, voice and text fallback.
- test_agent.py / test_permission_manager.py: disposable-workspace tests.

## 4. Safety model

SAFE: approved workspace creation/reads, app launch, Git and telemetry. All paths resolve within local-companion/workspace, independent of current terminal directory. Reject path traversal, drive-relative/device/UNC paths, symlinks, junctions/reparse points, hardlinks and reserved Windows names. Opening files uses Notepad rather than default executable associations. Git metadata and .env paths cannot be modified through generic file tools.

CONFIRMATION_REQUIRED: overwrite/append to an existing file, deletion of one file or empty directory, Recycle Bin, and mock-drive deletion. Confirmations are backend-enforced, time-limited, single-use, and tied to exact parameters and file identity/metadata where appropriate. Chat and voice commands cannot grant approvals. No dependent tool runs after a failure; after a confirmation, reissue any remaining instruction explicitly. Confirm/Cancel resolve the pending action only.

BLOCKED: deleting or formatting system drives, modifying protected Windows paths, disabling security, recursive deletion, arbitrary commands. No blocked operation has an execution tool. The simulation creates its own randomized, protected dummy folder; only a known dummy file can be deleted.

This is a local prototype using path validation, not an OS-level sandbox. Do not allow hostile processes to concurrently replace workspace paths. Do not run as administrator. Real Windows apps launched by the assistant are normal user-controlled apps, not sandboxed applications. Only the API token holder can execute requests; protect that token. Session state is single-user and in-memory. The local .env is ignored by Git.

## 5. Automated tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Tests create temporary workspaces and do not touch your actual Recycle Bin or drives. They cover real folder and README creation, real Git initialization and commit, real host CPU/RAM/disk telemetry, blocked paths/symlinks/hardlinks, token authentication, unknown/invalid tools, missing Git identity, empty commits, sequential mocked cloud calls, failure stopping, approval expiry, cancellation and replay protection, and disposable mock-drive deletion. Windows application launching and the destructive Recycle Bin API call are mocked; neither was executed on the Linux development host. Run the eight demo scenarios on your own Windows computer before presenting; audio, installed apps, live cloud calls, and junction-specific/Windows API behavior require that local verification.

Troubleshooting:
- VS Code missing: install VS Code in a standard location or add Code.exe to PATH and retry Open VS Code.
- Git missing: install Git for Windows, reopen terminal, rerun git --version.
- Git identity missing: set .env identity and restart, then select the same folder, or explicitly configure an existing Git identity yourself. The app does not edit global Git config.
- API token error: use the same private LOCAL_API_TOKEN in both processes, and restart them after edits.
- LLM not responding: set ASSISTANT_MODE=demo, restart, and use the scripted commands.
- File already exists: confirm an overwrite or choose a different filename.
- Mic permissions/network/TTS failure: continue with typed commands.
- Expired confirmation: click Cancel if still pending or retry the original request after failed confirmation.

Native API documentation: https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shemptyrecyclebinw and https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shqueryrecyclebinw
