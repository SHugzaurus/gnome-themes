#!/usr/bin/env python3
"""Génère le thème Cinnamon + GTK : Mint-Y-Dark-Aqua recoloré avec la palette sauge.

Usage : make-theme.py <dossier du thème> <retouches.css> <gtk4.css> <gtk3.css>
  retouches.css  src/cinnamon/cinnamon.scss compilé, ajouté à la fin de cinnamon.css
  gtk4.css       variables libadwaita compilées, ajoutées aux feuilles libadwaita de Mint
  gtk3.css       couleurs nommées compilées, ajoutées à celles de libadapta

Les gris de Mint suivent une rampe vers les surfaces de la palette, son bleu devient
l'accent ; les couleurs d'alerte (rouge, orange) ne bougent pas.
"""
import math
import re
import shutil
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image

SRC = Path(__file__).resolve().parents[1]
PALETTE = SRC / "_monbo-palette.scss"
BASE = Path("/usr/share/themes/Mint-Y-Dark-Aqua")
NAME = "Monbothemesamer"
MINT_ACCENT = "#1f9ede"


# --- couleurs : sRGB <-> OKLab (https://bottosson.github.io/posts/oklab/) ---

def to_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def to_hex(rgb):
    return "#%02x%02x%02x" % rgb


def mix(a, b, part):
    """part (0..1) de a, le reste de b, comme mix() en SCSS."""
    return tuple(round(x * part + y * (1 - part)) for x, y in zip(a, b))


def to_lab(rgb):
    r, g, b = (c / 255 / 12.92 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb)
    l = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def from_lab(lab):
    L, a, b = lab
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    out = []
    for c in (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
              -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
              -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s):
        c = min(max(c, 0), 1)
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        out.append(round(min(max(c, 0), 1) * 255))
    return tuple(out)


palette = dict(re.findall(r"\$monbo_(\w+):\s*(#[0-9a-fA-F]{6})", PALETTE.read_text()))
ACCENT, ACCENT_FG, PANEL, SURFACE, FG = (
    to_rgb(palette[k]) for k in ("accent", "accent_fg", "panel", "surface", "fg"))
BLACK = (0, 0, 0)
WINDOW = mix(PANEL, SURFACE, .40)   # mêmes mélanges que src/gtk/_gtk-colors.scss
VIEW = mix(PANEL, SURFACE, .70)
SRC_LAB, DST_LAB = to_lab(to_rgb(MINT_ACCENT)), to_lab(ACCENT)
SRC_CHROMA = math.hypot(*SRC_LAB[1:])


class Recolor:
    """Table gris de Mint -> surfaces de la palette, interpolée sur la luminosité."""

    def __init__(self, ramp, exact=None):
        self.ramp = sorted((to_lab(to_rgb(s))[0], to_lab(d)) for s, d in ramp.items())
        self.exact = {to_rgb(s): d for s, d in (exact or {}).items()}
        self.color = lru_cache(None)(self._color)

    def neutral(self, L):
        ramp = self.ramp
        L = min(max(L, ramp[0][0]), ramp[-1][0])
        for (l0, c0), (l1, c1) in zip(ramp, ramp[1:]):
            if L <= l1:
                t = (L - l0) / (l1 - l0)
                return tuple(x + (y - x) * t for x, y in zip(c0, c1))
        return ramp[-1][1]

    def _color(self, rgb):
        if rgb in self.exact:
            return self.exact[rgb]
        L, a, b = to_lab(rgb)
        # part d'accent dans la couleur, et ce qui s'en écarte
        t = (a * SRC_LAB[1] + b * SRC_LAB[2]) / SRC_CHROMA ** 2
        off = abs(a * SRC_LAB[2] - b * SRC_LAB[1]) / SRC_CHROMA
        if off > 0.045 or t < -0.15:
            return rgb                              # rouge, orange, vert : inchangé
        if t < 0.15:
            return from_lab(self.neutral(L))
        if t > 0.9:                                 # accent plus clair ou plus foncé
            return from_lab((DST_LAB[0] + L - SRC_LAB[0], *DST_LAB[1:]))
        # entre les deux (anticrénelage, accent pâli) : on démélange puis on remélange
        under = self.neutral((L - t * SRC_LAB[0]) / (1 - t))
        return from_lab(tuple(t * x + (1 - t) * y for x, y in zip(DST_LAB, under)))


