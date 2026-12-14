#!/usr/bin/env bash
# =============================================================================
# wings-heal.sh - Pterodactyl Wings installer + self-healer
#
#   sudo bash wings-heal.sh             install/repair everything + enable auto-heal watchdog
#   sudo bash wings-heal.sh heal        one repair pass (what the watchdog runs)
#   sudo bash wings-heal.sh status      health report only
#   sudo bash wings-heal.sh uninstall   remove watchdog (Wings + servers are untouched)
#
# Run this ON THE NODE server (not on the panel server, unless they are the same).
# Safe: never deletes server data (/var/lib/pterodactyl) or docker volumes.
# =============================================================================
set -uo pipefail

SELF_PATH="/usr/local/sbin/wings-heal"
CONFIG="/etc/pterodactyl/config.yml"
WINGS_BIN="/usr/local/bin/wings"
UNIT="/etc/systemd/system/wings.service"
LOG_FILE="/var/log/wings-heal.log"
LOCK_FILE="/run/wings-heal.lock"
MAX_ATTEMPTS=5
HEAL_INTERVAL="${HEAL_INTERVAL:-300}"   # seconds between watchdog checks (AxionHost: 5 minutes)
QUIET=0
HINTS=()

# ----------------------------------------------------------------- logging ---
_log() {
  local lvl="$1"; shift
  local line="[$(date '+%F %T')] [$lvl] $*"
  echo "$line" >> "$LOG_FILE" 2>/dev/null
  if [[ $QUIET -eq 1 && $lvl != ERROR ]]; then return 0; fi
  echo "$line"
}
info() { _log INFO "$@"; }
ok()   { _log OK "$@"; }
warn() { _log WARN "$@"; }
err()  { _log ERROR "$@"; }

need_root() { [[ $EUID -eq 0 ]] || { echo "Run as root: sudo bash $0 $*"; exit 1; }; }

# ------------------------------------------------------------ small helpers ---
pkg_install() {
  if command -v apt-get >/dev/null 2>&1; then DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"
  elif command -v dnf >/dev/null 2>&1; then dnf install -y "$@"
  elif command -v yum >/dev/null 2>&1; then yum install -y "$@"
  else return 1; fi
}

get_arch() {
  case "$(uname -m)" in
    x86_64|amd64) echo amd64 ;;
    aarch64|arm64) echo arm64 ;;
    *) err "Unsupported CPU architecture: $(uname -m)"; return 1 ;;
  esac
}

cfg_port()      { awk '/^api:/{a=1;next} /^[a-z]/{a=0} a&&/^[ ]+port:/{print $2;exit}' "$CONFIG" 2>/dev/null; }
cfg_ssl()       { awk '/^api:/{a=1;next} /^[a-z]/{a=0} a&&/ssl:/{s=1;next} a&&s&&/enabled:/{print $2;exit}' "$CONFIG" 2>/dev/null; }
cfg_sftp_port() { grep -m1 -E '^[[:space:]]+bind_port:' "$CONFIG" 2>/dev/null | awk '{print $2}'; }
cfg_cert()      { grep -m1 -E '^[[:space:]]+cert:' "$CONFIG" 2>/dev/null | awk '{print $2}'; }
cfg_key()       { grep -m1 -E '^[[:space:]]+key:' "$CONFIG" 2>/dev/null | awk '{print $2}'; }
cfg_remote()    { grep -m1 '^remote:' "$CONFIG" 2>/dev/null | sed -E "s/^remote:[[:space:]]*['\"]?([^'\"]*)['\"]?.*/\1/"; }

wings_api_up() {
  local port scheme code
  port=$(cfg_port); port=${port:-8080}
  scheme=http; [[ $(cfg_ssl) == "true" ]] && scheme=https
  code=$(curl -sk -m 5 -o /dev/null -w '%{http_code}' "$scheme://127.0.0.1:$port/" 2>/dev/null)
  [[ -n $code && $code != "000" ]]
}

is_healthy() {
  systemctl is-active --quiet docker && docker info >/dev/null 2>&1 \
    && systemctl is-active --quiet wings && wings_api_up
}

