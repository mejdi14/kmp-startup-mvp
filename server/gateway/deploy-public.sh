#!/bin/bash
# Run only in a physical origin release directory on the rootless Docker host.
set -euo pipefail
umask 077
root=$HOME/shadow-public-origin
release=${PWD##*/}
[[ "$release" =~ ^[0-9a-f]{40}$ && $(pwd -P) == "$root/releases/$release" ]]
[[ $(stat -c '%u:%a' "$root") == "$(id -u):700" ]]
action=${1:?pass issue or a key ID}

if [[ "$action" == issue ]]; then
    mkdir -p "$root/keys"
    key=$(mktemp "$root/keys/key-XXXXXXXX")
    openssl rand -hex 16 > "$key"
    chmod 440 "$key"
    printf 'KEY_ID=%s\n' "${key##*/}"
    exit 0
fi

export KEY_ID=$action
[[ "$KEY_ID" =~ ^key-[A-Za-z0-9]{8}$ ]]
key=$root/keys/$KEY_ID
[[ -f "$key" && ! -L "$key" && $(stat -c '%u:%a' "$key") == "$(id -u):440" ]]
[[ $(docker info --format '{{json .SecurityOptions}}') == *rootless* ]]
[[ $(docker network inspect --format '{{.Driver}}:{{.Internal}}' shadow-public-ingress) == bridge:true ]]
origin=shadow-public-origin
if docker container inspect "$origin" >/dev/null 2>&1; then
    [[ $(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$origin") == "$origin" ]]
fi

chmod 644 nginx.conf public.conf start-public.sh
compose=(docker compose -p "$origin" -f compose.public.yaml)
"${compose[@]}" config -q
"${compose[@]}" run --rm --no-deps --pull never "$origin" -t
# File-backed secrets require a fresh mount and a fresh NGINX master on rotation.
"${compose[@]}" up -d --force-recreate --no-deps --no-build --pull never "$origin"
docker inspect --format '{{.State.Status}} {{.RestartCount}} {{json .HostConfig.PortBindings}}' "$origin"
[[ $(docker inspect --format '{{.State.Running}}:{{len .HostConfig.PortBindings}}' "$origin") == true:0 ]]
printf '%s %s\n' "$release" "$KEY_ID" >> "$root/deployments"