gtk = Recolor(
    {"#000000": BLACK, "#18181b": mix(PANEL, BLACK, .8), "#202023": PANEL,
     "#2c2c31": WINDOW, "#38383e": mix(SURFACE, FG, .96), "#44444c": mix(SURFACE, FG, .90),
     "#676767": mix(SURFACE, FG, .70), "#dadada": mix(FG, SURFACE, .95), "#ffffff": FG},
    {"#222226": SURFACE, "#26262a": WINDOW, "#2e2e33": WINDOW,
     "#333339": VIEW, "#333338": VIEW,
     # boutons d'action verts de Mint-Y
     "#6db442": ACCENT, "#88c663": mix(ACCENT, (255, 255, 255), .85), "#568f34": mix(ACCENT, BLACK, .85)})

shell = Recolor(
    {"#000000": BLACK, "#161619": mix(PANEL, BLACK, .75), "#1d1d21": PANEL, "#222226": SURFACE,
     "#303036": mix(SURFACE, FG, .92), "#44444c": mix(SURFACE, FG, .84),
     "#6a6a77": mix(SURFACE, FG, .68), "#e1e1e1": FG, "#ffffff": mix(FG, (255, 255, 255), .6)},
    {"#3c5669": mix(ACCENT, PANEL, .28)})           # survol dans le panneau


# --- feuilles de style ---

COLOR = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)")
BLOCK = re.compile(r"([^{};]*)\{([^{}]*)\}")
BACKGROUND = re.compile(r"(?<![-\w])background(?:-color|-image)?:([^;]*)")
TEXT = re.compile(r"(?<![-\w])(color:\s*)(?:#fff(?:fff)?|#e1e1e1|white|rgba\(255, 255, 255(?=, 0\.[5-9]))(?![\w])", re.I)
ON_ACCENT = re.compile(r"#1f9ede|#4ab2e6|#34a8e3|#2fa6e2|#1d91cc|#6db442|#88c663|#568f34", re.I)
# règles sans fond propre mais dont le texte se pose sur un parent couleur d'accent
ON_ACCENT_SELECTORS = re.compile(
    r":selected|infobar|selection-mode|button\.close"
    r"|calendar-(?:event-button|events-no-events-button|today-home-button-enabled):hover \.calendar"
    r"|grouped-window-list-(?:number|notifications-badge)-label")
# :selected de Cinnamon et jours du calendrier : fond neutre, texte clair conservé
NOT_ACCENT = re.compile(r"trough:selected|desktop|calendar-not-today|workspace-thumbnail")


def recolor_text(text, table):
    def sub(m):
        if m[0].startswith("#"):
            return to_hex(table.color(to_rgb(m[0])))
        rgb = table.color(tuple(int(x) for x in m.groups()))
        return m[0].split("(")[0] + "(%d, %d, %d" % rgb
    return COLOR.sub(sub, text)


def recolor_css(text, table):
    fg = to_hex(ACCENT_FG)

    def block(m):
        selector, body = m[1], m[2]
        backgrounds = " ".join(BACKGROUND.findall(body))
        if ON_ACCENT.search(backgrounds) or (
                not COLOR.search(backgrounds.replace("rgba(255, 255, 255", ""))
                and ON_ACCENT_SELECTORS.search(selector) and not NOT_ACCENT.search(selector)):
            body = TEXT.sub(lambda t: t[1] + ("rgba(%d, %d, %d" % ACCENT_FG if "rgba" in t[0] else "@@FG@@"), body)
        return selector + "{" + body + "}"

    text = recolor_text(BLOCK.sub(block, text), table)
    return text.replace("@@FG@@", fg)


def recolor_png(path, table):
    image = Image.open(path).convert("RGBA")
    pixels = image.load()
    for y in range(image.height):
        for x in range(image.width):
            *rgb, alpha = pixels[x, y]
            if alpha:
                pixels[x, y] = (*table.color(tuple(rgb)), alpha)
    image.save(path)


# cases « -selected » : blanches sur une ligne sélectionnée, illisibles sur la sauge claire
gtk_selected = Recolor({"#000000": BLACK, "#ffffff": ACCENT_FG})


# fond du panneau flottant : retrait côté écran et aux extrémités
PANEL_GAP, PANEL_RADIUS = 6, 12      # à garder en phase avec cinnamon.scss
PANEL_OPACITY = .75     # fond seulement : icônes et texte restent opaques


