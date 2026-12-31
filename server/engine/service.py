"""One loopback-published ingress. Private workers only inherit a Unix listener."""
import asyncio
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import time
from dataclasses import dataclass

import httpx
import uvicorn
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect, Request
from starlette.responses import FileResponse, JSONResponse

STATE = Path("/libraries")
SOCKETS = Path("/tmp/workers")
MAX_WORKERS = 4
MAX_INSTALLS = 512
FIRST_UID = 10000
MIB = 1024**2
PUBLIC = {
    "/static/theme.css": Path("static/theme.css"),
    **{f"/web/{name}": Path("web/dist") / name for name in (
        "guide.html", "guide.js", "practice-smile.glb", "practice-smile.jpg",
    )},
    # Only the guide's eight pinned dependencies are packaged in this directory.
    **{f"/web/assets/{p.name}": p for p in Path("web/dist/assets").iterdir()
       if p.suffix in (".js", ".png") and p.is_file()},
}
SECURITY = {
    "cache-control": "no-store",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' blob: data:; connect-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'"
    ),
}

# The same table registers the private FastAPI endpoints. No desktop router is mounted.
ROUTES = (
    ("GET", "/api/library", "library"),
    ("GET", "/api/status", "status"),
    ("GET", "/api/progress", "progress"),
    ("GET", "/api/lesson/{lid}", "lesson"),
    ("PATCH", "/api/lesson/{lid}", "rename"),
    ("DELETE", "/api/lesson/{lid}", "delete"),
    ("POST", "/api/lesson/{lid}/export", "lesson_export"),
    ("GET", "/api/lesson/{lid}/transcript", "transcript"),
    ("GET", "/api/audio/{lid}", "audio"),
    ("GET", "/api/jobs/{jid}", "job"),
    ("POST", "/api/jobs/{jid}/cancel", "cancel_job"),
    ("POST", "/api/import", "youtube"),
    ("POST", "/api/upload", "upload"),
    ("GET", "/api/voice/{lid}/{index}", "voice"),
    ("POST", "/api/record/{lid}/{index}/{take_id}", "retryable_record"),
    ("PATCH", "/api/phrase/{lid}/{index}", "edit"),
    ("POST", "/api/resplit/{lid}", "resplit"),
    ("POST", "/api/phrase-restore/{lid}/{kind}", "restore_phrases"),
    ("GET", "/api/take/{lid}/{tid}", "take_audio"),
    ("POST", "/api/take/{lid}/{tid}/pin", "pin_take"),
    ("DELETE", "/api/take/{lid}/{tid}", "delete_take"),
)
ID = "[a-f0-9]{32}"
PATHS = [(method, re.compile(path.format(lid=ID, jid=ID, tid=ID, take_id=ID,
                                         index="[0-9]{1,6}", kind="(?:edit|split)")), name)
         for method, path, name in ROUTES]
FORWARDED = {b"content-length", b"content-type", b"range", b"if-range"}
RETURNED = {b"content-type", b"content-length", b"content-disposition", b"content-range",
            b"accept-ranges", b"retry-after", b"x-shadow-engine"}


@dataclass
class Worker:
    process: subprocess.Popen
    address: Path
    requests: int = 0


workers: dict[str, Worker] = {}
owners: dict[str, int] = {}
new_installs = []


def initialize():
    os.umask(0o077)
    lease = os.open(STATE, os.O_DIRECTORY | os.O_NOFOLLOW)
    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.fchmod(lease, 0o711)  # Traverse to an owned directory, never list as a worker.
    SOCKETS.mkdir(mode=0o700, exist_ok=True)
    for path in STATE.iterdir():
        info = path.lstat()
        if (not re.fullmatch("[0-9a-f]{64}", path.name)
                or not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
                or info.st_uid != info.st_gid or info.st_uid in owners.values()
                or not FIRST_UID <= info.st_uid < FIRST_UID + MAX_INSTALLS):
            raise RuntimeError("Review private library ownership before starting.")
        owners[path.name] = info.st_uid
    return lease


def provision(key):
    now = time.monotonic()
    new_installs[:] = [t for t in new_installs if t > now - 60]
    if len(new_installs) >= 8:
        raise HTTPException(429, "Please wait a minute before starting another library.")
    if len(owners) >= MAX_INSTALLS or shutil.disk_usage(STATE).free < 20 * 1024**3:
        raise HTTPException(507, "There is no space for another library.")
    uid = next(i for i in range(FIRST_UID, FIRST_UID + MAX_INSTALLS) if i not in owners.values())
    directory = STATE / key
    directory.mkdir(mode=0o700)
    try:
        os.chown(directory, uid, uid)
    except OSError:
        directory.rmdir()
        raise
    owners[key] = uid
    new_installs.append(now)


