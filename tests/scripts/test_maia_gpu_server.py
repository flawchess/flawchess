"""`maia_gpu_server.py` without a GPU: what happens when an inference fails."""

import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("numpy")

_SERVER = Path(__file__).resolve().parents[2] / "scripts" / "lib" / "maia_gpu_server.py"
_REQUEST_BYTES = 4 + 4 * 770
_DEADLINE_S = 20.0

# The real server with an onnxruntime whose model always fails.
_FAILING_SERVER = """
import runpy, sys, types

class InferenceSession:
    def __init__(self, *args, **kwargs): pass
    def get_providers(self): return ["CUDAExecutionProvider"]
    def run(self, *args): raise RuntimeError("out of memory")

sys.modules["onnxruntime"] = types.SimpleNamespace(InferenceSession=InferenceSession, preload_dlls=lambda: None)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def test_a_failed_inference_ends_the_server_and_hangs_up_on_its_clients(tmp_path: Path) -> None:
    """It used to wait for the clients to leave while they waited for an answer: the measurement stood still."""
    path = tmp_path / "maia.sock"
    server = subprocess.Popen(
        [sys.executable, "-c", _FAILING_SERVER, str(_SERVER), str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + _DEADLINE_S
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(_DEADLINE_S)
            client.connect(str(path))
            client.sendall(bytes(_REQUEST_BYTES))
            assert client.recv(1) == b""
        _, errors = server.communicate(timeout=_DEADLINE_S)
        assert server.returncode == 1
        assert "out of memory" in errors
    finally:
        server.kill()
