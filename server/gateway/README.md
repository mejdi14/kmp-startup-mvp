# Private mobile gateway

For public HTTPS, deploy the [restricted origin](#restricted-origin-for-public-https)
separately. Never route a public connector to the LAN gateway's TLS port.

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
git archive "$release:server/gateway" -- compose.yaml nginx.conf private.conf issue.sh deploy.sh README.md |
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

## Restricted origin for public HTTPS

This optional service uses a separate rootless Compose project. It has **no
published ports** and serves plain HTTP only inside Docker. Deploying it alone
does not enable public access. Keep the existing LAN gateway and its CA, leaf
and deployment directory separate. Both listeners include the same route
allowlist, streaming proxy, single-range checks and limits in `nginx.conf`.
Each instance enforces its own counters.

A future outbound connector must terminate or tunnel **verified HTTPS** and
target `http://shadow-public-origin:8080` with exactly
`Host: shadow-public-origin` (no port). A wrong Host returns 421. Attach only
the connector and origin to the dedicated internal `shadow-public-ingress`
bridge. Give the connector separate outbound connectivity. Keep it off the
engine, Storage, database and LAN gateway networks. Never publish or forward
the origin port. Only the origin joins the two existing backend networks for
this path.

Preserve the original paths, queries, methods, bodies, single ranges and
client-supplied access and installation headers. Never add a key for anonymous
visitors. Disable shared caching and request capture at every hop. Keep both
headers and all bodies out of logs. Respect the body size and inactivity
limits above.

| Allowed requests | Required headers beyond Host |
| --- | --- |
| API routes in the method and path allowlist | `X-Shadow-Access` and the installation's `X-Shadow-Token` |
| Theatre v1 manifest and hash-named objects, GET only | `X-Shadow-Access` |
| `/healthz`, `/static/theme.css`, guide and its pinned resources, GET only | None |

A missing or wrong `X-Shadow-Access` on API or Theatre requests returns
**HTTP 403** before proxying. Supply exactly 32 lowercase hex characters. NGINX
discards the access header on every route and forwards `X-Shadow-Token` only
to the practice API. The engine still validates the installation token.
Upstream 401 and 403 responses pass through unchanged. The shared access key
does not identify a user or replace the installation token.

### Deploy the origin

Use the same rootless Docker host and pinned image as the LAN gateway. The
engine and Storage access networks must already exist. Archive only these
files in a reviewed checkout and transfer the archive over a trusted channel
to the server owner's home directory.

```sh
release=$(git rev-parse HEAD)
git archive -o "$HOME/origin-$release.tar" "$release:server/gateway" -- \
  compose.public.yaml nginx.conf public.conf start-public.sh deploy-public.sh README.md
```

On the server, create the bridge once. Check any existing bridge's ownership,
members and isolation before reusing it. Use the full commit ID from above
as `release`. Extract each release into a new physical directory.

```sh
docker network create --driver bridge --internal shadow-public-ingress
umask 077
root=$HOME/shadow-public-origin
mkdir -p "$root/releases"
mkdir "$root/releases/${release:?set the release commit ID}"
cd "$root/releases/$release"
tar -xf "$HOME/origin-$release.tar"
bash deploy-public.sh issue
```

Issuance prints only a key ID. The server-only file
`~/shadow-public-origin/keys/KEY_ID` contains one random hex line with a final
newline. Keep the parent directory mode 0700 and the file mode 0440 for the
rootless container's group 0. Provision approved clients securely with the
value only, without the newline. Keep the file on the server. Never include a
key in source, a URL, command arguments, environment variables, build output
or logs. Disable shell tracing and never use `nginx -T`.

Run `bash deploy-public.sh KEY_ID` with the printed ID (omit `KEY_ID=`).
The script checks rootless mode, bridge isolation, Compose and NGINX syntax
before recreating only the origin. Startup validates the read-only mounted
secret and writes an include to private tmpfs. A malformed key stops startup.
Check for a running container, stable restart count and zero published ports.

```sh
docker inspect --format '{{.State.Status}} {{.RestartCount}} {{json .HostConfig.PortBindings}}' shadow-public-origin
docker network inspect --format '{{.Internal}} {{range .Containers}}{{.Name}} {{end}}' shadow-public-ingress
```

### Rotate or roll back

- From the current origin release, run `bash deploy-public.sh issue` again.
  Coordinate client provisioning and run `bash deploy-public.sh NEW_KEY_ID`
  during a quiet window. Only one key is active at a time. Clients with the
  old value will receive 403. Never edit a mounted file in place.
- Read `~/shadow-public-origin/deployments` for release and key IDs. To undo
  a configuration change, enter the last good release and run
  `bash deploy-public.sh CURRENT_KEY_ID`. Restore an older key only if still
  trusted and coordinated with clients. Revoke compromised keys permanently.
- To withdraw public access, disable the connector and run
  `docker stop -t 180 shadow-public-origin`. Leave the private TLS gateway,
  both backends and their data intact.

After a separately approved rollout, check anonymous guide and health GETs,
403 on missing and wrong keys for both protected paths, token isolation,
single-range audio seeking, a large upload and Theatre downloads. Check that
unlisted routes, Storage writes and Storage query strings remain blocked and
LAN TLS still works.
