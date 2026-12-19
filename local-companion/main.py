"""Local FastAPI execution service. All execution routes require a bearer token."""
import os
import secrets
import threading
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from agent import Agent

load_dotenv(Path(__file__).with_name(".env"))
app = FastAPI(title="AI OS local companion", version="1.0.0")
bearer = HTTPBearer(auto_error=False)
_agent = None
_init_lock = threading.Lock()


def require_token(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    token = os.getenv("LOCAL_API_TOKEN", "")
    if len(token) < 24 or token.startswith("replace"):
        raise HTTPException(503, "Set a unique LOCAL_API_TOKEN (at least 24 characters) in .env.")
    if credentials is None or not secrets.compare_digest(credentials.credentials, token):
        raise HTTPException(401, "Valid local API token required.")


def get_agent():
    global _agent
    with _init_lock:
        if _agent is None:
            _agent = Agent()
        return _agent


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ConfirmationRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=128)


class CreateFileRequest(BaseModel):
    file: str
    content: str = ""


class CreateFolderRequest(BaseModel):
    folder: str


class DeleteRequest(BaseModel):
    path: str


@app.get("/")
def home():
    return {"message": "AI OS local-companion is running", "status": "Online"}


@app.post("/chat", dependencies=[Depends(require_token)])
def chat(request: ChatRequest, agent=Depends(get_agent)):
    return agent.chat(request.text)


@app.post("/confirm", dependencies=[Depends(require_token)])
def confirm(request: ConfirmationRequest, agent=Depends(get_agent)):
    return agent.confirm(request.confirmation_id)


@app.post("/cancel", dependencies=[Depends(require_token)])
def cancel(request: ConfirmationRequest, agent=Depends(get_agent)):
    return agent.cancel(request.confirmation_id)


def execute(agent, name, args=None):
    with agent.lock:
        return agent.registry.execute(name, args)


@app.get("/state", dependencies=[Depends(require_token)])
def state(agent=Depends(get_agent)):
    return {"active_project": agent.state["active_project"], "current_git_repository": agent.state["current_git_repository"],
                "pending_confirmation": agent.state["pending_confirmation"], "logs": agent.state["previous_task_results"],
                "running_tool": agent.state.get("running_tool"), "last_file": agent.state.get("last_file"),
                "last_folder": agent.state.get("last_folder"), "mode": agent.mode, "workspace": str(agent.manager.workspace)}


@app.get("/health", dependencies=[Depends(require_token)])
def health(agent=Depends(get_agent)):
    # Read-only health display remains available while an operation is pending.
    from system_manager import get_system_health
    return get_system_health()


# Retain the original file routes, but enforce the same registry policy.
@app.get("/files", dependencies=[Depends(require_token)])
def get_files(folder: str = ".", agent=Depends(get_agent)):
    return execute(agent, "list_files", {"folder": folder})


@app.post("/folder", dependencies=[Depends(require_token)])
def post_folder(request: CreateFolderRequest, agent=Depends(get_agent)):
    return execute(agent, "create_folder", {"folder": request.folder})


@app.post("/file", dependencies=[Depends(require_token)])
def post_files(request: CreateFileRequest, agent=Depends(get_agent)):
    return execute(agent, "create_file", {"file": request.file, "content": request.content})


@app.get("/file/read", dependencies=[Depends(require_token)])
def read_file(file: str, agent=Depends(get_agent)):
    return execute(agent, "read_file", {"file": file})


@app.delete("/delete", dependencies=[Depends(require_token)])
def delete_file(request: DeleteRequest, agent=Depends(get_agent)):
    # A boolean confirm flag can never bypass the single-use confirmation endpoint.
    return execute(agent, "delete_file", {"path": request.path})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765)
