"""AxionHost — free public addresses through playit.gg.

For hosts with no public IPv4 (NAT / shared IP). After a one-time `.playit setup` (approve a link in the browser):
  * the playit agent is installed and kept running on the bot's machine,
  * every new port forward gets its own playit tunnel, created through the playit API,
  * the bot shows the playit address instead of `server_ip:port`, and removes the tunnel with the forward.

Everything here was written against the open-source client (github.com/playit-cloud/playit-agent, packages/api_client):
  POST https://api.playit.gg/claim/setup, /claim/exchange            (no auth)
  POST https://api.playit.gg/v1/agents/rundata, /v1/tunnels/create   (Authorization: Agent-Key <secret>)
  POST https://api.playit.gg/tunnels/delete
Responses are {"status": "success"|"fail"|"error", "data": ...}.

If playit refuses to let an agent key create tunnels (free-plan or scope limits), the bot says so and falls back to
`.playit link <host_port>`: create the tunnel once in the playit dashboard (origin 127.0.0.1:<host_port>) and the bot reads its address.
"""
import asyncio
import json
import os
import secrets
import types
from typing import Any, Dict, Optional

import aiohttp

API_BASE = os.environ.get("PLAYIT_API_BASE", "https://api.playit.gg").rstrip("/")
AGENT_VERSION = "legacy-cloud 1.0"
SECRET_FILE = "/etc/playit/playit.toml"

FAIL_TEXT = {
    "RequiresVerifiedAccount": "Verify your email on playit.gg first (Account → Settings), then try again.",
    "RequiresPlayitPremium": "This needs playit Premium. Free accounts only get a few tunnels.",
    "PublicPortRequiresPlayitPremium": "Choosing a public port needs playit Premium.",
    "RegionRequiresPlayitPremium": "That playit region needs Premium.",
    "AgentNotFound": "playit does not know this agent. Run `.playit reset` and `.playit setup` again.",
    "AgentVersionTooOld": "The playit agent is too old. Re-run `.playit setup` to update it.",
    "InvalidTunnelConfig": "playit refused the tunnel settings.",
    "InvalidPortCount": "playit refused the port count.",
}


class PlayitError(Exception):
    """Readable error; `.code` is the playit failure name when there is one."""
    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


async def api_call(path: str, body: Optional[Dict[str, Any]] = None, key: str = "", timeout: float = 20) -> Any:
    headers = {"Content-Type": "application/json", "User-Agent": AGENT_VERSION}
    if key:
        headers["Authorization"] = "Agent-Key " + key.strip()
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
            async with s.post(API_BASE + path, json=body if body is not None else {}, headers=headers) as r:
                text = await r.text()
                if r.status == 429:
                    raise PlayitError("playit is rate limiting us — try again in a minute.", "RateLimited")
                try:
                    res = json.loads(text)
                except ValueError:
                    raise PlayitError(f"playit sent an unexpected answer (HTTP {r.status}).", "BadResponse")
    except PlayitError:
        raise
    except Exception as e:
        raise PlayitError(f"Could not reach playit.gg: {e.__class__.__name__}", "Network")
    status = res.get("status")
    data = res.get("data")
    if status == "success":
        return data
    if status == "fail":
        code = data if isinstance(data, str) else json.dumps(data)
        raise PlayitError(FAIL_TEXT.get(code, f"playit said: {code}"), code)
    detail = data if isinstance(data, (str, dict)) else status
    code = ""
    if isinstance(detail, dict):
        code = str(detail.get("type", "")) + ":" + str(detail.get("data", ""))
    raise PlayitError(f"playit error: {detail}", code or "Error")


def tunnel_body(agent_id: str, local_port: int, kind: str, name: str) -> Dict[str, Any]:
    """kind: minecraft | bedrock | both | tcp | udp"""
    ports = {
        "minecraft": {"type": "tunnel-type", "details": "minecraft-java"},
        "bedrock": {"type": "tunnel-type", "details": "minecraft-bedrock"},
        "tcp": {"type": "custom-tcp", "details": 1},
        "udp": {"type": "custom-udp", "details": 1},
        "both": {"type": "custom-both", "details": 1},
    }[kind]
    return {
        "ports": ports,
        "origin": {"type": "agent", "data": {"agent_id": agent_id, "config": {"fields": [
            {"name": "local_ip", "value": "127.0.0.1"}, {"name": "local_port", "value": str(int(local_port))}]}}},
        "enabled": True, "alloc": None, "name": name[:40], "firewall_id": None,
    }


