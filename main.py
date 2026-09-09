"""Application entry point: the API and the Temporal worker in one process."""

import asyncio

import uvicorn

import settings
from Server.app import create_app
from Worker.worker import run_worker

app = create_app()


def bind_api():
    """Claim the API's port up front.

    Done before the worker starts so that a port clash is reported immediately, instead
    of after the models have been loaded and Temporal connected -- and so that no
    Temporal runtime is left mid-shutdown when the process gives up. uvicorn calls
    sys.exit() here on failure; SystemExit is a BaseException and would bypass the
    orderly shutdown below, so it becomes an ordinary error.
    """
    config = uvicorn.Config(app, host=settings.API_HOST, port=settings.API_PORT)
    try:
        return config, config.bind_socket()
    except SystemExit as exc:
        raise RuntimeError(
            f"the API could not start on {settings.API_HOST}:{settings.API_PORT}"
            f" -- is something already using port {settings.API_PORT}?") from exc


async def main():
    """Run the API and the worker until one stops, then stop the other.

    Without the cancellation, a shutdown signal would end the API and leave the worker
    polling on its own, keeping the process alive with half the application gone.
    """
    config, sock = bind_api()
    tasks = [asyncio.create_task(uvicorn.Server(config).serve(sockets=[sock])),
             asyncio.create_task(run_worker())]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        sock.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RuntimeError as exc:
        raise SystemExit(str(exc))
