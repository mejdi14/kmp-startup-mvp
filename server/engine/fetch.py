"""Short-lived YouTube helper. No credentials, persistent cache, plugins or external downloader."""
import ipaddress
import json
import os
import re
import resource
import socket
import sys
from urllib.parse import urlsplit
import urllib.request

LIMIT = 150 * 1024**2
DOMAINS = ("youtube.com", "youtubei.googleapis.com", "googlevideo.com", "ytimg.com")
allowed_addresses = set()


def permitted(host):
    return any(host == domain or host.endswith("." + domain) for domain in DOMAINS)


def audit(event, args):
    if event == "socket.connect":
        address = args[1]
        if not isinstance(address, tuple) or address[1] != 443 or address[0] not in allowed_addresses:
            raise PermissionError("Blocked destination")
    elif event in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"):
        raise PermissionError("External tools disabled")


resolve = socket.getaddrinfo


def resolve_public(host, port, *args, **kwargs):
    if isinstance(host, bytes):
        host = host.decode("ascii")
    if not host or not permitted(host.lower()) or str(port) != "443":
        raise PermissionError("Blocked host")
    # Use the results of this lookup directly. Validate the numeric address again at connect.
    addresses = resolve(host, port, *args, **kwargs)
    for _, _, _, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise PermissionError("Non-public address")
        allowed_addresses.add(address[0])
    return addresses


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise PermissionError("Unexpected media redirect")


def fetch(identifier, output):
    import yt_dlp

    options = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "cachedir": False,
        "socket_timeout": 20, "retries": 1, "extractor_retries": 1, "proxy": "",
        "js_runtimes": {}, "remote_components": [], "enable_file_urls": False,
        "format": "bestaudio[protocol=https]/best[protocol=https]",
    }
    with yt_dlp.YoutubeDL(options) as client:
        info = client.extract_info("https://www.youtube.com/watch?v=" + identifier,
                                   ie_key="Youtube", download=False)
    if (info["id"] != identifier or info.get("is_live") or not 0 < info["duration"] <= 1800
            or info.get("protocol") != "https" or (info.get("filesize") or 0) > LIMIT):
        raise ValueError("Unsupported clip")
    url = urlsplit(info["url"])
    if (url.scheme != "https" or url.username or url.password or url.port
            or not (url.hostname or "").endswith(".googlevideo.com")):
        raise ValueError("Unsupported stream")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    agent = info.get("http_headers", {}).get("User-Agent", "Mozilla/5.0")
    request = urllib.request.Request(info["url"], headers={"User-Agent": agent})
    with opener.open(request, timeout=25) as response:
        size = int(response.headers.get("Content-Length", "0"))
        if response.status != 200 or size > LIMIT:
            raise ValueError("Unsupported response")
        while chunk := response.read(64 * 1024):
            if output.tell() + len(chunk) > LIMIT:
                raise ValueError("Media too large")
            output.write(chunk)
        if size and size != output.tell():
            raise ValueError("Incomplete download")
    return str(info.get("title") or "YouTube practice")[:160]


if __name__ == "__main__":
    if not re.fullmatch("[a-zA-Z0-9_-]{11}", sys.argv[1]):
        raise ValueError("Invalid video ID")
    resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT, LIMIT))
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)
    socket.getaddrinfo = resolve_public
    sys.addaudithook(audit)
    with os.fdopen(int(sys.argv[2]), "wb") as stream:
        print(json.dumps(fetch(sys.argv[1], stream)))