# ------------------------------------------------------------ ensure steps ---
ensure_tools() {
  command -v curl >/dev/null 2>&1 || pkg_install curl ca-certificates || { err "Cannot install curl"; return 1; }
  command -v ss   >/dev/null 2>&1 || pkg_install iproute2 2>/dev/null || pkg_install iproute 2>/dev/null || warn "ss not available"
  command -v openssl >/dev/null 2>&1 || pkg_install openssl 2>/dev/null || true
  return 0
}

ensure_modules() {
  modprobe overlay 2>/dev/null; modprobe br_netfilter 2>/dev/null
  printf 'overlay\nbr_netfilter\n' > /etc/modules-load.d/pterodactyl.conf 2>/dev/null
  return 0
}

ensure_time() {
  timedatectl set-ntp true >/dev/null 2>&1
  if [[ $(timedatectl show -p NTPSynchronized --value 2>/dev/null) != "yes" ]]; then
    warn "Clock not synced - restarting time service"
    systemctl restart systemd-timesyncd 2>/dev/null || systemctl restart chronyd 2>/dev/null \
      || systemctl restart chrony 2>/dev/null || true
  fi
  return 0
}

ensure_disk() {
  local force="${1:-}" m p cleaned=0
  for m in / /var/lib/pterodactyl; do
    [[ -d $m ]] || continue
    p=$(df --output=pcent "$m" 2>/dev/null | tail -1 | tr -dc '0-9')
    if [[ -n $p && ( $p -ge 95 || -n $force ) ]]; then
      warn "$m is ${p}% full - cleaning journals, apt cache, unused docker images"
      journalctl --vacuum-size=200M >/dev/null 2>&1
      command -v apt-get >/dev/null 2>&1 && apt-get clean >/dev/null 2>&1
      docker image prune -f >/dev/null 2>&1
      docker builder prune -f >/dev/null 2>&1
      cleaned=1
    fi
  done
  for m in / /var/lib/pterodactyl; do
    [[ -d $m ]] || continue
    p=$(df --output=pcent "$m" 2>/dev/null | tail -1 | tr -dc '0-9')
    if [[ -n $p && $p -ge 98 ]]; then
      err "$m still ${p}% full after cleanup"
      HINTS+=("Disk is full. Delete old backups/servers or upgrade the disk, then run: sudo wings-heal heal")
      return 1
    fi
  done
  [[ $cleaned -eq 1 ]] && ok "Disk cleanup done"
  return 0
}

ensure_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    info "Docker missing - installing"
    curl -fsSL https://get.docker.com | sh || { err "Docker install failed"; HINTS+=("Docker install failed - check internet/DNS on this server"); return 1; }
  fi
  systemctl enable docker >/dev/null 2>&1
  if ! systemctl is-active --quiet docker; then
    warn "Docker not running - starting it"
    systemctl reset-failed docker 2>/dev/null
    systemctl start docker 2>/dev/null; sleep 3
  fi
  if ! docker info >/dev/null 2>&1; then
    warn "Docker daemon unresponsive - restarting"
    ensure_modules; systemctl restart docker 2>/dev/null; sleep 5
  fi
  if docker info >/dev/null 2>&1; then ok "Docker healthy"; return 0; fi
  err "Docker still unhealthy. Last logs:"
  journalctl -u docker -n 10 --no-pager 2>/dev/null | sed 's/^/    /'
  HINTS+=("Docker will not start. Check: journalctl -u docker -n 50  (often a kernel/virtualization limit on OpenVZ/LXC VPS)")
  return 1
}

install_wings_binary() {
  local arch url tmp
  arch=$(get_arch) || return 1
  url="https://github.com/pterodactyl/wings/releases/latest/download/wings_linux_${arch}"
  tmp=$(mktemp)
  info "Downloading Wings ($arch)"
  if ! curl -fL --retry 3 --connect-timeout 15 -o "$tmp" "$url"; then
    err "Wings download failed"; rm -f "$tmp"
    HINTS+=("Cannot download Wings from GitHub - check server internet/DNS")
    return 1
  fi
  if [[ $(stat -c%s "$tmp") -lt 5000000 ]]; then
    err "Downloaded Wings file looks invalid"; rm -f "$tmp"; return 1
  fi
  systemctl stop wings 2>/dev/null
  install -m 0755 "$tmp" "$WINGS_BIN"; rm -f "$tmp"
  ok "Wings binary installed"
}

