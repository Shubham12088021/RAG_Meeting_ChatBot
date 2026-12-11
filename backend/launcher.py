"""Select a working Ollama service before importing the API's model configuration."""

import argparse
import os
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import uvicorn
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def model_tag(name):
    return name if ":" in name.rsplit("/", 1)[-1] else name + ":latest"


def check_models(client, url, chat_model, embedding_model):
    tags = client.get(url + "/api/tags", timeout=3)
    tags.raise_for_status()
    installed = {model_tag(m["name"]) for m in tags.json()["models"]}
    missing = {model_tag(chat_model), model_tag(embedding_model)} - installed
    if missing:
        raise RuntimeError("Missing models: " + ", ".join(sorted(missing)))
    result = client.post(
        url + "/api/embed",
        json={"model": embedding_model, "input": "meeting search", "keep_alive": 0},
        timeout=90,
    )
    result.raise_for_status()
    vectors = result.json().get("embeddings")
    if not vectors or not vectors[0]:
        raise RuntimeError("The embedding model returned an empty vector.")


@contextmanager
def ready_ollama():
    url = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    if "://" not in url:
        url = "http://" + url
    chat = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
    embed = os.environ.get("EMBED_MODEL", "nomic-embed-text")
    with httpx.Client(trust_env=False) as client:
        try:
            check_models(client, url, chat, embed)
        except (httpx.HTTPError, ValueError, KeyError, RuntimeError) as exc:
            print(
                f"Ollama at {url} is unavailable for meeting search ({exc}).",
                flush=True,
            )
            if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}:
                raise RuntimeError(
                    "Check the models on the configured Ollama host."
                ) from exc
        else:
            yield url
            return

        bundled = ROOT / ".runtime" / "ollama" / "ollama.exe"
        executable = str(bundled) if bundled.is_file() else shutil.which("ollama")
        if not executable:
            raise RuntimeError(
                "Install Ollama and the configured chat and embedding models."
            )
        # A private port lets Minute use its own model store alongside the desktop app.
        with socket.socket() as port:
            port.bind(("127.0.0.1", 0))
            local_url = f"http://127.0.0.1:{port.getsockname()[1]}"
        env = dict(
            os.environ,
            OLLAMA_HOST=local_url,
            OLLAMA_MAX_LOADED_MODELS="1",
            OLLAMA_NUM_PARALLEL="1",
            OLLAMA_NOPRUNE="true",
        )
        store = ROOT / ".runtime" / "ollama-models"
        if store.is_dir():
            env["OLLAMA_MODELS"] = str(store)
        process = subprocess.Popen(
            [executable, "serve"],
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            until = time.monotonic() + 30
            while True:
                if process.poll() is not None:
                    raise RuntimeError(
                        "Minute's local Ollama service exited during startup."
                    )
                try:
                    check_models(client, local_url, chat, embed)
                    break
                except httpx.ConnectError:
                    if time.monotonic() >= until:
                        raise RuntimeError(
                            "Timed out starting the local Ollama service."
                        )
                    time.sleep(0.25)
                except (RuntimeError, httpx.HTTPError, KeyError, ValueError) as exc:
                    raise RuntimeError(
                        f"Check the local models {chat} and {embed}: {exc}"
                    ) from exc
            yield local_url
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


@contextmanager
def dashboard_socket(host, port=None):
    candidates = [port] if port is not None else range(8000, 8011)
    for candidate in candidates:
        with socket.socket() as listener:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                listener.bind((host, candidate))
            except OSError:
                address = f"http://{host}:{candidate}"
                with httpx.Client(trust_env=False, timeout=1) as client:
                    try:
                        info = (
                            client.get(address + "/openapi.json").json().get("info", {})
                        )
                    except (httpx.HTTPError, ValueError, AttributeError):
                        info = {}
                if info.get("title") == "RAG-Based AI Meeting Knowledge Assistant":
                    print(f"Minute is already running at {address}", flush=True)
                    yield None
                    return
                continue
            yield listener
            return
    raise RuntimeError(
        "Dashboard port unavailable. Start Minute with -Port and an available port."
    )


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    with dashboard_socket(args.host, args.port) as listener:
        if listener is None:
            return
        port = listener.getsockname()[1]
        with ready_ollama() as url:
            os.environ["OLLAMA_HOST"] = url
            print(
                f"Meeting search ready at {url}. Minute: http://{args.host}:{port}",
                flush=True,
            )
            server = uvicorn.Server(
                uvicorn.Config("backend.main:app", host=args.host, port=port)
            )
            server.run(sockets=[listener])
            if not server.started:
                raise RuntimeError(
                    "Minute could not start. Check the backend error above."
                )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass  # Uvicorn has finished shutdown and the private Ollama process is closed.