def write_panels(folder):
    folder.mkdir()
    gap, size = PANEL_GAP, 100
    for side in ("top", "bottom", "left", "right"):
        if side in ("top", "bottom"):
            x, y, w, h = gap, gap if side == "top" else 0, size - 2 * gap, size - gap
        else:
            x, y, w, h = gap if side == "left" else 0, gap, size - gap, size - 2 * gap
        (folder / f"panel-{side}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}">'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{PANEL_RADIUS}" fill="{to_hex(PANEL)}"'
            f' fill-opacity="{PANEL_OPACITY}"/></svg>\n')


def main():
    out, tweaks, gtk4, gtk3 = (Path(p) for p in sys.argv[1:5])
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for part in BASE.iterdir():
        if part.is_dir() and part.name not in ("xfwm4", "openbox-3"):
            shutil.copytree(part, out / part.name)

    for path in sorted(out.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        part = path.relative_to(out).parts[0]
        table = shell if part == "cinnamon" else gtk
        if part.startswith(("libadwaita", "libadapta")):
            # feuilles à base de variables : on redéfinit les variables à la fin
            if path.name == "gtk.css":
                # @accent_bg_color vient de libadwaita (accent système), pas du thème
                css = re.sub(r"(?<!-)background-color: @accent_bg_color",
                             "background-color: var(--accent-bg-color)", path.read_text())
                css = css.replace("button.close > image { color: white;",
                                  "button.close:not(:backdrop) > image { color: var(--accent-fg-color);")
                path.write_text(css + "\n" + gtk4.read_text())
            elif path.name.startswith("defaults-"):
                accent = "".join(f"@define-color {k} {to_hex(v)};\n" for k, v in (
                    ("mint_accent", ACCENT), ("accent_bg_color", ACCENT), ("accent_fg_color", ACCENT_FG)))
                if path.name == "defaults-dark.css":
                    accent += f"@define-color mint_header {to_hex(SURFACE)};\n" + gtk3.read_text()
                path.write_text(path.read_text() + "\n" + accent)
        elif path.suffix == ".css":
            css = path.read_text()
            if table is gtk:
                # infobulles en surface sombre plutôt qu'en accent, texte principal opaque
                css = css.replace("rgba(29, 150, 211, 0.95)", "rgba(%d, %d, %d, 0.97)" % SURFACE)
                css = css.replace("rgba(255, 255, 255, 0.87)", "#ffffff")
                css = re.sub(r"(@define-color \w*selected_fg_color )#FFFFFF", r"\1" + "@@FG@@", css)
                css = css.replace("@define-color wm_icon_close_bg #F8F8F8", "@define-color wm_icon_close_bg @@FG@@")
            css = recolor_css(css, table)
            if path.name == "cinnamon.css":
                css += "\n" + tweaks.read_text()
            path.write_text(css)
        elif path.suffix == ".svg":
            path.write_text(recolor_text(path.read_text(), table))
        elif path.suffix == ".rc" or path.name == "gtkrc":
            text = path.read_text().replace("selected_fg_color:#FFFFFF", "selected_fg_color:@@FG@@")
            text = text.replace("tooltip_fg_color:#4a4a4a", "tooltip_fg_color:#ffffff")
            text = text.replace("tooltip_bg_color:#fbeaa0", "tooltip_bg_color:#222226")
            path.write_text(recolor_text(text, table).replace("@@FG@@", to_hex(ACCENT_FG)))
        elif path.suffix == ".png" and path.name != "thumbnail.png":
            selected = re.search(r"-selected(@2)?\.png$", path.name)
            recolor_png(path, gtk_selected if selected else table)

    write_panels(out / "cinnamon" / "monbo-assets")
    (out / "index.theme").write_text(f"""[Desktop Entry]
Type=X-GNOME-Metatheme
Name={NAME}
Comment=Sauge sombre, dérivé de Mint-Y-Dark
Encoding=UTF-8

[X-GNOME-Metatheme]
GtkTheme={NAME}
MetacityTheme={NAME}
IconTheme={NAME}
CursorTheme=Bibata-Modern-Classic
ButtonLayout=:minimize,maximize,close
""")
    print(f"Thème Cinnamon/GTK : {out}")


if __name__ == "__main__":
    main()
