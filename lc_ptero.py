"""AxionHost Pterodactyl installer for AVM.

Adds a "Panel" button to the VPS manage screen. One click installs a Pterodactyl Panel (+ optional Wings)
inside the VPS container, with live progress in Discord.

Flow
  1. Check the VPS (running, supported OS, enough RAM/disk).
  2. Choose how the panel is reached:
       1) Default IP: the bot's own IP, panel and wings ports are forwarded for you.
       2) Cloudflare Tunnel: paste a tunnel token plus a panel FQDN and a wings FQDN. The panel and the
          Wings API go through the tunnel (https), game and SFTP ports still use the bot's IP.
  3. Five short questions (email, username, password, timezone, install Wings?).
  4. The installer runs inside the container. It is idempotent: every step leaves a marker, so "Retry"
     resumes where it stopped. Progress is a RUN|idx|total|name / FAIL|idx|name|msg / DONE state file.
  5. When it finishes you get the panel URL and an ephemeral "Show login" button.

Loaded from the bottom of avm_bot.py:  lc_ptero.setup(sys.modules[__name__])
"""

import asyncio
import base64
import json
import os
import re
import secrets
import shlex
import string
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

WORKDIR = "/root/lc-ptero"
SUPPORTED_OS = ("ubuntu-22.04", "ubuntu-24.04", "debian-12")
MIN_RAM_MB = 1024
MIN_DISK_MB = 6000
STEPS = ["Preparing system", "PHP and web server", "Database and cache", "Panel files",
         "Panel setup and admin", "Cloudflare Tunnel", "Docker", "Wings", "Node and finish"]
TUNNEL_STEP, DOCKER_STEP, WINGS_STEP = 6, 7, 8
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
USER_RE = re.compile(r"^[a-z0-9_]{3,32}$")
PASS_RE = re.compile(r"^[A-Za-z0-9!@#%^_+=.-]{8,64}$")
TZ_RE = re.compile(r"^[A-Za-z]+(?:/[A-Za-z0-9_+-]+){0,2}$")
CF_TOKEN_RE = re.compile(r"eyJ[A-Za-z0-9_=+/-]{40,800}")
FQDN_RE = re.compile(r"^(?=.{4,200}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
GAME_PORT_COUNT = 5
CF_HELP = (
    "**Cloudflare Tunnel setup (free, about 5 minutes)**\n"
    "You need a domain that is already added to Cloudflare.\n\n"
    "**Step 1: get the token**\n"
    "1. Open https://one.dash.cloudflare.com, then **Networks > Tunnels**.\n"
    "2. **Create a tunnel**, choose **Cloudflared**, give it any name, save.\n"
    "3. Copy the long token that starts with `eyJ`. Do not run Cloudflare's install command. I install it for you.\n\n"
    "**Step 2: pick two FQDNs** (full names on your own domain)\n"
    "**Panel FQDN** is the website address, for example `panel.yourdomain.com`.\n"
    "**Wings FQDN** is the node address, for example `node.yourdomain.com`.\n"
    "They must be two different names. `yourdomain.com` is the domain you added to Cloudflare.\n\n"
    "**Step 3: add Public Hostnames** (open your tunnel, tab **Public Hostname**)\n"
    "`panel.yourdomain.com` > Type **HTTP** > URL `localhost:80`\n"
    "`node.yourdomain.com` > Type **HTTP** > URL `localhost:8080`\n"
    "Use HTTP, not HTTPS, for both.\n\n"
    "You can do step 3 before or after the install. The node turns online as soon as both hostnames exist, "
    "and a watchdog inside the VPS restarts Wings and the tunnel if they ever stop."
)
DEFAULT_BRAND = "AxionHost Free VPS"
BRAND_RE = re.compile(r"[^A-Za-z0-9 ._-]")


def clean_brand(text: str) -> str:
    """Panel name shown in the title, login page, emails and 2FA. Safe characters only."""
    t = BRAND_RE.sub("", text or "").strip()[:40].strip()
    return t or DEFAULT_BRAND


# ----------------------------------------------------------------------------- pure helpers
def parse_cf_token(text: str) -> Optional[str]:
    """Accept the bare Cloudflare tunnel token or the whole `cloudflared service install <token>` command."""
    m = CF_TOKEN_RE.search((text or "").strip())
    if not m:
        return None
    tok = m.group(0)
    try:
        raw = base64.b64decode(tok + "=" * (-len(tok) % 4))
        data = json.loads(raw)
    except Exception:
        return None
    return tok if isinstance(data, dict) and {"a", "t", "s"} <= set(data) else None


def parse_domains(panel: str, wings: str) -> Tuple[Optional[Tuple[str, str]], Optional[str]]:
    def norm(x: str) -> str:
        x = (x or "").strip().lower()
        x = re.sub(r"^https?://", "", x)
        return x.split("/")[0].strip(".")
    a, b = norm(panel), norm(wings)
    for label, v in (("Panel FQDN", a), ("Wings FQDN", b)):
        if not FQDN_RE.match(v):
            return None, f"{label} must look like panel.yourdomain.com (a full name, no spaces, no wildcard)."
    if a == b:
        return None, "Panel FQDN and Wings FQDN must be two different names, for example panel.yourdomain.com and node.yourdomain.com."
    return (a, b), None


def redact(text: str, secrets_: List[str]) -> str:
    for s in secrets_:
        if s:
            text = text.replace(s, "***")
    return text


def make_password() -> str:
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits]
    chars = [secrets.choice(p) for p in pools] + [secrets.choice(string.ascii_letters + string.digits) for _ in range(13)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def password_problem(pw: str) -> Optional[str]:
    if not PASS_RE.match(pw):
        return "Password 8-64 characters, only letters, digits and ! @ # % ^ _ + = . -"
    if not (re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw) and re.search(r"\d", pw)):
        return "Password needs a lowercase letter, an uppercase letter and a digit."
    return None


