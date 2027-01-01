#!/usr/bin/env bash
# MorphyOS - setup.
# Run as root INSIDE ITS OWN CONTAINER (never on the Proxmox host):
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/setup.sh)"
# Afterwards, type:  morphyos
set -uo pipefail

REPO="MorphyDK/morphyos"
APP=/opt/morphyos
STATE=/var/lib/morphyos

G='\033[1;32m'; C='\033[1;36m'; Y='\033[1;33m'; R='\033[1;31m'; B='\033[1m'; D='\033[2m'; N='\033[0m'
step(){ echo -e "\n${C}==>${N} ${B}$*${N}"; }
ok(){   echo -e "   ${G}✓${N} $*"; }
warn(){ echo -e "   ${Y}!${N} $*"; }
err(){  echo -e "   ${R}✗${N} $*"; }
say(){  echo -e "   $*"; }
ask(){  local a; read -rp "$(echo -e "   ${C}?${N} $1${2:+ ${D}[$2]${N}}: ")" a; echo "${a:-${2:-}}"; }
secret(){ local a; read -rsp "$(echo -e "   ${C}?${N} $1 ${D}(hidden while you paste)${N}: ")" a; echo "$a"; }
yesno(){ local a; read -rp "$(echo -e "   ${C}?${N} $1 ${D}(y/N)${N}: ")" a; [[ "${a,,}" == y* ]]; }
pause(){ read -rp "$(echo -e "\n   ${D}Press Enter to go back to the menu${N}")" _; }

[[ $EUID -eq 0 ]] || { err "Run as root"; exit 1; }
if command -v pveversion >/dev/null 2>&1 || command -v pct >/dev/null 2>&1; then
  err "This is the Proxmox host. MorphyOS must have its own container. Nothing was changed."; exit 1
fi
if [[ -d /opt/homelab-dashboard ]]; then
  err "This container already runs the Homelab Dashboard. Make a new container for MorphyOS. Nothing was changed."; exit 1
fi

installed(){ [[ -f "$APP/server.py" ]]; }
need(){ installed || { err "Install MorphyOS first (choose 1)"; return 1; }; }
# Everything with settings runs as the user 'morphyos', never as root
mos(){ runuser -u morphyos -- env HOME="$STATE" python3 "$APP/server.py" "$@"; }
address(){ hostname -I | awk '{print $1}'; }
restart(){ systemctl restart morphyos; }

unit(){
  cat > /etc/systemd/system/morphyos.service <<EOF
[Unit]
Description=MorphyOS
After=network-online.target
Wants=network-online.target

[Service]
User=morphyos
Group=morphyos
Environment=HOME=$STATE
WorkingDirectory=$STATE
ExecStart=/usr/bin/python3 $APP/server.py
Restart=always
RestartSec=3
UMask=0077
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$STATE
RestrictNamespaces=true
LockPersonality=true
RestrictRealtime=true
RestrictSUIDSGID=true
SystemCallArchitectures=native
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK

[Install]
WantedBy=multi-user.target
EOF
  # Update from the web page: MorphyOS itself may not touch its own program. It leaves a note, and this part,
  # which belongs to root, then runs the same update as choice 1 in the menu. The note says nothing but "please".
  cat > /etc/systemd/system/morphyos-update.service <<EOF
[Unit]
Description=MorphyOS - update

[Service]
Type=oneshot
ExecStartPre=/bin/rm -f $STATE/update-request
ExecStart=$APP/setup.sh --update
StandardOutput=truncate:/var/log/morphyos-update.log
StandardError=inherit
EOF
  cat > /etc/systemd/system/morphyos-update.path <<EOF
[Unit]
Description=MorphyOS - update asked for from the web page

[Path]
PathExists=$STATE/update-request

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable morphyos >/dev/null 2>&1
  systemctl enable --now morphyos-update.path >/dev/null 2>&1
}

healthy(){
  local _ port
  port="$(python3 -c 'import json,sys; print(int(json.load(open(sys.argv[1])).get("https_port") or 443))' "$STATE/config.json" 2>/dev/null || echo 443)"
  for _ in $(seq 1 20); do
    sleep 1
    curl -fsk --max-time 3 "https://127.0.0.1:$port/ping" >/dev/null 2>&1 && return 0
  done
  return 1
}

# ------------------------------------------------------------------ 1) install or update

