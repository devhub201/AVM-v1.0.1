"""Theme CSS for Pterodactyl (AxionHost).

Pure functions, no Discord, no I/O. `build_css()` returns one stylesheet that restyles the client area
(React), the login/auth pages and the admin area (AdminLTE). It was checked against a real Pterodactyl 1.x
build. It only relies on:
  * Tailwind utility classes the panel ships (bg-neutral-NNN, text-neutral-NNN),
  * styled-components display names that survive the production build (ContentBox___, ServerRow___, Input-sc, ...).
Every rule is tagged !important because the panel's own styles are generated at runtime.
"""
import re
from typing import Dict, Optional

# name -> palette. a1/a2 are the two accent colours, bg* are the page backdrop, card is the glass surface.
THEMES: Dict[str, Dict[str, str]] = {
    "nebula":   {"label": "Nebula",   "emoji": "🌌", "a1": "#a78bfa", "a2": "#f472b6", "bg0": "#07051a", "bg1": "#2b1055", "bg2": "#7a2d8f",
                 "bg3": "#1b4fa8", "card": "20,12,50", "text": "#ede9fe", "muted": "#a5a0c8"},
    "midnight": {"label": "Midnight", "emoji": "🌃", "a1": "#60a5fa", "a2": "#38bdf8", "bg0": "#020617", "bg1": "#0b1d45", "bg2": "#102a63",
                 "bg3": "#0e3a73", "card": "8,16,40", "text": "#e0ecff", "muted": "#8fa4c8"},
    "aurora":   {"label": "Aurora",   "emoji": "🌠", "a1": "#34d399", "a2": "#22d3ee", "bg0": "#021512", "bg1": "#064e3b", "bg2": "#0e7490",
                 "bg3": "#3b2a8c", "card": "4,26,28", "text": "#e0fff4", "muted": "#8cc7b6"},
    "crimson":  {"label": "Crimson",  "emoji": "🩸", "a1": "#fb7185", "a2": "#f97316", "bg0": "#14040a", "bg1": "#4c0519", "bg2": "#881337",
                 "bg3": "#7c2d12", "card": "36,8,16", "text": "#ffe4e9", "muted": "#cf9aa6"},
    "sunset":   {"label": "Sunset",   "emoji": "🌇", "a1": "#fb923c", "a2": "#f43f5e", "bg0": "#150818", "bg1": "#5b1a4f", "bg2": "#b4361f",
                 "bg3": "#f59e0b", "card": "34,12,34", "text": "#fff1e6", "muted": "#d4a995"},
    "ocean":    {"label": "Ocean",    "emoji": "🌊", "a1": "#22d3ee", "a2": "#3b82f6", "bg0": "#021a24", "bg1": "#064663", "bg2": "#0e7490",
                 "bg3": "#1d4ed8", "card": "4,28,40", "text": "#e0f7ff", "muted": "#8dbfd1"},
    "sakura":   {"label": "Sakura",   "emoji": "🌸", "a1": "#f9a8d4", "a2": "#c084fc", "bg0": "#1a0a1c", "bg1": "#5b1f55", "bg2": "#9d3a86",
                 "bg3": "#4c3a9a", "card": "36,14,40", "text": "#ffe9f6", "muted": "#cfa0c4"},
    "mono":     {"label": "Mono",     "emoji": "⬛", "a1": "#ffffff", "a2": "#a3a3a3", "bg0": "#000000", "bg1": "#111111", "bg2": "#1c1c1c",
                 "bg3": "#262626", "card": "10,10,10", "text": "#f5f5f5", "muted": "#9a9a9a"},
}
DEFAULT_THEME = "nebula"

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
URL_RE = re.compile(r"^https://[A-Za-z0-9.-]{1,200}(:\d{1,5})?(/[A-Za-z0-9._~%!$&'()*+,;=:@/-]{0,300})?(\?[A-Za-z0-9._~%!$&'()*+,;=:@/?-]{0,200})?$")


LOCAL_BG_RE = re.compile(r"^/axion-bg\.(jpg|png|webp)(\?v=\d+)?$")


