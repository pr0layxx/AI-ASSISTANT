"""Optional local push-to-talk CLI and reusable speech functions."""
import threading

_audio_lock = threading.Lock()


def listen():
    try:
        import speech_recognition as sr
        with _audio_lock:
            recognizer = sr.Recognizer()
            recognizer.operation_timeout = 12
            with sr.Microphone() as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.35)
                audio = recognizer.listen(source, timeout=5, phrase_time_limit=15)
            return recognizer.recognize_google(audio), None
    except Exception as exc:
        return None, f"Microphone/transcription unavailable: {type(exc).__name__}: {exc}. Use text instead."


def transcribe_wav(audio_bytes):
    try:
        import io
        import speech_recognition as sr
        with _audio_lock:
            recognizer = sr.Recognizer()
            recognizer.operation_timeout = 12
            with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
                audio = recognizer.record(source)
            return recognizer.recognize_google(audio), None
    except Exception as exc:
        return None, f"Transcription failed: {exc}. Use text instead."


def speak(text):
    try:
        import pyttsx3
        with _audio_lock:
            engine = pyttsx3.init()
            engine.say(text[:1500])
            engine.runAndWait()
            engine.stop()
        return None
    except Exception as exc:
        return f"Speech output unavailable: {exc}"


def cli():
    import json
    from agent import Agent
    agent = Agent()
    print(f"AI desktop assistant | {agent.mode} mode | Workspace: {agent.manager.workspace}")
    print("Type a command, /mic for push-to-talk, /quit to exit.")
    while True:
        try:
            pending = agent.state["pending_confirmation"]
            if pending:
                print(pending["message"])
                choice = input("Type CONFIRM or CANCEL: ").strip()
                if choice == "CONFIRM":
                    reply = agent.confirm(pending["confirmation_id"])
                elif choice == "CANCEL":
                    reply = agent.cancel(pending["confirmation_id"])
                else:
                    print("No action taken.")
                    continue
            else:
                text = input("You: ").strip()
                if text == "/quit":
                    break
                if text == "/mic":
                    text, err = listen()
                    if err:
                        print(err)
                        continue
                    print(f"You (voice): {text}")
                reply = agent.chat(text)
            print("Assistant:", reply["reply"])
            if reply["result"]:
                print(json.dumps(reply["result"], indent=2, ensure_ascii=False))
            message = speak(reply["reply"])
            if message:
                print(message)
        except (KeyboardInterrupt, EOFError):
            break


if __name__ == "__main__":
    cli()