do_install(){
  step "Packages"
  local miss=()
  command -v python3 >/dev/null || miss+=(python3)
  command -v openssl >/dev/null || miss+=(openssl)
  command -v curl >/dev/null || miss+=(curl)
  command -v ssh >/dev/null || miss+=(openssh-client)
  [[ -f /etc/ssl/certs/ca-certificates.crt ]] || miss+=(ca-certificates)
  if ((${#miss[@]})); then
    say "${D}Installing ${miss[*]}…${N}"
    DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${miss[@]}" >/dev/null 2>&1 \
      || { err "Could not install ${miss[*]}"; return 1; }
  fi
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { err "MorphyOS needs Debian 12 or newer"; return 1; }
  ok "ready"

  step "Get MorphyOS"
  local tmp; tmp="$(mktemp -d)"
  if ! curl -fsSL --max-time 120 "https://codeload.github.com/$REPO/tar.gz/refs/heads/main" -o "$tmp/m.tar.gz"; then
    err "Could not download from github.com/$REPO"; rm -rf "$tmp"; return 1
  fi
  mkdir "$tmp/x"; tar xzf "$tmp/m.tar.gz" -C "$tmp/x" --strip-components=1 --no-same-owner || { err "The download is damaged. Try again"; rm -rf "$tmp"; return 1; }
  # The new version knows best how it wants to be installed, so its own setup does the rest. Files can then
  # move around on GitHub without anybody getting stuck on an old version.
  [[ -f "$tmp/x/setup.sh" ]] && bash -n "$tmp/x/setup.sh" || { err "The download is incomplete. Try again"; rm -rf "$tmp"; return 1; }
  local rc; AUTO="${AUTO:-}" bash "$tmp/x/setup.sh" --from "$tmp/x"; rc=$?
  rm -rf "$tmp"; return $rc
}

# The second half, run by the new version from the folder it was downloaded to
do_files(){
  local x="$1" new f
  for f in VERSION setup.sh app/{server,sources,updates,shell,screen,backup,twofa,phone}.py app/changes.json app/web/{index,welcome}.html app/web/{fonts,lib,pictures,wallpapers}; do
    [[ -e "$x/$f" ]] || { err "The download is incomplete ($f is missing)"; return 1; }
  done
  python3 -m py_compile "$x"/app/*.py || { err "The download is damaged. Try again"; return 1; }
  ok "version $(cat "$x/VERSION")"

  step "Install"
  id morphyos >/dev/null 2>&1 || useradd --system --home-dir "$STATE" --no-create-home --shell /usr/sbin/nologin morphyos
  install -d -m 0700 -o morphyos -g morphyos "$STATE"
  new="$APP.new"; rm -rf "$new"; install -d -m 0755 "$new"
  cp -r "$x"/app/. "$x/VERSION" "$x/setup.sh" "$new/"     # only what it needs to run. The rest is for GitHub
  rm -rf "$new/__pycache__"
  chown -R root:root "$new"; chmod -R u=rwX,go=rX "$new"; chmod 0755 "$new/setup.sh"
  rm -rf "$APP.old"; [[ -d "$APP" ]] && mv "$APP" "$APP.old"
  mv "$new" "$APP"
  ln -sfn "$APP/setup.sh" /usr/local/bin/morphyos
  local was=/etc/systemd/system/morphyos.service; rm -f "$was.old"; [[ -f "$was" ]] && cp -p "$was" "$was.old"
  unit; restart
  if healthy; then
    ok "MorphyOS is running"; rm -f "$was.old"
  elif [[ -d "$APP.old" ]]; then
    err "The new version did not start. Going back to the one you had"
    rm -rf "$APP"; mv "$APP.old" "$APP"; [[ -f "$was.old" ]] && mv "$was.old" "$was" && systemctl daemon-reload; restart; return 1
  else
    err "It did not start. See why with:  journalctl -u morphyos -n 30"; return 1
  fi

  [[ -z "${AUTO:-}" ]] || return 0
  if ! mos --show | grep -q "Password *saved"; then
    step "Whose desktop is it?"
    ask "Name on the lock screen" "Home" | mos --name
    do_password
  fi
  echo -e "\n   ${G}${B}Done!${N} Open ${C}http://$(address)${N} on your computer or phone."
  mos --show | grep -q "https://" || say "Log in there, and MorphyOS shows you how to connect Proxmox."
  say "${D}You can do everything from the MorphyOS menu in the browser. If you get locked out, type ${N}${C}morphyos${N}${D} here.${N}"
}

# ------------------------------------------------------------------ 2) Proxmox

do_pve(){
  need || return 1
  step "Connect Proxmox Host (read only)"
  cat <<EOF

   $(echo -e "${B}Make a key that can only look.${N} Do this in the Proxmox web page. Nothing is installed on Proxmox.")

   1. Datacenter → Permissions → API Tokens → Add
        User            $(echo -e "${C}root@pam${N}")
        Token ID        $(echo -e "${C}morphyos${N}")
        Privilege Separation must be $(echo -e "${B}on${N}")
      Press Add and copy the $(echo -e "${B}Secret${N}"). It is shown only once.

   2. Datacenter → Permissions → Add → API Token Permission
        Path            $(echo -e "${C}/${N}")
        API Token       $(echo -e "${C}root@pam!morphyos${N}")
        Role            $(echo -e "${C}PVEAuditor${N}")
        Propagate must be $(echo -e "${B}on${N}")

EOF
  local a t s out
  a="$(ask "Address of Proxmox, e.g. 192.168.1.10")"; [[ -n "$a" ]] || return 0
  t="$(ask "Token ID" "root@pam!morphyos")"
  s="$(secret "Secret")"; echo
  if out="$(printf '%s\n%s\n%s\n' "$a" "$t" "$s" | mos --pve 2>&1)"; then ok "$out"; restart; else err "$out"; say "Nothing was saved. Choose 2 to try again."; fi
}

# ------------------------------------------------------------------ 3) backup server

do_pbs(){
  need || return 1
  step "Connect Proxmox Backup Server (read only)"
  cat <<EOF

   In the web page of Proxmox Backup Server:

   1. Configuration → Access Control → API Token → Add
        User $(echo -e "${C}root@pam${N}")   Token Name $(echo -e "${C}morphyos${N}")
      Copy the $(echo -e "${B}Secret${N}"). It is shown only once.

   2. Configuration → Access Control → Permissions → Add → API Token Permission
        Path $(echo -e "${C}/${N}")   API Token $(echo -e "${C}root@pam!morphyos${N}")   Role $(echo -e "${C}Audit${N}")

EOF
  local a t s out
  a="$(ask "Address of the backup server")"; [[ -n "$a" ]] || return 0
  t="$(ask "Token ID" "root@pam!morphyos")"
  s="$(secret "Secret")"; echo
  say "${D}Counting the backups, this can take a minute…${N}"
  if out="$(printf '%s\n%s\n%s\n' "$a" "$t" "$s" | mos --pbs 2>&1)"; then ok "$out"; restart; else err "$out"; say "Nothing was saved."; fi
}

# ------------------------------------------------------------------ 4) UPS, 5) NAS

do_ups(){
  need || return 1
  step "Connect a UPS via SNMP (through its network card)"
  local a c out
  a="$(ask "Address of the UPS")"; [[ -n "$a" ]] || return 0
  c="$(ask "SNMP community" "public")"
  if out="$(printf '%s\n%s\n' "$a" "$c" | mos --ups 2>&1)"; then ok "$out"; restart; else err "$out"; say "Nothing was saved."; fi
}

do_nas(){
  need || return 1
  step "Connect a NAS via SNMP"
  say "${D}On a Synology: Control Panel → Terminal & SNMP → SNMP → Enable SNMPv1, SNMPv2c service${N}"
  local a n c w p out
  a="$(ask "Address of the NAS")"; [[ -n "$a" ]] || return 0
  n="$(ask "What do you call it" "NAS")"
  c="$(ask "SNMP community" "public")"
  if yesno "Is it always on? (then you are told if it stops answering)"; then w=yes; else w=no; fi
  p="$(ask "Port of its secure web page (Enter = find it)")"
  if out="$(printf '%s\n%s\n%s\n%s\n%s\n' "$a" "$n" "$c" "$w" "$p" | mos --nas 2>&1)"; then ok "$out"; restart; else err "$out"; say "Nothing was saved."; fi
}

# ------------------------------------------------------------------ 6) Plex

do_plex(){
  need || return 1
  step "Connect your Plex Media Server (who is watching)"
  command -v ssh >/dev/null || { err "The program ssh is missing. Choose 1 (Update) first"; return 1; }
  local a key out
  a="$(ask "Address of the machine Plex runs on")"; [[ -n "$a" ]] || return 0
  key="$(mos --plex-key)" || { err "Could not make a key"; return 1; }
  cat <<EOF

   $(echo -e "${B}Log in to the Plex machine as root${N} and paste this line there. It is one long line:")

$(echo -e "${G}")bash -c "\$(curl -fsSL https://raw.githubusercontent.com/$REPO/main/machines/plex.sh)" _ $(address) '$key'$(echo -e "${N}")

   It adds one small script that answers "what is playing", and a key that can run
   that script and nothing else, only from this address. Plex is not changed or restarted.

EOF
  read -rp "$(echo -e "   ${D}Press Enter here when it says Done over there${N}")" _
  if out="$(printf '%s\n' "$a" | mos --plex 2>&1)"; then ok "$out"; restart; else err "$out"; say "Nothing was saved."; fi
}

# ------------------------------------------------------------------ 7) password, 8) status, 9) disconnect

do_password(){
  need || return 1
  step "Choose a password for MorphyOS"
  say "${D}At least 10 characters. Everyone who is logged in must log in again.${N}"
  local a b
  while true; do
    a="$(secret "New password")"; echo
    [[ ${#a} -ge 10 ]] || { warn "Too short"; continue; }
    b="$(secret "Once more")"; echo
    [[ "$a" == "$b" ]] || { warn "They are not the same"; continue; }
    printf '%s\n' "$a" | mos --password >/dev/null && ok "Saved" || err "Could not save it"
    return 0
  done
}

do_two(){
  need || return 1
  step "Turn off two-factor login"
  say "Use this if you lost your phone and your backup codes. After it, your password is enough to log in."
  say "${D}You can turn it on again in MorphyOS, under Name and password.${N}"
  echo
  yesno "Turn it off now?" || { say "Nothing was changed."; return 0; }
  local out; if out="$(mos --two-off 2>&1)"; then ok "$out"; restart; else err "$out"; fi
}

do_status(){
  need || return 1
  step "Status"
  if systemctl is-active --quiet morphyos; then ok "MorphyOS $(cat "$APP/VERSION") is running on http://$(address)"; else err "MorphyOS is not running. See why with:  journalctl -u morphyos -n 30"; fi
  mos --show
}

do_remove(){
  need || return 1
  step "Disconnect a service"
  mos --show
  local w; w="$(ask "Type ups, pbs, plex or the name of a NAS (Enter = nothing)")"
  [[ -n "$w" ]] || return 0
  mos --remove "$w" >/dev/null && ok "$w is no longer connected" && restart
}

# ------------------------------------------------------------------ menu

if [[ "${1:-}" == "--from" ]]; then [[ -f "${2:-}/VERSION" ]] || exit 1; do_files "$2"; exit $?; fi
if [[ "${1:-}" == "--update" ]]; then AUTO=1; installed || exit 1; do_install; exit $?; fi
# updated from a version that could not update from the web page yet: add that part now
installed && [[ ! -f /etc/systemd/system/morphyos-update.path ]] && unit

if ! installed; then
  clear 2>/dev/null || true
  echo -e "\n  ${C}${B}MorphyOS${N}  ${D}first time setup${N}\n"
  say "This installs MorphyOS in this container ${D}($(hostname), $(address))${N}."
  say "It only looks at your machines, until you turn on updates for them yourself."
  echo
  yesno "Install MorphyOS now?" || { say "Nothing was changed."; exit 0; }
  do_install; exit $?
fi

while true; do
  clear
  echo -e "\n  ${C}${B}MorphyOS${N}  ${D}$(cat "$APP/VERSION") on $(hostname)${N}"
  echo -e "  ${D}────────────────────────────────${N}"
  echo -e "  ${G}1${N}  Update MorphyOS"
  echo -e "  ${G}2${N}  Connect Proxmox Host"
  echo -e "  ${G}3${N}  Connect Proxmox Backup Server"
  echo -e "  ${G}4${N}  Connect a UPS via SNMP"
  echo -e "  ${G}5${N}  Connect a NAS via SNMP"
  echo -e "  ${G}6${N}  Connect your Plex Media Server"
  echo -e "  ${G}7${N}  Change password"
  echo -e "  ${G}8${N}  Show status"
  echo -e "  ${G}9${N}  Disconnect a service"
  echo -e "  ${G}0${N}  Lost your phone? Turn off two-factor login"
  echo -e "  ${Y}q${N}  Quit\n"
  read -rp "$(echo -e "  ${C}Choose${N}: ")" pick || exit 0
  case "$pick" in
    0) do_two; pause ;;
    1) do_install; pause; [[ -x "$APP/setup.sh" ]] && exec "$APP/setup.sh" ;;
    2) do_pve; pause ;;
    3) do_pbs; pause ;;
    4) do_ups; pause ;;
    5) do_nas; pause ;;
    6) do_plex; pause ;;
    7) do_password; pause ;;
    8) do_status; pause ;;
    9) do_remove; pause ;;
    q|Q) exit 0 ;;
  esac
done
