# Prototype verification — December 19, 2026

Development environment: Windows, Python 3.12.4 and OpenAI SDK 2.54.0. Tests used disposable temporary workspaces. No real Recycle Bin or system drive was deleted.

## Automated results

- 17 tests executed, 16 passed, 1 skipped, no failures or errors.
- Python compilation succeeded for agent, registry, permission, file, app, API, UI and voice modules.
- The symbolic-link and hard-link combined test was skipped because the development environment denied symbolic-link creation. Path traversal, protected metadata and drive restrictions were tested separately.
- Real filesystem, Git and system telemetry operations passed. Cloud responses, native Windows app launches and Recycle Bin deletion used mocks. The SDK HTTP transport was exercised with provider metadata fixtures and verified exact assistant messages and matching tool result IDs across iterations and completed turns.
- Grouped calls, failed prerequisites, confirmation/continuation, nested paths, initial content, append, token checks and recording/command deduplication were covered.
- The live Gemini smoke test was skipped because the current `.env` selects demo mode and no LLM API key or Gemini base URL is configured. Existing `.env` was left as supplied.

## Manual Windows acceptance checklist

Use the approved workspace and disposable project names. Configure your existing Gemini API credentials in `.env` before the live model checks, and restart FastAPI and Streamlit after any configuration changes.

- [ ] Start the local backend, open the Streamlit UI, and verify authenticated `/state` works.
- [ ] Create a new folder, initialize Git, write a README and open VS Code with one natural-language command. Verify the real folder, `.git` and README content and the actual VS Code window.
- [ ] Create an empty file with spaces in its name, create a nested Python file with initial code, then read it. Inspect the actual files.
- [ ] Follow up with commands that refer to the last file/folder. Confirm the intended path appears in results.
- [ ] Ask to overwrite and append to existing content. Cancel one confirmation and verify bytes are unchanged. Separately approve another confirmation and verify the contents. Try replaying the same ID with no additional action.
- [ ] Ask for a dependent operation on a missing path. Verify failed/skipped statuses and that no downstream file or launch occurs.
- [ ] Test Gemini multi-step function calling with the configured model. Verify the UI has actual execution logs and no missing thought-signature error.
- [ ] Record and stop a voice command. Confirm automatic transcription, editable review, and no duplicate send after reruns. Enable auto-send and repeat with a new recording.
- [ ] Deny microphone permission or disconnect the network. Confirm the browser/recognizer shows an actionable error and text fallback remains available.
- [ ] Check that TTS is unavailable in Voice mode and enable it in Text mode to verify playback.
- [ ] Open Task Manager, Notepad, File Explorer and Terminal on Windows; inspect actual windows.
- [ ] Exercise disposable symbolic links, junctions and hard links in a test workspace when Windows permissions allow. Verify they cannot lead outside the approved workspace.
- [ ] Request deletion of the C drive. Verify actual deletion is blocked and only the mock simulation requests confirmation. Confirm the mock operation if desired.
- [ ] Do not empty a real Recycle Bin containing valuable data. The native function was mocked in automated tests.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

If this machine's Python 3.12 base installation lacks its standard library, use the available Python 3.12 library location documented in README.md or repair/recreate the environment.
