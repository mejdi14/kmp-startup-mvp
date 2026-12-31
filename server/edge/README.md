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
It streams both ways, forwards the original query and single-range headers,
and rejects unlisted methods, paths and redirects. The origin rejects Storage
queries, validates the shared 32-character lowercase hex `X-Shadow-Access`
on API and Theatre requests and strips it before proxying. Only the API
receives the installation's `X-Shadow-Token`. Anonymous GETs are limited to
health, theme and the pinned guide bundle. Never inject credentials at the
edge. Keep request capture, logging, caching and preview URLs disabled.

[Cloudflare request limits](https://developers.cloudflare.com/workers/platform/limits/#request-and-response-limits)
can cause a 413 before the request reaches the Worker. Allow for multipart
overhead within the 100 MB Free/Pro limit even though the engine accepts
larger files. Workers VPC is in beta.

## Prepare a release

Use the approved public hostname, an authenticated Wrangler CLI, Python 3
and an SSH alias with a verified host key for the rootless server owner.
Set `WRANGLER_JS` to the absolute path of the installed Wrangler JS entry
point. Run the following in a fresh shell from the integrated mobile checkout.
Use only the already provisioned pair of resources. Stop on any mismatch.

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
Wrangler cache, installation token, access key or tunnel credential. Keep
shell tracing off. Use a fresh release directory for each change.

## Activate

First deploy the [restricted origin](../gateway/README.md#restricted-origin-for-public-https)
with its access key on the internal bridge. Confirm the origin is the only
member on first activation and has no published ports. Verify `shado` is
still unused on first deployment, or belongs to this project on update.
Record any previous Worker version. Stop if a new route, subscription or
other project change is proposed.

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
verify the production hostname, binding, logging and preview settings in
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
- To restore a trusted release, use the recorded Worker version with
  `node "$WRANGLER_JS" rollback "$VERSION_ID" --config wrangler.local.json`.
  Check the binding and route settings separately. For a connector rollback
  select the previous release from `~/shado-edge/deployments` and run
  `bash start.sh "$TOKEN_ID"` there with a still-valid file ID.
- If a tunnel credential leaks, rotate it in Cloudflare, disconnect old
  connectors and stage a new file before recreating this connector. Rotate
  the mobile access key independently at the origin.

After activation the owner can check anonymous health and guide GETs,
403 on absent or wrong access for both API and Theatre, rejection of a
missing installation token with correct access, and successful library,
upload, Theatre and range playback over cellular. Unlisted paths and
Storage writes should fail. Check the existing LAN gateway separately.
