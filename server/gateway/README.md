# Private mobile gateway

The practice engine and public Theatre downloads share the origin
`https://192.168.1.212:8443`. Reserve that IPv4 address on the trusted LAN.
Keep port forwarding, tunnels and untrusted routed networks disabled. The bind
selects a destination address. It does not filter source addresses. Enforce
any subnet restrictions on the host or router, since rootless Docker may mask
the peer address. No changes to the Docker daemon or host firewall are needed
on an isolated LAN.

Only this project's NGINX container publishes the TLS port. Its two external
networks must already contain the engine and Storage services. Docker DNS
refreshes their addresses. The gateway has no database network, service keys,
Docker socket, host networking, persistent cache or writable host mounts.

- Keep the route map synchronized with `server/engine/service.py` and
  `server/engine/release.sh`. Forward the installation token only on mobile
  API routes. Public GETs cover health, theme and the guide bundle.
- Storage accepts anonymous GETs only for the v1 manifest and lowercase
  SHA-256 objects. Strip the leading `/storage/v1`. No client query strings,
  credentials, cookies, method overrides, encoded paths or directory listings.
- NGINX streams bodies and single ranges. The maximum is 150 MiB plus 64 KiB.
  Engine limits still apply. The 120 s upload timers measure inactivity.
  The gateway permits 48 concurrent requests, 80 requests/s and 30 library
  opens/minute across clients, with bursts. The engine limits new libraries.
- Access and request error logging are disabled. Use container status and
  syntax checks for diagnosis. Never log request bodies, tokens or headers.

## First deployment

Use the server owner's rootless Docker context with user lingering, Compose,
OpenSSL 3 and the image digest in `compose.yaml` already pulled. From a reviewed
mobile checkout, replace the SSH destination with the server owner's alias.

```sh
host=mobile-server
release=$(git rev-parse HEAD)
git archive "$release:server/gateway" -- compose.yaml nginx.conf issue.sh deploy.sh README.md |
  ssh "$host" "set -eu; umask 077; mkdir -p ~/shadow-gateway/releases; cd ~/shadow-gateway/releases; mkdir $release; cd $release; tar -xf -"
```

On the server, enter the new physical release directory under
`~/shadow-gateway/releases`. Run `bash issue.sh init` once. It refuses to
replace an existing authority. Record the printed public SHA-256 fingerprint
and pass the printed leaf ID (without the assignment) to `bash deploy.sh ID`.
The script checks the chain, IP, Compose and NGINX configuration before
starting only the gateway. Inspect service status without sending requests.

```sh
docker inspect --format '{{.State.Status}} {{.RestartCount}} {{json .NetworkSettings.Ports}}' shadow-gateway
ss -lnt 'sport = :8443'
```

Transfer **only** `~/shadow-gateway/shadow-mobile-ca.der` over trusted SSH.
Compare its SHA-256 with the recorded fingerprint. Scope client trust to the
gateway origin and retain IP verification. Never install a trust-all handler.
Keep the CA key inside `authority/` on the server. Only the selected leaf
directory and configuration are mounted read-only. Protect the server
account and keep `~/shadow-gateway` mode 0700.

## Renewal and rollback

- Inspect the last release and leaf with `tail -1 ~/shadow-gateway/deployments`.
  Renew at least 30 days before the 180-day leaf expires. In that release
  directory run `bash issue.sh renew`, then `bash deploy.sh NEW_ID` in a quiet
  window. This rotates the key and retains the client trust anchor. Check
  status again. The same deployment command accepts the current ID in a
  new release for configuration updates.
- Plan a new dedicated authority and client trust rollout well before the
  ten-year root expires. A compromised CA requires immediate shutdown and
  replacement of client trust. Never reuse affected keys.
- For rollback, select the last known good release and still-valid leaf from
  `deployments`. In its physical release directory run `bash deploy.sh OLD_ID`.
  To withdraw access completely use `docker stop -t 180 shadow-gateway`.
  The restart policy respects manual stops. Leave both backends and their
  networks, data and loopback ports intact.

After a change the operator can check mobile library access, guide rendering,
a large import, audio seeking, manifest and object downloads, and rejection
of missing API tokens, Storage writes and unlisted routes.
