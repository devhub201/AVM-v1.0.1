"""Pinggy tunnels for ports inside a VPS (v1.0).

Why: most hosts cannot give every customer a public IP. A Pinggy TCP tunnel gives a public `host:port` for any
port inside the VPS, so a game server (Minecraft 25565, Pterodactyl SFTP, anything) can be joined from outside.

How: each tunnel is a small watchdog script inside the VPS (/root/.lc_pinggy/<port>.sh) that runs
`ssh -R0:localhost:<port> tcp@<pinggy host>` in a loop. Free Pinggy tunnels end after about 60 minutes and
get a NEW random public port when they reconnect, so the script reconnects by itself and the panel always
reads the newest address from the log. With a Pinggy token (`./install.sh set pinggy_token <token>`) the
limits are lifted and the address is stable when a port is reserved in the Pinggy dashboard.

Uses the bot's own helpers (cexec, sh_install_missing, parse_pinggy_log, PINGGY_* settings), so it works for
local LXC and for SSH nodes alike.
"""

import re
import types
from typing import Any, Dict, List, Optional

DIR = "/root/.lc_pinggy"
MAX_PORT = 65535


class TunnelError(Exception):
    """Message is safe to show to the user."""


def parse_listing(text: str, parse_log) -> List[Dict[str, Any]]:
    """Turn the output of the list script into [{port, alive, host, public_port, error}]."""
    out: List[Dict[str, Any]] = []
    for chunk in (text or "").split("##T ")[1:]:
        head, _, log = chunk.partition("\n")
        parts = head.split()
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        found = parse_log(log)
        err = ""
        if not found:
            rows = [r.strip() for r in re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", log).replace("\r", "").splitlines() if r.strip()]
            err = " ".join(rows[-2:])[:200]
        out.append({"port": int(parts[0]), "alive": parts[1] == "1", "host": found[0] if found else "",
                    "public_port": found[1] if found else 0, "error": "" if found else err})
    return sorted(out, key=lambda t: t["port"])


def start_script(port: int, hosts: List[str], user: str) -> str:
    hostlist = " ".join(hosts)
    return f'''D={DIR}; P={port}
mkdir -p $D
if [ -f $D/$P.pid ] && kill -0 "$(cat $D/$P.pid)" 2>/dev/null; then echo REUSE; exit 0; fi
cat > $D/$P.sh <<'EOS'
#!/bin/sh
# Pinggy watchdog for port {port}: reconnects when the tunnel drops or the free 60 minute limit ends.
while true; do
  for H in {hostlist}; do
    ssh -p 443 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -o ConnectTimeout=15 -o BatchMode=yes -R0:localhost:{port} {user}@$H > {DIR}/{port}.log 2>&1 < /dev/null
    sleep 3
  done
done
EOS
chmod 700 $D/$P.sh
rm -f $D/$P.log
nohup sh $D/$P.sh >/dev/null 2>&1 </dev/null &
echo $! > $D/$P.pid
echo STARTED
'''


def stop_script(port: int) -> str:
    return (f'D={DIR}; P={port}; [ -f $D/$P.pid ] && {{ kill "$(cat $D/$P.pid)" 2>/dev/null; }}; '
            f'pkill -f "R0:localhost:$P " 2>/dev/null; rm -f $D/$P.pid $D/$P.sh $D/$P.log; echo STOPPED; exit 0')


LIST_SCRIPT = (f'D={DIR}; for f in $D/*.pid; do [ -f "$f" ] || continue; p=$(basename "$f" .pid); '
               f'if kill -0 "$(cat "$f")" 2>/dev/null; then a=1; else a=0; fi; echo "##T $p $a"; tail -c 700 $D/$p.log 2>/dev/null; echo; done; exit 0')


def setup(m):
    async def listing(container: str) -> List[Dict[str, Any]]:
        rc, out, _ = await m.cexec(container, LIST_SCRIPT, 20, "listing Pinggy tunnels")
        return parse_listing(out, m.parse_pinggy_log)

    async def start(container: str, port: int) -> Dict[str, Any]:
        if not isinstance(port, int) or not 1 <= port <= MAX_PORT:
            raise TunnelError("Port must be between 1 and 65535.")
        if port == 22:
            raise TunnelError("Use the SSH button for port 22.")
        if (await m.get_container_status(container)) != "running":
            raise TunnelError("Start the server first.")
        rc, _, err = await m.cexec(container, m.sh_install_missing(["client"]), 300, "installing the SSH client")
        if rc != 0:
            raise TunnelError(f"Could not install the SSH client in the server: {err.strip()[:200] or 'unknown error'}")
        await m.ensure_dns(container, m.PINGGY_HOSTS[0])
        rc, out, err = await m.cexec(container, start_script(port, list(m.PINGGY_HOSTS), m.PINGGY_USER), 25, "starting the Pinggy tunnel")
        if rc != 0:
            raise TunnelError(f"Could not start the tunnel: {(err or out).strip()[:200]}")
        return {"reused": out.strip() == "REUSE"}

    async def wait_address(container: str, port: int, seconds: int = 25) -> Optional[Dict[str, Any]]:
        import asyncio
        for _ in range(int(seconds / 1.5)):
            for t in await listing(container):
                if t["port"] == port and t["host"]:
                    return t
            await asyncio.sleep(1.5)
        return None

    async def stop(container: str, port: int):
        if not isinstance(port, int) or not 1 <= port <= MAX_PORT:
            raise TunnelError("Port must be between 1 and 65535.")
        await m.cexec(container, stop_script(port), 20, "stopping the Pinggy tunnel")

    m.pinggy = types.SimpleNamespace(listing=listing, start=start, stop=stop, wait_address=wait_address, TunnelError=TunnelError)
    m.logger.info("Legacy Cloud Pinggy tunnels loaded")