ensure_wings_binary() {
  if [[ -x $WINGS_BIN ]] && "$WINGS_BIN" --version >/dev/null 2>&1; then ok "Wings binary OK"; return 0; fi
  warn "Wings binary missing or broken"
  install_wings_binary
}

ensure_dirs() {
  mkdir -p /etc/pterodactyl /var/lib/pterodactyl/{volumes,archives,backups} /var/log/pterodactyl /tmp/pterodactyl
  return 0
}

ensure_config() {
  if [[ ! -s $CONFIG ]]; then
    err "$CONFIG is missing/empty - Wings cannot start without it"
    HINTS+=("Panel -> Admin -> Nodes -> your node -> Configuration tab -> 'Generate Token' -> paste that auto-deploy command here, then run: sudo wings-heal heal")
    return 1
  fi
  chmod 600 "$CONFIG" 2>/dev/null
  local k
  for k in uuid token_id token remote; do
    if ! grep -q "^${k}:" "$CONFIG"; then
      err "config.yml is missing required key '$k' (corrupted/incomplete)"
      HINTS+=("config.yml is broken. Backup it (cp $CONFIG $CONFIG.bak) and re-run the auto-deploy command from Panel -> Node -> Configuration")
      return 1
    fi
  done
  ok "config.yml present"

  local remote host
  remote=$(cfg_remote); host=$(echo "$remote" | sed -E 's#^[a-z]+://##; s#[:/].*##')
  if [[ -n $host ]] && ! getent hosts "$host" >/dev/null 2>&1; then
    warn "DNS cannot resolve panel host '$host'"
    if [[ -f /etc/resolv.conf && ! -L /etc/resolv.conf ]]; then
      grep -q '1.1.1.1' /etc/resolv.conf || echo 'nameserver 1.1.1.1' >> /etc/resolv.conf
      info "Added 1.1.1.1 to resolv.conf as fallback DNS"
    fi
  fi
  if [[ -n $remote ]]; then
    local code; code=$(curl -sk -m 10 -o /dev/null -w '%{http_code}' "$remote" 2>/dev/null)
    if [[ -z $code || $code == "000" ]]; then
      warn "Panel $remote not reachable from this node"
      HINTS+=("Node cannot reach the panel URL ($remote). Check panel is online, firewall, DNS, SSL.")
    fi
  fi
  return 0
}

ensure_ssl() {
  [[ $(cfg_ssl) == "true" ]] || return 0
  local cert key; cert=$(cfg_cert); key=$(cfg_key)
  if [[ ! -s $cert || ! -s $key ]]; then
    warn "SSL enabled but cert/key file missing ($cert)"
    command -v certbot >/dev/null 2>&1 && certbot renew -q 2>/dev/null
  fi
  if [[ ! -s $cert || ! -s $key ]]; then
    err "SSL certificate files not found"
    HINTS+=("SSL cert missing: $cert. Issue one: certbot certonly --standalone -d <node-fqdn>  (port 80 must be free)")
    return 1
  fi
  if command -v openssl >/dev/null 2>&1 && ! openssl x509 -checkend 0 -noout -in "$cert" >/dev/null 2>&1; then
    warn "SSL certificate expired - trying renew"
    command -v certbot >/dev/null 2>&1 && certbot renew -q 2>/dev/null
    if ! openssl x509 -checkend 0 -noout -in "$cert" >/dev/null 2>&1; then
      err "SSL certificate still expired"
      HINTS+=("Renew certificate: certbot renew --force-renewal")
      return 1
    fi
  fi
  ok "SSL certificate valid"
}

ensure_firewall() {
  local api sftp; api=$(cfg_port); api=${api:-8080}; sftp=$(cfg_sftp_port); sftp=${sftp:-2022}
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw allow "$api"/tcp >/dev/null 2>&1; ufw allow "$sftp"/tcp >/dev/null 2>&1
    ok "ufw: ports $api and $sftp allowed"
  fi
  return 0
}

