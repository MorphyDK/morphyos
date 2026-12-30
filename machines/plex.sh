#!/usr/bin/env bash
# MorphyOS - lets MorphyOS see who is watching Plex. Run as root on the machine where Plex runs.
# MorphyOS shows you the exact line to paste: type 'morphyos' in its container and choose Connect your Plex Media Server.
#
# What it does here:
#   * puts one small script in /usr/local/sbin/morphyos-plex. It asks Plex what is playing, and nothing else
#   * adds one key to /root/.ssh/authorized_keys. The key can only run that script, and only from MorphyOS' address
# Plex's own password (its token) is read and used here, and never leaves this machine.
# Remove it again:  bash plex.sh --remove
set -uo pipefail
SCRIPT=/usr/local/sbin/morphyos-plex
AK=/root/.ssh/authorized_keys
MARK="morphyos-plex"
ok(){ echo -e "   \033[1;32m✓\033[0m $*"; }
die(){ echo -e "   \033[1;31m✗\033[0m $*"; exit 1; }

[[ $EUID -eq 0 ]] || die "Run as root"
# Takes our own line out of the list of keys. The new list is written beside the old one and only then put in its
# place, so your other keys are safe even if the disk is full.
drop(){
  [[ -s "$AK" ]] || return 0
  local ak new; ak="$(readlink -f "$AK")"; new="$(mktemp "$ak.XXXXXX")" || die "Could not write in /root/.ssh. Is the disk full? Nothing was changed"
  grep -vE "ssh-ed25519 [A-Za-z0-9+/=]+ $MARK\$" "$ak" > "$new"
  # as many lines as there should be? Only then does it take the place of the old one
  [[ "$(grep -c '' "$new")" == "$(grep -cvE "ssh-ed25519 [A-Za-z0-9+/=]+ $MARK\$" "$ak")" ]] && chmod 600 "$new" && mv -f "$new" "$ak" || { rm -f "$new"; die "Could not write in /root/.ssh. Is the disk full? Nothing was changed"; }
}

if [[ "${1:-}" == "--remove" ]]; then
  drop; rm -f "$SCRIPT"; ok "Removed. MorphyOS can no longer see who is watching"; exit 0
fi

FROM="${1:-}"; KEY="${2:-}"
[[ "$FROM" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || die "The line is not complete. Copy it again from MorphyOS"
[[ "$KEY" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]{60,80}\ morphyos-plex$ ]] || die "The line is not complete. Copy it again from MorphyOS"
command -v pct >/dev/null 2>&1 && die "This is the Proxmox host. Run it on the machine where Plex runs. Nothing was changed"
systemctl cat plexmediaserver >/dev/null 2>&1 || pidof "Plex Media Server" >/dev/null 2>&1 || die "Plex Media Server was not found on this machine. Nothing was changed"
command -v curl >/dev/null 2>&1 || command -v wget >/dev/null 2>&1 || die "curl is missing. Run:  apt install -y curl"
if ! command -v sshd >/dev/null 2>&1 && [[ ! -x /usr/sbin/sshd ]]; then
  echo "   Installing openssh-server…"
  DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server >/dev/null || die "Could not install openssh-server"
  systemctl enable --now ssh >/dev/null 2>&1 || true
fi
[[ "$(/usr/sbin/sshd -T 2>/dev/null | awk '/^permitrootlogin/{print $2}')" != no ]] || die "SSH does not allow root here. Set PermitRootLogin prohibit-password, restart ssh and try again. Nothing was changed"

cat > "$SCRIPT.new" <<'EOS'
#!/bin/sh
# MorphyOS: prints what Plex is playing right now. It takes no orders: whatever is asked for, this is the answer.
set -u
PATH=/usr/sbin:/usr/bin:/sbin:/bin
echo "MORPHYOS-PLEX 1"
pid="$(systemctl show plexmediaserver -p MainPID --value 2>/dev/null)"
[ "${pid:-0}" != 0 ] || pid="$(pidof 'Plex Media Server' 2>/dev/null | awk '{print $1}')"
[ -n "${pid:-}" ] || { echo STOPPED; exit 0; }
dir="$(tr '\0' '\n' 2>/dev/null < "/proc/$pid/environ" | sed -n 's/^PLEX_MEDIA_SERVER_APPLICATION_SUPPORT_DIR=//p' | head -n 1)"
prefs="${dir:-/var/lib/plexmediaserver/Library/Application Support}/Plex Media Server/Preferences.xml"
token="$(sed -n 's/.* PlexOnlineToken="\([A-Za-z0-9_.-]*\)".*/\1/p' "$prefs" 2>/dev/null | head -n 1)"
for s in http https; do                      # the token goes in through a pipe or a private file, never on the command line
  if command -v curl >/dev/null 2>&1; then
    x="$(printf 'header = "X-Plex-Token: %s"\n' "$token" | curl -fsk -m 8 --noproxy '*' -K - "$s://127.0.0.1:32400/status/sessions" 2>/dev/null)"
  else
    f="$(mktemp)"; printf 'header = X-Plex-Token: %s\n' "$token" > "$f"
    x="$(wget --config="$f" --no-proxy --no-check-certificate -q -T 8 -t 1 -O - "$s://127.0.0.1:32400/status/sessions" 2>/dev/null)"; rm -f "$f"
  fi
  [ -z "$x" ] || { echo PLAYING; printf '%s\n' "$x"; exit 0; }
done
echo NOANSWER
EOS
chown root:root "$SCRIPT.new" && chmod 0755 "$SCRIPT.new" && mv -f "$SCRIPT.new" "$SCRIPT" || die "Could not write $SCRIPT"
ok "$SCRIPT"
install -d -m 0700 /root/.ssh; touch "$AK"; chmod 0600 "$AK"
drop
[[ -s "$AK" && -n "$(tail -c1 "$AK")" ]] && echo >> "$AK"
echo "command=\"$SCRIPT\",from=\"$FROM\",restrict $KEY" >> "$AK"
ok "MorphyOS at $FROM may run that script, and nothing else"
echo -e "\n   Done. Go back to MorphyOS and press Enter.\n"
