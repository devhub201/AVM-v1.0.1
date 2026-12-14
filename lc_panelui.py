"""AxionHost panel designer for AVM: `.panelui` (alias `.theme`).

One Discord embed to restyle the Pterodactyl panel installed by the Panel button:
  * theme picker (Nebula is the default, plus Midnight, Aurora, Crimson, Sunset, Ocean, Sakura, Mono),
  * background image (https link, or upload a picture right in Discord), dim and blur,
  * accent colour, panel name,
  * apply / remove / re-apply (after a panel upgrade), and node heal.

The CSS comes from lc_panelcss.py (checked against a real Pterodactyl 1.15 panel). The theme is a single file,
public/axion-theme.css, linked from the two panel layouts. Nothing is downloaded from third parties and no panel
code is replaced.
"""
import asyncio
import base64
import json
import re
import time
from typing import Any, Dict, Optional, Tuple

import discord

import lc_panelcss as css

PANEL_DIR = "/var/www/pterodactyl"
LINK_TAG = "axion-theme.css"
LAYOUTS = ("resources/views/templates/wrapper.blade.php", "resources/views/layouts/admin.blade.php")
BG_RE = re.compile(r"^/axion-bg\.(jpg|png|webp)(\?v=\d+)?$")
BRAND_RE = re.compile(r"[^A-Za-z0-9 ._-]")
MAX_BG_BYTES = 3 * 1024 * 1024
CHUNK = 48 * 1024
SETTING = "axion_panelui"


def clean_name(text: str) -> str:
    t = BRAND_RE.sub("", text or "").strip()[:40]
    return t or "AxionHost"


def bg_ok(url: str) -> bool:
    return bool(url) and css.valid_image_url(url)


def build_apply_script(stylesheet: str, brand: str, stamp: int) -> str:
    """Bash for inside the VPS. Idempotent. Never touches panel code except one <link> in two blade layouts."""
    b64 = base64.b64encode(stylesheet.encode()).decode()
    brand = clean_name(brand)
    lay = " ".join(LAYOUTS)
    return f"""set -e
P={PANEL_DIR}
[ -d "$P/public" ] || {{ echo NO_PANEL; exit 3; }}
printf %s '{b64}' | base64 -d > "$P/public/{LINK_TAG}"
chmod 644 "$P/public/{LINK_TAG}"
chown www-data:www-data "$P/public/{LINK_TAG}" 2>/dev/null || true
for f in {lay}; do
  [ -f "$P/$f" ] || continue
  if grep -q '{LINK_TAG}' "$P/$f"; then
    sed -i -E 's#{LINK_TAG}\\?v=[0-9]+#{LINK_TAG}?v={int(stamp)}#' "$P/$f"
  else
    sed -i 's#</head>#    <link rel="stylesheet" href="/{LINK_TAG}?v={int(stamp)}">\\n    </head>#' "$P/$f"
  fi
done
if [ -f "$P/.env" ]; then
  if grep -q '^APP_NAME=' "$P/.env"; then sed -i 's#^APP_NAME=.*#APP_NAME="{brand}"#' "$P/.env"; else printf '\nAPP_NAME="{brand}"\n' >> "$P/.env"; fi
fi
if command -v mysql >/dev/null 2>&1; then
  mysql -N panel -e "REPLACE INTO settings (\\`key\\`,\\`value\\`) VALUES ('settings::app:name','{brand}')" >/dev/null 2>&1 || true
fi
cd "$P" && php artisan view:clear >/dev/null 2>&1 || true
php artisan config:clear >/dev/null 2>&1 || true
echo OK
"""


def build_remove_script() -> str:
    lay = " ".join(LAYOUTS)
    return f"""P={PANEL_DIR}
[ -d "$P/public" ] || {{ echo NO_PANEL; exit 3; }}
for f in {lay}; do
  [ -f "$P/$f" ] && sed -i '/{LINK_TAG}/d' "$P/$f"
done
rm -f "$P/public/{LINK_TAG}" "$P"/public/axion-bg.*
cd "$P" && php artisan view:clear >/dev/null 2>&1 || true
echo OK
"""


def sniff_image(data: bytes) -> Optional[str]:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def default_state() -> Dict[str, Any]:
    return {"theme": css.DEFAULT_THEME, "bg": "", "dim": 35, "blur": 14, "accent": "", "brand": "AxionHost"}