def valid_image_url(url: str) -> bool:
    """https only, no quotes, spaces, backslashes or parentheses tricks that could break out of url("...")."""
    url = (url or "").strip()
    if LOCAL_BG_RE.match(url):
        return True
    return bool(URL_RE.match(url)) and len(url) <= 500 and "(" not in url and ")" not in url and "'" not in url


def hex_to_rgb(h: str) -> str:
    h = h.lstrip("#")
    return "%d,%d,%d" % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def resolve(theme: str, accent: Optional[str] = None) -> Dict[str, str]:
    p = dict(THEMES.get((theme or "").lower(), THEMES[DEFAULT_THEME]))
    if accent and HEX_RE.match(accent):
        p["a1"] = accent
    p["a1rgb"] = hex_to_rgb(p["a1"])
    p["a2rgb"] = hex_to_rgb(p["a2"])
    return p


def backdrop(p: Dict[str, str], bg_url: str, dim: int, blur: int) -> str:
    """The page background: a custom image when set, otherwise a CSS nebula with stars."""
    dim = max(0, min(90, int(dim)))
    if bg_url and valid_image_url(bg_url):
        return ('body{background:transparent !important}\n'
                f'html{{background:linear-gradient(rgba(0,0,0,{dim/100:.2f}),rgba(0,0,0,{dim/100:.2f})),url("{bg_url}") center/cover fixed no-repeat !important}}\n')
    stars = ("radial-gradient(1.2px 1.2px at 12% 18%,#fff,transparent),radial-gradient(1px 1px at 78% 12%,#fff,transparent),"
             "radial-gradient(1.4px 1.4px at 35% 72%,#fff,transparent),radial-gradient(1px 1px at 90% 66%,#fff,transparent),"
             "radial-gradient(1.2px 1.2px at 58% 40%,#fff,transparent),radial-gradient(1px 1px at 22% 90%,#fff,transparent),"
             "radial-gradient(1px 1px at 66% 88%,#fff,transparent),radial-gradient(1.3px 1.3px at 5% 55%,#fff,transparent)")
    return ('body{background:transparent !important}\n'
            f'html{{background:{stars},'
            f'radial-gradient(ellipse 60% 50% at 15% 10%,{p["bg2"]}cc,transparent 70%),'
            f'radial-gradient(ellipse 55% 55% at 88% 20%,{p["bg3"]}b0,transparent 70%),'
            f'radial-gradient(ellipse 70% 60% at 50% 105%,{p["bg1"]},transparent 75%),'
            f'{p["bg0"]} !important;background-attachment:fixed !important;background-size:520px 520px,520px 520px,520px 520px,520px 520px,520px 520px,520px 520px,520px 520px,520px 520px,auto,auto,auto,auto !important}}\n')


