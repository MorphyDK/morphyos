#!/usr/bin/env bash
# MorphyOS - lets MorphyOS update this machine. Run as root on each machine you want to update from the desktop.
# MorphyOS shows you the exact line to paste, under Updates in its menu. The line is the same for every machine.
#
# What it does here:
#   * puts one script in /usr/local/sbin/morphyos-update. It knows nine words and nothing else:
#     hello, check and count (how many updates are waiting), run (apt upgrade: never removes a package, respects
#     apt-mark hold, and leaves Plex alone while somebody watches), reboot, and selfupdate (a newer version of this
#     script, always from github.com/MorphyDK/morphyos), tidy (apt autoremove: old kernels and libraries that nothing
#     needs any more, never without your yes), and remove and removeall (cleans up after MorphyOS: deletes
#     this script and its key, and with removeall also your terminal key. Other keys are never touched)
#   * adds one key to /root/.ssh/authorized_keys. It can only run that script, and only from MorphyOS' address
# Remove it again:  bash update.sh --remove
set -uo pipefail
SCRIPT=/usr/local/sbin/morphyos-update
AK=/root/.ssh/authorized_keys
MARK="morphyos-update"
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
  drop; rm -f "$SCRIPT"; ok "Removed. MorphyOS can no longer update $(hostname)"; exit 0
