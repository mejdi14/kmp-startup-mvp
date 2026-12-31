# Mobile HTTPS edge

Only the `shado` Worker handles the configured HTTPS host. A single
[HTTP VPC Service](https://developers.cloudflare.com/workers-vpc/api/)
named `shado-origin` dials `shadow-public-origin:8080` through the remotely
managed `shado-mobile` tunnel. Docker resolves the name on the internal
`shadow-public-ingress` bridge. The Worker uses a portless URL to set
`Host: shadow-public-origin`. Only the last hop on this bridge uses plain HTTP.

Keep the tunnel free of published hostnames, ingress rules and private routes.
Do not add DNS records, port mappings or VPC Network bindings. The connector
gets its own egress bridge and needs DNS and [outbound UDP on port 7844 for
QUIC](https://developers.cloudflare.com/workers-vpc/configuration/tunnel/).
Its metrics listener stays on container loopback. Keep the pinned image on
the rootless host. No pulls, host networking, backend networks or Docker
socket mounts are needed.

Keep `worker.mjs` synchronized with the [gateway](../gateway/README.md).
It streams both ways, preserves API queries and single-range headers, and
rejects unlisted methods, paths and redirects. The Worker and public origin
each require one `X-Shadow-Token` of exactly 64 lowercase hex characters on
every API request. Start with `GET /api/library` to open the installation's
private library. A missing, malformed or repeated token gets 401. Only the
API receives the token. Ignore and strip any legacy `X-Shadow-Access` header.
Never inject credentials or enable request capture, logging, caching or
preview URLs.

Anonymous GETs cover health, theme, the pinned guide bundle and the published
Theatre v1 manifest and hash-named objects only. Both hops reject Storage
queries. Keep Storage writes, listings and all other buckets inaccessible.

[Cloudflare request limits](https://developers.cloudflare.com/workers/platform/limits/#request-and-response-limits)
can cause a 413 before the request reaches the Worker. Allow for multipart
overhead within the 100 MB Free/Pro limit even though the engine accepts
larger files. Workers VPC is in beta.

## Source limits

The Worker uses [rate limiting bindings](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/)
after route and token validation, before forwarding any body. Only Cloudflare's
[`CF-Connecting-IP`](https://developers.cloudflare.com/fundamentals/reference/http-headers/#cf-connecting-ip)
determines the counter key, one IPv4 address or IPv6 /64. Changing tokens,
lesson IDs or query strings does not reset a budget. Keep these addresses
out of logs. Mobile users behind a shared address can share an allowance.

| Binding | Requests per source | Applies to |
| --- | --- | --- |
| `LIBRARY_BURST` and `LIBRARY_LIMIT` | 3 per 10 s and 12 per minute | Every library open, including refreshes |
| `JOB_LIMIT` | 4 per minute | Imports, uploads, resplits and lesson ZIP exports combined |
| `PRACTICE_LIMIT` | 20 per minute | Recording attempts, lesson changes, phrase edits and restores |
| `ANALYSIS_LIMIT` | 60 per minute | Voice maps, progress and transcripts |

These are approximate limits per Cloudflare location. Polls, cancellation
and range playback stay outside those counters. A limit returns 429 with
`Retry-After` in seconds. A missing or invalid source or failed binding on a
metered route returns 503. Wait before retrying and keep the installation
token and any pending take ID. The gateway's aggregate limits and the
engine's worker, provisioning and disk limits still apply. Anyone can open
a new library with a fresh token. Monitor capacity, especially the engine's
512-installation ceiling.

## Prepare a release

Use the approved public hostname, an authenticated Wrangler CLI, Python 3
and an SSH alias with a verified host key for the rootless server owner.
Set `WRANGLER_JS` to the absolute path of the installed Wrangler JS entry
point. Run the following in a fresh shell from the integrated mobile checkout.
Use only the existing tunnel and VPC service. Check the five numeric rate
limit namespace IDs in the template are dedicated to this Worker within
the account. Use Wrangler 4.36 or later with VPC service support. Verify
all five bindings in the dry run and keep the existing Free plan. Stop on
any mismatch, unrecognized setting, new service or charge.

```bash
set -euo pipefail
umask 077
export WRANGLER_JS="${WRANGLER_JS:?set the Wrangler path}"
export WRANGLER_SEND_METRICS=false WRANGLER_WRITE_LOGS=false DO_NOT_TRACK=1
host=mobile-server
public_host="shado.${WORKERS_SUBDOMAIN:?set the approved subdomain}.workers.dev"
release=$(git rev-parse HEAD)
work=$(mktemp -d)
git archive "$release:server/edge" | tar -xf - -C "$work"
cd "$work"
python3 prepare.py "$public_host"
node "$WRANGLER_JS" deploy --dry-run --config wrangler.local.json
```

Preparation checks the account, tunnel, resolver, destination and single
HTTP port through management APIs. It writes the account and service IDs
only into a new private local config. Never commit or distribute the config,
Wrangler cache, installation token or tunnel credential. Keep
shell tracing off. Use a fresh release directory for each change.

## Migrate an existing shared-code deployment

Use a quiet window. Record the previous Worker version, origin release and
key ID, and keep the server's old key files and connector intact. Do not
deploy the new origin behind the old Worker, which lacks source limits.

1. Stop only the connector on the server with `docker stop -t 45 shado-edge`.
   Confirm it has stopped and the tunnel is disconnected. Public requests
   will be unavailable during the switch.
2. From the prepared directory, run `node "$WRANGLER_JS" deploy --config wrangler.local.json`.
   Verify the new version serves all production traffic with the expected host,
   VPC service and five limiters. Keep logs and Version URLs off.
3. Deploy the [token-only origin](../gateway/README.md#deploy-the-origin)
   and confirm its bridge membership and absence of published ports.
4. Run `docker start shado-edge` on the server. Verify network membership
   as below and check `node "$WRANGLER_JS" tunnel info shado-mobile` locally.
   Reuse the connector and its token. Skip the first activation steps.

If a step fails, keep the connector stopped until the releases agree.

## First activation

For a new installation, first verify `shado` is unused and there is no
active public route. Deploy the [restricted origin](../gateway/README.md#restricted-origin-for-public-https)
on the internal bridge. Confirm the origin is the only member and has no
published ports. Stop if a new subscription or other project change is proposed.

From the same local shell, copy only the connector release and deliver the
[tunnel token](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/)
directly over SSH. The helper prints only a file ID. The private directory
is mode 0700. Group 0 inside rootless Docker reads the 0440 file as UID
65532. No token value enters a command argument or environment variable.

```bash
tar -cf - compose.yaml start.sh | ssh -T -o StrictHostKeyChecking=yes "$host" \
  "set -eu; umask 077; mkdir -p ~/shado-edge/releases; cd ~/shado-edge/releases; mkdir $release; cd $release; tar -xf -"
python3 prepare.py "$public_host" --stage-token "$host"
```

On the server, use the full commit ID as `release` and set `TOKEN_ID` to the
printed file ID. The start script checks bridge membership, rootless Docker,
token permissions and Compose before recreating only the connector.

```bash
cd "$HOME/shado-edge/releases/${release:?set the release commit ID}"
bash start.sh "${TOKEN_ID:?set the token file ID}"
docker inspect --format '{{.State.Status}} {{.RestartCount}} {{json .HostConfig.PortBindings}}' shado-edge
docker network inspect --format '{{.Name}} {{range .Containers}}{{.Name}} {{end}}' shadow-public-ingress shado-edge_egress
```

Expect no published ports, a stable restart count, only origin and
connector on ingress, and only the connector on egress. Back in the local
shell, wait for the dedicated tunnel to report healthy. **The final deploy
publishes the Worker.** Keep Version URLs disabled. Record the version and
verify the production hostname, bindings, logging and preview settings in
Cloudflare management status.

```bash
node "$WRANGLER_JS" tunnel info shado-mobile
# Only after the checks above and approval to publish
node "$WRANGLER_JS" deploy --config wrangler.local.json
```

## Withdraw or roll back

- To withdraw immediately, run `docker stop -t 45 shado-edge` on the server.
  Disable only this Worker's workers.dev route and Version URLs in Cloudflare.
  Confirm the tunnel is disconnected and the route disabled. Leave the LAN
  gateway, Storage, engine and their data intact. The next normal deployment
  re-enables the production route.
- To return to shared codes, stop the connector first. Restore the
  [previous keyed origin](../gateway/README.md#roll-back-or-withdraw) before
  rolling back the Worker. A Worker rollback alone leaves the origin open
  without source limits. Old clients need the matching trusted code.
- To restore a trusted Worker release, use the recorded version with
  `node "$WRANGLER_JS" rollback "$VERSION_ID" --config wrangler.local.json`.
  Check bindings, route and logging settings before restarting the connector
  and confirming tunnel health. For a connector rollback
  select the previous release from `~/shado-edge/deployments` and run
  `bash start.sh "$TOKEN_ID"` there with a still-valid file ID.
- If a tunnel credential leaks, rotate it in Cloudflare, disconnect old
  connectors and stage a new file before recreating this connector.

After activation the owner can check anonymous health and guide GETs,
anonymous Theatre downloads, 401 on absent, repeated or malformed API tokens
even with a legacy code, independent libraries, uploads and range playback
over cellular. Check 429 and recovery after the retry interval, rejection
of unlisted paths, Storage queries and writes, and unchanged LAN access.