def kind_for(vps_port: int) -> str:
    return {25565: "minecraft", 19132: "bedrock"}.get(int(vps_port), "both")


def find_tunnel(rundata: Dict[str, Any], tunnel_id: str = "", local_port: int = 0) -> Optional[Dict[str, Any]]:
    for t in (rundata or {}).get("tunnels", []):
        if tunnel_id and t.get("id") == tunnel_id:
            return t
        if local_port:
            for f in (t.get("agent_config") or {}).get("fields", []):
                if f.get("name") == "local_port" and str(f.get("value")) == str(local_port):
                    return t
    return None


INSTALL_SCRIPT = r'''
set -e
export DEBIAN_FRONTEND=noninteractive
if ! command -v playitd >/dev/null 2>&1 && [ ! -x /opt/playit/playitd ]; then
  command -v apt-get >/dev/null 2>&1 || { echo "NO_APT"; exit 3; }
  apt-get update -y >/dev/null
  apt-get install -y curl gnupg ca-certificates >/dev/null
  curl -SsL https://playit-cloud.github.io/ppa/key.gpg | gpg --dearmor > /etc/apt/trusted.gpg.d/playit.gpg
  echo "deb [signed-by=/etc/apt/trusted.gpg.d/playit.gpg] https://playit-cloud.github.io/ppa/data ./" > /etc/apt/sources.list.d/playit-cloud.list
  apt-get update -y >/dev/null
  apt-get install -y --no-install-recommends playit >/dev/null
fi
mkdir -p /etc/playit
( umask 077; printf 'secret_key = "%s"\n' "$PLAYIT_KEY" > /etc/playit/playit.toml )
chown root:playit /etc/playit/playit.toml 2>/dev/null || true
chmod 640 /etc/playit/playit.toml
systemctl daemon-reload >/dev/null 2>&1 || true
systemctl enable playit >/dev/null 2>&1 || true
systemctl restart playit
sleep 2
systemctl is-active playit
'''


