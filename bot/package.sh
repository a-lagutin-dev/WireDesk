#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
dest="$PWD/dist/WireDesk-Bot-0.1.zip"
mkdir -p dist
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/WireDesk-Bot"
cp bot/{agent.py,bot.py,test_bot.py,install.sh,wiredesk-bot.service,README.md} register.py test_register.py LICENSE "$tmp/WireDesk-Bot/"
cd "$tmp"
chmod 755 WireDesk-Bot WireDesk-Bot/{agent.py,install.sh}
chmod 644 WireDesk-Bot/{README.md,LICENSE,register.py,bot.py,test_*.py,wiredesk-bot.service}
(cd WireDesk-Bot && python3 -B -m unittest && bash -n install.sh)
zip -q -X package.zip WireDesk-Bot/*
mv package.zip "$dest"
