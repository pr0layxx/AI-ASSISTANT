"""Minimal Streamlit client. The local API is the only execution authority."""
import os
import hashlib
from pathlib import Path
import requests
import streamlit as st
from dotenv import load_dotenv
from voice import transcribe_wav, speak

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
if "seen_audio" not in st.session_state:
    st.session_state.seen_audio = None


def add_response(response):
    if response:
        st.session_state.history.append(("assistant", response["reply"], response.get("result")))
        if st.session_state.get("speech_output"):
            problem = speak(response["reply"])
            if problem:
                st.warning(problem)


def send(text):
    st.session_state.history.append(("user", text, None))
    with st.spinner("Executing approved tools…"):
        response = api("POST", "/chat", {"text": text})
    add_response(response)


status = api("GET", "/state")
if status is None:
    st.stop()
with st.sidebar:
    st.header("Session")
    st.write("Mode:", status["mode"])
    st.write("Active project")
    st.code(status["active_project"] or "None")
    st.write("Git repository:", status["current_git_repository"] or "None")
    st.checkbox("Speak assistant responses", key="speech_output")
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

with st.expander("Microphone (push to record)", expanded=False):
    st.caption("Speech transcription uses Google's online speech recognition service. Text works without a microphone.")
    audio = st.audio_input("Record a command", disabled=bool(pending))
    if audio is not None:
        data = audio.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        if st.button("Transcribe recording", disabled=digest == st.session_state.seen_audio):
            with st.spinner("Transcribing…"):
                transcript, err = transcribe_wav(data)
            if err:
                st.warning(err)
            else:
                st.session_state.seen_audio = digest
                st.session_state.voice_text = transcript
    transcript = st.text_input("Review transcription", key="voice_text")
    if st.button("Send voice command", disabled=not transcript.strip() or bool(pending)):
        send(transcript)
        st.rerun()

command = st.chat_input("Ask me to create a project, check CPU health, or open an app…", disabled=bool(pending))
if command:
    send(command)
    st.rerun()

with st.expander("Task execution logs"):
    for entry in reversed(status["logs"][-20:]):
        result = {k: v for k, v in entry["result"].items() if k != "confirmation_id"}
        st.json({**entry, "result": result}, expanded=False)