ensure_service() {
  local tmp; tmp=$(mktemp)
  cat > "$tmp" <<'EOF'
[Unit]
Description=Pterodactyl Wings Daemon
After=docker.service network-online.target
Wants=network-online.target
Requires=docker.service
PartOf=docker.service
StartLimitIntervalSec=0

[Service]
User=root
WorkingDirectory=/etc/pterodactyl
LimitNOFILE=65536
ExecStart=/usr/local/bin/wings
Restart=always
RestartSec=5s

[Install]
WantedBy=multi-user.target
EOF
  if ! cmp -s "$tmp" "$UNIT"; then
    install -m 0644 "$tmp" "$UNIT"; systemctl daemon-reload
    ok "wings.service written (auto-restart enabled)"
  fi
  rm -f "$tmp"
  systemctl enable wings >/dev/null 2>&1
}

# -------------------------------------------------------- failure handling ---
free_ports() {
  local p owner
  for p in "$(cfg_port)" "$(cfg_sftp_port)"; do
    [[ -z $p ]] && continue
    owner=$(ss -H -ltnp "sport = :$p" 2>/dev/null | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | head -1)
    [[ -z $owner ]] && continue
    if [[ $owner == "wings" ]]; then
      if ! systemctl is-active --quiet wings; then
        warn "Stale wings process holding :$p - killing it"
        pkill -9 -x wings; sleep 1
      fi
    else
      err "Port $p is used by '$owner'"
      HINTS+=("Port $p is occupied by '$owner'. Stop it (systemctl stop $owner) or change the Wings port in Panel node settings + config.yml")
    fi
  done
}

auto_fix_from_logs() {
  local logs; logs=$(journalctl -u wings -n 80 --no-pager 2>/dev/null | tr '[:upper:]' '[:lower:]')
  [[ -z $logs ]] && return 0
  grep -q 'address already in use' <<<"$logs" && { warn "Detected: port conflict"; free_ports; }
  grep -q 'no space left' <<<"$logs" && { warn "Detected: disk full"; ensure_disk force; }
  if grep -qE 'x509|certificate (has expired|is not yet valid)' <<<"$logs"; then
    warn "Detected: certificate/time problem"; ensure_time; ensure_ssl
  fi
  if grep -qE 'cannot connect to the docker daemon|docker\.sock' <<<"$logs"; then
    warn "Detected: docker socket problem"; systemctl restart docker; sleep 5
  fi
  if grep -qE 'iptables|br_netfilter|network .*(already exists|not found)|overlay' <<<"$logs"; then
    warn "Detected: docker network problem"; ensure_modules; docker network prune -f >/dev/null 2>&1
    systemctl restart docker; sleep 5
  fi
  if grep -qE 'exec format error|illegal instruction|segmentation fault' <<<"$logs"; then
    warn "Detected: broken binary"; install_wings_binary
  fi
  if grep -qE '401|403|unauthorized|invalid token|forbidden' <<<"$logs"; then
    err "Panel rejected this node's token"
    HINTS+=("Token mismatch: Panel -> Node -> Configuration -> Generate Token -> run the new auto-deploy command, then: sudo wings-heal heal")
  fi
  if grep -qE 'yaml|unmarshal' <<<"$logs"; then
    err "config.yml cannot be parsed"
    HINTS+=("config.yml is invalid YAML. Re-run auto-deploy command from the panel (backup first).")
  fi
  return 0
}

start_wings() {
  systemctl daemon-reload
  systemctl reset-failed wings 2>/dev/null
  systemctl restart wings 2>/dev/null
  local i
  for i in $(seq 1 30); do
    if systemctl is-active --quiet wings && wings_api_up; then return 0; fi
    sleep 1
  done
  return 1
}

# ------------------------------------------------------------------- modes ---
preflight() {
  ensure_tools || return 1
  ensure_modules
  ensure_time
  ensure_dirs
  ensure_docker || return 1
  ensure_disk || true
  ensure_wings_binary || return 1
  ensure_config || return 1
  ensure_ssl || true
  ensure_firewall
  ensure_service
  return 0
}