def worker_for(key, create):
    # All registry updates run without an await on the single ingress event loop.
    for digest, worker in list(workers.items()):
        if worker.process.poll() is not None:
            if worker.process.returncode:
                print("Private worker stopped unexpectedly.", file=sys.stderr)
            worker.address.unlink(missing_ok=True)
            del workers[digest]
    if key not in owners and not create:
        raise HTTPException(403, "Open your library first.")
    if key in workers:
        worker = workers[key]
        if worker.requests >= 6:
            raise HTTPException(429, "Wait for a request to finish and try again.")
        return worker
    if len(workers) >= MAX_WORKERS:
        raise HTTPException(429, "The engine is busy. Please try again shortly.")
    if key not in owners:
        provision(key)
    uid = owners[key]
    address = SOCKETS / f"{uid}.sock"
    address.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(address))
        listener.listen(8)
        fd = listener.fileno()
        directory = str(STATE / key)
        child = subprocess.Popen(
            [sys.executable, "worker.py", str(fd)], pass_fds=(fd,),
            user=uid, group=uid, extra_groups=(), umask=0o077,
            env={**os.environ, "SHADOW_LIBRARY": directory, "HOME": directory, "TMPDIR": directory},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    worker = workers[key] = Worker(child, address)
    return worker


async def forward(request, send, worker, limit):
    async def body():
        total = 0
        async with asyncio.timeout(600):
            iterator = request.stream()
            while True:
                try:
                    chunk = await asyncio.wait_for(anext(iterator), 30)
                except StopAsyncIteration:
                    break
                total += len(chunk)
                if total > limit:
                    raise HTTPException(413, "The upload is too large.")
                if chunk:
                    yield chunk

    # Rebuild from a checked ASCII path. Neither Host nor the capability reaches the worker.
    url = httpx.URL("http://worker" + request.scope["path"], query=request.scope["query_string"])
    headers = [(k, v) for k, v in request.headers.raw if k in FORWARDED]
    headers.append((b"accept-encoding", b"identity"))
    upload = "transfer-encoding" in request.headers or request.headers.get("content-length", "0") != "0"
    transport = httpx.AsyncHTTPTransport(uds=str(worker.address), retries=0)
    async with httpx.AsyncClient(transport=transport, timeout=120, trust_env=False) as client:
        async with client.stream(request.method, url, headers=headers,
                                 content=body() if upload else None) as response:
            outgoing = [(k.lower(), v) for k, v in response.headers.raw if k.lower() in RETURNED]
            await send({"type": "http.response.start", "status": response.status_code, "headers": outgoing})
            async for chunk in response.aiter_raw():
                if await request.is_disconnected():
                    return
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b""})


async def dispatch(scope, receive, send):
    request = Request(scope, receive)
    path = scope["path"]
    if scope["raw_path"] != path.encode() or len(scope["query_string"]) > 2048:
        raise HTTPException(400, "Invalid request.")
    ranges = request.headers.getlist("range")
    if len(ranges) > 1 or (ranges and not re.fullmatch(r"bytes=(?:[0-9]{1,12}-[0-9]{0,12}|-[0-9]{1,12})", ranges[0])):
        raise HTTPException(416, "Please request a single range.")
    if request.method == "GET":
        if path == "/healthz":
            return await JSONResponse({"ok": True})(scope, receive, send)
        if path in PUBLIC:
            return await FileResponse(PUBLIC[path])(scope, receive, send)
    if not path.startswith("/api/"):
        raise HTTPException(404, "Not found.")
    tokens = request.headers.getlist("x-shadow-token")
    if len(tokens) != 1 or not re.fullmatch("[0-9a-f]{64}", tokens[0]):
        raise HTTPException(401, "A valid installation token is required.")
    key = hashlib.sha256(tokens[0].encode("ascii")).hexdigest()
    name = next((name for method, pattern, name in PATHS
                 if method == request.method and pattern.fullmatch(path)), None)
    if not name:
        raise HTTPException(404, "Not found.")
    limit = {"upload": 150 * MIB + 65536, "retryable_record": 12 * MIB}.get(name, 65536)
    length = request.headers.get("content-length", "0")
    if not re.fullmatch("[0-9]{1,10}", length) or int(length) > limit:
        raise HTTPException(413, "The upload is too large.")
    worker = worker_for(key, name == "library")
    worker.requests += 1
    try:
        await forward(request, send, worker, limit)
    finally:
        worker.requests -= 1


async def ingress(scope, receive, send):
    if scope["type"] == "lifespan":
        await receive()
        await send({"type": "lifespan.startup.complete"})
        await receive()
        for worker in workers.values():
            worker.process.terminate()
        await asyncio.gather(*(asyncio.to_thread(w.process.wait) for w in workers.values()))
        await send({"type": "lifespan.shutdown.complete"})
        return
    started = False

    async def secure(message):
        nonlocal started
        if message["type"] == "http.response.start":
            started = True
            message["headers"].extend((k.encode(), v.encode()) for k, v in SECURITY.items())
        await send(message)

    try:
        async with asyncio.timeout(900):
            await dispatch(scope, receive, secure)
        return
    except ClientDisconnect:
        return
    except HTTPException as error:
        code, detail = error.status_code, error.detail
    except (TimeoutError, httpx.TimeoutException):
        code, detail = 408, "The transfer timed out. Please try again."
    except Exception:
        code, detail = 503, "The engine is unavailable. Please try again shortly."
    if started:
        # Force the connection closed on truncated audio or exports. Never append an error body.
        raise RuntimeError("Transfer interrupted") from None
    headers = {"Retry-After": "10"} if code in (429, 503) else {}
    await JSONResponse({"detail": detail}, status_code=code, headers=headers)(scope, receive, secure)


if __name__ == "__main__":
    lease = initialize()
    uvicorn.run(ingress, host="0.0.0.0", port=8000, proxy_headers=False, ws="none",
                http="h11", access_log=False, log_level="critical", server_header=False,
                limit_concurrency=40, timeout_keep_alive=5, timeout_graceful_shutdown=30)
