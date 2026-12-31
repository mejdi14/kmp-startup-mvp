#!/bin/bash
# Run only in a physical origin release directory on the rootless Docker host.
set -euo pipefail
umask 077
root=$HOME/shadow-public-origin
release=${PWD##*/}
[[ "$release" =~ ^[0-9a-f]{40}$ && $(pwd -P) == "$root/releases/$release" ]]
[[ $(stat -c '%u:%a' "$root") == "$(id -u):700" ]]
if [[ $# != 1 || ${1:-} != token-only ]]; then
    echo "Usage: bash deploy-public.sh token-only" >&2
    exit 1
fi

[[ $(docker info --format '{{json .SecurityOptions}}') == *rootless* ]]
ingress=shadow-public-ingress
[[ $(docker network inspect --format '{{.Driver}}:{{.Internal}}' "$ingress") == bridge:true ]]
origin=shadow-public-origin
members=$(docker network inspect --format '{{range .Containers}}{{println .Name}}{{end}}' "$ingress" | sed '/^$/d' | LC_ALL=C sort)
[[ -z "$members" || "$members" == "$origin" || "$members" == shado-edge || "$members" == $'shado-edge\nshadow-public-origin' ]]
if docker container inspect "$origin" >/dev/null 2>&1; then
    [[ $(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$origin") == "$origin" ]]
fi

chmod 644 nginx.conf public.conf
compose=(docker compose -p "$origin" -f compose.public.yaml)
"${compose[@]}" config -q
"${compose[@]}" run --rm --no-deps --pull never "$origin" -t
# Replace any previous container and its secret mount. Leave rollback files intact.
"${compose[@]}" up -d --force-recreate --no-deps --no-build --pull never "$origin"
docker inspect --format '{{.State.Status}} {{.RestartCount}} {{json .HostConfig.PortBindings}}' "$origin"
[[ $(docker inspect --format '{{.State.Running}}:{{len .HostConfig.PortBindings}}' "$origin") == true:0 ]]
printf '%s token-only\n' "$release" >> "$root/deployments"