print_hints() {
  [[ ${#HINTS[@]} -eq 0 ]] && return 0
  echo; echo "=== ACTION NEEDED (cannot be auto-fixed) ==="
  local h; for h in "${HINTS[@]}"; do echo " * $h"; done
}

heal() {
  if [[ ${1:-} != "force" ]] && is_healthy; then ok "Node healthy - nothing to do"; return 0; fi
  warn "Node unhealthy - starting repair"
  if ! preflight; then
    err "Preflight failed - Wings cannot be started yet"; print_hints; return 1
  fi
  local attempt
  for attempt in $(seq 1 $MAX_ATTEMPTS); do
    info "Start attempt $attempt/$MAX_ATTEMPTS"
    free_ports
    if start_wings; then ok "Wings is running and API is answering - node is HEALTHY"; return 0; fi
    err "Attempt $attempt failed. Last Wings logs:"
    journalctl -u wings -n 15 --no-pager 2>/dev/null | sed 's/^/    /'
    auto_fix_from_logs
    case $attempt in
      2) warn "Escalation: restarting Docker"; systemctl restart docker; sleep 5 ;;
      3) warn "Escalation: reinstalling Wings binary"; install_wings_binary ;;
      4) warn "Escalation: pruning docker networks + resync time"; docker network prune -f >/dev/null 2>&1; ensure_time; systemctl daemon-reexec ;;
    esac
    sleep $((attempt * 3))
  done
  err "Could not heal node after $MAX_ATTEMPTS attempts. Log: $LOG_FILE"
  print_hints
  return 1
}

status() {
  echo "docker : $(systemctl is-active docker 2>/dev/null)"
  echo "wings  : $(systemctl is-active wings 2>/dev/null)"
  echo "api    : $(wings_api_up && echo responding || echo NOT responding) (port $(cfg_port || echo 8080))"
  echo "disk / : $(df --output=pcent / | tail -1 | tr -d ' ')"
  echo "clock  : NTP synced = $(timedatectl show -p NTPSynchronized --value 2>/dev/null)"
  echo "watchdog timer: $(systemctl is-active wings-heal.timer 2>/dev/null)"
  echo; echo "--- last wings logs ---"
  journalctl -u wings -n 15 --no-pager 2>/dev/null
}

install_watchdog() {
  if [[ -f $0 && $(readlink -f "$0") != "$SELF_PATH" ]]; then
    install -m 0755 "$(readlink -f "$0")" "$SELF_PATH"
  elif [[ ! -x $SELF_PATH ]]; then
    err "Run this from a saved file (bash wings-heal.sh), not via a pipe, so the watchdog can be installed"
    return 1
  fi
  cat > /etc/systemd/system/wings-heal.service <<EOF
[Unit]
Description=Wings self-heal health check
After=docker.service

[Service]
Type=oneshot
ExecStart=$SELF_PATH heal --quiet
EOF
  cat > /etc/systemd/system/wings-heal.timer <<EOF
[Unit]
Description=Run Wings health check every ${HEAL_INTERVAL}s

[Timer]
OnBootSec=30
OnUnitActiveSec=${HEAL_INTERVAL}
AccuracySec=5s

[Install]
WantedBy=timers.target
EOF
  cat > /etc/logrotate.d/wings-heal <<EOF
$LOG_FILE {
  weekly
  rotate 4
  compress
  missingok
  notifempty
}
EOF
  systemctl daemon-reload
  systemctl enable --now wings-heal.timer >/dev/null 2>&1
  ok "Watchdog enabled: health check every ${HEAL_INTERVAL}s + on boot (auto-heals if node goes off)"
}

uninstall() {
  systemctl disable --now wings-heal.timer 2>/dev/null
  rm -f /etc/systemd/system/wings-heal.{service,timer} "$SELF_PATH" /etc/logrotate.d/wings-heal
  systemctl daemon-reload
  ok "Watchdog removed (Wings and server data untouched)"
}

# -------------------------------------------------------------------- main ---
CMD="${1:-install}"
[[ " $* " == *" --quiet "* ]] && QUIET=1
need_root "$@"
touch "$LOG_FILE" 2>/dev/null

if command -v flock >/dev/null 2>&1; then
  exec 9>"$LOCK_FILE"
  flock -n 9 || { echo "Another wings-heal run is in progress."; exit 0; }
fi

case "$CMD" in
  install)
    rc=0
    heal force || rc=$?
    install_watchdog || true
    echo; status
    print_hints
    exit $rc ;;
  heal)      heal; exit $? ;;
  status)    status ;;
  uninstall) uninstall ;;
  *) echo "Usage: sudo bash $0 [install|heal|status|uninstall]"; exit 1 ;;
esac