def state_css(st: Dict[str, Any]) -> str:
    return css.build_css(st.get("theme", css.DEFAULT_THEME), st.get("bg", ""), st.get("dim", 35), st.get("blur", 14),
                         st.get("accent") or None, st.get("brand", "AxionHost"))


def setup(m):
    bot = m.bot

    # ------------------------------------------------------------------ storage
    def load() -> Dict[str, Any]:
        try:
            return json.loads(m.get_setting(SETTING, "{}") or "{}")
        except ValueError:
            return {}

    def get_state(container: str) -> Dict[str, Any]:
        st = default_state()
        st.update(load().get(container, {}))
        return st

    def put_state(container: str, st: Dict[str, Any]):
        db = load()
        db[container] = st
        m.set_setting(SETTING, json.dumps(db))

    def is_staff(uid: str) -> bool:
        return uid == str(m.MAIN_ADMIN_ID) or uid in m.admin_data.get("admins", [])

    def can_manage(uid: str, container: str) -> bool:
        return is_staff(uid) or any(v.get("container_name") == container for v in m.vps_data.get(uid, []))

    async def sh(container: str, script: str, timeout: int = 90) -> Tuple[int, str]:
        rc, out, err = await m.run_lxc_exec(container, ["bash", "-c", script], timeout=timeout)
        return rc, (out + ("\n" + err if err.strip() else "")).strip()

    # ------------------------------------------------------------------ actions
    async def apply(container: str, st: Dict[str, Any]) -> Tuple[bool, str]:
        script = build_apply_script(state_css(st), st.get("brand", "AxionHost"), int(time.time()))
        rc, out = await sh(container, script, 120)
        if "NO_PANEL" in out:
            return False, "No panel found in this VPS. Install it with the **Panel** button first."
        if rc != 0 or "OK" not in out.splitlines()[-1:]:
            return False, f"Could not write the theme: {out[-300:] or 'no output'}"
        return True, "Theme applied. Hard-refresh the panel (Ctrl+Shift+R) to see it."

    async def push_image(container: str, data: bytes, ext: str) -> Tuple[bool, str]:
        tmp = "/tmp/axion-bg.b64"
        rc, out = await sh(container, f"rm -f {tmp}; mkdir -p {PANEL_DIR}/public || exit 3", 20)
        if rc != 0:
            return False, "No panel folder in this VPS."
        b64 = base64.b64encode(data).decode()
        for i in range(0, len(b64), CHUNK * 4 // 3):
            piece = b64[i:i + CHUNK * 4 // 3]
            rc, out = await sh(container, f"printf %s '{piece}' >> {tmp}", 30)
            if rc != 0:
                return False, f"Upload stopped: {out[-200:]}"
        rc, out = await sh(container, f"rm -f {PANEL_DIR}/public/axion-bg.*; base64 -d {tmp} > {PANEL_DIR}/public/axion-bg.{ext} && chmod 644 {PANEL_DIR}/public/axion-bg.{ext}; rm -f {tmp}", 30)
        return rc == 0, out[-200:]

    def make_embed(container: str, st: Dict[str, Any], note: str = "") -> discord.Embed:
        p = css.resolve(st["theme"], st.get("accent") or None)
        e = discord.Embed(title=f"{p['emoji']} Panel designer", description=f"Restyle the panel on `{container}`." + (f"\n\n{note}" if note else ""),
                          color=int(p["a1"].lstrip("#"), 16))
        e.add_field(name="Theme", value=f"{p['emoji']} **{p['label']}**", inline=True)
        e.add_field(name="Panel name", value=st.get("brand", "AxionHost"), inline=True)
        e.add_field(name="Accent", value=st.get("accent") or "from theme", inline=True)
        bg = st.get("bg") or "built-in nebula"
        e.add_field(name="Background", value=(bg if len(bg) < 80 else bg[:77] + "...") + f"\nDim {st['dim']}% • Blur {st['blur']}px", inline=False)
        e.set_footer(text=m.FOOTER_TEXT)
        return e

    # ------------------------------------------------------------------ modals
    class BgModal(discord.ui.Modal, title="Background and glass"):
        def __init__(self, view):
            super().__init__()
            self.pv = view
            st = view.st
            self.url = discord.ui.TextInput(label="Image link (https, leave empty for nebula)", required=False, default=st.get("bg", "") if not BG_RE.match(st.get("bg", "")) else "", max_length=400)
            self.dim = discord.ui.TextInput(label="Darkness over the image (0-90)", default=str(st["dim"]), max_length=2)
            self.blur = discord.ui.TextInput(label="Glass blur (0-30)", default=str(st["blur"]), max_length=2)
            for it in (self.url, self.dim, self.blur):
                self.add_item(it)

        async def on_submit(self, interaction: discord.Interaction):
            url = self.url.value.strip()
            if url and not css.valid_image_url(url):
                return await interaction.response.send_message("That link is not usable. It must start with https:// and point to an image.", ephemeral=True)
            try:
                dim, blur = int(self.dim.value), int(self.blur.value)
            except ValueError:
                return await interaction.response.send_message("Darkness and blur must be numbers.", ephemeral=True)
            self.pv.st.update({"bg": url, "dim": max(0, min(90, dim)), "blur": max(0, min(30, blur))})
            await self.pv.save_and_refresh(interaction, "Saved. Press **Apply** to publish it.")

    class BrandModal(discord.ui.Modal, title="Panel name"):
        def __init__(self, view):
            super().__init__()
            self.pv = view
            self.name = discord.ui.TextInput(label="Name shown in the panel", default=view.st.get("brand", "AxionHost"), max_length=40)
            self.accent = discord.ui.TextInput(label="Accent colour #RRGGBB (empty = theme)", required=False, default=view.st.get("accent", ""), max_length=7)
            self.add_item(self.name)
            self.add_item(self.accent)

        async def on_submit(self, interaction: discord.Interaction):
            acc = self.accent.value.strip()
            if acc and not css.HEX_RE.match(acc):
                return await interaction.response.send_message("Accent must look like `#a78bfa`.", ephemeral=True)
            self.pv.st.update({"brand": clean_name(self.name.value), "accent": acc})
            await self.pv.save_and_refresh(interaction, "Saved. Press **Apply** to publish it.")

    # ------------------------------------------------------------------ view
    class PanelUI(discord.ui.View):
        def __init__(self, container: str, uid: str):
            super().__init__(timeout=900)
            self.container, self.uid = container, uid
            self.st = get_state(container)
            self.busy = False
            sel = discord.ui.Select(placeholder="Choose a theme", options=[
                discord.SelectOption(label=v["label"], value=k, emoji=v["emoji"], default=(k == self.st["theme"])) for k, v in css.THEMES.items()])
            sel.callback = self.on_theme
            self.add_item(sel)
            self.sel = sel

        async def interaction_check(self, interaction: discord.Interaction) -> bool:
            if str(interaction.user.id) != self.uid and not is_staff(str(interaction.user.id)):
                await interaction.response.send_message("This designer belongs to someone else.", ephemeral=True)
                return False
            return True

        async def save_and_refresh(self, interaction: discord.Interaction, note: str = ""):
            put_state(self.container, self.st)
            for o in self.sel.options:
                o.default = (o.value == self.st["theme"])
            await interaction.response.edit_message(embed=make_embed(self.container, self.st, note), view=self)

        async def on_theme(self, interaction: discord.Interaction):
            self.st["theme"] = self.sel.values[0]
            await self.save_and_refresh(interaction, "Theme picked. Press **Apply** to publish it.")

        async def run(self, interaction: discord.Interaction, work, ok_note: str):
            if self.busy:
                return await interaction.response.send_message("Still working on the last step.", ephemeral=True)
            self.busy = True
            await interaction.response.defer()
            try:
                ok, msg = await work()
            except Exception as exc:
                m.logger.exception("panelui action failed")
                ok, msg = False, f"Failed: {exc}"
            finally:
                self.busy = False
            await interaction.edit_original_response(embed=make_embed(self.container, self.st, ("✅ " if ok else "❌ ") + (msg if not ok else ok_note or msg)), view=self)

        @discord.ui.button(label="Apply", emoji="✅", style=discord.ButtonStyle.success, row=1)
        async def b_apply(self, interaction: discord.Interaction, button: discord.ui.Button):
            put_state(self.container, self.st)
            await self.run(interaction, lambda: apply(self.container, self.st), "Theme applied. Hard-refresh the panel (Ctrl+Shift+R) to see it.")

        @discord.ui.button(label="Background", emoji="🖼️", style=discord.ButtonStyle.primary, row=1)
        async def b_bg(self, interaction: discord.Interaction, button: discord.ui.Button):
            await interaction.response.send_modal(BgModal(self))

        @discord.ui.button(label="Upload image", emoji="📤", style=discord.ButtonStyle.primary, row=1)
        async def b_up(self, interaction: discord.Interaction, button: discord.ui.Button):
            await interaction.response.send_message("Send the picture in this channel in the next 60 seconds (png, jpg or webp, up to 3 MB).", ephemeral=True)

            def check(msg: discord.Message):
                return msg.author.id == interaction.user.id and msg.channel.id == interaction.channel_id and msg.attachments
            try:
                msg = await bot.wait_for("message", check=check, timeout=60)
            except asyncio.TimeoutError:
                return await interaction.followup.send("No picture received. Press Upload image to try again.", ephemeral=True)
            att = msg.attachments[0]
            if att.size > MAX_BG_BYTES:
                return await interaction.followup.send("That picture is over 3 MB. Shrink it and try again.", ephemeral=True)
            data = await att.read()
            ext = sniff_image(data)
            if not ext:
                return await interaction.followup.send("That file is not a png, jpg or webp picture.", ephemeral=True)
            try:
                await msg.delete()
            except Exception:
                pass
            ok, note = await push_image(self.container, data, ext)
            if not ok:
                return await interaction.followup.send(f"Upload failed: {note}", ephemeral=True)
            self.st["bg"] = f"/axion-bg.{ext}?v={int(time.time())}"
            put_state(self.container, self.st)
            await interaction.followup.send("Picture uploaded. Press **Apply** to use it.", ephemeral=True)

        @discord.ui.button(label="Name and accent", emoji="✏️", style=discord.ButtonStyle.secondary, row=2)
        async def b_brand(self, interaction: discord.Interaction, button: discord.ui.Button):
            await interaction.response.send_modal(BrandModal(self))

        @discord.ui.button(label="Heal node", emoji="🩹", style=discord.ButtonStyle.secondary, row=2)
        async def b_heal(self, interaction: discord.Interaction, button: discord.ui.Button):
            async def work():
                ptero = getattr(m, "ptero", None)
                if not ptero or not hasattr(ptero, "deploy_heal"):
                    return False, "The Pterodactyl installer is not loaded."
                ok, out = await ptero.deploy_heal(self.container)
                return ok, ("Wings repaired and re-checked every 5 minutes from now on." if ok else f"Heal did not finish: {out[-300:]}")
            await self.run(interaction, work, "")

        @discord.ui.button(label="Reset", emoji="♻️", style=discord.ButtonStyle.danger, row=2)
        async def b_reset(self, interaction: discord.Interaction, button: discord.ui.Button):
            async def work():
                rc, out = await sh(self.container, build_remove_script(), 60)
                if "NO_PANEL" in out:
                    return False, "No panel found in this VPS."
                self.st = default_state()
                put_state(self.container, self.st)
                return rc == 0, "Original panel look restored." if rc == 0 else out[-300:]
            await self.run(interaction, work, "")
            for o in self.sel.options:
                o.default = (o.value == css.DEFAULT_THEME)

    # ------------------------------------------------------------------ command
    @bot.command(name="panelui", aliases=["theme", "paneldesign"])
    async def panelui_cmd(ctx, container: str = ""):
        uid = str(ctx.author.id)
        if not container:
            mine = [v["container_name"] for v in m.vps_data.get(uid, [])]
            if len(mine) != 1:
                names = ", ".join(f"`{n}`" for n in mine) or "none"
                return await ctx.send(embed=m.create_info_embed("Panel designer", f"Use `{m.PREFIX}panelui <container>`.\nYour VPS: {names}"))
            container = mine[0]
        if not can_manage(uid, container):
            return await ctx.send(embed=m.create_error_embed("Access Denied", "This is not your VPS."))
        view = PanelUI(container, uid)
        await ctx.send(embed=make_embed(container, view.st, "Pick a theme, press **Apply**. Nebula is the default."), view=view)

    import types
    m.panelui = types.SimpleNamespace(apply=apply, get_state=get_state, put_state=put_state)
    m.logger.info("AxionHost panel designer loaded • themes=%s", ",".join(css.THEMES))
