#!/bin/zsh
set -eu
cd "${0:A:h}/.."
if [[ ! -d .private/v2/dist/Pulse.app ]]; then
    echo "Build Pulse once with mac_app/Build.command. See mac_app/README.md."
    exit 1
fi
exec /usr/bin/open .private/v2/dist/Pulse.app
