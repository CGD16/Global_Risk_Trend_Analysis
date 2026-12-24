"""Dark mode for the website.

The templates contain fixed light colours, because email programs do not support CSS
variables. For the website these colours are replaced by variables with two sets of values.
"""

import re

from src.publish.subscribers import signup_form

# Defined here because render.py imports this module.
FONT_STACK = (
    "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
)

# name: (light value as used in the templates, dark value)
COLORS = {
    "bg": ("#edf1f7", "#0d1626"),
    "surface": ("#ffffff", "#15233a"),
    "header": ("#0b1f3a", "#08101d"),
    "ink": ("#16202e", "#e6ecf5"),
    "ink-soft": ("#3c4858", "#c4cfdf"),
    "muted": ("#566172", "#9fb0c7"),
    "line": ("#e1e7ef", "#26374f"),
    "border": ("#c3ccd8", "#3d516e"),
    "soft": ("#f2f5fa", "#1c2d48"),
    "track": ("#d5deea", "#2d4160"),
    "accent": ("#005eb8", "#2a72c8"),
    "up": ("#007a45", "#4cc38a"),
    "down": ("#c4261d", "#ff8a80"),
    # Categories: lighter steps that stay distinguishable on the dark surface.
    "economic": ("#0a81c4", "#2f8fd6"),
    "environmental": ("#008550", "#17965f"),
    "geopolitical": ("#e87e23", "#cc8a1f"),
    "societal": ("#e63229", "#e5484d"),
    "technological": ("#922372", "#b65ac0"),
}
# Used by the page only, not part of the templates: links and the steps of the heatmap,
# where a high value always stands out most from the surface.
EXTRA = {
    "link": ("#005eb8", "#7db8f5"),
    "heat1": ("#dcebf8", "#1d3a5e"),
    "heat2": ("#b3d3ef", "#24507f"),
    "heat3": ("#7fb3e0", "#2f6ba6"),
    "heat4": ("#4790cc", "#4a8ccb"),
    "heat5": ("#1c6bb0", "#7fb3e6"),
    "heat6": ("#0b447c", "#c2ddf7"),
}


def _values(index: int) -> str:
    return "".join(f"--{k}:{v[index]};" for k, v in (COLORS | EXTRA).items())


# The setting of the device applies until the reader chooses; the choice is remembered for
# all pages. Pages opened as local files do not share their storage, so there the choice is
# also passed on in the links (?theme=dark).
HEAD = f"""<style>
:root{{color-scheme:light;{_values(0)}}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{color-scheme:dark;{_values(1)}}}}}
:root[data-theme=dark]{{color-scheme:dark;{_values(1)}}}
html{{scroll-padding-top:84px}}
header.site{{position:sticky;top:0;z-index:4;background:#0b1f3a;border-bottom:1px solid #2b4468;font:16px/1.4 {FONT_STACK}}}
header.site>div{{display:flex;align-items:center;flex-wrap:wrap;gap:8px 28px;max-width:1120px;margin:0 auto;padding:14px 20px}}
header.site a{{color:#c9d8ec;text-decoration:none}} header.site a:hover{{color:#fff;text-decoration:underline}}
header.site a:focus-visible{{outline:2px solid #62b0ff;outline-offset:3px}}
header.site .name{{font-size:19px;font-weight:bold;color:#fff}} header.site .name:hover{{text-decoration:none}} header.site .name span{{color:#62b0ff}}
header.site nav{{display:flex;flex-wrap:wrap;gap:6px 24px;font-size:15px}} header.site .theme{{margin-left:auto}}
.signup{{display:flex;margin-left:auto}} .signup input,.signup button{{box-sizing:border-box;height:32px;font:inherit;font-size:14px;border:1px solid #8fa6c6}}
.signup input{{width:180px;min-width:0;padding:0 6px 0 14px;border-right:0;border-radius:16px 0 0 16px;background:#fff;color:#16202e}} .signup input::placeholder{{color:#566172;opacity:1}}
.signup button{{padding:0 14px;border-radius:0 16px 16px 0;background:#005eb8;color:#fff;font-weight:bold;cursor:pointer}} .signup button:hover{{background:#004a92}}
.signup :focus-visible{{outline:2px solid #62b0ff;outline-offset:2px}} header.site .signup+.theme{{margin-left:-16px}}
@media(max-width:1100px){{header.site .signup{{order:3;width:100%;margin:0}} .signup input{{flex:0 1 280px}} header.site .signup+.theme{{margin-left:auto}} html{{scroll-padding-top:124px}}}}
@media(max-width:700px){{header.site>div{{column-gap:10px}} header.site nav{{order:2;width:100%}} .signup input{{flex:1;font-size:16px}} html{{scroll-padding-top:164px}}}}
.theme{{font:inherit;font-size:14px;font-weight:normal;color:#c9d8ec;background:none;border:1px solid #4a5f80;border-radius:16px;padding:4px 13px;cursor:pointer;white-space:nowrap}}
.theme:hover{{color:#fff;border-color:#c9d8ec}} .theme:focus-visible{{outline:2px solid #62b0ff;outline-offset:2px}}
</style>
<script>{{let t=new URLSearchParams(location.search).get("theme");try{{t=t||localStorage.getItem("theme")}}catch{{}}if(t==="dark"||t==="light")document.documentElement.dataset.theme=t}}</script>
</head>"""