fi
if [[ "${1:-}" != "--refresh" ]]; then
  FROM="${1:-}"; KEY="${2:-}"
  [[ "$FROM" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || die "The line is not complete. Copy it again from MorphyOS"
  [[ "$KEY" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]{60,80}\ morphyos-update$ ]] || die "The line is not complete. Copy it again from MorphyOS"
  command -v pveversion >/dev/null 2>&1 && die "This is the Proxmox host. MorphyOS never updates that. Nothing was changed"
fi
command -v apt-get >/dev/null 2>&1 || die "Only Debian and Ubuntu can be updated this way. Nothing was changed"
command -v flock >/dev/null 2>&1 || die "The program flock is missing (package util-linux). Nothing was changed"

if [[ "${1:-}" != "--refresh" ]]; then
  if ! command -v sshd >/dev/null 2>&1 && [[ ! -x /usr/sbin/sshd ]]; then
    echo "   Installing openssh-server…"
    DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server >/dev/null || die "Could not install openssh-server"
  fi
  systemctl enable --now ssh >/dev/null 2>&1 || true
  [[ "$(/usr/sbin/sshd -T 2>/dev/null | awk '/^permitrootlogin/{print $2}')" != no ]] || die "SSH does not allow root here. Set PermitRootLogin prohibit-password, restart ssh and try again. Nothing was changed"
fi

cat > "$SCRIPT.new" <<'EOS'
#!/bin/sh
# Called only by MorphyOS' locked key. Anything it does not know is refused.
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
PLEX_URL=127.0.0.1:32400
plex_version() { dpkg-query -W -f='${db:Status-Abbrev} ${Version}\n' plexmediaserver 2>/dev/null | sed -n 's/^[a-z][iUFWt][^ ]* *//p'; }
plex_pid() {
  pid="$(systemctl show plexmediaserver -p MainPID --value 2>/dev/null)"
  [ "${pid:-0}" != 0 ] || pid="$(pidof 'Plex Media Server' 2>/dev/null | awk '{print $1}')"
  echo "${pid:-}"
}
plex_get() {
  # Asks Plex on this machine only. The token goes in through a pipe/private file, so it never shows up in "ps".
  for scheme in http https; do
    if command -v curl >/dev/null 2>&1; then
      printf 'header = "X-Plex-Token: %s"\n' "$PX_TOKEN" | curl -fsk -m 8 --noproxy '*' -K - "$scheme://$PLEX_URL$1" 2>/dev/null && return 0
    else
      cf="$(mktemp)"; printf 'header = X-Plex-Token: %s\n' "$PX_TOKEN" > "$cf"
      wget --config="$cf" --no-proxy --no-check-certificate -q -T 8 -t 1 -O - "$scheme://$PLEX_URL$1" 2>/dev/null; wrc=$?
      rm -f "$cf"; [ $wrc -eq 0 ] && return 0
    fi
  done
  return 1
}
plex_sessions() {
  # PX_N = number of streams right now, or "?" when Plex runs but does not answer. "?" counts as in use.
  PX_N="?"; PX_XML=""; PX_TOKEN=""
  ppid="$(plex_pid)"
  [ -n "$ppid" ] || { PX_N=0; return 0; }
  dir="$(tr '\0' '\n' 2>/dev/null < "/proc/$ppid/environ" | sed -n 's/^PLEX_MEDIA_SERVER_APPLICATION_SUPPORT_DIR=//p' | head -n 1)"
  prefs="${dir:-/var/lib/plexmediaserver/Library/Application Support}/Plex Media Server/Preferences.xml"
  # Plex's own token is read here, used here, and never sent anywhere
  PX_TOKEN="$(sed -n 's/.* PlexOnlineToken="\([A-Za-z0-9_.-]*\)".*/\1/p' "$prefs" 2>/dev/null | head -n 1)"
  PX_XML="$(plex_get /status/sessions | tr '\r\n' '  ')"
  n="$(printf '%s' "$PX_XML" | sed -n 's/.*<MediaContainer[^>]* size="\([0-9][0-9]*\)".*/\1/p')"
  [ -z "$n" ] || PX_N="$n"
}

extra() {
  # Only a simulation: what could go because nothing needs it any more (old kernels, unused libraries).
  # apt never lists the kernel that is running, or the newest one.
  apt-get -s autoremove 2>/dev/null | awk '/^Remv /{n++; if (n <= 60) l = l " " $2} END {printf "@@EXTRA %d%s\n", n+0, l}'
}

reboot_needed() {
  # Ubuntu leaves this file after an update that needs a reboot
  [ -f /var/run/reboot-required ] && return 0
  # Debian does not, so compare the running kernel with the newest one installed. Containers use the host's kernel.
  if command -v systemd-detect-virt >/dev/null 2>&1 && systemd-detect-virt -c -q 2>/dev/null; then return 1; fi
  grep -qa 'container=' /proc/1/environ 2>/dev/null && return 1
  run="$(uname -r)"
  newest="$(ls /boot/vmlinuz-* 2>/dev/null | sed 's|.*/vmlinuz-||' | sort -V | tail -n 1)"
  [ -n "$newest" ] && [ "$newest" != "$run" ]
}

case "${SSH_ORIGINAL_COMMAND:-}" in
  hello)
    echo "morphyos-update 4" ;;
  check)
    # Read-only: refreshes the package lists and COUNTS waiting updates. Installs nothing.
    exec 9>/run/homelab-dashboard-update.lock
    flock -n 9 || { echo "@@BUSY"; exit 75; }
    export DEBIAN_FRONTEND=noninteractive LC_ALL=C
    apt-get update -qq -o DPkg::Lock::Timeout=60 >/dev/null 2>&1 || true
    apt-get -s upgrade --with-new-pkgs 2>/dev/null | awk '/^Inst /{n++; if (tolower($0) ~ /security/) s++} END {printf "@@PENDING %d %d\n", n+0, s+0}'
    extra
    reboot_needed && echo "@@REBOOT"
    echo "@@UPTIME $(cut -d. -f1 /proc/uptime 2>/dev/null)"
    exit 0 ;;
  count)
    # Read-only and quick: counts waiting updates from the package lists already on the machine (no download).
    # Lets MorphyOS notice within minutes that the machine was updated by hand.
    exec 9>/run/homelab-dashboard-update.lock
    flock -n 9 || { echo "@@BUSY"; exit 75; }
    export LC_ALL=C
    apt-get -s upgrade --with-new-pkgs 2>/dev/null | awk '/^Inst /{n++; if (tolower($0) ~ /security/) s++} END {printf "@@PENDING %d %d\n", n+0, s+0}'
    extra
    reboot_needed && echo "@@REBOOT"
    echo "@@UPTIME $(cut -d. -f1 /proc/uptime 2>/dev/null)"
    exit 0 ;;
  run)
    exec 9>/run/homelab-dashboard-update.lock
    flock -n 9 || { echo "@@BUSY"; exit 75; }
    export DEBIAN_FRONTEND=noninteractive LC_ALL=C
    set -- -y -q -o DPkg::Lock::Timeout=180 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold
    apt-get update -q -o DPkg::Lock::Timeout=180; rc=$?
    pin=""; pv="$(plex_version)"
    if [ $rc -eq 0 ] && [ -n "$pv" ]; then
      # Plex lives here: download first, then look who is watching at the very last moment.
      # If anyone is, everything else is updated and Plex stays on its version until next time.
      apt-get "$@" --download-only upgrade --with-new-pkgs; rc=$?
      plex_sessions
      if [ "$PX_N" != 0 ]; then
        pin="$(mktemp)"
        { printf 'Package: plexmediaserver\nPin: version %s\nPin-Priority: 1001\n\n' "$pv"; cat /etc/apt/preferences 2>/dev/null; } > "$pin"
        chmod 644 "$pin"
        set -- "$@" -o "Dir::Etc::Preferences=$pin"
        # While people watch, no service may be restarted by the update (needrestart): Plex keeps running untouched
        export NEEDRESTART_SUSPEND=1 NEEDRESTART_MODE=l
        if apt-get "$@" -s upgrade --with-new-pkgs 2>/dev/null | grep -q '^Inst plexmediaserver '; then
          echo "Could not keep Plex out of the update while it is in use - nothing was installed"; rm -f "$pin"; exit 1
        fi
        echo "@@PLEXHELD $PX_N"
      fi
    fi
    [ $rc -ne 0 ] || { apt-get "$@" upgrade --with-new-pkgs; rc=$?; }
    [ -z "$pin" ] || rm -f "$pin"
    reboot_needed && echo "@@REBOOT"
    exit $rc ;;
  reboot)
    echo "@@REBOOTING"
    nohup setsid sh -c 'sleep 2; systemctl reboot || reboot' >/dev/null 2>&1 </dev/null &
    exit 0 ;;
  selfupdate)
    tmp="$(mktemp)"; url=https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/update.sh
    if command -v curl >/dev/null 2>&1; then curl -fsSL -m 60 "$url" -o "$tmp"; else wget -q -T 60 -O "$tmp" "$url"; fi || { rm -f "$tmp"; echo "Download failed"; exit 4; }
    head -n 1 "$tmp" | grep -q bash && grep -q "morphyos-update" "$tmp" && bash -n "$tmp" || { rm -f "$tmp"; echo "Unexpected file"; exit 5; }
    bash "$tmp" --refresh; rc=$?; rm -f "$tmp"; exit $rc ;;
  tidy)
    # Only when you press Clean up. No --purge, so settings stay. Nothing is restarted.
    exec 9>/run/homelab-dashboard-update.lock
    flock -n 9 || { echo "@@BUSY"; exit 75; }
    export DEBIAN_FRONTEND=noninteractive LC_ALL=C
    apt-get -y -q -o DPkg::Lock::Timeout=180 autoremove; rc=$?
    [ $rc -ne 0 ] || echo "@@TIDY"
    exit $rc ;;
  remove|removeall)
    # Cleans up after MorphyOS. Only lines that end in MorphyOS' own names are taken out, everything else stays.
    exec 9>/run/homelab-dashboard-update.lock
    flock -n 9 || { echo "@@BUSY"; exit 75; }
    ak=/root/.ssh/authorized_keys; what='morphyos-update'
    [ "$SSH_ORIGINAL_COMMAND" = remove ] || what='morphyos-(update|terminal)'
    if [ -f "$ak" ]; then
      ak="$(readlink -f "$ak")"; new="$(mktemp "$ak.XXXXXX")" || { echo "Could not write"; exit 6; }
      grep -vE "ssh-ed25519 [A-Za-z0-9+/=]+ $what\$" "$ak" > "$new"
      # grep says 1 when nothing is left, which is fine. Anything above that is a real error: change nothing
      [ $? -le 1 ] && chmod 600 "$new" && mv -f "$new" "$ak" || { rm -f "$new"; echo "Could not write"; exit 6; }
    fi
    rm -f /usr/local/sbin/morphyos-update
    echo "@@REMOVED"; exit 0 ;;
  *)
    echo "Refused" >&2; exit 2 ;;
esac
EOS
sh -n "$SCRIPT.new" || die "The script is damaged. Nothing was changed"
chown root:root "$SCRIPT.new" && chmod 0755 "$SCRIPT.new" && mv -f "$SCRIPT.new" "$SCRIPT" || die "Could not write $SCRIPT"
ok "$SCRIPT"
[[ "${1:-}" != "--refresh" ]] || exit 0
install -d -m 0700 /root/.ssh; touch "$AK"; chmod 0600 "$AK"
drop
[[ -s "$AK" && -n "$(tail -c1 "$AK")" ]] && echo >> "$AK"
echo "command=\"$SCRIPT\",from=\"$FROM\",restrict $KEY" >> "$AK"
ok "MorphyOS at $FROM may run that script, and nothing else"
echo -e "\n   Done: $(hostname) is ready. Take the next machine, or go back to MorphyOS.\n"
