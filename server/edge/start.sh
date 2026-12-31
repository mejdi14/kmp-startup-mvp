#!/bin/bash
# Run only from a reviewed connector release on the rootless host.
set -euo pipefail
umask 077
root=$HOME/shado-edge
release=${PWD##*/}
[[ "$release" =~ ^[0-9a-f]{40}$ && $(pwd -P) == "$root/releases/$release" ]]
[[ $(stat -c '%u:%a' "$root") == "$(id -u):700" ]]
export TOKEN_ID=${1:?pass the tunnel token file ID}
[[ "$TOKEN_ID" =~ ^token-[A-Za-z0-9]{8}$ ]]
file=$root/tokens/$TOKEN_ID
[[ ! -L "$root/tokens" && -f "$file" && -s "$file" && ! -L "$file" ]]
[[ $(stat -c '%u:%g:%a' "$file") == "$(id -u):$(id -g):440" ]]
[[ $(docker info --format '{{json .SecurityOptions}}') == *rootless* ]]

ingress=shadow-public-ingress
[[ $(docker network inspect --format '{{.Driver}}:{{.Internal}}' "$ingress") == bridge:true ]]
# Docker may append a blank line after the last name. Drop it before sorting.
members=$(docker network inspect --format '{{range .Containers}}{{println .Name}}{{end}}' "$ingress" | sed '/^$/d' | LC_ALL=C sort)
[[ "$members" == shadow-public-origin || "$members" == $'shado-edge\nshadow-public-origin' ]]
[[ $(docker inspect --format '{{.State.Running}}:{{len .HostConfig.PortBindings}}' shadow-public-origin) == true:0 ]]

project=shado-edge
if docker container inspect "$project" >/dev/null 2>&1; then
    [[ $(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$project") == "$project" ]]
fi
if docker network inspect shado-edge_egress >/dev/null 2>&1; then
    [[ $(docker network inspect --format '{{index .Labels "com.docker.compose.project"}}' shado-edge_egress) == "$project" ]]
    peers=$(docker network inspect --format '{{range .Containers}}{{println .Name}}{{end}}' shado-edge_egress)
    [[ -z "$peers" || "$peers" == "$project" ]]
fi

compose=(docker compose -p "$project" -f compose.yaml)
"${compose[@]}" config -q
"${compose[@]}" up -d --force-recreate --no-deps --no-build --pull never connector
[[ $(docker inspect --format '{{.State.Running}}:{{len .HostConfig.PortBindings}}' "$project") == true:0 ]]
printf '%s %s\n' "$release" "$TOKEN_ID" >> "$root/deployments"
