#!/usr/bin/env bash
# MorphyOS - lets you log in to this machine from the terminal in MorphyOS with your terminal key.
# MorphyOS shows you the exact line to paste: type 'key' in its terminal. It is the same line for every machine.
#
# It adds one key to /root/.ssh/authorized_keys. The key only works from MorphyOS' address, and it is locked with
# words that only you know. MorphyOS asks for them every time and never saves them.
# Remove it again:  bash shell.sh --remove
set -uo pipefail
AK=/root/.ssh/authorized_keys
MARK="morphyos-terminal"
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
if [[ "${1:-}" == "--remove" ]]; then drop; ok "Removed. The terminal key no longer works on $(hostname)"; exit 0; fi
FROM="${1:-}"; KEY="${2:-}"
[[ "$FROM" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || die "The line is not complete. Copy it again from MorphyOS"
[[ "$KEY" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]{60,80}\ morphyos-terminal$ ]] || die "The line is not complete. Copy it again from MorphyOS"
command -v pveversion >/dev/null 2>&1 && die "This is the Proxmox host. The terminal in MorphyOS is only for your machines. Nothing was changed"
if ! command -v sshd >/dev/null 2>&1 && [[ ! -x /usr/sbin/sshd ]]; then
  command -v apt-get >/dev/null 2>&1 || die "Install an SSH server first. Nothing was changed"
  echo "   Installing openssh-server…"
  DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server >/dev/null || die "Could not install openssh-server"
fi
systemctl enable --now ssh >/dev/null 2>&1 || true
[[ "$(/usr/sbin/sshd -T 2>/dev/null | awk '/^permitrootlogin/{print $2}')" != no ]] || die "SSH does not allow root here. Set PermitRootLogin prohibit-password, restart ssh and try again. Nothing was changed"
install -d -m 0700 /root/.ssh; touch "$AK"; chmod 0600 "$AK"
drop
[[ -s "$AK" && -n "$(tail -c1 "$AK")" ]] && echo >> "$AK"
echo "from=\"$FROM\",no-port-forwarding,no-agent-forwarding,no-X11-forwarding $KEY" >> "$AK"
ok "You can log in to $(hostname) from the terminal in MorphyOS"
echo -e "\n   Done. Take the next machine, or go back to MorphyOS.\n"
