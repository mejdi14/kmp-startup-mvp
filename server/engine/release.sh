#!/bin/bash
# Stream an explicit, tracked subset from the two repositories to an empty build context.
set -euo pipefail
cd "$(dirname "$0")"
desktop=$1
host=$2
revision=f707753c0a72298ba36914ffdde89828ad6f71d8
release=$(git rev-parse --verify HEAD)
context=$(mktemp -d)
trap 'rm -rf "$context"' EXIT
mkdir "$context/desktop"
git -C "$desktop" archive "$revision" -- \
    app.py mac/{cmudict.dict,CMUDICT-LICENSE.txt} static/theme.css \
    static/practice/{CREDITS.md,catalog.json,en-bus.wav,en-coffee.wav,en-directions.wav,en-report.wav,en-speaking.wav,en-tokyo.wav,fr-boston.wav,fr-french.wav,fr-news.wav,fr-report.wav,fr-table.wav,fr-waiting.wav} \
    web/dist/{guide.html,guide.js,practice-smile.glb,practice-smile.jpg,three-LICENSE.txt} \
    web/dist/assets/{practiceSmile-D5cfxstq.js,three.module-CwpmOSEJ.js,smileMouth-Cho5Xy1u.js,smileSpeech-CkAJ6Lj2.js,practiceSpeech-dBMr_TNh.js,preload-helper-C6FXZGv_.js,smileTongue-BSsInQj9.png,smileGlitter-Dm-jhh26.png} \
    | tar -xf - -C "$context/desktop"
git -C ../.. archive "$release:server/engine" -- Dockerfile requirements.txt models.py prepare.py service.py worker.py media.py decode.py fetch.py compose.yaml deploy.sh \
    | tar -xf - -C "$context"
COPYFILE_DISABLE=1 tar -C "$context" -cf - . | ssh -o BatchMode=yes "$host" \
    "set -eu; umask 077; mkdir -p ~/shadow-engine; cd ~/shadow-engine; mkdir -p state releases/$release; cd releases/$release; umask 022; tar -xf -; bash deploy.sh $release"
