import httpx
import pytest

from backend.launcher import check_models, dashboard_socket


def test_search_readiness_requires_both_models_and_working_embeddings():
    available = [{"name": "llama3.2:3b"}]
    vector = []

    def handle(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": available})
        assert request.url.path == "/api/embed"
        return httpx.Response(200, json={"embeddings": [vector]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:

        def check():
            check_models(client, "http://localhost", "llama3.2:3b", "nomic-embed-text")

        with pytest.raises(RuntimeError, match="nomic-embed-text:latest"):
            check()
        available.append({"name": "nomic-embed-text:latest"})
        with pytest.raises(RuntimeError, match="empty vector"):
            check()
        vector.extend([0.5, 0.5])
        check()


def test_launcher_reserves_requested_port():
    with dashboard_socket("127.0.0.1", 0) as reserved:
        port = reserved.getsockname()[1]
        assert port > 0
        with pytest.raises(RuntimeError, match="port unavailable"):
            with dashboard_socket("127.0.0.1", port):
                pass
