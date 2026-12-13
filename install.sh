#!/usr/bin/env bash
# ╔══════════════════════════════════════════════════════════╗
# ║  AVM — Legacy Cloud VPS Manager • Installer & Control    ║
# ║  Made by Peter Parker                                    ║
# ╚══════════════════════════════════════════════════════════╝
#
#   ./install.sh                       guided install (token, IDs, logo…)
#   ./install.sh set <key> <value>     change one config value
#   ./install.sh logo <url>            set the logo      (direct image link)
#   ./install.sh banner <url>          set the banner    (direct image link)
#   ./install.sh show                  print config (token hidden)
#   ./install.sh service               install + start the 24/7 systemd service
#   ./install.sh update <url>          download a new bot file, verify, swap, restart
#   ./install.sh status | start | stop | restart | logs | help
#
set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="$DIR/config.json"
VENV="$DIR/venv"
SVC="axionhost-bot"
WORKLOG="$DIR/.install.log"
AUTHOR="Peter Parker"

# ───────────────────────── look & feel ─────────────────────────
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != "dumb" ]; then FANCY=1; else FANCY=0; fi
if [ "$FANCY" = 1 ]; then
  R=$'\e[0m'; B=$'\e[1m'; DIM=$'\e[2m'
  RED=$'\e[38;5;203m'; GRN=$'\e[38;5;84m'; YEL=$'\e[38;5;221m'; BLU=$'\e[38;5;75m'
  PUR=$'\e[38;5;141m'; PNK=$'\e[38;5;213m'; CYN=$'\e[38;5;87m'; WHT=$'\e[38;5;255m'; GRY=$'\e[38;5;245m'
  trap 'printf "\e[?25h"' EXIT
  trap 'printf "\e[?25h\n"; exit 130' INT TERM
else
  R=''; B=''; DIM=''; RED=''; GRN=''; YEL=''; BLU=''; PUR=''; PNK=''; CYN=''; WHT=''; GRY=''
fi
FRAMES=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏)

hide_cursor() { [ "$FANCY" = 1 ] && printf '\e[?25l'; return 0; }
show_cursor() { [ "$FANCY" = 1 ] && printf '\e[?25h'; return 0; }
nap() { [ "$FANCY" = 1 ] && sleep "$1"; return 0; }

ok()   { printf ' %s✔%s %s\n' "$GRN" "$R" "$*"; }
info() { printf ' %s➜%s %s\n' "$CYN" "$R" "$*"; }
warn() { printf ' %s⚠%s  %s%s%s\n' "$YEL" "$R" "$YEL" "$*" "$R"; }
bad()  { printf ' %s✘%s %s\n' "$RED" "$R" "$*"; }

die() {
  show_cursor
  printf '\n %s╭─ ERROR ─────────────────────────────╮%s\n' "$RED" "$R" >&2
  printf ' %s│%s %s%s%s\n' "$RED" "$R" "$WHT" "$*" "$R" >&2
  printf ' %s╰─────────────────────────────────────╯%s\n\n' "$RED" "$R" >&2
  exit 1
}

