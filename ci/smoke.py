"""WebSocket smoke test: the harness must accept a connection on $PORT
within 120 seconds of container start (evaluator listen check)."""

import asyncio
import sys
import time

import websockets


async def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8765"
    deadline = time.monotonic() + 120
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            async with websockets.connect(url, open_timeout=5):
                print(f"smoke OK: WebSocket accepted at {url}")
                return 0
        except Exception as e:  # noqa: BLE001 - retry until deadline
            last_err = e
            await asyncio.sleep(2)
    print(f"smoke FAIL: no WebSocket at {url} within 120s: {last_err}")
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