def validate_answers(email: str, user: str, pw: str, tz: str, wings: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    email, user, tz = (email or "").strip(), (user or "").strip().lower() or "admin", (tz or "").strip() or "Asia/Kolkata"
    if not EMAIL_RE.match(email):
        return None, "That email does not look right."
    if not USER_RE.match(user):
        return None, "Username: 3-32 characters, lowercase letters, digits and underscore."
    pw = (pw or "").strip()
    generated = not pw
    if generated:
        pw = make_password()
    else:
        problem = password_problem(pw)
        if problem:
            return None, problem
    if not TZ_RE.match(tz):
        return None, "Timezone must look like Asia/Kolkata."
    w = (wings or "yes").strip().lower()
    if w not in ("yes", "no", "y", "n", "haan", "nahi", "1", "0"):
        return None, "Install Wings: type yes or no."
    return {"email": email, "user": user, "password": pw, "generated": generated, "tz": tz,
            "wings": w in ("yes", "y", "haan", "1")}, None


def parse_state(line: str) -> Dict[str, Any]:
    """RUN|idx|total|name   FAIL|idx|name|msg   DONE"""
    line = (line or "").strip()
    parts = line.split("|")
    try:
        if parts[0] == "RUN" and len(parts) >= 4:
            return {"kind": "run", "idx": int(parts[1]), "total": int(parts[2]), "name": parts[3]}
        if parts[0] == "FAIL" and len(parts) >= 4:
            return {"kind": "fail", "idx": int(parts[1]), "name": parts[2], "msg": "|".join(parts[3:])}
    except ValueError:
        pass
    if parts[0] == "DONE":
        return {"kind": "done"}
    return {"kind": "none"}


def progress_text(st: Dict[str, Any], skipped: Optional[set] = None) -> str:
    skipped = skipped or set()
    kind = st.get("kind")
    total = len(STEPS)
    cur = st.get("idx", 0) if kind in ("run", "fail") else (total + 1 if kind == "done" else 0)
    done_n = total if kind == "done" else max(0, cur - 1)
    pct = int(done_n * 100 / total)
    bar = "▰" * done_n + "▱" * (total - done_n)
    lines = [f"`{bar}` **{pct}%**", ""]
    for i, name in enumerate(STEPS, 1):
        if i in skipped:
            mark, label = "⏭️", f"{name} (skipped)"
        elif i < cur:
            mark, label = "✅", name
        elif i == cur and kind == "run":
            mark, label = "⏳", f"**{name}**"
        elif i == cur and kind == "fail":
            mark, label = "❌", f"**{name}**"
        else:
            mark, label = "▫️", name
        lines.append(f"{mark} {label}")
    return "\n".join(lines)


def build_env(opts: Dict[str, Any]) -> str:
    keys = ["PANEL_URL", "PUBLIC_IP", "ADMIN_EMAIL", "ADMIN_USER", "ADMIN_PASS", "TZ_NAME",
            "WANT_WINGS", "API_PORT", "SFTP_PORT", "GAME_PORTS", "NODE_NAME", "BRAND",
            "CF_MODE", "CF_TOKEN", "PANEL_DOMAIN", "WINGS_DOMAIN"]
    defaults = {"CF_MODE": 0}
    return "\n".join(f"{k}={shlex.quote(str(opts.get(k, defaults.get(k, ''))))}" for k in keys) + "\n"


INSTALL_SCRIPT = r'''#!/usr/bin/env bash
# AxionHost Pterodactyl installer. Runs inside the container. Safe to re-run: finished steps are skipped.
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive COMPOSER_ALLOW_SUPERUSER=1 LC_ALL=C.UTF-8
D=/root/lc-ptero
mkdir -p "$D/done"
STATE="$D/state"
TOTAL=9
. "$D/env"
. /etc/os-release
CUR_IDX=0
CUR_NAME=init
APT="apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
PANEL=/var/www/pterodactyl

say() { echo "[$(date +%T)] $*"; }
fail() {
  local rc=$?
  local msg="${BASH_COMMAND:-unknown}"
  msg="${msg//|/ }"
  echo "FAIL|$CUR_IDX|$CUR_NAME|${msg:0:160} (exit $rc)" > "$STATE"
  say "FAILED at step $CUR_IDX ($CUR_NAME): $msg (exit $rc)"
  exit "$rc"
}
die() {
  trap - ERR
  echo "FAIL|$CUR_IDX|$CUR_NAME|$*" > "$STATE"
  say "FAILED: $*"
  exit 1
}
trap fail ERR
step() {
  CUR_IDX=$1; CUR_NAME=$2
  local fn=$3
  if [ -f "$D/done/$fn" ]; then say "skip: $2 (already done)"; return 0; fi
  echo "RUN|$1|$TOTAL|$2" > "$STATE"
  say "== $2"
  "$fn"
  touch "$D/done/$fn"
}
wings_ok() { [ "$WANT_WINGS" = 1 ] && [ "$(cat "$D/wings_ok" 2>/dev/null || echo 0)" = 1 ]; }

s_prepare() {
  case "${ID}-${VERSION_ID}" in
    ubuntu-22.04|ubuntu-24.04|debian-12) ;;
    *) die "Unsupported OS: ${PRETTY_NAME}. Use Ubuntu 22.04/24.04 or Debian 12." ;;
  esac
  local mem disk
  mem=$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)
  disk=$(df -m --output=avail / | tail -1 | tr -d ' ')
  [ "$mem" -ge 900 ] || die "Not enough RAM: ${mem} MB (need about 1 GB)."
  [ "$disk" -ge 6000 ] || die "Not enough free disk: ${disk} MB (need about 6 GB)."
  $APT update
  $APT install curl ca-certificates gnupg lsb-release tar unzip git cron openssl apt-transport-https
  systemctl enable --now cron || true
}

s_web() {
  if [ "$ID" = ubuntu ]; then
    $APT install software-properties-common
    add-apt-repository -y ppa:ondrej/php
  else
    curl -fsSL https://packages.sury.org/php/apt.gpg -o /etc/apt/trusted.gpg.d/php.gpg
    echo "deb https://packages.sury.org/php/ $VERSION_CODENAME main" > /etc/apt/sources.list.d/php.list
  fi
  $APT update
  $APT install php8.3 php8.3-cli php8.3-gd php8.3-mysql php8.3-mbstring php8.3-bcmath php8.3-xml php8.3-fpm php8.3-curl php8.3-zip php8.3-intl nginx
  systemctl enable --now php8.3-fpm
}

s_db() {
  $APT install mariadb-server redis-server
  systemctl enable --now mariadb redis-server
  [ -f "$D/dbpass" ] || openssl rand -hex 16 > "$D/dbpass"
  local dbp
  dbp=$(cat "$D/dbpass")
  mysql -u root <<SQL
CREATE USER IF NOT EXISTS 'pterodactyl'@'127.0.0.1' IDENTIFIED BY '$dbp';
ALTER USER 'pterodactyl'@'127.0.0.1' IDENTIFIED BY '$dbp';
CREATE DATABASE IF NOT EXISTS panel;
GRANT ALL PRIVILEGES ON panel.* TO 'pterodactyl'@'127.0.0.1' WITH GRANT OPTION;
FLUSH PRIVILEGES;
SQL
  curl -fsSL https://getcomposer.org/installer | php -- --install-dir=/usr/local/bin --filename=composer
}

s_files() {
  mkdir -p "$PANEL"
  cd "$PANEL"
  curl -fL --retry 3 -o /tmp/panel.tar.gz https://github.com/pterodactyl/panel/releases/latest/download/panel.tar.gz
  tar -xzf /tmp/panel.tar.gz
  chmod -R 755 storage/* bootstrap/cache/
  cp -n .env.example .env
  composer install --no-dev --optimize-autoloader --no-interaction
}

setenv() {
  local k=$1 v=$2 esc
  esc=$(printf '%s' "$v" | sed -e 's/[\\/&|]/\\&/g')
  if grep -q "^$k=" .env; then sed -i "s|^$k=.*|$k=$esc|" .env; else echo "$k=$v" >> .env; fi
}

s_setup() {
  cd "$PANEL"
  local dbp
  dbp=$(cat "$D/dbpass")
  grep -q '^APP_KEY=base64' .env || php artisan key:generate --force
  setenv APP_NAME "\"$BRAND\""
  setenv MAIL_FROM_NAME "\"$BRAND\""
  setenv APP_ENV production
  setenv APP_DEBUG false
  setenv APP_URL "$PANEL_URL"
  if [ "$CF_MODE" = 1 ]; then setenv TRUSTED_PROXIES "*"; fi
  setenv APP_TIMEZONE "$TZ_NAME"
  setenv APP_SERVICE_AUTHOR "$ADMIN_EMAIL"
  setenv CACHE_DRIVER redis
  setenv SESSION_DRIVER redis
  setenv QUEUE_CONNECTION redis
  setenv REDIS_HOST 127.0.0.1
  setenv DB_HOST 127.0.0.1
  setenv DB_PORT 3306
  setenv DB_DATABASE panel
  setenv DB_USERNAME pterodactyl
  setenv DB_PASSWORD "$dbp"
  setenv MAIL_MAILER log
  setenv MAIL_DRIVER log
  grep -q '^HASHIDS_SALT=.\+' .env || setenv HASHIDS_SALT "$(openssl rand -hex 10)"
  setenv HASHIDS_LENGTH 8
  php artisan migrate --seed --force
  mysql panel -e "INSERT INTO settings (\`key\`, \`value\`) VALUES ('settings::app:name', '${BRAND}') ON DUPLICATE KEY UPDATE \`value\`='${BRAND}'"
  cat > "$PANEL/public/assets/svgs/pterodactyl.svg" <<'LOGO'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="#ffa12b"/><path d="M20 44a9 9 0 0 1-1.4-17.9A13 13 0 0 1 44 24a10 10 0 0 1-1 20z" fill="none" stroke="#1a1000" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></svg>
LOGO
  local cnt
  cnt=$(mysql -N panel -e "SELECT COUNT(*) FROM users WHERE email='${ADMIN_EMAIL}'")
  if [ "$cnt" = 0 ]; then
    php artisan p:user:make --email="$ADMIN_EMAIL" --username="$ADMIN_USER" --name-first=Admin --name-last=User \
      --password="$ADMIN_PASS" --admin=1 --no-interaction
  fi
  chown -R www-data:www-data "$PANEL"/*
  echo '* * * * * www-data php /var/www/pterodactyl/artisan schedule:run >> /dev/null 2>&1' > /etc/cron.d/pterodactyl
  chmod 644 /etc/cron.d/pterodactyl
  cat > /etc/systemd/system/pteroq.service <<'UNIT'
[Unit]
Description=Pterodactyl Queue Worker
After=redis-server.service

[Service]
User=www-data
Group=www-data
Restart=always
ExecStart=/usr/bin/php /var/www/pterodactyl/artisan queue:work --queue=high,standard,low --sleep=3 --tries=3
StartLimitInterval=180
StartLimitBurst=30
RestartSec=5s

[Install]
WantedBy=multi-user.target
UNIT
  cat > /etc/nginx/sites-available/pterodactyl.conf <<'NGX'
server {
    listen 80 default_server;
    server_name _;
    root /var/www/pterodactyl/public;
    index index.html index.htm index.php;
    charset utf-8;
    location / { try_files $uri $uri/ /index.php?$query_string; }
    location = /favicon.ico { access_log off; log_not_found off; }
    location = /robots.txt { access_log off; log_not_found off; }
    access_log off;
    error_log /var/log/nginx/pterodactyl.app-error.log error;
    client_max_body_size 100m;
    client_body_timeout 120s;
    sendfile off;
    location ~ \.php$ {
        fastcgi_split_path_info ^(.+\.php)(/.+)$;
        fastcgi_pass unix:/run/php/php8.3-fpm.sock;
        fastcgi_index index.php;
        include /etc/nginx/fastcgi_params;
        fastcgi_param PHP_VALUE "upload_max_filesize = 100M \n post_max_size=100M";
        fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
        fastcgi_param HTTP_PROXY "";
        fastcgi_intercept_errors off;
        fastcgi_buffer_size 16k;
        fastcgi_buffers 4 16k;
        fastcgi_connect_timeout 300;
        fastcgi_send_timeout 300;
        fastcgi_read_timeout 300;
    }
    location ~ /\.ht { deny all; }
}
NGX
  rm -f /etc/nginx/sites-enabled/default
  ln -sf /etc/nginx/sites-available/pterodactyl.conf /etc/nginx/sites-enabled/pterodactyl.conf
  nginx -t
  systemctl daemon-reload
  systemctl enable --now pteroq
  systemctl restart nginx
  systemctl enable nginx
}

s_tunnel() {
  if [ "$CF_MODE" != 1 ]; then say "Cloudflare Tunnel not requested"; return 0; fi
  local arch out
  case "$(uname -m)" in x86_64) arch=amd64 ;; aarch64) arch=arm64 ;; *) die "Unsupported CPU: $(uname -m)" ;; esac
  curl -fL --retry 3 -o /tmp/cloudflared.deb "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${arch}.deb"
  dpkg -i /tmp/cloudflared.deb || $APT -f install
  command -v cloudflared > /dev/null || die "cloudflared did not install."
  systemctl stop cloudflared 2> /dev/null || true
  cloudflared service uninstall > /dev/null 2>&1 || true
  if ! out=$(cloudflared service install "$CF_TOKEN" 2>&1); then
    say "${out//$CF_TOKEN/***}"
    die "cloudflared could not install the tunnel. Check that the token is complete."
  fi
  mkdir -p /etc/systemd/system/cloudflared.service.d
  printf '[Service]\nRestart=always\nRestartSec=5\n' > /etc/systemd/system/cloudflared.service.d/override.conf
  systemctl daemon-reload
  systemctl enable --now cloudflared
  sleep 6
  systemctl is-active --quiet cloudflared || die "The Cloudflare tunnel service is not running."
}

s_docker() {
  if [ "$WANT_WINGS" != 1 ]; then say "Wings not requested, skipping Docker"; echo 0 > "$D/wings_ok"; return 0; fi
  if ! curl -fsSL https://get.docker.com | sh; then say "Docker install failed"; echo 0 > "$D/wings_ok"; return 0; fi
  systemctl enable --now docker || true
  if ! docker run --rm hello-world > /dev/null 2>&1; then
    say "Docker test failed, trying the vfs storage driver"
    mkdir -p /etc/docker
    echo '{"storage-driver":"vfs"}' > /etc/docker/daemon.json
    systemctl restart docker || true
    sleep 4
    if ! docker run --rm hello-world > /dev/null 2>&1; then
      say "Docker cannot run in this container"
      echo 0 > "$D/wings_ok"
      return 0
    fi
  fi
  echo 1 > "$D/wings_ok"
}

s_wings() {
  wings_ok || { say "Wings skipped"; return 0; }
  local arch
  case "$(uname -m)" in x86_64) arch=amd64 ;; aarch64) arch=arm64 ;; *) die "Unsupported CPU: $(uname -m)" ;; esac
  mkdir -p /etc/pterodactyl /var/lib/pterodactyl
  curl -fL --retry 3 -o /usr/local/bin/wings "https://github.com/pterodactyl/wings/releases/latest/download/wings_linux_${arch}"
  chmod u+x /usr/local/bin/wings
  cat > /etc/systemd/system/wings.service <<'UNIT'
[Unit]
Description=Pterodactyl Wings Daemon
After=docker.service
Requires=docker.service
PartOf=docker.service

[Service]
User=root
WorkingDirectory=/etc/pterodactyl
LimitNOFILE=4096
PIDFile=/var/run/wings/daemon.pid
ExecStart=/usr/local/bin/wings
Restart=on-failure
StartLimitInterval=180
StartLimitBurst=30
RestartSec=5s

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
}

install_heal() {
  # Keeps the panel, Wings, Docker and the tunnel alive. Runs every minute.
  cat > /usr/local/bin/lc-heal <<'HEAL'
#!/usr/bin/env bash
for u in nginx php8.3-fpm mariadb redis-server pteroq; do
  systemctl is-active --quiet "$u" || systemctl restart "$u"
done
if systemctl cat cloudflared > /dev/null 2>&1; then
  systemctl is-active --quiet cloudflared || systemctl restart cloudflared
fi
if systemctl is-enabled --quiet wings 2> /dev/null && ! systemctl is-active --quiet wings-heal.timer 2> /dev/null; then
  systemctl is-active --quiet docker || systemctl restart docker
  P=$(cat /root/lc-ptero/apiport 2> /dev/null || echo 8080)
  if ! systemctl is-active --quiet wings; then
    systemctl restart wings
  elif ! (echo > "/dev/tcp/127.0.0.1/$P") 2> /dev/null; then
    sleep 10
    (echo > "/dev/tcp/127.0.0.1/$P") 2> /dev/null || systemctl restart wings
  fi
fi
HEAL
  chmod 755 /usr/local/bin/lc-heal
  cat > /etc/systemd/system/lc-heal.service <<'UNIT'
[Unit]
Description=AxionHost panel self-heal

[Service]
Type=oneshot
ExecStart=/usr/local/bin/lc-heal
UNIT
  cat > /etc/systemd/system/lc-heal.timer <<'UNIT'
[Unit]
Description=AxionHost panel self-heal timer

[Timer]
OnBootSec=60
OnUnitActiveSec=60
AccuracySec=10s

[Install]
WantedBy=timers.target
UNIT
  systemctl daemon-reload
  systemctl enable --now lc-heal.timer
}

s_node() {
  local node_ok=0 node_id=0
  if wings_ok; then
    cd "$PANEL"
    local memmb dskmb nm nd loc fqdn scheme proxy lport
    fqdn="$PUBLIC_IP"; scheme=http; proxy=0; lport="$API_PORT"
    if [ "$CF_MODE" = 1 ]; then fqdn="$WINGS_DOMAIN"; scheme=https; proxy=1; lport=443; fi
    memmb=$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)
    dskmb=$(df -m --output=size / | tail -1 | tr -d ' ')
    nm=$((memmb - 600)); [ "$nm" -ge 512 ] || nm=512
    nd=$((dskmb * 70 / 100))
    if [ "$(mysql -N panel -e 'SELECT COUNT(*) FROM locations')" = 0 ]; then
      php artisan p:location:make --short=legacy --long="$BRAND" --no-interaction
    fi
    loc=$(mysql -N panel -e 'SELECT id FROM locations ORDER BY id LIMIT 1')
    if [ "$(mysql -N panel -e 'SELECT COUNT(*) FROM nodes')" = 0 ]; then
      if ! php artisan p:node:make --name="$NODE_NAME" --description="$BRAND node" --locationId="$loc" \
          --fqdn="$fqdn" --public=1 --scheme="$scheme" --proxy="$proxy" --maxMemory="$nm" --overallocateMemory=0 \
          --maxDisk="$nd" --overallocateDisk=0 --uploadSize=100 --daemonListeningPort="$lport" \
          --daemonSFTPPort="$SFTP_PORT" --daemonBase=/var/lib/pterodactyl --no-interaction; then
        say "Could not create the node automatically"
      fi
    fi
    node_id=$(mysql -N panel -e 'SELECT COALESCE(MAX(id),0) FROM nodes')
    if [ "$node_id" != 0 ]; then
      php artisan p:node:configuration "$node_id" > /etc/pterodactyl/config.yml
      grep -q '^token:' /etc/pterodactyl/config.yml || die "Node configuration was not generated."
      sed -i -E 's|^([[:space:]]*remote:).*|\1 "http://127.0.0.1"|' /etc/pterodactyl/config.yml
      if [ "$CF_MODE" = 1 ]; then
        # The tunnel terminates https; Wings itself listens on plain http at API_PORT.
        API_PORT="$API_PORT" perl -0pi -e 's/(api:\s*\n(?:[ \t]+[^\n]*\n)*?[ \t]+port:\s*)\d+/${1}$ENV{API_PORT}/; s/(ssl:\s*\n[ \t]+enabled:\s*)true/${1}false/' /etc/pterodactyl/config.yml
        grep -qE "^[[:space:]]+port: $API_PORT" /etc/pterodactyl/config.yml || die "Could not set the Wings port for the tunnel."
      fi
      echo "$API_PORT" > "$D/apiport"
      for p in $GAME_PORTS; do
        mysql panel -e "INSERT INTO allocations (node_id, ip, ip_alias, port, created_at, updated_at) SELECT $node_id, '0.0.0.0', '$PUBLIC_IP', $p, NOW(), NOW() FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM allocations WHERE node_id=$node_id AND port=$p)"
      done
      systemctl enable --now wings
      install_heal
      for _ in $(seq 1 30); do (echo > "/dev/tcp/127.0.0.1/$API_PORT") 2> /dev/null && break; sleep 2; done
      if (echo > "/dev/tcp/127.0.0.1/$API_PORT") 2> /dev/null; then node_ok=1; else say "Wings did not open its port"; fi
    fi
  fi
  local tunnel_flag=false panel_flag=false
  if [ "$CF_MODE" = 1 ]; then
    local code i
    for i in $(seq 1 15); do
      code=$(curl -s -o /dev/null -m 8 -w '%{http_code}' "https://$PANEL_DOMAIN/" || true)
      case "$code" in 200|301|302|403) panel_flag=true; break ;; esac
      sleep 4
    done
    if [ "$node_ok" = 1 ]; then
      for i in $(seq 1 15); do
        code=$(curl -s -o /dev/null -m 8 -w '%{http_code}' "https://$WINGS_DOMAIN/api/system" || true)
        case "$code" in 200|401|403) tunnel_flag=true; break ;; esac
        sleep 4
      done
    fi
    say "Tunnel check: panel=$panel_flag wings=$tunnel_flag"
  fi
  chown -R www-data:www-data "$PANEL"/* || true
  local wings_flag=false node_flag=false
  wings_ok && wings_flag=true
  [ "$node_ok" = 1 ] && node_flag=true
  cat > "$D/credentials.json" <<JSON
{"mode":"$([ "$CF_MODE" = 1 ] && echo cloudflare || echo default)","panel_domain":"$PANEL_DOMAIN","wings_domain":"$WINGS_DOMAIN","panel_ok":$panel_flag,"tunnel_ok":$tunnel_flag,"url":"$PANEL_URL","email":"$ADMIN_EMAIL","username":"$ADMIN_USER","password":"$ADMIN_PASS","ip":"$PUBLIC_IP","wings":$wings_flag,"node":$node_flag,"node_id":$node_id,"api_port":$API_PORT,"sftp_port":$SFTP_PORT,"game_ports":"$GAME_PORTS"}
JSON
  chmod 600 "$D/credentials.json"
}

step 1 "Preparing system" s_prepare
step 2 "PHP and web server" s_web
step 3 "Database and cache" s_db
step 4 "Panel files" s_files
step 5 "Panel setup and admin" s_setup
step 6 "Cloudflare Tunnel" s_tunnel
step 7 "Docker" s_docker
step 8 "Wings" s_wings
step 9 "Node and finish" s_node
echo "DONE" > "$STATE"
say "All done."
'''


def script_b64() -> str:
    return base64.b64encode(INSTALL_SCRIPT.encode()).decode()


# ----------------------------------------------------------------------------- bot integration
def setup(m):
    import discord

    bot = m.bot
    ORANGE = 0xFFA12B
    data_dir = os.path.join(m.BASE_DIR, "lc_data")
    os.makedirs(data_dir, mode=0o700, exist_ok=True)
    STORE = os.path.join(data_dir, "ptero.json")
    flows: Dict[str, asyncio.Task] = {}      # container -> watcher task

    def load() -> Dict[str, Any]:
        try:
            with open(STORE) as fh:
                return json.load(fh)
        except Exception:
            return {}

    def save(db: Dict[str, Any]):
        tmp = STORE + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(db, fh)
        os.replace(tmp, STORE)

    def embed(title: str, desc: str, color: int = ORANGE):
        return discord.Embed(title=title, description=desc, color=color)

    async def sh(container: str, script: str, timeout: int = 60) -> Tuple[int, str]:
        rc, out, err = await m.run_lxc_exec(container, ["bash", "-c", script], timeout=timeout)
        return rc, (out + ("\n" + err if err.strip() else "")).strip()

    def is_staff(uid: str) -> bool:
        return uid == str(m.MAIN_ADMIN_ID) or uid in m.admin_data.get("admins", [])

    def can_manage(uid: str, container: str) -> bool:
        if is_staff(uid):
            return True
        return any(v.get("container_name") == container for v in m.vps_data.get(uid, []))

    # ------------------------------------------------------------ checks and port setup
    async def preflight(container: str) -> Tuple[bool, str]:
        status = await m.get_container_status(container)
        if str(status).lower() != "running":
            return False, f"`{container}` is {status}. Start it first, then press Panel again."
        rc, out = await sh(container, ". /etc/os-release; echo \"${ID}-${VERSION_ID}\"; awk '/MemTotal/{print int($2/1024)}' /proc/meminfo; df -m --output=avail / | tail -1", 30)
        lines = [x.strip() for x in out.splitlines() if x.strip()]
        if rc != 0 or len(lines) < 3:
            return False, "Could not inspect the VPS. Try again in a minute."
        os_id, mem, disk = lines[0], int(lines[1]), int(lines[2])
        if os_id not in SUPPORTED_OS:
            return False, f"`{os_id}` is not supported. Use Ubuntu 22.04, Ubuntu 24.04 or Debian 12."
        if mem < MIN_RAM_MB:
            return False, f"This VPS has {mem} MB RAM. The panel needs about 1 GB or more."
        if disk < MIN_DISK_MB:
            return False, f"Only {disk} MB free disk. The panel needs about 6 GB."
        return True, os_id

    async def ensure_nesting(container: str):
        """Docker (Wings) needs security.nesting. A restart is needed if it was off."""
        try:
            cur = await m.execute_lxc(f"lxc config get {container} security.nesting")
        except Exception:
            return
        if str(cur).strip().lower() == "true":
            return
        await m.execute_lxc(f"lxc config set {container} security.nesting true")
        await m.execute_lxc(f"lxc restart {container}", timeout=120)
        for _ in range(30):
            try:
                rc, _ = await sh(container, "true", 10)
                if rc == 0:
                    return
            except Exception:
                pass
            await asyncio.sleep(2)

    def record_forward(user_id: str, container: str, port: int):
        conn = m.get_db()
        conn.execute("INSERT INTO port_forwards (user_id, vps_container, vps_port, host_port, created_at) VALUES (?, ?, ?, ?, ?)",
                     (user_id, container, port, port, datetime.now().isoformat()))
        conn.commit()
        conn.close()

    async def same_port_forward(user_id: str, container: str, port: int):
        await m.execute_lxc(f"lxc config device add {container} tcp_proxy_{port} proxy listen=tcp:0.0.0.0:{port} connect=tcp:127.0.0.1:{port}")
        await m.execute_lxc(f"lxc config device add {container} udp_proxy_{port} proxy listen=udp:0.0.0.0:{port} connect=udp:127.0.0.1:{port}")
        record_forward(user_id, container, port)

    async def plan_default_ip(owner: str, container: str, wings: bool) -> Dict[str, Any]:
        """Option 1: the bot's IP. Panel gets a forwarded port, wings/sftp/game ports are forwarded same-port."""
        ip = m.YOUR_SERVER_IP
        if not ip:
            raise RuntimeError("The bot has no server_ip configured, so it cannot build the default panel address.")
        panel_port = await m.create_port_forward(owner, container, 80)
        if not panel_port:
            raise RuntimeError("No free port left to forward the panel.")
        plan = {"mode": "default", "ip": ip, "panel_url": f"http://{ip}:{panel_port}", "api_port": 8080, "sftp_port": 2022, "game_ports": []}
        if wings:
            ports = []
            for _ in range(2 + GAME_PORT_COUNT):
                p = m.get_available_host_port()
                if not p or p in ports:
                    raise RuntimeError("Not enough free ports for Wings.")
                ports.append(p)
                await same_port_forward(owner, container, p)
            plan.update(api_port=ports[0], sftp_port=ports[1], game_ports=ports[2:])
        return plan

    async def plan_pinggy(owner: str, container: str, wings: bool) -> Dict[str, Any]:
        """Option 3: no public IP needed. Pinggy TCP tunnels give the panel (and SFTP and a game port) public addresses."""
        pg = getattr(m, "pinggy", None)
        if not pg:
            raise RuntimeError("Pinggy tunnels are not available on this host.")
        import asyncio, socket
        try:
            await pg.start(container, 80)
        except pg.TunnelError as exc:
            raise RuntimeError(str(exc))
        found = await pg.wait_address(container, 80, 40)
        if not found:
            raise RuntimeError("Pinggy did not give an address for the panel. The free plan allows very few tunnels per IP. "
                               "Add a Pinggy token with `./install.sh set pinggy_token <token>` and try again.")
        try:
            ip = await asyncio.get_running_loop().run_in_executor(None, socket.gethostbyname, found["host"])
        except Exception:
            ip = found["host"]
        plan = {"mode": "pinggy", "ip": ip, "panel_url": f"http://{found['host']}:{found['public_port']}",
                "api_port": 8080, "sftp_port": 2022, "game_ports": []}
        if wings:
            plan["game_ports"] = [25565]
            for extra in (2022, 25565):     # best effort: the free plan may refuse more than one tunnel
                try:
                    await pg.start(container, extra)
                except Exception:
                    m.logger.warning("pinggy tunnel for %s port %s failed", container, extra)
        return plan

    async def plan_cloudflare(owner: str, container: str, wings: bool, cf: Dict[str, Any]) -> Dict[str, Any]:
        """Option 2: panel and Wings API go through the tunnel. SFTP and game ports still need the bot's IP."""
        ip = m.YOUR_SERVER_IP
        plan = {"mode": "cloudflare", "ip": ip or "", "panel_url": f"https://{cf['panel_domain']}", "api_port": 8080,
                "sftp_port": 2022, "game_ports": [], "panel_domain": cf["panel_domain"],
                "wings_domain": cf["wings_domain"], "cf_token": cf["cf_token"]}
        if wings:
            if not ip:
                raise RuntimeError("The bot has no server_ip configured, so it cannot give you SFTP and game ports.")
            ports = []
            for _ in range(1 + GAME_PORT_COUNT):
                p = m.get_available_host_port()
                if not p or p in ports:
                    raise RuntimeError("Not enough free ports for Wings.")
                ports.append(p)
                await same_port_forward(owner, container, p)
            plan.update(sftp_port=ports[0], game_ports=ports[1:])
        return plan

    # ------------------------------------------------------------ install runner
    async def start_install(container: str, owner: str, requester: str, answers: Dict[str, Any], plan: Dict[str, Any], channel):
        brand = clean_brand(m.get_setting("panel_brand", DEFAULT_BRAND))
        opts = {"PANEL_URL": plan["panel_url"], "PUBLIC_IP": plan["ip"], "ADMIN_EMAIL": answers["email"],
                "ADMIN_USER": answers["user"], "ADMIN_PASS": answers["password"], "TZ_NAME": answers["tz"],
                "WANT_WINGS": 1 if answers["wings"] else 0, "API_PORT": plan["api_port"], "SFTP_PORT": plan["sftp_port"],
                "GAME_PORTS": " ".join(str(p) for p in plan["game_ports"]), "NODE_NAME": brand, "BRAND": brand,
                "CF_MODE": 1 if plan["mode"] == "cloudflare" else 0, "CF_TOKEN": plan.get("cf_token", ""),
                "PANEL_DOMAIN": plan.get("panel_domain", ""), "WINGS_DOMAIN": plan.get("wings_domain", "")}
        env_b64 = base64.b64encode(build_env(opts).encode()).decode()
        prep = (f"mkdir -p {WORKDIR} && umask 077 && echo {env_b64} | base64 -d > {WORKDIR}/env && "
                f"echo {script_b64()} | base64 -d > {WORKDIR}/install.sh && chmod 700 {WORKDIR}/install.sh && rm -f {WORKDIR}/state")
        rc, out = await sh(container, prep, 60)
        if rc != 0:
            raise RuntimeError(f"Could not write the installer: {out[-300:]}")
        try:  # the VPS (and so the panel and node) comes back by itself after a host reboot
            await m.execute_lxc(f"lxc config set {container} boot.autostart true")
        except Exception:
            m.logger.warning("could not set boot.autostart on %s", container)
        await launch(container)
        db = load()
        db[container] = {"owner": owner, "mode": plan["mode"], "ip": plan["ip"], "url": plan["panel_url"],
                         "wings": answers["wings"], "started": time.time(), "status": "running"}
        save(db)
        if channel is not None:        # Discord flow posts live progress; the web panel polls read_state itself
            await watch(container, requester, channel, plan)

    HEAL_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "wings-heal.sh")

    async def deploy_heal(container: str, interval: int = 300) -> Tuple[bool, str]:
        """Put wings-heal inside the VPS and run it: repairs Wings now, then re-checks the node every 5 minutes."""
        try:
            with open(HEAL_SCRIPT, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode()
        except OSError as exc:
            return False, f"tools/wings-heal.sh is missing from the bot folder ({exc.__class__.__name__})."
        script = ("set -e; echo '%s' | base64 -d > /usr/local/sbin/wings-heal; chmod 755 /usr/local/sbin/wings-heal; "
                  "HEAL_INTERVAL=%d bash /usr/local/sbin/wings-heal install 2>&1 | tail -n 25" % (b64, int(interval)))
        try:
            rc, out = await sh(container, script, 600)
        except Exception as exc:
            return False, f"Could not reach the VPS: {exc}"
        return rc == 0, out[-900:]

    async def launch(container: str):
        rc, out = await sh(container, f"cd {WORKDIR} && (flock -n {WORKDIR}/lock bash {WORKDIR}/install.sh > {WORKDIR}/log 2>&1 < /dev/null &) ; sleep 1; echo started", 30)
        if rc != 0:
            raise RuntimeError(f"Could not start the installer: {out[-300:]}")

    async def read_state(container: str) -> Dict[str, Any]:
        try:
            rc, out = await sh(container, f"cat {WORKDIR}/state 2>/dev/null || true", 20)
        except Exception:
            return {"kind": "unreachable"}
        return parse_state(out)

    async def read_log(container: str, lines: int = 25) -> str:
        try:
            rc, out = await sh(container, f"tail -n {lines} {WORKDIR}/log 2>/dev/null", 20)
        except Exception as exc:
            return f"(could not read log: {exc})"
        return out[-1500:] or "(log is empty)"

    async def read_creds(container: str) -> Optional[Dict[str, Any]]:
        try:
            rc, out = await sh(container, f"cat {WORKDIR}/credentials.json", 20)
            return json.loads(out) if rc == 0 else None
        except Exception:
            return None

    class RetryView(discord.ui.View):
        def __init__(self, container: str, requester: str, plan: Dict[str, Any]):
            super().__init__(timeout=3600)
            self.container, self.requester, self.plan = container, requester, plan

        @discord.ui.button(label="Retry", style=discord.ButtonStyle.primary)
        async def retry(self, interaction: discord.Interaction, _b):
            if not can_manage(str(interaction.user.id), self.container):
                return await interaction.response.send_message("Not your VPS.", ephemeral=True)
            if self.container in flows and not flows[self.container].done():
                return await interaction.response.send_message("Already running.", ephemeral=True)
            await interaction.response.send_message("Resuming the install from the failed step.", ephemeral=True)
            try:
                await launch(self.container)
            except Exception as exc:
                return await interaction.followup.send(embed=m.create_error_embed("Could not restart", str(exc)), ephemeral=True)
            await watch(self.container, self.requester, interaction.channel, self.plan)

        @discord.ui.button(label="Show log", style=discord.ButtonStyle.secondary)
        async def log(self, interaction: discord.Interaction, _b):
            if not can_manage(str(interaction.user.id), self.container):
                return await interaction.response.send_message("Not your VPS.", ephemeral=True)
            await interaction.response.defer(ephemeral=True)
            text = await read_log(self.container, 30)
            await interaction.followup.send(f"```\n{text[-1800:]}\n```", ephemeral=True)

    class DoneView(discord.ui.View):
        def __init__(self, container: str):
            super().__init__(timeout=None)
            self.container = container

        @discord.ui.button(label="Show login", style=discord.ButtonStyle.success)
        async def show(self, interaction: discord.Interaction, _b):
            if not can_manage(str(interaction.user.id), self.container):
                return await interaction.response.send_message("Only the VPS owner can see this.", ephemeral=True)
            await interaction.response.defer(ephemeral=True)
            c = await read_creds(self.container)
            if not c:
                return await interaction.followup.send("Could not read the login. Try again in a moment.", ephemeral=True)
            extra = f"**Wings FQDN:** `{c['wings_domain']}`\n" if c.get("mode") == "cloudflare" else ""
            await interaction.followup.send(embed=embed("Panel login",
                f"**URL:** {c['url']}\n{extra}**Email:** `{c['email']}`\n**Username:** `{c['username']}`\n**Password:** ||`{c['password']}`||\n\n"
                "Change the password after you sign in.", 0x00FF88), ephemeral=True)

    async def watch(container: str, requester: str, channel, plan: Dict[str, Any]):
        msg = await channel.send(content=f"<@{requester}>", embed=embed("Installing Pterodactyl Panel", progress_text({"kind": "none"})))

        async def loop():
            last = None
            started = time.time()
            skipped: set = set()
            miss = 0
            while True:
                await asyncio.sleep(5)
                st = await read_state(container)
                if st["kind"] == "unreachable":
                    miss += 1
                    if miss > 24:
                        await msg.edit(embed=embed("Lost contact", "The VPS stopped answering. Start it and press Panel to resume.", 0xFF3366))
                        return
                    continue
                miss = 0
                if not plan.get("wings_expected", True):
                    skipped.update({DOCKER_STEP, WINGS_STEP})
                if plan.get("mode") != "cloudflare":
                    skipped.add(TUNNEL_STEP)
                if st["kind"] == "done":
                    c = await read_creds(container) or {}
                    if c.get("wings"):
                        await msg.edit(embed=embed("Almost done", "Installing the node self-heal (checks Wings every 5 minutes)…"))
                        healed, _out = await deploy_heal(container)
                        if healed and not c.get("node"):
                            c = await read_creds(container) or c
                    skip = set() if c.get("wings") else {DOCKER_STEP, WINGS_STEP}
                    if c.get("mode") != "cloudflare":
                        skip.add(TUNNEL_STEP)
                    lines = [progress_text(st, skip), "", f"**Panel:** {plan['panel_url']}"]
                    cf = c.get("mode") == "cloudflare"
                    if cf and c.get("node") and c.get("tunnel_ok"):
                        lines.append(f"**Node:** online through Cloudflare (`{c['wings_domain']}`). SFTP port `{plan['sftp_port']}`, game ports: `{' '.join(str(p) for p in plan['game_ports'])}` on `{plan['ip']}`")
                    elif cf and (c.get("node") or not c.get("panel_ok")):
                        lines.append(f"**Almost there:** I could not reach your hostnames yet. In Cloudflare Zero Trust > Networks > Tunnels > your tunnel > **Public Hostname**, add (HTTP only):\n"
                                     f"`{c.get('panel_domain')}` > `localhost:80`\n`{c.get('wings_domain')}` > `localhost:8080`\n"
                                     "The node turns online by itself a minute after both exist.")
                    elif c.get("node"):
                        lines.append(f"**Node:** ready, Wings is online on port `{plan['api_port']}`. Game ports: `{' '.join(str(p) for p in plan['game_ports'])}`")
                    elif c.get("wings"):
                        lines.append("**Node:** Wings is installed but the node did not come online. Open the panel, check Admin > Nodes.")
                    else:
                        lines.append("**Wings:** not installed (Docker could not run in this VPS, or you chose no). The panel works; add a node on another machine.")
                    db = load()
                    db.setdefault(container, {})["status"] = "done"
                    save(db)
                    await msg.edit(embed=embed("Panel is ready", "\n".join(lines), 0x00FF88), view=DoneView(container))
                    return
                if st["kind"] == "fail":
                    log = await read_log(container, 12)
                    secret = [plan.get("cf_token", "")]
                    await msg.edit(embed=embed("Install stopped", redact(f"{progress_text(st, skipped)}\n\n**Why:** `{st['msg'][:200]}`\n```\n{log[-700:]}\n```\nPress **Retry** to continue from this step.", secret), 0xFF3366),
                                   view=RetryView(container, requester, plan))
                    return
                key = (st.get("kind"), st.get("idx"))
                if key != last:
                    last = key
                    await msg.edit(embed=embed("Installing Pterodactyl Panel", progress_text(st, skipped) + "\n\nThis takes about 10 to 20 minutes."))
                if time.time() - started > 3600:
                    await msg.edit(embed=embed("Taking too long", "The install ran for over an hour. Press Panel again to check on it.", 0xFF3366))
                    return

        task = asyncio.create_task(loop())
        flows[container] = task

        def cleanup(_t):
            flows.pop(container, None)
        task.add_done_callback(cleanup)

    # ------------------------------------------------------------ UI: IP choice, token, questions
    class Questions(discord.ui.Modal, title="Panel setup (5 quick questions)"):
        def __init__(self, container: str, owner: str, plan: Dict[str, Any]):
            super().__init__()
            self.container, self.owner, self.plan = container, owner, plan
            self.email = discord.ui.TextInput(label="1. Admin email", placeholder="you@example.com", max_length=120)
            self.user = discord.ui.TextInput(label="2. Admin username", default="admin", max_length=32)
            self.pw = discord.ui.TextInput(label="3. Password (empty = we generate one)", required=False, max_length=64)
            self.tz = discord.ui.TextInput(label="4. Timezone", default="Asia/Kolkata", max_length=40)
            self.wings = discord.ui.TextInput(label="5. Install Wings too? (yes/no)", default="yes", max_length=3)
            for it in (self.email, self.user, self.pw, self.tz, self.wings):
                self.add_item(it)

        async def on_submit(self, interaction: discord.Interaction):
            answers, problem = validate_answers(self.email.value, self.user.value, self.pw.value, self.tz.value, self.wings.value)
            if problem:
                return await interaction.response.send_message(embed=m.create_error_embed("Check your answers", problem), ephemeral=True)
            await interaction.response.defer(ephemeral=True)
            plan = dict(self.plan)
            try:
                if answers["wings"]:
                    await ensure_nesting(self.container)
                if plan["mode"] == "default":
                    plan = await plan_default_ip(self.owner, self.container, answers["wings"])
                elif plan["mode"] == "cloudflare":
                    plan = await plan_cloudflare(self.owner, self.container, answers["wings"], plan)
                plan["wings_expected"] = answers["wings"]
                await interaction.followup.send("Starting. Progress will appear in this channel.", ephemeral=True)
                await start_install(self.container, self.owner, str(interaction.user.id), answers, plan, interaction.channel)
            except Exception as exc:
                m.logger.exception("ptero start failed")
                await interaction.followup.send(embed=m.create_error_embed("Could not start", str(exc)), ephemeral=True)

    class CFModal(discord.ui.Modal, title="Cloudflare Tunnel details"):
        def __init__(self, container: str, owner: str):
            super().__init__()
            self.container, self.owner = container, owner
            self.token = discord.ui.TextInput(label="1. Tunnel token", placeholder="Starts with eyJ... (from Zero Trust > Tunnels)",
                                              style=discord.TextStyle.paragraph, max_length=900)
            self.panel = discord.ui.TextInput(label="2. Panel FQDN", placeholder="panel.yourdomain.com", max_length=200)
            self.wings = discord.ui.TextInput(label="3. Wings FQDN (different name)", placeholder="node.yourdomain.com", max_length=200)
            for it in (self.token, self.panel, self.wings):
                self.add_item(it)

        async def on_submit(self, interaction: discord.Interaction):
            tok = parse_cf_token(self.token.value)
            if not tok:
                return await interaction.response.send_message(embed=m.create_error_embed("Token not recognised",
                    "That is not a Cloudflare tunnel token. In Zero Trust > Networks > Tunnels, open your tunnel and copy the long text that starts with `eyJ`."), ephemeral=True)
            doms, problem = parse_domains(self.panel.value, self.wings.value)
            if problem:
                return await interaction.response.send_message(embed=m.create_error_embed("Check the FQDNs", problem), ephemeral=True)
            plan = {"mode": "cloudflare", "cf_token": tok, "panel_domain": doms[0], "wings_domain": doms[1]}
            await interaction.response.send_message(embed=embed("Cloudflare details saved",
                f"**Panel:** `{doms[0]}`\n**Wings:** `{doms[1]}`\n\n"
                "Make sure these two **Public Hostnames** exist in your tunnel (HTTP only):\n"
                f"`{doms[0]}` > `localhost:80`\n`{doms[1]}` > `localhost:8080`\n\n"
                "Press Continue for the 5 short questions."),
                view=ContinueView(self.container, self.owner, plan), ephemeral=True)

    class ContinueView(discord.ui.View):
        def __init__(self, container: str, owner: str, plan: Dict[str, Any]):
            super().__init__(timeout=900)
            self.container, self.owner, self.plan = container, owner, plan

        @discord.ui.button(label="Continue", style=discord.ButtonStyle.success)
        async def go(self, interaction: discord.Interaction, _b):
            if not can_manage(str(interaction.user.id), self.container):
                return await interaction.response.send_message("Not your VPS.", ephemeral=True)
            await interaction.response.send_modal(Questions(self.container, self.owner, self.plan))

    class CFReadyView(discord.ui.View):
        def __init__(self, container: str, owner: str):
            super().__init__(timeout=900)
            self.container, self.owner = container, owner

        @discord.ui.button(label="I have the token, continue", style=discord.ButtonStyle.success)
        async def go(self, interaction: discord.Interaction, _b):
            if not can_manage(str(interaction.user.id), self.container):
                return await interaction.response.send_message("Not your VPS.", ephemeral=True)
            await interaction.response.send_modal(CFModal(self.container, self.owner))

    class IPChoiceView(discord.ui.View):
        def __init__(self, container: str, owner: str):
            super().__init__(timeout=900)
            self.container, self.owner = container, owner

        @discord.ui.button(label="1. Default IP (from the bot)", style=discord.ButtonStyle.success)
        async def default(self, interaction: discord.Interaction, _b):
            if not can_manage(str(interaction.user.id), self.container):
                return await interaction.response.send_message("Not your VPS.", ephemeral=True)
            await interaction.response.send_modal(Questions(self.container, self.owner, {"mode": "default"}))

        @discord.ui.button(label="2. Cloudflare Tunnel (token)", style=discord.ButtonStyle.primary)
        async def custom(self, interaction: discord.Interaction, _b):
            if not can_manage(str(interaction.user.id), self.container):
                return await interaction.response.send_message("Not your VPS.", ephemeral=True)
            await interaction.response.send_message(embed=embed("Cloudflare Tunnel", CF_HELP), view=CFReadyView(self.container, self.owner), ephemeral=True)

    # ------------------------------------------------------------ entry point
    async def open_panel_flow(interaction: discord.Interaction, container: str, owner: str):
        uid = str(interaction.user.id)
        if not can_manage(uid, container):
            return await interaction.response.send_message(embed=m.create_error_embed("Access Denied", "This is not your VPS."), ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            running = container in flows and not flows[container].done()
            if running:
                return await interaction.followup.send(embed=embed("Already installing", "An install is running for this VPS. Watch the progress message in the channel."), ephemeral=True)
            st = await read_state(container) if str(await m.get_container_status(container)).lower() == "running" else {"kind": "none"}
            if st["kind"] == "done":
                return await interaction.followup.send(embed=embed("Panel already installed", "Press the button to see your login."), view=DoneView(container), ephemeral=True)
            if st["kind"] in ("run", "fail"):
                old = load().get(container) or {}
                plan = {"panel_url": old.get("url", "?"), "mode": old.get("mode", "default"), "api_port": 8080, "sftp_port": 2022, "game_ports": []}
                await interaction.followup.send("An earlier install was found. Resuming it.", ephemeral=True)
                await launch(container)
                return await watch(container, uid, interaction.channel, plan)
            ok, info = await preflight(container)
            if not ok:
                return await interaction.followup.send(embed=m.create_error_embed("Cannot install here", info), ephemeral=True)
            await interaction.followup.send(embed=embed("Pterodactyl Panel",
                f"VPS `{container}` ({info}) is ready.\n\n**Which IP should your panel use?**\n"
                "**1. Default IP:** the IP the bot gave you. Ports are forwarded for you.\n"
                "**2. Cloudflare Tunnel:** use your own domain. You give a Cloudflare token and two FQDNs; the panel gets https and the node stays online. I explain every field on the next screen.\n\n"
                "After this I ask 5 short questions."), view=IPChoiceView(container, owner), ephemeral=True)
        except Exception as exc:
            m.logger.exception("ptero flow failed")
            await interaction.followup.send(embed=m.create_error_embed("Panel setup failed", f"`{type(exc).__name__}: {exc}`"), ephemeral=True)

    # ------------------------------------------------------------ ManageView button
    orig_add = m.ManageView.add_action_buttons

    def patched_add(self):
        orig_add(self)
        try:
            if self.is_shared and not self.is_admin:
                return
            btn = discord.ui.Button(label="Panel", emoji="🦅", style=discord.ButtonStyle.primary)

            async def on_click(interaction: discord.Interaction, view=self):
                if view.selected_index is None:
                    return await interaction.response.send_message("Select a VPS first.", ephemeral=True)
                idx = view.actual_index if view.is_shared else view.indices[view.selected_index]
                v = m.vps_data[view.owner_id][idx]
                await open_panel_flow(interaction, v["container_name"], view.owner_id)

            btn.callback = on_click
            self.add_item(btn)
        except Exception:
            m.logger.exception("Could not add the Panel button")

    m.ManageView.add_action_buttons = patched_add

    # ------------------------------------------------------------ .ptero command
    @bot.command(name="ptero")
    async def ptero_cmd(ctx, container: str = ""):
        uid = str(ctx.author.id)
        if not container:
            mine = [v["container_name"] for v in m.vps_data.get(uid, [])]
            if len(mine) != 1:
                names = ", ".join(f"`{n}`" for n in mine) or "none"
                return await ctx.send(embed=embed("Pterodactyl Panel", f"Use `{m.PREFIX}ptero <container>` or press **Panel** in `{m.PREFIX}manage`.\nYour VPS: {names}"))
            container = mine[0]
        if not can_manage(uid, container):
            return await ctx.send(embed=m.create_error_embed("Access Denied", "This is not your VPS."))
        owner = uid
        for o, lst in m.vps_data.items():
            if any(v.get("container_name") == container for v in lst):
                owner = o
        view = discord.ui.View(timeout=300)
        b = discord.ui.Button(label="Set up panel", emoji="🦅", style=discord.ButtonStyle.primary)

        async def go(interaction: discord.Interaction):
            await open_panel_flow(interaction, container, owner)
        b.callback = go
        view.add_item(b)
        await ctx.send(embed=embed("Pterodactyl Panel", f"Install a panel on `{container}`."), view=view)

    @bot.command(name="wheal", aliases=["nodeheal"])
    async def wheal_cmd(ctx, container: str = ""):
        """Repair Wings now and keep re-checking every 5 minutes (wings-heal)."""
        uid = str(ctx.author.id)
        if not container:
            mine = [v["container_name"] for v in m.vps_data.get(uid, [])]
            if len(mine) != 1:
                return await ctx.send(embed=embed("Node heal", f"Use `{m.PREFIX}wheal <container>`."))
            container = mine[0]
        if not can_manage(uid, container):
            return await ctx.send(embed=m.create_error_embed("Access Denied", "This is not your VPS."))
        note = await ctx.send(embed=embed("Node heal", f"Repairing Wings on `{container}`… this can take a minute."))
        ok, out = await deploy_heal(container)
        await note.edit(embed=embed("Node healed" if ok else "Heal did not finish",
                                    f"```\n{out or 'no output'}\n```" + ("\nWings is re-checked every 5 minutes from now on." if ok else ""),
                                    0x00FF88 if ok else 0xFF3366))

    def record(container: str) -> Dict[str, Any]:
        return load().get(container, {})

    def mark(container: str, status: str):
        db = load()
        if container in db:
            db[container]["status"] = status
            save(db)

    def busy(container: str) -> bool:
        t = flows.get(container)
        return bool(t and not t.done())

    async def prepare_plan(owner: str, container: str, answers: Dict[str, Any], mode: str, cf: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Same steps the Discord questions modal runs: nesting, ports, plan. Used by the web panel."""
        if answers["wings"]:
            await ensure_nesting(container)
        if mode == "cloudflare":
            plan = await plan_cloudflare(owner, container, answers["wings"], cf or {})
        elif mode == "pinggy":
            plan = await plan_pinggy(owner, container, answers["wings"])
        else:
            plan = await plan_default_ip(owner, container, answers["wings"])
        plan["wings_expected"] = answers["wings"]
        return plan

    import types
    m.ptero = types.SimpleNamespace(
        STEPS=STEPS, DOCKER_STEP=DOCKER_STEP, WINGS_STEP=WINGS_STEP, TUNNEL_STEP=TUNNEL_STEP,
        preflight=preflight, prepare_plan=prepare_plan, deploy_heal=deploy_heal, start_install=start_install, launch=launch,
        read_state=read_state, read_log=read_log, read_creds=read_creds, record=record, mark=mark, busy=busy,
        validate_answers=validate_answers, parse_cf_token=parse_cf_token, parse_domains=parse_domains, redact=redact,
    )
    m.logger.info("AxionHost Pterodactyl installer loaded")
