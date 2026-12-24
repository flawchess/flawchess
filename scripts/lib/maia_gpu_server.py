"""Maia inference on the GPU for the calibration scripts, over a Unix socket.

Every searched bot move costs about 50 Maia calls of 75 ms in the browser's single-threaded wasm; on a laptop GPU
they take 1 to 2 ms, also with several harness processes sharing one server. Client: `maia-socket-session.mjs`,
used by `createMaiaSession` when `CALIBRATION_MAIA_SOCKET` is set. A tool for measurements only, never for the app.

Needs an environment of its own, because `onnxruntime-gpu` cannot live next to the project's `onnxruntime`:
    uv venv temp/gpuvenv --python 3.13
    VIRTUAL_ENV=temp/gpuvenv uv pip install "onnxruntime-gpu[cuda,cudnn]==1.29.0" numpy
    temp/gpuvenv/bin/python scripts/lib/maia_gpu_server.py /path/to/maia.sock

Wire format, little endian. Request: uint32 id, 770 float32 (768 board tokens, own Elo, opponent's Elo).
Reply: uint32 id, 4355 float32 (4352 policy logits, 3 value logits).
"""

import asyncio
import os
import struct
import sys
import traceback
from pathlib import Path

import numpy as np
import onnxruntime as ort

_MODEL = Path(__file__).resolve().parents[2] / "frontend/public/maia/maia3_simplified.onnx"
_TOKENS = 64 * 12
_REQUEST_FLOATS = _TOKENS + 2
_REQUEST_BYTES = 4 + 4 * _REQUEST_FLOATS
_MAX_BATCH = 64
_CLIENT_GONE = (asyncio.IncompleteReadError, ConnectionResetError)

_Request = tuple[int, np.ndarray, asyncio.StreamWriter]


def _infer(session: ort.InferenceSession, rows: np.ndarray) -> np.ndarray:
    policy, value = session.run(
        ["logits_move", "logits_value"],
        {
            "tokens": rows[:, :_TOKENS].reshape(-1, 64, 12),
            "elo_self": rows[:, _TOKENS],
            "elo_oppo": rows[:, _TOKENS + 1],
        },
    )
    logits = [np.asarray(head).reshape(len(rows), -1) for head in (policy, value)]
    return np.concatenate(logits, axis=1).astype("<f4")


async def _serve_batches(session: ort.InferenceSession, queue: "asyncio.Queue[_Request]") -> None:
    """Answers whatever has arrived in one batch, so parallel games share a GPU call."""
    while True:
        batch = [await queue.get()]
        while len(batch) < _MAX_BATCH and not queue.empty():
            batch.append(queue.get_nowait())
        out = await asyncio.to_thread(_infer, session, np.stack([row for _, row, _ in batch]))
        for (request_id, _, writer), logits in zip(batch, out):
            if not writer.is_closing():
                writer.write(struct.pack("<I", request_id) + logits.tobytes())


async def main(socket_path: str) -> None:
    ort.preload_dlls()
    session = ort.InferenceSession(str(_MODEL), providers=["CUDAExecutionProvider"])
    if session.get_providers()[0] != "CUDAExecutionProvider":
        raise SystemExit("No CUDA device: the calibration would run on the CPU without saying so.")
    queue: asyncio.Queue[_Request] = asyncio.Queue()

    async def read_requests(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                data = await reader.readexactly(_REQUEST_BYTES)
                (request_id,) = struct.unpack_from("<I", data)
                await queue.put((request_id, np.frombuffer(data, "<f4", offset=4), writer))
        except _CLIENT_GONE:
            writer.close()

    server = await asyncio.start_unix_server(read_requests, socket_path)
    print(f"ready on {socket_path}", flush=True)
    async with server:
        try:
            await _serve_batches(session, queue)
        except Exception:
            # Leaving `async with server` waits until every client has hung up, while the clients wait for their
            # answers: a failed inference used to stop the measurement for good, without a word. Exiting closes
            # the connections, and the clients end their runs.
            traceback.print_exc()
            os._exit(1)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
