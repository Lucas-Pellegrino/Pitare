"""Barre de qualite mesurable : contrastes WCAG et presence des etats dans le QSS."""

import re

from pitare.ui.theme import stylesheet
from pitare.ui.tokens import DARK_TOKENS, tokens


def _rgb(hex_or_rgba: str):
    hex_or_rgba = hex_or_rgba.strip()
    if hex_or_rgba.startswith("rgba"):
        m = re.match(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)", hex_or_rgba)
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a = float(m.group(4))
        # sur fond sombre supposé pour le calcul
        return tuple(int(c * a + 15 * (1 - a)) for c in (r, g, b))
    h = hex_or_rgba.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def _luminance(rgb):
    def chan(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def contrast(fg: str, bg: str) -> float:
    l1, l2 = _luminance(_rgb(fg)), _luminance(_rgb(bg))
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_text_contrast_aa_dark():
    t = DARK_TOKENS
    assert contrast(t["text"], t["bg"]) >= 7.0
    assert contrast(t["muted"], t["bg"]) >= 4.5
    assert contrast(t["faint"], t["bg"]) >= 4.5  # AA renforcé (était 3.0)
    assert contrast(t["text"], t["surface"]) >= 7.0
    assert contrast(t["muted"], t["surface"]) >= 4.5
    assert contrast("#ffffff", t["accent"]) >= 4.5  # bouton primaire AA
    assert contrast(t["accent_text"], t["bg"]) >= 4.5  # texte accent sur fond sombre
    assert contrast(t["text"], t["accent_soft"]) >= 4.5
    assert contrast(t["ok"], t["bg"]) >= 3.0  # indicateurs non-texte : 3:1 suffit
    assert contrast(t["danger"], t["bg"]) >= 3.0


def test_tokens_custom_accent_derives_soft_hover_text():
    t = tokens("dark", "#FF8800")
    assert t["accent"] == "#FF8800"
    assert t["accent_soft"].startswith("rgba(")
    assert t["accent_hover"] != t["accent"]
    assert t["accent_text"] != t["accent"]  # éclairci en dark pour rester lisible


def test_qss_defines_all_states():
    qss = stylesheet("dark")
    for selector in [
        ":hover",  # etats de survol
        ":selected",  # selection
        "#emptyTitle",  # etat vide
        "#placeholder",  # panneau vide
        ":focus",  # focus clavier
        ":disabled",  # desactive
    ]:
        assert selector in qss, f"etat manquant dans le QSS: {selector}"


def test_list_items_are_readable():
    qss = stylesheet("dark")
    assert "QListWidget::item" in qss
    block = qss.split("QListWidget::item {")[1].split("}")[0]
    assert "padding: 12px 12px" in block
    assert f"color: {tokens('dark')['text']}" in block


def test_table_rows_tall_enough():
    qss = stylesheet("dark")
    assert "QTableWidget::item" in qss


def test_tokens_cover_both_themes():
    for theme in ("dark",):
        t = tokens(theme)
        for key in ("bg", "surface", "text", "muted", "accent", "danger", "ok"):
            assert key in t


def test_danger_and_ok_pill_contrast_aa():
    """Boutons danger (blanc dessus) et pill daemon online (sombre sur ok) >= 4.5:1."""
    from pitare.ui.tokens import tokens

    for theme in ("dark",):
        t = tokens(theme)
        assert contrast("#ffffff", t["danger"]) >= 4.5, f"danger {theme}"
        assert contrast("#0A0C10", t["ok"]) >= 4.5, f"pill ok {theme}"


def test_focus_states_visible_in_qss():
    """Le focus clavier n'est plus supprimé (WCAG 2.4.7) : checkbox + slider stylés."""
    from pitare.ui.theme import stylesheet

    qss = stylesheet("dark", "#4F46E5", "comfortable", False)
    assert "QCheckBox:focus" in qss and "border: 2px solid" in qss
    assert "QSlider:focus::handle" in qss


def test_card_grid_keyboard_focus_is_visible():
    """Une card atteinte au clavier (Tab/flèches) a un indicateur de focus visible."""
    from pitare.ui.theme import stylesheet

    qss = stylesheet("dark")
    selector = "CardGrid#cardGrid QLabel#cardGridCard:focus"
    assert selector in qss
    block = qss.split(selector, 1)[1].split("}", 1)[0]
    assert "border: 2px solid" in block


def test_qss_has_transitions_on_interactive_selectors():
    """Micro-interactions : les contrôles interactifs ont une transition ~150ms (ressenti réactif)."""
    qss = stylesheet("dark")
    assert qss.count("transition:") >= 8
    for sel in ("QPushButton {", "QListWidget#sidebarList::item {", "QListWidget#cardGrid::item {", "QTabBar::tab {"):
        block = qss.split(sel, 1)[1].split("}")[0]
        assert "transition:" in block, sel


def _composite_over(rgba_str: str, base_hex: str) -> str:
    """Aplatit un rgba sur une couleur de fond -> hex opaque (calcul de contraste)."""
    m = re.match(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)", rgba_str.strip())
    r, g, b, a = int(m.group(1)), int(m.group(2)), int(m.group(3)), float(m.group(4))
    br, bg, bb = _rgb(base_hex)
    eff = tuple(int(round(c * a + bc * (1 - a))) for c, bc in zip((r, g, b), (br, bg, bb)))
    return "#" + "".join(f"{c:02X}" for c in eff)


def test_chipsoft_accent_text_on_accent_soft_aa_both_themes():
    """chipSoft (ui-polish F1) : accent_text sur accent_soft >= 4.5:1 en dark ET light,
    que l'aplat semi-transparent soit posé sur surface ou sur bg (WCAG AA)."""
    for theme in ("dark",):
        t = tokens(theme)
        for base_key in ("surface", "bg"):
            eff = _composite_over(t["accent_soft"], t[base_key])
            ratio = contrast(t["accent_text"], eff)
            assert ratio >= 4.5, f"{theme}/{base_key}: {ratio:.2f}:1 < 4.5:1"
        # état actif du chip : blanc sur accent plein
        assert contrast("#ffffff", t["accent"]) >= 4.5, f"{theme} :checked"


def test_qss_chipsoft_selector_and_states():
    """Le QSS définit QPushButton#chipSoft + :hover / :checked / :disabled (état actif visible)."""
    for theme in ("dark",):
        qss = stylesheet(theme)
        assert "QPushButton#chipSoft" in qss, theme
        assert "#chipSoft:hover" in qss, theme
        assert "#chipSoft:checked" in qss, theme
        assert "#chipSoft:disabled" in qss, theme
def test_secondary_checked_accent_text_on_accent_soft_aa_both_themes():
    """Boutons #secondary :checked (fond accent_soft, texte/bordure accent_text) :
    accent_text sur accent_soft >= 4.5:1 en dark ET light, aplati sur surface ou bg (WCAG AA)."""
    for theme in ("dark",):
        t = tokens(theme)
        for base_key in ("surface", "bg"):
            eff = _composite_over(t["accent_soft"], t[base_key])
            ratio = contrast(t["accent_text"], eff)
            assert ratio >= 4.5, f"{theme}/{base_key}: {ratio:.2f}:1 < 4.5:1"


def test_qss_secondary_checked_selector_and_colors_both_themes():
    """Le QSS definit QPushButton#secondary:checked (etat coche visible) en dark ET light,
    avec le fond accent_soft et la bordure/le texte accent_text."""
    from pitare.ui.theme import stylesheet

    for theme in ("dark",):
        qss = stylesheet(theme)
        assert "QPushButton#secondary:checked" in qss, theme
        block = qss.split("QPushButton#secondary:checked {")[1].split("}")[0]
        t = tokens(theme)
        assert t["accent_soft"] in block, f"fond accent_soft absent {theme}"
        assert t["accent_text"] in block, f"accent_text absent {theme}"


def test_qss_has_no_dead_ghost_selector():
    """u14 : QPushButton#ghost est retire du QSS (aucun widget ne fait setObjectName("ghost"))."""
    for theme in ("dark",):
        qss = stylesheet(theme)
        assert "#ghost" not in qss, theme


def test_custom_accent_derived_oklch_dark():
    """Accent custom dérivé en OKLCH (tokens v4) : hover/text != base, chroma de
    accent_text clampée (désaturation dark), contraste accent_text/fond >= 4.5:1."""
    from pitare.ui.tokens import _hex_to_oklch, derive_accent

    d = derive_accent("#FF8800", "dark")
    assert d["accent"] == "#FF8800"
    assert d["accent_hover"] != d["accent"]
    assert d["accent_text"] != d["accent"]
    _l, c_text, _h = _hex_to_oklch(d["accent_text"])
    assert c_text <= 0.14, f"chroma non clampée: {c_text}"
    assert contrast(d["accent_text"], tokens("dark")["bg"]) >= 4.5


def test_stylesheet_reduce_motion_disables_all_transitions():
    """settings.reduce_motion -> plus aucune transition animée dans le QSS."""
    import re

    assert re.search(r"transition: \d+ms", stylesheet("dark"))
    assert not re.search(r"transition: \d+ms", stylesheet("dark", reduce_motion=True))


def test_qss_variable_system_font_motion_tokens_surface_highlight():
    from pitare.ui.tokens import MOTION

    qss = stylesheet("dark")
    assert "Segoe UI Variable" in qss  # font système Win11 (wght/opsz auto)
    assert tokens("dark")["surface_highlight"] in qss  # highlight bord haut des panneaux surélevés
    for k in ("fast", "base", "slow", "pop_in", "pop_out", "shimmer"):
        assert k in MOTION and MOTION[k] > 0


def _qss_alpha(rgba: str) -> float:
    return float(rgba.rsplit(",", 1)[1].rstrip(")"))


def test_mica_tokens_translucent_window_and_surfaces():
    """tokens(mica=True) : fond fenêtre en DÉGRADÉ légèrement translucide (alpha 0.92,
    le Mica DWM transparaît à 8 %) + surfaces rgba. L'alpha ne doit JAMAIS être 0 :
    une fenêtre WS_EX_LAYERED est hit-testée par le DWM pixel par pixel, alpha 0 =
    click-through vers le bureau."""
    t = tokens("dark", mica=True)
    for key in ("win_bg", "win_grad_top", "win_grad_bottom"):
        assert t[key].startswith("rgba("), key
        a = _qss_alpha(t[key])
        assert a == 0.92, f"{key}: alpha={a} (attendu 0.92 ; 0 = click-through DWM)"
    assert t["surface"].startswith("rgba(")
    assert t["bg_rail"].startswith("rgba(")
    # sans mica : fenêtre opaque, win_bg = bg, stops du dégradé opaques
    t0 = tokens("dark")
    assert t0["win_bg"] == t0["bg"]
    assert _qss_alpha(t0["win_grad_top"]) == 1.0
    assert _qss_alpha(t0["win_grad_bottom"]) == 1.0


def test_window_gradient_stops_follow_accent():
    """Le dégradé de fond prend la couleur d'accent en compte : win_grad_top =
    GRAY_DARK[900] teinté accent (différent du gris pur), win_grad_bottom = quasi-noir
    (= bg). Avec un accent custom, la teinte du haut suit l'accent."""
    from pitare.ui.tokens import GRAY_DARK, _hex_to_rgb, parse_rgba

    t = tokens("dark")
    top = parse_rgba(t["win_grad_top"])[:3]
    assert top != _hex_to_rgb(GRAY_DARK[900]), "win_grad_top devrait être teinté accent"
    bottom = parse_rgba(t["win_grad_bottom"])[:3]
    assert bottom == _hex_to_rgb(t["bg"]), "win_grad_bottom devrait être le quasi-noir du bg"
    t2 = tokens("dark", accent="#FF8800")
    top2 = parse_rgba(t2["win_grad_top"])[:3]
    assert top2 != top, "la teinte du dégradé devrait suivre l'accent custom"


def test_non_dark_theme_is_normalized_to_dark():
    """Thème clair supprimé (2026-12-13) : toute valeur != dark retombe sur dark."""
    assert tokens("light") == tokens("dark")
    assert tokens("light", mica=True) == tokens("dark", mica=True)


def test_mica_contrast_on_simulated_wallpaper():
    """En Mica, le texte reste lisible sur la surface translucide composée sur un
    fond d'écran simulé (sombre en dark grâce à DWMWA_USE_IMMERSIVE_DARK_MODE)."""
    for theme in ("dark",):
        t = tokens(theme, mica=True)
        mica_sim = "#2A2D33" if theme == "dark" else "#D8DCE3"
        eff = _composite_over(t["surface"], mica_sim)
        assert contrast(t["text"], eff) >= 7.0, f"{theme} text {contrast(t['text'], eff):.2f}"
        assert contrast(t["muted"], eff) >= 4.5, f"{theme} muted {contrast(t['muted'], eff):.2f}"


def test_stylesheet_mica_mainwindow_gradient_translucent():
    """QSS QMainWindow : dégradé vertical (qlineargradient) ; en Mica les 2 stops sont
    rgba alpha 0.92 (jamais 0, sinon click-through DWM ; Mica visible à 8 %)."""
    qss = stylesheet("dark", mica=True)
    block = qss.split("QMainWindow {")[1].split("}")[0]
    assert "qlineargradient" in block
    stops = re.findall(r"stop:\d rgba\(\d+,\d+,\d+,([\d.]+)\)", block)
    assert len(stops) == 2, stops
    for a in stops:
        assert float(a) == 0.92, f"alpha stop={a} (attendu 0.92, jamais 0)"
    # hors Mica : dégradé opaque
    block0 = stylesheet("dark").split("QMainWindow {")[1].split("}")[0]
    stops0 = re.findall(r"stop:\d rgba\(\d+,\d+,\d+,([\d.]+)\)", block0)
    assert all(float(a) == 1.0 for a in stops0)
    # QDialog reste opaque (fenêtre à part, lisibilité)
    block_d = qss.split("QDialog {")[1].split("}")[0]
    assert "rgba(" not in block_d


def test_sidebar_nav_items_have_no_border_left():
    """Refonte sidebar 2026-12-13 : les items de nav sont des pilules, plus de
    border-left (look daté) ; le conteneur QWidget#sidebar peint le rail et la
    liste QListWidget#sidebarList est transparente."""
    import pathlib
    src = pathlib.Path(__file__).resolve().parent.parent / "pitare" / "ui" / "theme.py"
    texte = src.read_text(encoding="utf-8")
    bloc = texte.split("QListWidget#sidebarList::item")[1].split("QLabel#navBadge")[0]
    assert "border-left" not in bloc
    qss = stylesheet("dark")
    assert "QWidget#sidebar" in qss
    assert "QListWidget#sidebarList" in qss


def _font_sizes(qss: str) -> list[int]:
    return [int(m) for m in re.findall(r"font-size:\s*(\d+)px", qss)]


def test_text_scale_100_is_identity():
    """text_scale=100 (défaut) ne change aucune taille : QSS strictement identique."""
    assert stylesheet("dark", text_scale=100) == stylesheet("dark")
    assert stylesheet("dark", text_scale=100, tv=True) == stylesheet("dark", tv=True)


def test_text_scale_scales_every_font_size():
    """Toutes les déclarations font-size: Npx sont mises à l'échelle (round(N*scale/100)),
    y compris les tailles en dur (hero 24px, logo 17px, badges 11px...)."""
    base = _font_sizes(stylesheet("dark"))
    assert base, "le QSS doit contenir des font-size en px"
    scaled = _font_sizes(stylesheet("dark", text_scale=150))
    assert len(scaled) == len(base)
    for b, s in zip(base, scaled):
        assert s == round(b * 1.5), (b, s)
    assert min(scaled) > min(base)  # tout grossit


def test_text_scale_80_shrinks_every_font_size():
    base = _font_sizes(stylesheet("dark"))
    scaled = _font_sizes(stylesheet("dark", text_scale=80))
    for b, s in zip(base, scaled):
        assert s == max(1, round(b * 0.8)), (b, s)
    assert max(scaled) < max(base)
