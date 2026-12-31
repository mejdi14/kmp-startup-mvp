"""One private process per active installation. Never bind a TCP socket here."""
import asyncio
import os
import shutil
import socket
import sys
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import app as engine
import media
from service import ROUTES

if os.getuid() == 0 or engine.DATA.stat().st_uid != os.getuid():
    raise RuntimeError("Invalid worker identity")

engine.convert = media.convert
private = FastAPI(docs_url=None, redoc_url=None, openapi_url=None,
                  redirect_slashes=False, lifespan=engine.engine_lifespan)


def lesson_export(lid: str):
    # Reuse the validated, streaming single-session archive. No whole-library export.
    return engine.zip_export(engine.ident(lid))


def status():
    return JSONResponse({"local": False, "modelReady": bool(engine.models), "ffmpeg": True,
                         "elevenLabsCLI": False}, headers={"X-Shadow-Engine": engine.ENGINE_SIGNATURE})


@private.exception_handler(OSError)
async def unavailable(request: Request, error: OSError):
    return JSONResponse({"detail": "The session could not be saved or opened. Check your library."},
                        status_code=507)


handlers = {"youtube": media.youtube, "lesson_export": lesson_export, "status": status}
for method, path, name in ROUTES:
    private.add_api_route(path, handlers.get(name) or getattr(engine, name), methods=[method])


def space_available(importing):
    if shutil.disk_usage(engine.DATA).free < 16 * 1024**3:
        return False
    used = files = 0
    for root, dirs, names in os.walk(engine.DATA):
        if importing and root == str(engine.DATA) and len(dirs) >= 257:
            return False
        for name in names:
            try:
                used += os.stat(os.path.join(root, name), follow_symlinks=False).st_size
            except FileNotFoundError:
                continue  # Concurrent move or job cleanup.
            files += 1
            if used >= 1024**3 or files >= 25000:
                return False
    return True


last_active = time.monotonic()
requests = 0
exporting = False


async def guarded(scope, receive, send):
    global requests, last_active, exporting
    if scope["type"] != "http":
        return await private(scope, receive, send)
    path = scope["path"]
    export = path.endswith("/export")
    if export and exporting:
        return await JSONResponse({"detail": "Wait for the current export to finish."}, 429)(scope, receive, send)
    if export:
        exporting = True
    requests += 1
    try:
        if scope["method"] in ("PATCH", "POST") and not (export or path.endswith(("/cancel", "/pin"))):
            if not await asyncio.to_thread(space_available, path in ("/api/upload", "/api/import")):
                return await JSONResponse({"detail": "Storage is full. Export and remove an older session."},
                                          507)(scope, receive, send)
        await private(scope, receive, send)
    finally:
        if export:
            exporting = False
        requests -= 1
        last_active = time.monotonic()


async def retire(server):
    global last_active
    while not server.should_exit:
        await asyncio.sleep(5)
        if requests or engine.active_job or engine.pending_jobs:
            last_active = time.monotonic()
        elif time.monotonic() - last_active > 90:
            server.should_exit = True


async def main():
    config = uvicorn.Config(guarded, proxy_headers=False, ws="none", http="h11",
                            access_log=False, log_level="critical", server_header=False,
                            lifespan="on", timeout_keep_alive=2, timeout_graceful_shutdown=30)
    server = uvicorn.Server(config)
    watcher = asyncio.create_task(retire(server))
    try:
        with socket.socket(fileno=int(sys.argv[1])) as listener:
            await server.serve(sockets=[listener])
    finally:
        watcher.cancel()


if __name__ == "__main__":
    asyncio.run(main())
