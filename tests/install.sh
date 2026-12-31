#!/usr/bin/env bash
# Installs MorphyOS on a throwaway computer, the way you do it, and updates it from the version before.
# Never run this on a computer you use: it installs a service and makes a password that everybody knows.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true ]] || { echo "This is only for the test computers of GitHub"; exit 1; }
new="$(cd "$(dirname "$0")/.." && pwd)" old="${1:-}"
note(){ echo "✅ $1"; echo "- ✅ $1" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"; }
fail(){ echo "❌ $1"; echo "- ❌ $1" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"; systemctl --no-pager status morphyos || true; journalctl -u morphyos -n 40 --no-pager || true; exit 1; }
login(){ curl -sk --max-time 20 -o /dev/null -w '%{http_code}' -H 'X-Requested-With: morphyos' -d '{"password":"only-for-the-tests"}' https://127.0.0.1/api/login; }
put(){ AUTO=1 bash "$1/setup.sh" --from "$1" || fail "$2"; }

if [[ -n "$old" && -f "$old/setup.sh" ]]; then
  put "$old" "The version before could not be installed"
  echo only-for-the-tests | runuser -u morphyos -- env HOME=/var/lib/morphyos python3 /opt/morphyos/server.py --password
  put "$new" "The update did not work"
  note "Updated from $(cat "$old/VERSION") to $(cat "$new/VERSION")"
else
  put "$new" "It could not be installed"
  echo only-for-the-tests | runuser -u morphyos -- env HOME=/var/lib/morphyos python3 /opt/morphyos/server.py --password
  note "Installed on an empty computer"
fi
[[ "$(cat /opt/morphyos/VERSION)" == "$(cat "$new/VERSION")" ]] || fail "The wrong version is installed"
systemctl is-active --quiet morphyos || fail "It does not run"
[[ "$(ps -o user= -p "$(systemctl show -p MainPID --value morphyos)")" == morphyos ]] || fail "It runs as the wrong user"
note "It runs, and not as root"
[[ "$(login)" == 200 ]] || fail "You can't log in"
note "You can log in with the password from before"
[[ -z "$(find /var/lib/morphyos -perm /077 ! -type l)" ]] || fail "Others can read the settings"
note "Nobody else on the machine can read the settings"
systemctl restart morphyos; for _ in {1..30}; do [[ "$(login)" == 200 ]] && break; sleep 1; done
[[ "$(login)" == 200 ]] || fail "It did not come back after a restart"
note "It comes back after a restart"