typewrite() {  # text [delay]
  local text="$1" d="${2:-0.012}" i
  if [ "$FANCY" != 1 ]; then printf '%s\n' "$text"; return; fi
  for ((i = 0; i < ${#text}; i++)); do printf '%s' "${text:$i:1}"; sleep "$d"; done
  printf '\n'
}

bar() {  # pct [width] → coloured bar string
  local pct=$1 w=${2:-24} f e i out=""
  [ "$pct" -gt 100 ] && pct=100
  f=$((pct * w / 100)); e=$((w - f))
  local cols=(213 177 141 105 75 81 87 84)
  for ((i = 0; i < f; i++)); do
    if [ "$FANCY" = 1 ]; then out+=$'\e[38;5;'"${cols[$((i * ${#cols[@]} / w))]}"'m█'; else out+='#'; fi
  done
  out+="${GRY}"
  for ((i = 0; i < e; i++)); do out+='░'; done
  printf '%s%s' "$out" "$R"
}

banner() {
  [ "$FANCY" = 1 ] && printf '\e[2J\e[H'
  printf '\n'
  printf '   %s╔═╗╦  ╦╔╦╗%s\n' $'\e[38;5;213m' "$R" | { [ "$FANCY" = 1 ] && cat || sed 's/\x1b\[[0-9;]*m//g'; }
  printf '   %s╠═╣╚╗╔╝║║║%s   %sLegacy Cloud VPS Manager%s\n' $'\e[38;5;177m' "$R" "$B$WHT" "$R" | { [ "$FANCY" = 1 ] && cat || sed 's/\x1b\[[0-9;]*m//g'; }
  printf '   %s╩ ╩ ╚╝ ╩ ╩%s   %sby Legacy Cloud%s\n' $'\e[38;5;141m' "$R" "$GRY" "$R" | { [ "$FANCY" = 1 ] && cat || sed 's/\x1b\[[0-9;]*m//g'; }
  printf '\n'
  printf ' %s╭────────────────────────────────────╮%s\n' "$PUR" "$R"
  printf ' %s│%s  %s⚡ Made by %s%s%s                  %s│%s\n' "$PUR" "$R" "$YEL" "$B$PNK" "$AUTHOR" "$R" "$PUR" "$R"
  printf ' %s╰────────────────────────────────────╯%s\n\n' "$PUR" "$R"
  nap 0.25
}

loading_intro() {  # quick animated bar for style
  [ "$FANCY" = 1 ] || return 0
  hide_cursor
  local p
  for p in 0 8 17 29 41 55 68 80 91 100; do
    printf '\r %s %s%3d%%%s %sstarting up…%s' "$(bar "$p" 26)" "$B" "$p" "$R" "$GRY" "$R"
    sleep 0.06
  done
  printf '\r\e[2K'
  show_cursor
}

step() {  # n total title
  local n=$1 t=$2; shift 2
  printf '\n %s[%s/%s]%s %s%s%s\n' "$PUR" "$n" "$t" "$R" "$B$WHT" "$*" "$R"
  printf ' %s  %s%s %s%d%%%s\n' "" "$(bar $(((n - 1) * 100 / t)) 20)" "$R" "$GRY" $(((n - 1) * 100 / t)) "$R"
}

run_step() {  # "label" cmd args…   (spinner; full output goes to .install.log)
  local label="$1"; shift
  local pid i=0 start=$SECONDS rc
  { echo; echo "### $label"; } >>"$WORKLOG" 2>/dev/null
  "$@" >>"$WORKLOG" 2>&1 &
  pid=$!
  if [ "$FANCY" = 1 ]; then
    hide_cursor
    while kill -0 "$pid" 2>/dev/null; do
      printf '\r\e[2K %s%s%s %s %s%ss%s' "$PNK" "${FRAMES[i % ${#FRAMES[@]}]}" "$R" "$label" "$GRY" "$((SECONDS - start))" "$R"
      i=$((i + 1)); sleep 0.08
    done
  else
    printf ' … %s\n' "$label"
  fi
  wait "$pid"; rc=$?
  if [ $rc -eq 0 ]; then
    [ "$FANCY" = 1 ] && printf '\r\e[2K'
    printf ' %s✔%s %s %s%ss%s\n' "$GRN" "$R" "$label" "$GRY" "$((SECONDS - start))" "$R"
  else
    [ "$FANCY" = 1 ] && printf '\r\e[2K'
    printf ' %s✘%s %s %s(failed, exit %s)%s\n' "$RED" "$R" "$label" "$RED" "$rc" "$R"
    printf '%s' "$DIM"; tail -n 8 "$WORKLOG" | sed 's/^/     /'; printf '%s' "$R"
  fi
  show_cursor
  return $rc
}

# ───────────────────────── helpers ─────────────────────────
find_bot() {
  if [ -f "$DIR/avm_bot.py" ]; then BOT="$DIR/avm_bot.py"
  elif [ -f "$DIR/axionhost_bot.py" ]; then BOT="$DIR/axionhost_bot.py"
  else die "Bot file not found. Put avm_bot.py (or axionhost_bot.py) next to install.sh."; fi
}

need_py() { command -v python3 >/dev/null 2>&1 || die "python3 not found — run: apt install -y python3 python3-venv python3-pip"; }

cfg_set() {  # key value
  need_py
  python3 - "$CFG" "$1" "$2" <<'PY'
import json, os, sys
path, key, value = sys.argv[1:4]
data = {}
if os.path.exists(path):
    with open(path) as f:
        data = json.load(f)
data[key] = value
with open(path, "w") as f:
    json.dump(data, f, indent=2)
os.chmod(path, 0o600)
PY
}

cfg_get() {  # key → value ('' if unset)
  [ -f "$CFG" ] || { echo ""; return; }
  python3 - "$CFG" "$1" <<'PY' 2>/dev/null
import json, sys
try:
    print(json.load(open(sys.argv[1])).get(sys.argv[2], "") or "")
except Exception:
    print("")
PY
}

check_url() {
  local url="$1"
  [[ "$url" =~ ^https?:// ]] || die "URL must start with http:// or https://"
  if [[ "$url" == *cdn.discordapp.com* || "$url" == *media.discordapp.net* ]]; then
    die "Discord CDN links expire in ~24h. Use a permanent link (GitHub raw URL), or attach the image to .setlogo inside Discord."
  fi
  command -v curl >/dev/null 2>&1 || die "curl not found — run: apt install -y curl"
  local ct
  ct=$(curl -sIL --max-time 15 -o /dev/null -w '%{http_code} %{content_type}' "$url") || die "Could not reach $url"
  [[ "$ct" == 200\ image/* ]] || die "URL is not a reachable image (got: $ct)"
}

mask() {  # hide most of a secret
  local v="$1"
  [ -z "$v" ] && { echo "not set"; return; }
  [ "${#v}" -le 8 ] && { echo "••••"; return; }
  echo "${v:0:4}••••••${v: -3}"
}

ask() {  # "Label" key [secret|digits] ["hint"]
  local label="$1" key="$2" mode="${3:-}" hint="${4:-}" cur val shown tries=0
  cur="$(cfg_get "$key")"
  if [ "$mode" = secret ]; then shown="$(mask "$cur")"; else shown="${cur:-}"; fi
  while :; do
    printf ' %s❯%s %s%s%s' "$PUR" "$R" "$B$WHT" "$label" "$R"
    [ -n "$hint" ] && printf ' %s(%s)%s' "$GRY" "$hint" "$R"
    [ -n "$shown" ] && printf ' %s[%s]%s' "$GRY" "$shown" "$R"
    printf '%s: ' ""
    if [ "$mode" = secret ]; then read -r -s val; echo; else read -r val; fi
    [ -z "$val" ] && return 0                       # Enter = keep current
    if [ "$mode" = digits ] && ! [[ "$val" =~ ^[0-9]{5,25}$ ]]; then
      tries=$((tries + 1))
      bad "That should be a numeric Discord ID."
      [ $tries -ge 3 ] && { warn "Skipped $label — set it later with: ./install.sh set $key <id>"; return 0; }
      continue
    fi
    cfg_set "$key" "$val"
    ok "$label saved"
    return 0
  done
}

setup_venv() {
  need_py
  if [ ! -d "$VENV" ]; then
    python3 -m venv "$VENV" || return 1
  fi
  "$VENV/bin/pip" install -q -r "$DIR/requirements.txt"
}

# ───────────────────────── commands ─────────────────────────
cmd_install() {
  banner
  loading_intro
  : >"$WORKLOG"

  step 1 4 "Checking your server"
  need_py
  ok "Python $(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
  find_bot
  ok "Bot file: $(basename "$BOT")"
  [ "$(id -u)" -eq 0 ] && ok "Running as root" || warn "Not root — the 24/7 service step needs sudo"
  if command -v lxc >/dev/null 2>&1; then ok "LXD found"; else warn "LXD not found — install it: snap install lxd && lxd init --auto"; fi
  nap 0.3

  step 2 4 "Preparing Python environment"
  run_step "Creating virtual environment" bash -c "[ -d '$VENV' ] || python3 -m venv '$VENV'" \
    || die "Could not create the virtualenv — run: apt install -y python3-venv"
  run_step "Installing dependencies (discord.py …)" "$VENV/bin/pip" install -q -r "$DIR/requirements.txt" \
    || die "pip install failed — see $WORKLOG"

  step 3 4 "Configuration"
  [ -f "$CFG" ] || echo '{}' >"$CFG"
  chmod 600 "$CFG"
  cfg_set brand_name "Legacy Cloud"
  printf ' %sPress Enter to keep a value shown in [brackets].%s\n\n' "$GRY" "$R"
  ask "Discord bot token" token secret
  ask "Your Discord user ID" main_admin_id digits "main admin"
  ask "Your server (guild) ID" guild_id digits
  ask "This node's public IP" server_ip
  ask "Node name" node_name "" "e.g. Node-1"
  local L B2
  printf ' %s❯%s %sLogo URL%s %s(direct image link, Enter to skip)%s: ' "$PUR" "$R" "$B$WHT" "$R" "$GRY" "$R"; read -r L
  if [ -n "$L" ]; then (check_url "$L") && cfg_set logo_url "$L" && ok "Logo saved" || warn "Logo skipped"; fi
  printf ' %s❯%s %sBanner URL%s %s(Enter to skip)%s: ' "$PUR" "$R" "$B$WHT" "$R" "$GRY" "$R"; read -r B2
  if [ -n "$B2" ]; then (check_url "$B2") && cfg_set banner_url "$B2" && ok "Banner saved" || warn "Banner skipped"; fi

  panel_setup

  step 4 4 "Finishing up"
  nap 0.3
  summary_box
}

# ───────────────────────── web panel (Cloudflare Tunnel + admin login) ─────────────────────────
valid_cf_token() {  # tunnel tokens are base64 JSON: they start with eyJ
  local t="$1"; t="${t##* }"
  [[ "$t" =~ ^eyJ[A-Za-z0-9_=-]{60,}$ ]]
}

set_admin_password() {  # asks twice, stores only a hash
  local p1 p2 hash tries=0
  while [ $tries -lt 4 ]; do
    printf ' %s❯%s %sAdmin password%s %s(10+ chars, upper+lower+digit)%s: ' "$PUR" "$R" "$B$WHT" "$R" "$GRY" "$R"; read -r -s p1; echo
    [ -z "$p1" ] && { warn "Skipped — set it later with: ./install.sh admin"; return 1; }
    printf ' %s❯%s %sRepeat password%s: ' "$PUR" "$R" "$B$WHT" "$R"; read -r -s p2; echo
    [ "$p1" = "$p2" ] || { bad "Passwords do not match."; tries=$((tries + 1)); continue; }
    if hash="$(printf '%s\n' "$p1" | python3 "$DIR/lc_web.py" hash 2>&1)"; then
      cfg_set web_admin_hash "$hash"; ok "Admin password saved (stored as a hash)"; return 0
    fi
    bad "$hash"; tries=$((tries + 1))
  done
  warn "Skipped — set it later with: ./install.sh admin"; return 1
}

cmd_admin() {  # ./install.sh admin  → set the web panel admin email + password
  need_py
  [ -f "$CFG" ] || echo '{}' >"$CFG"
  ask "Admin email (panel login)" web_admin_email "" "you@gmail.com"
  [ -n "$(cfg_get web_admin_email)" ] || die "An admin email is required."
  set_admin_password || die "No password set."
  info "Apply it with: ./install.sh restart"
}

panel_setup() {
  printf '\n %s── Web panel ──%s\n' "$B$PNK" "$R"
  printf ' %sRuns behind a Cloudflare Tunnel, so no ports are opened. Press Enter to skip anything.%s\n\n' "$GRY" "$R"
  ask "Panel domain" web_domain "" "e.g. panel.legacycloud.fun"
  local tok
  printf ' %s❯%s %sCloudflare tunnel token%s %s(starts with eyJ, Enter to skip)%s: ' "$PUR" "$R" "$B$WHT" "$R" "$GRY" "$R"; read -r -s tok; echo
  if [ -n "$tok" ]; then
    tok="${tok##* }"
    if valid_cf_token "$tok"; then cfg_set cf_tunnel_token "$tok"; ok "Tunnel token saved"
    else bad "That does not look like a tunnel token. Set it later: ./install.sh set cf_tunnel_token <token>"; fi
  fi
  ask "Admin email (panel login)" web_admin_email "" "you@gmail.com"
  if [ -n "$(cfg_get web_admin_email)" ]; then set_admin_password || true; fi
  ask "Discord app Client ID" discord_client_id digits "optional, for Sign in with Discord"
  [ -n "$(cfg_get discord_client_id)" ] && ask "Discord app Client Secret" discord_client_secret secret
  if [ -n "$(cfg_get web_domain)" ] && [ -n "$(cfg_get cf_tunnel_token)" ]; then
    printf '\n %sLast step in Cloudflare:%s Zero Trust > Networks > Tunnels > your tunnel > Public Hostname:\n' "$YEL" "$R"
    printf '   %s%s%s  >  HTTP  >  %slocalhost:8088%s\n' "$B" "$(cfg_get web_domain)" "$R" "$B" "$R"
    printf ' %sThen run:  sudo ./install.sh service%s\n' "$GRY" "$R"
  fi
}

cloudflared_bin() {
  if command -v cloudflared >/dev/null 2>&1; then command -v cloudflared; return 0; fi
  local arch url
  case "$(uname -m)" in x86_64|amd64) arch=amd64 ;; aarch64|arm64) arch=arm64 ;; armv7l|armhf) arch=arm ;; *) return 1 ;; esac
  url="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$arch"
  curl -fsSL --retry 3 -o /usr/local/bin/cloudflared "$url" && chmod 755 /usr/local/bin/cloudflared && echo /usr/local/bin/cloudflared
}

cmd_tunnel() {  # install cloudflared + a systemd unit that runs the tunnel with the saved token
  svc_check tunnel
  local tok bin
  tok="$(cfg_get cf_tunnel_token)"
  [ -n "$tok" ] || die "No tunnel token saved. Run: ./install.sh set cf_tunnel_token <token>"
  valid_cf_token "$tok" || die "The saved tunnel token looks wrong. Copy it again from Cloudflare Zero Trust."
  : >"$WORKLOG"
  run_step "Installing cloudflared" cloudflared_bin || die "Could not download cloudflared (needs curl and internet). See $WORKLOG"
  bin="$(command -v cloudflared || echo /usr/local/bin/cloudflared)"
  ( umask 077; printf 'TUNNEL_TOKEN=%s\n' "$tok" >/etc/lc-tunnel.env )
  cat >/etc/systemd/system/lc-tunnel.service <<UNIT
[Unit]
Description=Legacy Cloud panel tunnel (Cloudflare)
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile=/etc/lc-tunnel.env
ExecStart=$bin tunnel --no-autoupdate run
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
  run_step "Starting the tunnel" bash -c "systemctl daemon-reload && systemctl enable lc-tunnel && systemctl restart lc-tunnel" || die "systemctl failed — see $WORKLOG"
  sleep 3
  if systemctl is-active --quiet lc-tunnel; then
    ok "Tunnel is running"
    [ -n "$(cfg_get web_domain)" ] && info "Panel: https://$(cfg_get web_domain)  (add the Public Hostname in Cloudflare if you have not: HTTP, localhost:8088)"
  else
    journalctl -u lc-tunnel -n 15 --no-pager 2>/dev/null | sed 's/^/     /'
    die "The tunnel did not stay up — read the log above."
  fi
}

summary_box() {
  local tok; tok="$(cfg_get token)"
  printf '\n %s╭────────────────────────────────────────╮%s\n' "$GRN" "$R"
  printf ' %s│%s  %s✔  All set!%s                             %s│%s\n' "$GRN" "$R" "$B$GRN" "$R" "$GRN" "$R"
  printf ' %s├────────────────────────────────────────┤%s\n' "$GRN" "$R"
  printf ' %s│%s  %s1.%s sudo ./install.sh service            %s│%s\n' "$GRN" "$R" "$YEL" "$R" "$GRN" "$R"
  printf ' %s│%s  %s2.%s ./install.sh logs                    %s│%s\n' "$GRN" "$R" "$YEL" "$R" "$GRN" "$R"
  printf ' %s│%s  %s3.%s In Discord:                          %s│%s\n' "$GRN" "$R" "$YEL" "$R" "$GRN" "$R"
  printf ' %s│%s     .setalertchannel #alerts            %s│%s\n' "$GRN" "$R" "$GRN" "$R"
  printf ' %s│%s     .setstatuschannel #node-status      %s│%s\n' "$GRN" "$R" "$GRN" "$R"
  printf ' %s│%s     .branding                           %s│%s\n' "$GRN" "$R" "$GRN" "$R"
  printf ' %s╰────────────────────────────────────────╯%s\n' "$GRN" "$R"
  [ -z "$tok" ] && warn "No bot token saved yet — run: ./install.sh set token <TOKEN>"
  printf '\n %s♥ Made by %s%s%s%s\n\n' "$GRY" "$B$PNK" "$AUTHOR" "$R" ""
}

cmd_show() {
  [ -f "$CFG" ] || die "No config.json yet — run ./install.sh first."
  need_py
  banner
  python3 - "$CFG" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
tok = d.get("token") or ""
d["token"] = "•••• hidden ••••" if tok else "NOT SET"
for k in ("razorpay_key_secret", "stripe_secret_key", "paypal_secret", "cf_tunnel_token", "web_admin_hash", "discord_client_secret"):
    if d.get(k):
        d[k] = "•••• hidden ••••"
w = max(len(k) for k in d) if d else 0
DIM = "\033[38;5;245m\u2014\033[0m"
for k, v in d.items():
    shown = v if v != "" else DIM
    print("  \033[38;5;141m" + k.ljust(w) + "\033[0m  " + str(shown))
PY
  echo
}

cmd_set() {
  [ $# -ge 2 ] || die "usage: ./install.sh set <key> <value>"
  local key="$1" val="$2"
  [[ "$key" == *url ]] && [ -n "$val" ] && check_url "$val"
  cfg_set "$key" "$val"
  ok "Saved ${B}$key${R}"
  info "Apply it with: ./install.sh restart"
}

svc_check() {
  command -v systemctl >/dev/null 2>&1 || die "systemd not found on this server."
  [ "$(id -u)" -eq 0 ] || die "Run as root:  sudo ./install.sh $1"
}

cmd_service() {
  svc_check service
  find_bot
  [ -f "$CFG" ] || die "No config.json — run ./install.sh first."
  python3 -c "import json,sys;sys.exit(0 if json.load(open('$CFG')).get('token') else 1)" || die "Token missing — run: ./install.sh set token <TOKEN>"
  banner
  : >"$WORKLOG"
  step 1 2 "Installing the service"
  [ -x "$VENV/bin/python" ] || run_step "Preparing Python environment" setup_venv || die "Environment setup failed — see $WORKLOG"
  cat >"/etc/systemd/system/$SVC.service" <<UNIT
[Unit]
Description=AVM - Legacy Cloud VPS Manager
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=$DIR
ExecStart=$VENV/bin/python $BOT
Restart=always
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
UNIT
  ok "Service file written (runs $(basename "$BOT"))"
  run_step "Enabling & starting the bot" bash -c "systemctl daemon-reload && systemctl enable --now $SVC" || die "systemctl failed — see $WORKLOG"
  if [ -n "$(cfg_get cf_tunnel_token)" ]; then ( cmd_tunnel ) || warn "Tunnel setup failed. Retry with: sudo ./install.sh tunnel"; fi
  step 2 2 "Health check"
  local i
  for i in 1 2 3 4 5 6; do sleep 1; systemctl is-active --quiet "$SVC" || break; done
  if systemctl is-active --quiet "$SVC"; then
    ok "${GRN}${B}Bot is running 24/7${R}"
    info "Watch it live:  ./install.sh logs"
    printf '\n %s♥ Made by %s%s%s\n\n' "$GRY" "$B$PNK" "$AUTHOR" "$R"
  else
    journalctl -u "$SVC" -n 25 --no-pager 2>/dev/null | sed 's/^/     /'
    die "The service did not stay up — read the log above."
  fi
}

cmd_update() {
  [ $# -ge 1 ] || die "usage: ./install.sh update <direct-url-to-bot-file>   (e.g. a GitHub raw link)"
  local url="$1" tmp
  [[ "$url" =~ ^https?:// ]] || die "URL must start with http:// or https://"
  need_py; find_bot
  command -v curl >/dev/null 2>&1 || die "curl not found — run: apt install -y curl"
  banner
  : >"$WORKLOG"
  tmp="$(mktemp)"
  step 1 3 "Downloading"
  run_step "Fetching new bot file" curl -fsSL --max-time 90 -o "$tmp" "$url" || { rm -f "$tmp"; die "Download failed (private repo or wrong link?)"; }
  step 2 3 "Verifying"
  run_step "Checking Python syntax" python3 -c "import ast,sys;ast.parse(open(sys.argv[1],encoding='utf-8').read())" "$tmp" || { rm -f "$tmp"; die "That file is not valid Python — nothing was changed."; }
  grep -q "commands.Bot" "$tmp" || { rm -f "$tmp"; die "That doesn't look like the AVM bot file — nothing was changed."; }
  local ver; ver="$(grep -m1 -E '^VERSION *= *' "$tmp" | sed -E 's/.*"([^"]+)".*/\1/')"
  ok "New version: ${B}${ver:-unknown}${R}"
  step 3 3 "Swapping in the new version"
  cp "$BOT" "$BOT.bak-$(date +%Y%m%d-%H%M%S)" && ok "Old file backed up"
  cat "$tmp" >"$BOT" && rm -f "$tmp"
  ok "Updated $(basename "$BOT")"
  if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "$SVC" 2>/dev/null; then
    run_step "Restarting the bot" systemctl restart "$SVC" || die "Restart failed — roll back with the .bak file."
  else
    info "Service is not running — start it with: sudo ./install.sh service"
  fi
  printf '\n %s♥ Made by %s%s%s\n\n' "$GRY" "$B$PNK" "$AUTHOR" "$R"
}

cmd_upgrade() {  # pull every file of the new version (the bot is now several files) and restart
  find_bot; need_py
  command -v git >/dev/null 2>&1 || die "git not found — run: apt install -y git"
  [ -d "$DIR/.git" ] || die "This folder is not a git clone, so it cannot pull updates. Re-clone the repo, or replace the files by hand."
  banner
  : >"$WORKLOG"
  step 1 3 "Pulling the new version"
  cp "$BOT" "$BOT.bak-$(date +%Y%m%d-%H%M%S)" && ok "Old bot file backed up"
  run_step "git pull" git -C "$DIR" pull --ff-only || die "git pull failed (local edits in the way?) — see $WORKLOG"
  step 2 3 "Installing dependencies"
  [ -x "$VENV/bin/python" ] || run_step "Preparing Python environment" setup_venv || die "Environment setup failed — see $WORKLOG"
  run_step "pip install -r requirements.txt" "$VENV/bin/pip" install -q -r "$DIR/requirements.txt" || die "pip install failed — see $WORKLOG"
  step 3 3 "Restarting"
  if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "$SVC" 2>/dev/null; then
    run_step "Restarting the bot" systemctl restart "$SVC" || die "Restart failed — roll back with the .bak file."
  else
    info "Service is not running — start it with: sudo ./install.sh service"
  fi
  local ver; ver="$(grep -m1 -E '^VERSION *= *' "$BOT" | sed -E 's/.*"([^"]+)".*/\1/')"
  ok "Now on version ${B}${ver:-unknown}${R}"
}

cmd_status() {
  find_bot
  banner
  local state="stopped" col="$RED" ver
  if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "$SVC" 2>/dev/null; then state="running"; col="$GRN"; fi
  ver="$(grep -m1 -E '^VERSION *= *' "$BOT" | sed -E 's/.*"([^"]+)".*/\1/')"
  printf '  %s●%s Service   %s%s%s\n' "$col" "$R" "$B" "$state" "$R"
  printf '  %s●%s Bot file  %s\n' "$BLU" "$R" "$(basename "$BOT")"
  printf '  %s●%s Version   %s\n' "$BLU" "$R" "${ver:-unknown}"
  printf '  %s●%s Token     %s\n' "$BLU" "$R" "$(mask "$(cfg_get token)")"
  printf '  %s●%s Node      %s\n\n' "$BLU" "$R" "$(cfg_get node_name)"
}

cmd_ctl() {  # start|stop|restart
  svc_check "$1"
  run_step "${1^}ing the bot" systemctl "$1" "$SVC" || die "systemctl $1 failed — try: ./install.sh logs"
  ok "Done"
}

cmd_help() {
  banner
  local rows=(
    "install|Guided setup (token, IDs, logo)"
    "set <key> <value>|Change one config value"
    "logo <url>|Set the logo"
    "banner <url>|Set the banner"
    "show|Print config (secrets hidden)"
    "admin|Set the web panel admin email + password"
    "tunnel|Start the Cloudflare tunnel for the web panel"
    "service|Install + start the 24/7 service (and the tunnel)"
    "upgrade|git pull all files + deps + restart (recommended)"
    "update <url>|Replace only the main bot file from a link"
    "status|Is it running? which version?"
    "start / stop / restart|Control the service"
    "logs|Follow the live log"
  )
  local r
  for r in "${rows[@]}"; do printf '  %s./install.sh %-22s%s %s%s%s\n' "$PUR" "${r%%|*}" "$R" "$GRY" "${r##*|}" "$R"; done
  printf '\n %s♥ Made by %s%s%s\n\n' "$GRY" "$B$PNK" "$AUTHOR" "$R"
}

main() {
  case "${1:-install}" in
    install)         cmd_install ;;
    set)             shift; cmd_set "$@" ;;
    logo)            [ $# -ge 2 ] || die "usage: ./install.sh logo <url>";   check_url "$2"; cfg_set logo_url "$2";   ok "Logo saved — ./install.sh restart" ;;
    banner)          [ $# -ge 2 ] || die "usage: ./install.sh banner <url>"; check_url "$2"; cfg_set banner_url "$2"; ok "Banner saved — ./install.sh restart" ;;
    show)            cmd_show ;;
    admin)           cmd_admin ;;
    tunnel)          cmd_tunnel ;;
    service)         cmd_service ;;
    upgrade)         cmd_upgrade ;;
    update)          shift; cmd_update "$@" ;;
    status)          cmd_status ;;
    start|stop|restart) cmd_ctl "$1" ;;
    logs)            command -v journalctl >/dev/null 2>&1 || die "journalctl not found"; journalctl -u "$SVC" -f -n 50 ;;
    help|-h|--help)  cmd_help ;;
    *)               die "Unknown command '$1' — run ./install.sh help" ;;
  esac
}

# run only when executed (lets tests `source` this file)
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
