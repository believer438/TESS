"""Phase 0 worker runtime.

This process proves lifecycle, shutdown and queue ownership boundaries without
claiming that a job was processed. A real worker must add a durable queue,
idempotency, bounded retries and a dead-letter queue before activation.
"""

from __future__ import annotations

import asyncio
import os
import signal


async def run() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    for signal_name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signal_name, stop.set)

    service = os.getenv("TESS_WORKER_NAME", "worker-runtime")
    mode = os.getenv("TESS_WORKER_MODE", "ARCHITECTURE_ONLY").upper()
    if mode == "OUTBOX":
        from core.database import db_manager
        from workers.outbox.runner import run_postgres_outbox

        db_manager.connect()
        print(f"{service} started in OUTBOX mode", flush=True)
        try:
            await run_postgres_outbox(
                stop,
                db_manager,
                dispatch_url=os.environ.get("TESS_OUTBOX_DISPATCH_URL", ""),
                dispatch_secret=os.environ.get("TESS_OUTBOX_DISPATCH_SECRET", ""),
                poll_seconds=float(os.environ.get("TESS_OUTBOX_POLL_SECONDS", "1")),
            )
        finally:
            await db_manager.disconnect()
        return

    print(f"{service} started in ARCHITECTURE_ONLY mode", flush=True)
    await stop.wait()
    print(f"{service} stopped gracefully", flush=True)


if __name__ == "__main__":
    asyncio.run(run())