async def run_shell(script: str, env_extra: Dict[str, str], timeout: float = 420):
    env = dict(os.environ)
    env.update(env_extra)
    proc = await asyncio.create_subprocess_exec("bash", "-c", script, env=env,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", "timed out"
    return proc.returncode, out.decode(errors="replace").strip(), err.decode(errors="replace").strip()


def setup(m):
    bot = m.bot
    state: Dict[str, Any] = {"agent_id": "", "claim": None, "warned": False}

    # ---------------------------------------------------------------- storage
    def key() -> str:
        return (m.get_setting("playit_secret", "") or "").strip()

    def enabled() -> bool:
        return bool(key()) and m.get_setting("playit_enabled", "1") != "0"

    def load_map() -> Dict[str, Dict[str, Any]]:
        try:
            return json.loads(m.get_setting("playit_map", "{}") or "{}")
        except ValueError:
            return {}

    def save_map(d: Dict[str, Dict[str, Any]]):
        m.set_setting("playit_map", json.dumps(d))

    def address_for(host_port) -> str:
        rec = load_map().get(str(host_port))
        return (rec or {}).get("address", "")

    def external_address(host_port) -> str:
        """What a player should type: the playit address when there is one, else server_ip:port."""
        a = address_for(host_port)
        if a:
            return a
        ip = getattr(m, "YOUR_SERVER_IP", "") or ""
        return f"{ip}:{host_port}" if ip else str(host_port)

    # ---------------------------------------------------------------- playit calls
    async def agent_id() -> str:
        if state["agent_id"]:
            return state["agent_id"]
        rd = await api_call("/v1/agents/rundata", {}, key())
        state["agent_id"] = str(rd.get("agent_id", ""))
        if not state["agent_id"]:
            raise PlayitError("playit did not return an agent id.", "NoAgent")
        return state["agent_id"]

    async def wait_address(tunnel_id: str, seconds: int = 40) -> str:
        for _ in range(max(1, int(seconds / 2))):
            rd = await api_call("/v1/agents/rundata", {}, key())
            t = find_tunnel(rd, tunnel_id=tunnel_id)
            addr = (t or {}).get("display_address") or ""
            if addr:
                return addr
            await asyncio.sleep(2)
        return ""

    async def provision(host_port: int, vps_port: int, who: str = "") -> Dict[str, Any]:
        aid = await agent_id()
        kind = kind_for(vps_port)
        name = f"lc-{host_port}"
        created = await api_call("/v1/tunnels/create", tunnel_body(aid, host_port, kind, name), key())
        tid = str(created.get("id", "")) if isinstance(created, dict) else ""
        addr = await wait_address(tid) if tid else ""
        rec = {"tunnel_id": tid, "address": addr, "kind": kind, "vps_port": vps_port, "user": who}
        d = load_map()
        d[str(host_port)] = rec
        save_map(d)
        return rec

    async def link_existing(host_port: int) -> str:
        rd = await api_call("/v1/agents/rundata", {}, key())
        t = find_tunnel(rd, local_port=host_port)
        if not t:
            raise PlayitError(f"No playit tunnel points at 127.0.0.1:{host_port} yet. Create one in the playit dashboard "
                              f"(origin 127.0.0.1:{host_port}), then run this again.", "NotFound")
        addr = t.get("display_address") or ""
        d = load_map()
        d[str(host_port)] = {"tunnel_id": t.get("id", ""), "address": addr, "kind": "linked", "vps_port": 0, "user": ""}
        save_map(d)
        return addr

    async def drop(host_port: int):
        d = load_map()
        rec = d.pop(str(host_port), None)
        save_map(d)
        if rec and rec.get("tunnel_id") and rec.get("kind") != "linked" and enabled():
            try:
                await api_call("/tunnels/delete", {"tunnel_id": rec["tunnel_id"]}, key())
            except PlayitError as e:
                m.logger.warning("playit: could not delete tunnel %s: %s", rec["tunnel_id"], e)

    async def agent_running() -> bool:
        rc, out, _ = await run_shell("systemctl is-active playit", {}, 15)
        return out.strip() == "active"

    # ---------------------------------------------------------------- hook into port forwards
    orig_create = m.create_port_forward
    orig_remove = m.remove_port_forward

    async def create_port_forward(user_id: str, container: str, vps_port: int):
        host_port = await orig_create(user_id, container, vps_port)
        if host_port and enabled():
            try:
                await provision(int(host_port), int(vps_port), str(user_id))
            except PlayitError as e:
                m.logger.warning("playit: no tunnel for port %s: %s", host_port, e)
                if not state["warned"]:
                    state["warned"] = True
                    try:
                        admin = await bot.fetch_user(int(m.MAIN_ADMIN_ID))
                        await admin.send(f"⚠️ playit could not create a tunnel automatically: {e}\n"
                                         f"Create it by hand in the playit dashboard (origin 127.0.0.1:{host_port}) "
                                         f"and run `{m.PREFIX}playit link {host_port}`. This message is sent once per restart.")
                    except Exception:
                        pass
        return host_port

    async def remove_port_forward(forward_id: int, is_admin: bool = False):
        host_port = None
        try:
            conn = m.get_db()
            row = conn.execute("SELECT host_port FROM port_forwards WHERE id = ?", (forward_id,)).fetchone()
            conn.close()
            host_port = row[0] if row else None
        except Exception:
            pass
        res = await orig_remove(forward_id, is_admin)
        if res and res[0] and host_port:
            await drop(int(host_port))
        return res

    m.create_port_forward = create_port_forward
    m.remove_port_forward = remove_port_forward
    m.external_address = external_address

    # ---------------------------------------------------------------- setup flow
    async def finish_setup(ctx, code: str):
        try:
            last = None
            for _ in range(300):  # about 10 minutes
                st = await api_call("/claim/setup", {"code": code, "agent_type": "self-managed", "version": AGENT_VERSION})
                if st == "UserAccepted":
                    break
                if st == "UserRejected":
                    await ctx.send(embed=m.create_error_embed("playit", "The link was rejected in the browser. Run the setup again."))
                    return
                last = st
                await asyncio.sleep(2)
            else:
                await ctx.send(embed=m.create_error_embed("playit", "Timed out waiting for you to open the link. Run the setup again."))
                return
            secret = ""
            for _ in range(30):
                try:
                    res = await api_call("/claim/exchange", {"code": code})
                    secret = (res or {}).get("secret_key", "")
                    break
                except PlayitError as e:
                    if e.code not in ("NotAccepted", "NotSetup"):
                        raise
                    await asyncio.sleep(2)
            if not secret:
                await ctx.send(embed=m.create_error_embed("playit", "Could not get the agent key from playit. Run the setup again."))
                return
            m.set_setting("playit_secret", secret)
            m.set_setting("playit_enabled", "1")
            state["agent_id"] = ""
            await ctx.send(embed=m.create_info_embed("playit", "Approved. Installing the playit agent on this machine…"))
            rc, out, err = await run_shell(INSTALL_SCRIPT, {"PLAYIT_KEY": secret})
            if rc != 0 or "active" not in out.splitlines()[-1:][0:1] + [""]:
                tail = (err or out)[-600:] or "no output"
                if "NO_APT" in out:
                    tail = "This machine has no apt. Install playit from https://github.com/playit-cloud/playit-agent and put the key in /etc/playit/playit.toml."
                await ctx.send(embed=m.create_error_embed("playit", f"The key is saved, but the agent did not start:\n```{tail}```\nFix it, then run `{m.PREFIX}playit setup` again."))
                return
            await ctx.send(embed=m.create_success_embed("playit is ready",
                "The agent is running. From now on every new port forward gets its own playit address automatically.\n"
                f"Existing forwards: `{m.PREFIX}playit sync`."))
        except PlayitError as e:
            await ctx.send(embed=m.create_error_embed("playit", str(e)))
        except Exception as e:  # never let a background task die silently
            m.logger.exception("playit setup failed")
            await ctx.send(embed=m.create_error_embed("playit", f"Setup failed: {e}"))
        finally:
            state["claim"] = None

    # ---------------------------------------------------------------- commands
    @bot.group(name="playit", invoke_without_command=True)
    @m.is_admin()
    async def playit_group(ctx):
        p = m.PREFIX
        if not key():
            body = (f"Not set up yet. Run `{p}playit setup`: you open one link in your browser and approve it. "
                    "After that every server and port forward gets a free public address automatically — no public IP needed.")
        else:
            running = await agent_running()
            n = len(load_map())
            body = (f"Agent: **{'running ✅' if running else 'not running ❌'}**\nAutomatic tunnels: **{'on' if enabled() else 'off'}**\n"
                    f"Addresses handed out: **{n}**")
        e = m.create_info_embed("playit.gg — free public addresses", body)
        e.add_field(name="Commands", value=(
            f"`{p}playit setup` — connect your playit account (main admin)\n"
            f"`{p}playit status` • `{p}playit list`\n"
            f"`{p}playit sync` — give tunnels to port forwards that have none\n"
            f"`{p}playit link <host_port>` — pick up a tunnel you made by hand\n"
            f"`{p}playit on|off` • `{p}playit reset` (main admin)"), inline=False)
        await ctx.send(embed=e)

    @playit_group.command(name="setup")
    @m.is_main_admin()
    async def playit_setup(ctx):
        if state["claim"]:
            await ctx.send(embed=m.create_warning_embed("playit", f"Setup is already waiting: https://playit.gg/claim/{state['claim']}"))
            return
        code = secrets.token_hex(5)
        state["claim"] = code
        await ctx.send(embed=m.create_info_embed("Connect playit",
            f"1. Open this link and approve it:\n**https://playit.gg/claim/{code}**\n"
            "2. Sign in or make a free playit account when it asks.\n"
            "3. Come back here. I will install the agent myself. This link is valid for about 10 minutes."))
        asyncio.create_task(finish_setup(ctx, code))

    @playit_group.command(name="status")
    @m.is_admin()
    async def playit_status(ctx):
        if not key():
            await ctx.send(embed=m.create_warning_embed("playit", f"Not set up. Run `{m.PREFIX}playit setup`."))
            return
        lines = [f"Agent service: **{'running' if await agent_running() else 'NOT running'}**"]
        try:
            rd = await api_call("/v1/agents/rundata", {}, key())
            lines.append(f"Account link: **ok** · tunnels on this agent: **{len(rd.get('tunnels', []))}**")
            for n in rd.get("notices", [])[:3]:
                lines.append(f"Notice: {str(n)[:150]}")
        except PlayitError as e:
            lines.append(f"Account link: **failed** — {e}")
        await ctx.send(embed=m.create_info_embed("playit status", "\n".join(lines)))

    @playit_group.command(name="list")
    @m.is_admin()
    async def playit_list(ctx):
        d = load_map()
        if not d:
            await ctx.send(embed=m.create_info_embed("playit", "No addresses yet."))
            return
        rows = [f"`{hp}` → **{r.get('address') or 'pending'}** ({r.get('kind')})" for hp, r in sorted(d.items(), key=lambda x: int(x[0]))]
        await ctx.send(embed=m.create_info_embed("playit addresses", "\n".join(rows[:25])))

    @playit_group.command(name="sync")
    @m.is_admin()
    async def playit_sync(ctx):
        if not enabled():
            await ctx.send(embed=m.create_warning_embed("playit", "Not set up or switched off."))
            return
        conn = m.get_db()
        rows = conn.execute("SELECT host_port, vps_port, user_id FROM port_forwards").fetchall()
        conn.close()
        have = load_map()
        todo = [r for r in rows if str(r[0]) not in have]
        done, failed = 0, []
        for hp, vp, uid in todo[:20]:
            try:
                await provision(int(hp), int(vp), str(uid))
                done += 1
            except PlayitError as e:
                failed.append(str(e))
                break
        text = f"Created **{done}** tunnel(s)."
        if len(todo) > 20:
            text += f" {len(todo) - 20} more left — run again."
        if failed:
            text += f"\nStopped: {failed[0]}"
        await ctx.send(embed=(m.create_error_embed if failed else m.create_success_embed)("playit sync", text))

    @playit_group.command(name="link")
    @m.is_admin()
    async def playit_link(ctx, host_port: int):
        if not key():
            await ctx.send(embed=m.create_warning_embed("playit", f"Not set up. Run `{m.PREFIX}playit setup`."))
            return
        try:
            addr = await link_existing(int(host_port))
        except PlayitError as e:
            await ctx.send(embed=m.create_error_embed("playit", str(e)))
            return
        await ctx.send(embed=m.create_success_embed("Linked", f"Port `{host_port}` → **{addr or 'address still pending'}**"))

    @playit_group.command(name="on")
    @m.is_main_admin()
    async def playit_on(ctx):
        m.set_setting("playit_enabled", "1")
        await ctx.send(embed=m.create_success_embed("playit", "Automatic tunnels are on."))

    @playit_group.command(name="off")
    @m.is_main_admin()
    async def playit_off(ctx):
        m.set_setting("playit_enabled", "0")
        await ctx.send(embed=m.create_success_embed("playit", "Automatic tunnels are off. Existing ones keep working."))

    @playit_group.command(name="reset")
    @m.is_main_admin()
    async def playit_reset(ctx):
        m.set_setting("playit_secret", "")
        state["agent_id"] = ""
        await run_shell("systemctl stop playit; systemctl disable playit", {}, 30)
        await ctx.send(embed=m.create_success_embed("playit", f"Key removed and the agent stopped. Run `{m.PREFIX}playit setup` to connect again."))

    m.playit = types.SimpleNamespace(provision=provision, drop=drop, address_for=address_for, external_address=external_address,
                                     link_existing=link_existing, api_call=api_call, tunnel_body=tunnel_body, find_tunnel=find_tunnel,
                                     kind_for=kind_for, PlayitError=PlayitError)
    m.logger.info("AxionHost playit.gg addresses loaded")
