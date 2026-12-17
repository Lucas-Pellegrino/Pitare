"""Feuille de style v3 ("Nocturne") generee a partir des tokens v3 (tokens.py).

Regles : couleurs 100% depuis tokens ; ombres = elevation (QSS ne sait pas faire
d'ombres -> apply_dialog_shadow/shadow avec QGraphicsDropShadowEffect) ; bordures
reservees aux inputs, separateurs et selections ; focus visible partout.
Voir docs/DESIGN.md et docs/superpowers/plans/2026-12-09-visual-redesign.md.
"""

from __future__ import annotations

import re

from .tokens import ELEVATIONS, MOTION, RADII, TYPE, tokens


def _qss(t: dict) -> str:
    r = RADII
    ty = TYPE
    m = MOTION
    return f"""
* {{ font-family: "Segoe UI Variable", "Segoe UI", "DejaVu Sans", sans-serif; }}  /* Segoe UI Variable = font système Win11 (axes wght/opsz auto) */
/* ATTENTION ordre des regles : QWidget transparent AVANT QMainWindow/QDialog,
   sinon la regle generique (meme specificite, plus tardive) masquerait leur fond. */
QWidget {{ color: {t['text']}; font-size: {ty['body']}px; background: transparent; }}
QMainWindow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t['win_grad_top']}, stop:1 {t['win_grad_bottom']});  /* dégradé vertical gris sombre teinté accent -> quasi-noir ; en Mica le QSS ne peint pas la top-level translucide, c'est paintEvent qui peint le même dégradé (alpha 0.92) */
    color: {t['text']};
}}
QDialog {{
    background: {t['bg']};
    color: {t['text']};
}}

/* --- typographie --- */
QLabel#title {{ font-size: {ty['section']}px; font-weight: 700; color: {t['text']}; }}
QLabel#queryTitle {{ font-size: {ty['meta']}px; font-weight: 700; color: {t['text']}; }}
QLabel#sectionLabel {{
    font-size: {ty['caption']}px;
    font-weight: 700;
    color: {t['faint']};
    text-transform: uppercase;
    letter-spacing: 0.08em;
}}
QLabel#logo {{
    background: {t['accent']};
    color: #ffffff;
    border-radius: 10px;
    padding: 4px 12px;
    font-weight: 800;
    font-size: 17px;
}}
QLabel#appName {{ font-size: {ty['section']}px; font-weight: 700; color: {t['text']}; }}
QLabel#subtitle, QLabel#status {{ color: {t['muted']}; }}
QLabel#body {{ color: {t['text']}; }}
QLabel#emptyTitle {{ font-size: {ty['section']}px; font-weight: 700; color: {t['text']}; }}
QLabel#emptyHint, QLabel#placeholder {{ color: {t['muted']}; font-size: {ty['body']}px; }}
QLabel#empty {{ color: {t['muted']}; }}
QLabel#chip {{
    background: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 999px;
    padding: 4px 12px;
    font-size: {ty['caption']}px;
    font-weight: 600;
    color: {t['muted']};
}}
/* liens dans les chips (casting) : même couleur que le texte du chip */
QLabel#chip a {{ color: {t['muted']}; font-weight: 600; text-decoration: none; }}
QLabel#chip a:hover {{ text-decoration: underline; }}
/* badges acteurs (casting) : texte blanc comme le reste du texte du hero */
QLabel#chip[cast="true"] {{ color: #ffffff; }}
QLabel#chip[cast="true"] a {{ color: #ffffff; }}
QLabel#chip[cast="true"] a:hover {{ text-decoration: underline; }}
/* actions inline des lignes de streams (lot B) : discrets, fond au hover */
QToolButton#rowAction {{ background: transparent; border: none; border-radius: 4px; padding: 2px; }}
QToolButton#rowAction:hover {{ background: {t['surface_2']}; }}

/* --- pilules --- */
QLabel#daemonPill, QPushButton#daemonPill {{
    border-radius: 999px;
    padding: 6px 12px;
    text-align: left;
    font-size: {ty['caption']}px;
    font-weight: 600;
    color: #ffffff;
    border: none;
}}

/* --- champs --- */
QLineEdit, QComboBox, QSpinBox {{
    transition: {m["fast"]}ms;
    background: {t['input']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 8px 12px;
    color: {t['text']};
    selection-background-color: {t['accent']};
}}
QLineEdit#globalSearch, QLineEdit#searchInput {{ padding-left: 34px; }}  /* icône loupe à gauche */
/* flèche des combos : chevron SVG embarqué, couleur = token faint du thème */
QComboBox::drop-down {{ width: 26px; border: none; background: transparent; }}
QComboBox::drop-down:hover {{ background: {t['surface_2']}; }}
QComboBox::down-arrow {{
    image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='12' height='12' fill='none' stroke='{t['faint'].replace('#', '%23')}' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'><path d='m6 9 6 6 6-6'/></svg>");
    width: 12px; height: 12px;
}}
/* flèches des spinbox : mêmes chevrons (sinon rendu natif moche, ex. filtre Année) */
QSpinBox::up-button, QSpinBox::down-button {{ width: 22px; border: none; background: transparent; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {t['surface_2']}; }}
QSpinBox::up-arrow {{
    image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='10' height='10' fill='none' stroke='{t['faint'].replace('#', '%23')}' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'><path d='m18 15-6-6-6 6'/></svg>");
    width: 10px; height: 10px;
}}
QSpinBox::down-arrow {{
    image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='10' height='10' fill='none' stroke='{t['faint'].replace('#', '%23')}' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'><path d='m6 9 6 6 6-6'/></svg>");
    width: 10px; height: 10px;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{ border: 1px solid {t['border_strong']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {t['accent']}; outline: none; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {t['faint']}; background: {t['surface_2']}; }}
QLineEdit::placeholder {{ color: {t['faint']}; }}
QComboBox QAbstractItemView {{
    background: {t['surface']};
    border: 1px solid {t['border_strong']};
    border-radius: {r['sm']}px;
    selection-background-color: {t['accent']};
    selection-color: #ffffff;
    outline: none;
}}

/* --- boutons --- */
QPushButton {{
    transition: {m["fast"]}ms;
    background: {t['accent']};
    color: #ffffff;
    border: none;
    border-radius: {r['sm']}px;
    padding: 8px 16px;
    font-weight: 600;
    font-size: {ty['body']}px;
}}
QPushButton:hover {{ background: {t['accent_hover']}; }}
QPushButton:pressed {{ background: {t['accent']}; }}
QPushButton:checked {{ background: {t['accent_hover']}; }}
QPushButton:disabled {{ background: {t['surface_2']}; color: {t['faint']}; }}
QPushButton:focus {{ border: 2px solid {t['accent_text']}; }}
QPushButton#secondary {{
    transition: {m["fast"]}ms;
    background: {t['input']};
    color: {t['text']};
    border: 1px solid {t['border']};
}}
QPushButton#secondary:hover {{ background: {t['surface_2']}; border-color: {t['border_strong']}; }}
QPushButton#secondary:focus {{ border: 2px solid {t['accent']}; }}
QPushButton#secondary:checked {{ background: {t['accent_soft']}; border-color: {t['accent_text']}; color: {t['accent_text']}; }}
QPushButton#secondary[iconOnly="true"] {{ padding: 0px; }}  /* F7 : boutons icone carres 36 px */
QPushButton#danger {{ background: {t['danger']}; color: #ffffff; }}
QPushButton#danger:hover {{ background: {t['danger_hover']}; }}
QPushButton#chipSoft {{
    transition: {m["fast"]}ms;
    background: {t['accent_soft']};
    color: {t['accent_text']};
    border: 1px solid transparent;
    border-radius: {r['sm']}px;
    padding: 4px 12px;
    font-weight: 600;
}}
QPushButton#chipSoft:hover {{ background: {t['accent_soft']}; border-color: {t['border_strong']}; }}
QPushButton#chipSoft:focus {{ border: 2px solid {t['accent_text']}; }}
QPushButton#chipSoft:checked {{
    background: {t['accent']};
    color: #ffffff;
    border-color: {t['accent']};
}}
QPushButton#chipSoft:checked:hover {{ background: {t['accent_hover']}; }}
QPushButton#chipSoft:disabled {{ background: {t['surface_2']}; color: {t['faint']}; }}

/* segmented control 2 boutons (GenrePicker) */
QWidget#segControl {{ background: {t['input']}; border: 1px solid {t['border']}; border-radius: 8px; }}
QWidget#segControl QPushButton {{ background: transparent; border: none; padding: 4px 10px; border-radius: 7px; color: {t['muted']}; }}
QWidget#segControl QPushButton:hover {{ color: {t['text']}; }}
QWidget#segControl QPushButton:checked {{ background: {t['accent_soft']}; color: {t['accent_text']}; }}
QWidget#segControl QPushButton:focus {{ border: 2px solid {t['accent_text']}; }}


/* --- tables --- */
QTableWidget {{
    background: {t['surface']};
    alternate-background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: {r['md']}px;
    gridline-color: {t['border']};
    selection-background-color: transparent;
    selection-color: {t['text']};
    outline: none;
}}
QTableWidget:focus {{ border: 1px solid {t['accent']}; }}
QTableWidget::item {{ padding: 8px 12px; border: none; }}  /* pas de color ici : laisser le ForegroundRole des items (seeders colorés) */
QTableWidget::item:hover {{ background: {t['surface_2']}; }}
QTableWidget::item:selected {{
    background: {t['accent_soft']};
    border-left: 3px solid {t['accent']};
    color: {t['text']};
}}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: transparent;
    color: {t['faint']};
    border: none;
    border-bottom: 1px solid {t['border']};
    padding: 8px 12px;
    font-weight: 700;
    text-transform: uppercase;
    font-size: {ty['caption']}px;
    letter-spacing: 0.05em;
}}

/* --- progression --- */
QProgressBar {{
    background: {t['input']};
    border: none;
    border-radius: 4px;
    text-align: center;
    color: {t['text']};
    height: 8px;
}}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 4px; }}
QProgressBar#dlProgress {{ height: 8px; }}
QLabel#dlPercent {{ color: {t['muted']}; }}

QStatusBar {{
    background: {t['bg_rail']};
    color: {t['muted']};
    border-top: 1px solid {t['border']};
}}

/* --- listes --- */
QListWidget {{
    background: {t['surface']};
    border: 1px solid {t['border']};
    border-radius: {r['md']}px;
    padding: 4px;
    outline: none;
}}
QListWidget:focus {{ border: 1px solid {t['accent']}; }}
QListWidget::item {{
    transition: {m["fast"]}ms;
    padding: 12px 12px;
    border-radius: {r['sm']}px;
    color: {t['text']};
    font-size: {ty['body']}px;
    border-left: 3px solid transparent;
}}
QListWidget::item:hover {{ background: {t['surface_2']}; border-left: 3px solid {t['border_strong']}; }}
QListWidget::item:selected {{
    background: {t['accent_soft']};
    border-left: 3px solid {t['accent']};
    color: {t['text']};
    font-weight: 600;
}}

QLabel#rowTitle {{ color: {t['text']}; font-weight: 600; font-size: {ty['subtitle']}px; }}
QLabel#rowSubtitle, QLabel#rowMeta {{ color: {t['muted']}; font-size: {ty['caption']}px; }}

QSplitter::handle {{ background: {t['border']}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}

QToolTip {{
    background: {t['surface_2']};
    color: {t['text']};
    border: 1px solid {t['border_strong']};
    border-radius: {r['sm']}px;
    padding: 8px 12px;
}}

QMenu {{
    background: {t['surface']};
    border: 1px solid {t['border_strong']};
    border-radius: {r['md']}px;
}}
QMenu::item {{ padding: 8px 16px; border-radius: {r['sm']}px; }}
QMenu::item:selected {{ background: {t['accent_soft']}; }}
QMenu::item:disabled {{ color: {t['faint']}; }}

QScrollArea {{ background: transparent; border: none; }}

/* --- volet latéral des filtres (catalogue) --- */
QWidget#filterDrawer {{
    background: {t['surface']};
    border: 1px solid {t['border']};
    border-top: 1px solid {t['surface_highlight']};  /* lumière sur le bord haut (élévation) */
    border-radius: {r['md']}px;
}}

/* --- sidebar (conteneur peint le rail, liste transparente : nav en pilules) --- */
QWidget#sidebar {{ background: {t['bg_rail']}; border-right: 1px solid {t['border']}; }}
QListWidget#sidebarList {{
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
    outline: none;
}}
QListWidget#sidebarList:focus {{ border: none; }}
QListWidget#sidebarList::item {{
    transition: {m["fast"]}ms;
    padding: 9px 12px;
    margin: 2px 8px;
    border-radius: {r['sm']}px;
    color: {t['muted']};
    font-weight: 600;
    font-size: {ty['body']}px;
}}
QListWidget#sidebarList::item:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QLabel#navBadge {{ background: {t['accent']}; color: #ffffff; border-radius: 9px; font-size: 11px; font-weight: 700; }}
QListWidget#sidebarList::item:selected {{
    background: {t['accent_soft']};
    color: {t['text']};
    font-weight: 700;
}}

/* --- titlebar custom (fenêtre frameless Win11) --- */
QWidget#titleBar {{ background: {t['bg_rail']}; border-bottom: 1px solid {t['border']}; }}
QLabel#titleLogo {{
    background: {t['accent']}; color: #ffffff; border-radius: 6px;
    padding: 2px 8px; font-weight: 800; font-size: 13px;
}}
QLabel#titleName {{ color: {t['muted']}; font-weight: 600; font-size: {ty['caption']}px; }}
QPushButton#minBtn, QPushButton#maxBtn, QPushButton#closeBtn {{
    background: transparent; border: none; border-radius: 0;
    padding: 0px; color: {t['text']};
}}
QPushButton#minBtn:hover, QPushButton#maxBtn:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QPushButton#closeBtn:hover {{ background: #E81123; color: #ffffff; }}  /* rouge Win11 */
QPushButton#minBtn:focus, QPushButton#maxBtn:focus, QPushButton#closeBtn:focus {{ border: 2px solid {t['accent']}; }}
QWidget#detailsPanel {{
    background: {t['bg_rail']};
    border-left: 1px solid {t['border']};
}}
QWidget#miniPlayer {{
    background: {t['bg_rail']};
    border-top: 1px solid {t['border']};
}}
QLabel#miniThumb {{
    background: {t['surface_2']};
    border-radius: {r['sm']}px;
}}
QLabel#timeCur, QLabel#timeDur, QLabel#pctLabel {{
    color: {t['muted']};
    font-size: {ty['caption']}px;
}}

/* --- grilles de cartes --- */
QListWidget#cardGrid {{ background: transparent; border: none; outline: none; }}
QListWidget#cardGrid::item {{
    transition: {m["fast"]}ms;
    background: transparent;
    border: 2px solid {t['border']};
    border-radius: 0;  /* cards plein cadre (arrondis retires, 2026-12-13) ; r['card'] reste pour #busyCard */
    padding: 0px;
}}
QListWidget#cardGrid::item:hover {{ border: 2px solid {t['accent']}; background: {t['surface_2']}; }}
QListWidget#cardGrid::item:selected {{
    border: 2px solid {t['accent']};
    background: {t['accent_soft']};
}}
CardGrid#cardGrid {{ background: transparent; border: none; outline: none; }}
CardGrid#cardGrid QLabel#cardGridCard {{
    background: transparent;
    border: 2px solid {t['border']};
    border-radius: 0;
    padding: 0px;
}}
CardGrid#cardGrid QLabel#cardGridCard:hover {{ border: 2px solid {t['accent']}; background: {t['surface_2']}; }}
CardGrid#cardGrid QLabel#cardGridCard:focus {{ border: 2px solid {t['accent']}; background: {t['accent_soft']}; }}

/* --- header de section repliable --- */
QWidget#sectionHeader {{ border-radius: {r['sm']}px; }}
/* QToolButton générique : hover/checked/focus visibles partout (WCAG 2.4.7) */
QToolButton {{
    transition: {m["fast"]}ms;
    border: none;
    background: transparent;
    border-radius: {r['sm']}px;
    padding: 4px;
    color: {t['muted']};
}}
QToolButton:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QToolButton:checked {{ background: {t['accent_soft']}; color: {t['accent_text']}; }}
QToolButton:disabled {{ color: {t['faint']}; }}
QToolButton:focus {{ border: 2px solid {t['accent']}; }}
QToolButton#sectionChevron, QToolButton#sectionGridBtn {{
    transition: {m["fast"]}ms;
    border: none;
    background: transparent;
    border-radius: {r['sm']}px;
    padding: 4px;
    color: {t['muted']};
}}
QToolButton#sectionChevron:hover, QToolButton#sectionGridBtn:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QToolButton#sectionChevron:checked, QToolButton#sectionGridBtn:checked {{ background: {t['accent_soft']}; color: {t['accent_text']}; }}
QToolButton#sectionChevron:focus, QToolButton#sectionGridBtn:focus {{ border: 2px solid {t['accent']}; }}

/* --- onglets --- */
QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar::tab {{
    transition: {m["fast"]}ms;
    background: transparent;
    color: {t['muted']};
    padding: 8px 18px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}}
QTabBar::tab:selected {{ color: {t['text']}; border-bottom: 2px solid {t['accent']}; }}
QTabBar::tab:hover {{ color: {t['text']}; }}
QTabBar::tab:focus {{ border-bottom: 2px solid {t['accent']}; }}

/* --- cases à cocher --- */
QCheckBox {{ spacing: 8px; color: {t['text']}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border-radius: 4px;
    border: 1px solid {t['border_strong']};
    background: {t['input']};
}}
QCheckBox::indicator:checked {{
    background: {t['accent']};
    border: 1px solid {t['accent']};
    image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='11' height='11' fill='none' stroke='white' stroke-width='3.2' stroke-linecap='round' stroke-linejoin='round'><path d='m5 13 4 4L19 7'/></svg>");
}}
QCheckBox:focus {{ border: 2px solid {t['accent']}; border-radius: 4px; }}  /* focus clavier visible (WCAG 2.4.7) */

/* --- sliders --- */
QSlider::groove:horizontal {{ height: 6px; background: {t['input']}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: {t['text']};
    width: 14px; height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}}
QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 3px; }}
QSlider:focus::handle:horizontal {{ background: {t['accent']}; width: 18px; height: 18px; margin: -6px 0; }}  /* focus clavier visible */

/* --- scrollbars fines --- */
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border_strong']}; border-radius: 4px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {t['faint']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['border_strong']}; border-radius: 4px; min-width: 24px; }}
QScrollBar::handle:horizontal:hover {{ background: {t['faint']}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* --- overlay de chargement (carte centrée sur voile sombre) --- */
QWidget#busyOverlay {{ background: rgba(10,12,16,0.72); }}
QWidget#busyCard {{
    background: {t['surface']};
    border: 1px solid {t['border']};
    border-top: 1px solid {t['surface_highlight']};
    border-radius: {r['card']}px;
}}
QLabel#busyText {{ color: {t['text']}; font-size: {ty['subtitle']}px; font-weight: 600; }}

/* --- fiche détail --- */
QLabel#breadcrumb {{ color: {t['muted']}; font-size: {ty['body']}px; }}

/* --- hero banner fiche détail (texte blanc sur scrim sombre, même en thème clair) --- */
QWidget#heroBanner {{ background: transparent; }}
QLabel#heroTitle {{ color: #ffffff; font-size: 24px; font-weight: 700; }}
QLabel#heroMeta {{ color: rgba(255,255,255,0.85); }}
QLabel#heroTagline {{ color: rgba(255,255,255,0.7); font-size: 13px; font-style: italic; }}
QLabel#heroOverview {{ color: rgba(255,255,255,0.85); font-size: 13px; }}
QWidget#heroCastRow {{ background: transparent; }}
QLabel#castPrefix {{ color: rgba(255,255,255,0.6); font-size: 12px; font-weight: 600; }}
QLabel#heroBreadcrumb {{ color: rgba(255,255,255,0.6); font-size: 11px; font-weight: 700; text-transform: uppercase; }}
QLabel#heroLibBadge {{ color: rgba(255,255,255,0.9); background: rgba(108,140,255,0.25); border: 1px solid rgba(108,140,255,0.5); border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}
QLabel#heroPoster {{ border-radius: 10px; border: 1px solid rgba(255,255,255,0.18); background: rgba(0,0,0,0.35); }}
/* F6 : barre de progression fine du hero « Reprendre » — le scrim du hero reste
   toujours sombre (même en thème clair), donc piste claire fixe dans les 2 thèmes */
QProgressBar#heroProgress {{
    background: rgba(255,255,255,0.12);
    border: none;
    border-radius: 3px;
    height: 6px;
}}
QProgressBar#heroProgress::chunk {{ background: {t['accent']}; border-radius: 3px; }}
QLabel#heroProgressLabel {{ color: rgba(255,255,255,0.7); font-size: 11px; font-weight: 600; }}

/* --- command palette --- */
QDialog#commandPalette {{ background: {t['surface']}; border: 1px solid {t['border_strong']}; border-top: 1px solid {t['surface_highlight']}; border-radius: 14px; }}
QLineEdit#paletteInput {{ padding: 10px 12px; font-size: 15px; }}
QListWidget#paletteList {{ background: transparent; border: none; outline: none; }}
QListWidget#paletteList::item {{ padding: 2px 4px; border-radius: 8px; color: {t['text']}; }}
QLabel#paletteFooter {{ color: {t['faint']}; font-size: {ty['caption']}px; padding: 2px 10px 0px 10px; }}
QListWidget#paletteList::item:hover {{ background: {t['surface_2']}; }}
QListWidget#paletteList::item:selected {{ background: {t['accent_soft']}; color: {t['text']}; }}
QLabel#paletteHeader {{ color: {t['faint']}; font-size: 11px; font-weight: 700; text-transform: uppercase; padding: 4px 10px; }}
QLineEdit#sideSearch {{
    background: {t['input']}; border: 1px solid {t['border']}; border-radius: {r['sm']}px;
    color: {t['text']}; padding: 8px 12px; font-size: {ty['body']}px;
}}
QLineEdit#sideSearch:hover {{ background: {t['surface_2']}; border-color: {t['border_strong']}; }}
QLineEdit#sideSearch:focus {{ border: 2px solid {t['accent']}; }}
QPushButton#sideSearchIcon {{
    background: {t['input']}; border: 1px solid {t['border']}; border-radius: {r['sm']}px;
    color: {t['muted']}; padding: 0px;
}}
QPushButton#sideSearchIcon:hover {{ background: {t['surface_2']}; border-color: {t['border_strong']}; }}
QPushButton#collapseBtn {{
    background: transparent; border: none; border-radius: {r['sm']}px;
    color: {t['muted']}; padding: 0px;
}}
QPushButton#collapseBtn:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QPushButton#collapseBtn:focus {{ border: 2px solid {t['accent']}; }}

/* --- toasts --- */
QWidget#toast {{
    background: {t['surface']};
    border: 1px solid {t['border']};
    border-top: 1px solid {t['surface_highlight']};
    border-radius: {r['md']}px;
}}
QPushButton#toastClose {{
    transition: {m["fast"]}ms;
    background: transparent; color: {t['muted']}; border: none;
    border-radius: 4px; padding: 4px 8px; font-size: 14px;
}}
QPushButton#toastClose:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QPushButton#toastAction {{
    transition: {m["fast"]}ms;
    background: transparent;
    border: none;
    color: {t['accent_text']};
    font-weight: 600;
    text-align: left;
    padding: 0px;
    border-radius: {r['sm']}px;
}}
QPushButton#toastAction:hover {{ color: {t['accent']}; }}
QPushButton#toastAction:focus {{ border: 2px solid {t['accent']}; }}
/* barre de progression fine en bas du toast (déplétion auto-dismiss) */
QProgressBar#toastProgress {{ background: transparent; border: none; border-radius: 0; height: 2px; }}
QProgressBar#toastProgress::chunk {{ background: {t['accent']}; border-radius: 1px; }}


QDialogButtonBox {{ spacing: 8px; }}

/* séparateur de dialogue */
QFrame#separator {{ background: {t['border']}; max-height: 1px; border: none; }}

/* barre d'actions sticky en bas du panneau Paramètres (F13) */
QFrame#settingsActionBar {{
    background: {t['surface']};
    border-top: 1px solid {t['border']};
}}
"""


