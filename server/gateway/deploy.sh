#!/bin/bash
# Run in a physical release directory with a leaf ID from issue.sh.
set -euo pipefail
umask 077
root=$HOME/shadow-gateway
release=${PWD##*/}
[[ "$release" =~ ^[0-9a-f]{40}$ && $(pwd -P) == "$root/releases/$release" ]]
export LEAF=${1:?pass the leaf ID}
[[ "$LEAF" =~ ^[0-9]{8}-[A-Za-z0-9]{8}$ ]]
[[ $(docker info --format '{{json .SecurityOptions}}') == *rootless* ]]
if docker container inspect shadow-gateway >/dev/null 2>&1; then
    [[ $(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' shadow-gateway) == shadow-gateway ]]
fi
openssl verify -purpose sslserver -verify_ip 192.168.1.212 -CAfile "$root/authority/ca.pem" \
    "$root/leaves/$LEAF/server.pem"
chmod 644 nginx.conf private.conf
docker compose config -q
docker compose run --rm --no-deps --pull never gateway -t
docker compose up -d --no-deps --no-build --pull never gateway
docker inspect --format '{{.State.Status}} {{.RestartCount}} {{json .NetworkSettings.Ports}}' shadow-gateway
[[ $(docker inspect --format '{{.State.Running}}' shadow-gateway) == true ]]
printf '%s %s\n' "$release" "$LEAF" >> "$root/deployments"