def site_header(brand: str, links: list[tuple[str, str]]) -> str:
    """The bar at the top of every web page; it stays visible while scrolling."""
    items = "".join(f'<a href="{url}">{label}</a>' for url, label in links)
    return f"""<header class="site"><div>
<a class="name" href="index.html"><span>&#9650;</span> {brand}</a>
<nav aria-label="Main">{items}</nav>
{signup_form()}<button type="button" class="theme" hidden>Dark mode</button></div></header>"""


SCRIPT = """<script>
(() => {
  const root = document.documentElement, button = document.querySelector(".theme");
  const device = matchMedia("(prefers-color-scheme: dark)");
  const dark = () => (root.dataset.theme || (device.matches ? "dark" : "light")) === "dark";
  // Links to own pages, collected before they are changed.
  const links = [...document.querySelectorAll("a[href]")]
    .filter((a) => /^[\\w-]+\\.html/.test(a.getAttribute("href")));
  const save = () => { try { localStorage.setItem("theme", root.dataset.theme); } catch {} };
  const update = () => {
    button.textContent = dark() ? "Light mode" : "Dark mode";
    if (location.protocol !== "file:" || !root.dataset.theme) return;
    const query = "?theme=" + root.dataset.theme;
    links.forEach((a) => { a.search = query; });
    try { history.replaceState(null, "", query + location.hash); } catch {}
  };
  button.addEventListener("click", () => {
    root.dataset.theme = dark() ? "light" : "dark";
    save();
    update();
  });
  device.addEventListener("change", update);
  // Other open tabs follow at once.
  addEventListener("storage", (e) => {
    if (e.key === "theme" && e.newValue) { root.dataset.theme = e.newValue; update(); }
  });
  button.hidden = false;
  if (root.dataset.theme) save();
  update();
})();
</script></body>"""


def themed(page: str) -> str:
    """Replace the light colours of a web page by variables and add the switch."""
    # White text on buttons and links in the accent colour have their own roles.
    page = re.sub(r"(?<![\w-])color:#005eb8", "color:var(--link)", page)
    page = page.replace("background:#ffffff", "background:var(--surface)")
    for name, (light, _) in COLORS.items():
        if name != "surface":
            page = page.replace(light, f"var(--{name})")
    page = page.replace("</head>", HEAD, 1)
    before, _, after = page.rpartition("</body>")
    return before + SCRIPT + after