def _scaled(qss: str, density: str, tv: bool) -> str:
    if tv:
        return qss.replace(f"font-size: {TYPE['body']}px", f"font-size: {TYPE['body'] + 4}px").replace(
            f"font-size: {TYPE['title']}px", f"font-size: {TYPE['title'] + 6}px"
        )
    if density == "compact":
        # un cran plus bas sur la grille 4px : inputs 8x12 -> 4x8, boutons 8x16 -> 4x12
        return qss.replace("padding: 8px 16px", "padding: 4px 12px").replace("padding: 8px 12px", "padding: 4px 8px")
    return qss


def _apply_text_scale(qss: str, text_scale: int) -> str:
    """Scale uniforme de TOUTES les tailles de police du QSS (échelle TYPE de tokens.py
    + tailles en dur : hero 24px, logo 17px, badges 11px...) : font-size: Npx ->
    round(N * text_scale / 100). À 100, identité stricte (round(N*1.0) == N)."""
    f = max(1, int(text_scale)) / 100.0
    return re.sub(
        r"font-size:\s*(\d+)px",
        lambda m: f"font-size: {max(1, round(int(m.group(1)) * f))}px",
        qss,
    )


def stylesheet(theme: str, accent: str | None = None, density: str = "comfortable", tv: bool = False,
               reduce_motion: bool = False, mica: bool = False, text_scale: int = 100) -> str:
    # text_scale s'applique APRES _scaled : le cran fixe du mode TV est lui aussi
    # mis à l'échelle (cohérent visuellement avec le reste des textes).
    qss = _apply_text_scale(_scaled(_qss(tokens(theme, accent, mica=mica)), density, tv), text_scale)
    if reduce_motion:  # accessibilité : plus aucune transition animée (prefers-reduced-motion)
        qss = re.sub(r"transition: \d+ms", "transition: none", qss)
    return qss


def shadow(widget, level: int = 4, dy: int | None = None) -> None:
    """Ombre portée d'un niveau ELEVATIONS[level] (0 bouton → 4 dialogue/toast).
    `dy` permet de décaler l'ombre (ex. -4 pour un mini-lecteur en haut)."""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QGraphicsDropShadowEffect

    e = ELEVATIONS[max(0, min(level, len(ELEVATIONS) - 1))]
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(e["blur"])
    eff.setOffset(0, e["y"] if dy is None else dy)
    eff.setColor(QColor(0, 0, 0, e["alpha"]))
    widget.setGraphicsEffect(eff)


def apply_dialog_shadow(dialog) -> None:
    """Ombre niveau 4 (modale) sur les dialogues."""
    shadow(dialog, level=4)
