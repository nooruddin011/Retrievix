"""Exercise the installed application through a real local HTTP server, without model downloads."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(base: str, path: str, method: str = "GET", body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(base + path, data=data, method=method,
                  headers={"Content-Type": "application/json"} if data is not None else {})
    with urlopen(req, timeout=15) as response:
        raw = response.read()
        return response.headers, raw


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="ahsr-smoke-") as temp:
        docs = Path(temp) / "docs"
        shutil.copytree(ROOT / "data" / "docs", docs)
        port = free_port()
        env = os.environ.copy()
        env.update({
            "AHSR_SKIP_DOTENV": "1",
            "ENCODER_BACKEND": "hash",
            "HISTORY_PATH": ":memory:",
            "QDRANT_URL": ":memory:",
            "DOCS_DIR": str(docs),
            "AUTO_INGEST": "1",
            "API_KEY": "",
            "GROQ_API_KEY": "",
            "GEMINI_API_KEY": "",
            "GITHUB_REPO": "",
            "GITHUB_TOKEN": "",
            "CODE_ROOT": "",
            "RATE_LIMIT_PER_MIN": "100000",
            "SERVE_UI": "0",
            "PYTHONPATH": str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", ""),
        })
        command = [sys.executable, "-m", "uvicorn", "ahsr.api.main:app", "--host", "127.0.0.1", "--port", str(port)]
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"uvicorn exited with status {process.returncode}")
                try:
                    _, raw = request(base, "/health")
                    health = json.loads(raw)
                    if health.get("status") == "ok":
                        break
                except (URLError, TimeoutError, json.JSONDecodeError):
                    time.sleep(0.25)
            else:
                raise RuntimeError("API health check did not become ready within 30 seconds")

            _, raw = request(base, "/route", "POST", {"query": "ERR_0x884A"})
            assert json.loads(raw)["label"] == "identifier"
            _, raw = request(base, "/search", "POST", {"query": "how to stop billing", "top_k": 2})
            assert json.loads(raw)["hits"], "search returned no hits"
            _, raw = request(base, "/ask", "POST", {"question": "how to stop billing"})
            assert json.loads(raw)["citations"], "agent returned no citations"
            headers, raw = request(base, "/ask/stream", "POST", {"question": "how to stop billing"})
            assert headers.get_content_type() == "text/event-stream"
            events = [line[7:] for line in raw.decode().splitlines() if line.startswith("event: ")]
            assert events[0] == "start" and "synthesize" in events and events[-1] == "done", events

            _, raw = request(base, "/documents/smoke-check.md", "PUT", {"content": "# Smoke check\n\nA unique smoke test passage."})
            assert json.loads(raw)["added"] > 0
            _, raw = request(base, "/documents")
            assert "smoke-check.md" in [doc["path"] for doc in json.loads(raw)["documents"]]
            _, raw = request(base, "/documents/smoke-check.md", "DELETE")
            assert json.loads(raw)["removed_chunks"] > 0
            upload = Request(base + "/uploads?name=smoke.csv", data=b"sku,price\nQUOKKA-7,12\n", method="POST",
                             headers={"Content-Type": "application/octet-stream"})
            with urlopen(upload, timeout=15) as response:
                job = json.loads(response.read())["job"]
            while job["status"] in ("queued", "processing") and time.monotonic() < deadline + 30:
                time.sleep(0.1)
                job = json.loads(request(base, f"/uploads/{job['id']}")[1])
            assert job["status"] == "indexed", job
            _, raw = request(base, "/search", "POST", {"query": "QUOKKA-7", "top_k": 1})
            assert json.loads(raw)["hits"][0]["row_start"] == 2

            _, raw = request(base, "/ingest", "POST")
            assert "chunks" in json.loads(raw)
            print("Offline HTTP smoke passed: health, route, search, ask, SSE, document create/list/delete, upload, and ingest.")
            return 0
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())