def build_css(theme: str = DEFAULT_THEME, bg_url: str = "", dim: int = 35, blur: int = 14, accent: Optional[str] = None,
              brand: str = "AxionHost") -> str:
    p = resolve(theme, accent)
    blur = max(0, min(30, int(blur)))
    a1, a2, card, text, muted = p["a1"], p["a2"], p["card"], p["text"], p["muted"]
    glass = f"background:rgba({card},.62) !important;backdrop-filter:blur({blur}px) saturate(140%);-webkit-backdrop-filter:blur({blur}px) saturate(140%)"
    border = f"1px solid rgba({p['a1rgb']},.22)"
    grad = f"linear-gradient(135deg,{a1},{a2})"
    safe_brand = re.sub(r"[^A-Za-z0-9 ._-]", "", brand)[:40] or "AxionHost"
    css = f"""/* AxionHost panel theme: {p['label']} (generated by the bot, edit with the panel UI command) */
:root{{--ax-a1:{a1};--ax-a2:{a2};--ax-text:{text};--ax-muted:{muted}}}
"""
    css += backdrop(p, bg_url, dim, blur)
    css += f"""
body,#app{{color:{text} !important;font-family:"Inter","IBM Plex Sans",system-ui,sans-serif}}
::selection{{background:rgba({p['a1rgb']},.45)}}
::-webkit-scrollbar{{width:10px;height:10px}}::-webkit-scrollbar-track{{background:rgba(0,0,0,.25)}}
::-webkit-scrollbar-thumb{{background:rgba({p['a1rgb']},.45);border-radius:8px}}
/* ---------- client area: navigation + surfaces ---------- */
html,body{{min-height:100%}}
.bg-neutral-900:not(body){{background:rgba({card},.72) !important;backdrop-filter:blur({blur}px);-webkit-backdrop-filter:blur({blur}px);border-bottom:{border}}}
.bg-neutral-800:not(body),.bg-neutral-700:not(body),.bg-neutral-600:not(body){{{glass}}}
.bg-neutral-500:not(body){{background:rgba({p['a1rgb']},.35) !important}}
.text-neutral-200,.text-neutral-100,.text-neutral-50,.text-white{{color:{text} !important}}
.text-neutral-300,.text-neutral-400,.text-neutral-500{{color:{muted} !important}}
#logo a{{background:{grad};-webkit-background-clip:text;background-clip:text;color:transparent !important;font-weight:700;letter-spacing:.3px}}
[class*="NavigationBar__RightNavigation"] a,[class*="NavigationBar__RightNavigation"] button{{transition:all .2s;color:{muted} !important}}
[class*="NavigationBar__RightNavigation"] a:hover,[class*="NavigationBar__RightNavigation"] button:hover,
[class*="NavigationBar__RightNavigation"] a.active{{color:{a1} !important;box-shadow:inset 0 -2px 0 {a1} !important;background:rgba({p['a1rgb']},.08) !important}}
[class*="SubNavigation"],[class*="SubNavigation"]>div{{{glass};border-bottom:{border}}}
[class*="SubNavigation"] a,[class*="SubNavigation"] a:visited{{color:{muted} !important}}
[class*="SubNavigation"] a.active,[class*="SubNavigation"] a:hover{{color:{a1} !important;box-shadow:inset 0 -2px 0 {a1} !important}}
[class*="ContentBox___"][class*="StyledDiv"],[class*="TitledGreyBox___StyledDiv2"],[class*="TitledGreyBox"] > div,
[class*="ServerRow"],[class*="GreyRowBox"],[class*="ServerContentBlock"] [class*="Box"]{{{glass};border:{border} !important;border-radius:14px !important;box-shadow:0 8px 32px rgba(0,0,0,.35) !important}}
[class*="ServerRow"]:hover,[class*="GreyRowBox"]:hover{{border-color:rgba({p['a1rgb']},.6) !important;transform:translateY(-1px);transition:all .2s}}
[class*="ContentBox___StyledH"],[class*="TitledGreyBox"] p,h1,h2,h3{{color:{text} !important}}
[class*="PageContentBlock___StyledP"],[class*="Label-sc"],label,.input-help{{color:{muted} !important}}
a{{color:{a1}}}
/* ---------- forms and buttons ---------- */
input,select,textarea,[class*="Input-sc"]{{background:rgba(0,0,0,.35) !important;border:1px solid rgba({p['a1rgb']},.28) !important;color:{text} !important;border-radius:10px !important}}
input:focus,select:focus,textarea:focus{{border-color:{a1} !important;box-shadow:0 0 0 3px rgba({p['a1rgb']},.25) !important;outline:none !important}}
input::placeholder{{color:{muted} !important}}
button[class*="style-module"],[class*="Button__ButtonStyle"],[class*="Button___"],button.bg-blue-600,.btn-primary,.btn-success{{background:{grad} !important;border:0 !important;color:#fff !important;border-radius:10px !important;font-weight:600;letter-spacing:.4px;box-shadow:0 6px 20px rgba({p['a1rgb']},.35) !important;transition:transform .15s,box-shadow .15s}}
button[class*="style-module"]:hover,[class*="Button__ButtonStyle"]:hover,[class*="Button___"]:hover{{transform:translateY(-1px);box-shadow:0 10px 26px rgba({p['a1rgb']},.5) !important}}
button[class*="style-module"][class*="secondary"],button[class*="Button___"][class*="secondary"]{{background:rgba(255,255,255,.08) !important;box-shadow:none !important}}
[class*="Switch__ToggleContainer"] input:checked + label,[class*="Switch___"] input:checked + label{{background:{a1} !important}}
/* ---------- server console + file manager ---------- */
.xterm,[class*="Console"] .xterm-viewport,#terminal{{background:rgba(0,0,0,.55) !important;border-radius:12px}}
[class*="StatBlock"],[class*="ServerDetailsBlock"],[class*="Chart"]{{{glass};border-radius:14px !important}}
[class*="FileManager"] [class*="FileObjectRow"]:hover,[class*="FileObjectRow"]:hover{{background:rgba({p['a1rgb']},.12) !important}}
[class*="Modal"] > div,.ReactModal__Content,[class*="ModalMask"] > div{{{glass};border:{border} !important;border-radius:16px !important}}
/* ---------- login / auth pages ---------- */
[class*="LoginFormContainer___StyledDiv-sc"]{{{glass};border:{border} !important;border-radius:18px !important;box-shadow:0 20px 60px rgba(0,0,0,.5) !important}}
[class*="LoginFormContainer___StyledDiv2"],[class*="LoginFormContainer___StyledDiv3"]{{background:transparent !important}}
[class*="LoginFormContainer___StyledDiv2"] img{{filter:drop-shadow(0 0 24px rgba({p['a1rgb']},.55))}}
[class*="LoginFormContainer___StyledA"],[class*="LoginContainer___StyledLink"]{{color:{a1} !important}}
.bg-white:not(body){{background:rgba({card},.7) !important;color:{text} !important}}
.text-neutral-700,.text-neutral-900,.text-gray-700,.text-gray-900{{color:{text} !important}}
[class*="LoginFormContainer___StyledH"]{{background:{grad};-webkit-background-clip:text;background-clip:text;color:transparent !important}}
/* ---------- admin area (AdminLTE) ---------- */
.wrapper,.skin-blue .wrapper{{background:transparent !important}}
.skin-blue .main-header .navbar,.skin-blue .main-header .logo{{background:rgba({card},.8) !important;backdrop-filter:blur({blur}px);border-bottom:{border}}}
.skin-blue .main-header .logo{{background:{grad} !important;color:#fff !important;font-weight:700}}
.skin-blue .main-sidebar,.skin-blue .left-side{{background:rgba({card},.72) !important;backdrop-filter:blur({blur}px);border-right:{border}}}
.skin-blue .sidebar-menu>li>a{{color:{muted} !important}}
.skin-blue .sidebar-menu>li.active>a,.skin-blue .sidebar-menu>li:hover>a{{color:#fff !important;background:rgba({p['a1rgb']},.18) !important;border-left-color:{a1} !important}}
.skin-blue .sidebar-menu>li.header{{background:rgba(0,0,0,.25) !important;color:{muted} !important}}
.content-wrapper,.right-side,.main-footer{{background:transparent !important;color:{text} !important}}
.content-header h1,.content-header>.breadcrumb>li>a,.content-header small{{color:{text} !important}}
.box,.small-box,.nav-tabs-custom,.modal-content{{{glass};border:{border} !important;border-radius:14px !important;color:{text} !important;box-shadow:0 8px 32px rgba(0,0,0,.35) !important}}
.box-header,.box-footer,.box.box-primary,.box-header.with-border,.box-footer{{background:transparent !important;border-color:rgba({p['a1rgb']},.18) !important;color:{text} !important}}
.box-title,.box .box-header .box-title,.box-body,.box-body label,.table>thead>tr>th,.table>tbody>tr>td{{color:{text} !important;border-color:rgba({p['a1rgb']},.15) !important}}
.table-hover>tbody>tr:hover{{background:rgba({p['a1rgb']},.1) !important}}
.form-control,.select2-selection{{background:rgba(0,0,0,.35) !important;color:{text} !important;border:1px solid rgba({p['a1rgb']},.28) !important;border-radius:10px !important}}
.btn-primary,.btn-info{{background:{grad} !important;border:0 !important;color:#fff !important;border-radius:10px !important}}
.label-default,.label-primary{{background:{a1} !important}}
.small-box{{background:rgba({p['a1rgb']},.2) !important}}
.small-box .icon{{color:rgba({p['a1rgb']},.3) !important}}
@media (max-width:640px){{[class*="ServerRow"],[class*="ContentBox___"]{{border-radius:12px !important}}}}
"""
    css += f'#logo a::after{{content:"";}}\n/* brand: {safe_brand} */\n'
    return css


def theme_list() -> str:
    return ", ".join(f"{v['emoji']} {k}" for k, v in THEMES.items())
