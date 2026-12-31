#!/bin/bash
# Called in ~/shadow-engine/releases/<commit> by release.sh.
set -euo pipefail
release=$1
[[ "$release" =~ ^[0-9a-f]{40}$ && "$PWD" == "$HOME/shadow-engine/releases/$release" ]]
[[ $(docker info --format '{{json .SecurityOptions}}') == *rootless* ]]
[[ $(docker info --format '{{.CgroupVersion}} {{.CgroupDriver}}') == '2 systemd' ]]
if docker container inspect shadow-engine >/dev/null 2>&1; then
    [[ $(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' shadow-engine) == shadow-engine ]]
fi
sed "s/:COMMIT$/:$release/" compose.yaml > release.yaml
docker compose -f release.yaml config -q
docker build --tag "shadow-engine:$release" .
docker compose -f release.yaml up -d --no-build --pull never engine
docker inspect --format '{{.State.Status}} {{.Image}} {{json .NetworkSettings.Ports}}' shadow-engine
ln -sfn "releases/$release" ../../current
