"""Minimal Streamlit client. The local API is the only execution authority."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
import streamlit as st
from dotenv import load_dotenv
from voice import recording_digest, transcribe_once, claim_voice_command, speak

load_dotenv(Path(__file__).with_name(".env"))
BASE = "http://127.0.0.1:8765"
st.set_page_config(page_title="AI Desktop Assistant", page_icon="🖥️", layout="wide")
st.title("AI Desktop Assistant")
st.caption("Local Windows companion")
token = os.getenv("LOCAL_API_TOKEN", "")
if len(token) < 24 or token.startswith("replace"):
    st.error("Configure LOCAL_API_TOKEN in .env, then restart both the backend and UI.")
    st.stop()


def api(method, path, payload=None):
    try:
        response = requests.request(method, BASE + path, json=payload,
                                    headers={"Authorization": f"Bearer {token}"}, timeout=300)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        st.error(f"Local API unavailable: {exc}. Run python main.py in another terminal.")
        return None


if "history" not in st.session_state:
    st.session_state.history = []
if "recordings" not in st.session_state:
    st.session_state.recordings = {}
    st.session_state.sent_recordings = set()
    st.session_state.current_recording = None


def add_response(response):
    if response:
        st.session_state.history.append(("assistant", response["reply"], response.get("result")))
        if st.session_state.get("speech_output") and st.session_state.get("input_mode") == "Text":
            problem = speak(response["reply"])
            if problem:
                st.warning(problem)


def send(text):
    st.session_state.history.append(("user", text, None))
    with st.status("Processing command…", expanded=True) as progress:
        display = st.empty()
        before = max((entry["sequence"] for entry in status["logs"]), default=0)
        def request():
            return requests.post(BASE + "/chat", json={"text": text},
                                 headers={"Authorization": f"Bearer {token}"}, timeout=300)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(request)
                while not future.done():
                    current = api("GET", "/state")
                    if current:
                        lines = [format_log(item) for item in current["logs"] if item["sequence"] > before]
                        if current.get("running_tool"):
                            lines.append(format_log(current["running_tool"]))
                        display.markdown("\n\n".join(lines) or "Waiting for the model…")
                    time.sleep(0.4)
                raw = future.result()
                raw.raise_for_status()
                response = raw.json()
            display.markdown("\n\n".join(format_log(item) for item in response.get("logs", [])) or "No tool executed.")
            result = response.get("result") or {}
            if response.get("pending_confirmation"):
                progress.update(label="Waiting for confirmation", state="complete")
            elif result and not result.get("ok"):
                progress.update(label="Task stopped", state="error")
            else:
                progress.update(label="Command processed", state="complete")
        except requests.RequestException as exc:
            progress.update(label="Local API request failed", state="error")
            st.error(f"Local API unavailable: {exc}")
            response = None
    add_response(response)


def format_log(entry):
    result = entry.get("result", {})
    label = entry["tool"].replace("_", " ").capitalize()
    return f"**{label}** — {entry.get('status', 'Completed' if result.get('ok') else 'Failed')}" + (f" — {result['message']}" if result.get('message') else "")


status = api("GET", "/state")
if status is None:
    st.stop()
with st.sidebar:
    st.header("Session")
    st.write("Mode:", status["mode"])
    st.write("Active project")
    st.code(status["active_project"] or "None")
    st.write("Git repository:", status["current_git_repository"] or "None")
    st.radio("Command input", ["Text", "Voice"], key="input_mode", horizontal=True)
    st.checkbox("Speak assistant responses (text mode)", key="speech_output", disabled=st.session_state.input_mode == "Voice")
    st.checkbox("Auto-send Voice Commands", key="auto_send")
    st.header("System health")
    if st.button("Refresh health"):
        st.session_state.health = api("GET", "/health")
    health = st.session_state.get("health")
    if health and health.get("ok"):
        st.metric("CPU utilization", f'{health["cpu"]["utilization_percent"]}%')
        st.metric("RAM utilization", f'{health["ram"]["utilization_percent"]}%')
        st.metric("Disk utilization", f'{health["disk"]["utilization_percent"]}%')
        st.json(health, expanded=False)

pending = status["pending_confirmation"]
if pending:
    st.warning(pending["message"])
    st.caption(f"Approval expires after {pending['expires_in_seconds']} seconds. One approval, one action.")
    left, right = st.columns(2)
    if left.button("Confirm", type="primary"):
        add_response(api("POST", "/confirm", {"confirmation_id": pending["confirmation_id"]}))
        st.rerun()
    if right.button("Cancel"):
        add_response(api("POST", "/cancel", {"confirmation_id": pending["confirmation_id"]}))
        st.rerun()

for role, message, result in st.session_state.history:
    with st.chat_message(role):
        st.write(message)
        if result and role == "assistant":
            show = {k: v for k, v in result.items() if k != "confirmation_id"}
            if len(show) > 2:
                st.json(show, expanded=bool(result.get("cpu") or result.get("simulation")))

if st.session_state.input_mode == "Voice":
    st.subheader("🎙️ Voice command")
    st.caption("Click the microphone to record, then stop to transcribe automatically. Allow microphone access in your browser.")
    st.markdown("<style>[data-testid='stAudioInput'] button { min-width: 52px; min-height: 52px; } [data-testid='stAudioInput'] button svg { width: 28px; height: 28px; }</style>", unsafe_allow_html=True)
    audio = st.audio_input("Record or stop recording", disabled=bool(pending))
    if audio is not None:
        data = audio.getvalue()
        digest = recording_digest(data)
        if digest != st.session_state.current_recording:
            with st.spinner("Transcribing…"):
                _, (transcript, err) = transcribe_once(data, st.session_state.recordings)
            st.session_state.current_recording = digest
            st.session_state.voice_text = transcript or ""
            if err:
                st.warning(err)
            elif transcript and st.session_state.auto_send and not pending and claim_voice_command(digest, st.session_state.sent_recordings):
                send(transcript)
                st.rerun()
        cached = st.session_state.recordings.get(digest)
        if cached and cached[1]:
            st.warning(cached[1])
    transcript = st.text_input("Review transcription", key="voice_text")
    digest = st.session_state.current_recording
    if st.button("Send voice command", disabled=not transcript.strip() or bool(pending) or not digest or digest in st.session_state.sent_recordings):
        if claim_voice_command(digest, st.session_state.sent_recordings):
            send(transcript)
            st.rerun()

command = st.chat_input("Ask me to create a project, check CPU health, or open an app…", disabled=bool(pending) or st.session_state.input_mode == "Voice")
if command:
    send(command)
    st.rerun()

with st.expander("Task execution logs"):
    for entry in reversed(status["logs"][-20:]):
        st.markdown(format_log(entry))
        result = {k: v for k, v in entry["result"].items() if k != "confirmation_id"}
        st.json({**entry, "result": result}, expanded=False)
