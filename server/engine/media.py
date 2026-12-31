"""A narrow media boundary for the desktop import and scoring jobs."""
import json
import re
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

from fastapi import HTTPException, Request

import app as engine


def convert(source, destination, start=None, duration=None):
    if start is not None:
        raise ValueError("Unexpected media offset.")
    # Seekable inherited descriptors also handle MP4s with a trailing index. Never let
    # a demuxer open a filename, a playlist, a device or a network protocol.
    command = [
        sys.executable, "-I", "decode.py", "-nostdin", "-v", "error", "-xerror", "-max_alloc", "67108864",
        "-protocol_whitelist", "fd", "-format_whitelist",
        "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav,mp3,ogg,flac,aac,aiff,asf,avi,mpeg,mpegts,amr,caf",
        "-max_streams", "32", "-threads", "2", "-i", "fd:", "-map", "0:a:0", "-map_metadata", "-1",
        "-vn", "-sn", "-dn", "-t", str(min(duration or 1801, 1801)),
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-f", "wav", "fd:",
    ]
    error = "Audio processing failed. Try another audio or video file."
    try:
        with source.open("rb") as media, destination.open("xb") as output:
            with subprocess.Popen(command, stdin=media, stdout=output, stderr=subprocess.DEVNULL) as process:
                engine.finish(process, 180)
            if process.returncode:
                raise ValueError(error)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(error) from exc


def video_id(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("https", "http") or parsed.username or parsed.password or parsed.port:
            return None
        if parsed.hostname == "youtu.be":
            value = parsed.path.strip("/")
        elif parsed.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com"):
            if parsed.path == "/watch":
                value = parse_qs(parsed.query).get("v", [""])[0]
            elif parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
                value = parsed.path.split("/")[2]
            else:
                return None
        else:
            return None
        return value if re.fullmatch("[a-zA-Z0-9_-]{11}", value) else None
    except ValueError:
        return None


async def youtube(request: Request):
    try:
        data = await request.json()
        identifier = video_id(str(data["url"]).strip())
    except (TypeError, KeyError, ValueError, RecursionError):
        identifier = None
    if not identifier:
        raise HTTPException(400, "Paste a YouTube video link.")
    language = engine.import_language(data.get("language", "en"))
    canonical = "https://www.youtube.com/watch?v=" + identifier

    def action(jid):
        path = engine.job_workspace(jid) / jid
        source = path / "upload.media"
        engine.step(jid, "Downloading YouTube audio…")
        try:
            with source.open("xb") as output:
                fd = output.fileno()
                with subprocess.Popen(
                    [sys.executable, "-I", "fetch.py", identifier, str(fd)], pass_fds=(fd,),
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                ) as process:
                    title, _ = engine.finish(process, 240)
            if process.returncode or not 0 < source.stat().st_size <= engine.UPLOAD_FILE_LIMIT:
                raise ValueError
            title = engine.clean_title(json.loads(title))
        except (OSError, ValueError, HTTPException, subprocess.TimeoutExpired) as exc:
            raise ValueError("YouTube could not provide this clip. Choose a public video under "
                             "30 minutes and 150 MB or upload a file.") from exc
        engine.step(jid, "Converting YouTube audio…")
        convert(source, path / "audio.wav")
        source.unlink()
        return engine.finish_import(jid, title, canonical, jid, language)

    return engine.job_start(action, "Checking the YouTube video…", kind="import")
