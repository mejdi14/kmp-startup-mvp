# Mobile practice engine

The service packages a reviewed subset of desktop revision
f707753c0a72298ba36914ffdde89828ad6f71d8. The desktop repository is only needed
on the release machine. No desktop data, local model cache or credentials are
included. The build downloads the two pinned Systran faster-whisper models,
checks the weights and loads them locally during practice. It keeps the recorded
practice credits, CMU dictionary license and Three.js license in the image.

## Deployment

Use a dedicated rootless Docker Compose project named shadow-engine. The target
needs Linux x86-64, a rootless UID/GID mapping covering IDs 10000–10511,
a user Docker service with lingering enabled, and systemd cgroup v2 with
cpu, memory and pids delegation. Reserve 6 GiB RAM and keep at least 20 GiB
of disk free. From the mobile checkout at the intended commit, run

    server/engine/release.sh "/absolute/path/to/Shadow Studio" user@host

The script sends only tracked release files over SSH. It builds on the server
in ~/shadow-engine/releases/<mobile-commit> and replaces only the engine after
a successful build. The active release is linked at ~/shadow-engine/current.
State is a separate bind mount at ~/shadow-engine/state. Never build from the
home directory or include state in a build context. Keep the parent directory
mode 0700. The Docker restart policy is unless-stopped.

Inspect deployment status without sending practice requests with

    docker inspect --format '{{.State.Status}} {{.RestartCount}} {{json .NetworkSettings.Ports}}' shadow-engine
    ss -ltn 'sport = :18765'
    docker stats --no-stream shadow-engine

The only published port is 127.0.0.1:18765 to container port 8000. Terminate
TLS at the gateway. Forward the original path, query, content type, range and
X-Shadow-Token header. Preserve streaming, Content-Disposition and status codes.
Allow at least 150 MiB plus 64 KiB for multipart overhead. Turn off proxy caching,
body buffering, access logs and header dumps. Rate-limit new libraries at the
gateway. Only expose the service to trusted clients. A new random installation
can claim storage without a login. Avoid making this a public registration API.

## Request contract

Each installation generates and securely stores 32 random bytes as 64 lowercase
hex characters. Send that string in exactly one X-Shadow-Token header on **every**
API request, including audio, downloads and polls. Start with GET /api/library.
It creates or reopens the installation's library. An unknown token on other
routes gets 403, malformed or missing credentials get 401. The bearer capability
is the only proof of ownership. Losing it loses access. There is no account
lookup, server token issuer or fallback to another library. Only the SHA-256
digest of its ASCII representation is used as the directory name.

The supported methods and routes are in service.py. The engine allows individual
lesson exports and excludes desktop pages, directory browsing, full backups,
restore, PDF processing and API docs. Only these GET paths are public.

- /healthz (ingress liveness only)
- /static/theme.css
- /web/guide.html, /web/guide.js, /web/practice-smile.glb and /web/practice-smile.jpg
- The eight exact /web/assets/ files in release.sh

The ingress starts workers under distinct unprivileged UIDs through private Unix
sockets. Each process owns one 0700 library, a file lease, one job thread and its
own engine globals. Four workers can be active, each serving up to six requests
and three queued jobs behind the running job. Idle workers retire after about
90 seconds. Busy clients receive 429 and should retry with backoff. At most
eight installations can be created per minute and 512 can be stored.

Admission checks limit each library to approximately 1 GiB, 25,000 files and
256 sessions including samples. In-flight jobs and temporary staging can exceed
those thresholds. New writes stop below 16 GiB free. Exports, deletions and
unpinning remain available. The host should monitor free space. Daily progress
uses the container's UTC clock.

File and YouTube imports retain the 150 MiB and 30 minute limits. Only canonical
YouTube IDs are passed to the downloader. It restricts outbound hosts and IPs,
requires a direct HTTPS stream and runs without an external JavaScript runtime.
Some videos require a challenge, login or segmented stream. Use file upload for
these. FFmpeg reads only a seekable inherited file descriptor, with bounded
demuxers, time, address space and output size. The server processes and stores
private audio and progress locally on its disk. The service operator can access
this data. Protect the host and encrypt backups.

## Maintenance and recovery

1. Drain traffic and allow active jobs to finish. Stop only this container with
   docker stop -t 120 shadow-engine before an offline snapshot. Keep the complete
   state directory, including hidden job receipts, hard links and numeric
   ownership, in a protected filesystem snapshot. A rootless host user may need
   a user-namespace-aware backup tool or an administrator to preserve mapped IDs.
2. Restart with docker start shadow-engine. The next library request takes the
   lease, recovers job receipts and reconciles saved sessions and recordings.
   Interrupted jobs can return an error. Reopen the library and check take
   history before retrying. Never remove lock files or receipts by hand.
3. To roll back the program, enter a known-good physical releases/<commit>
   directory and run docker compose -f release.yaml up -d --no-build --pull never engine.
   Point the current symlink to that release after checking status. The same
   state mount is retained. Keep previous images for rollback.
4. For disk loss or corruption, stop the engine, preserve the current tree
   separately and restore a complete offline snapshot with the same UID/GID
   mapping. The supervisor rejects unexpected owners, modes or directory names.
   Resolve such errors before restarting. Never recursively assign all libraries
   to one owner or expose them through a static server.

After deployment, the operator can verify that two fresh installations see
independent libraries, wrong credentials cannot read another installation's IDs,
uploads and scoring survive reconnects, and audio, guide playback and a single
lesson ZIP still work. Check persistence after a scheduled restart.
