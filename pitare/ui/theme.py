"""Feuille de style generee a partir des tokens de design (tokens.py)."""

from __future__ import annotations

from .tokens import RADII, SPACING, TYPE, tokens


def _qss(t: dict) -> str:
    r = RADII
    return f"""
* {{ font-family: "DejaVu Sans", "Segoe UI", sans-serif; }}
QMainWindow, QDialog {{
    background: {t['bg']};
    color: {t['text']};
}}
QWidget {{ color: {t['text']}; font-size: {TYPE['body']}px; }}

QLineEdit, QComboBox, QSpinBox {{
    background: {t['bg_input']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 7px 10px;
    color: {t['text']};
    selection-background-color: {t['accent']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {t['accent']};
}}
QComboBox QAbstractItemView {{
    background: {t['bg_surface']};
    border: 1px solid {t['border_strong']};
    selection-background-color: {t['accent']};
    selection-color: #ffffff;
}}

QPushButton {{
    background: {t['accent']};
    color: #ffffff;
    border: none;
    border-radius: {r['sm']}px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {t['accent_hover']}; }}
QPushButton:pressed {{ background: {t['accent']}; }}
QPushButton:disabled {{ background: {t['bg_surface_alt']}; color: {t['text_faint']}; }}
QPushButton#secondary {{
    background: {t['bg_input']};
    color: {t['text']};
    border: 1px solid {t['border']};
}}
QPushButton#secondary:hover {{ background: {t['bg_surface_alt']}; border-color: {t['border_strong']}; }}
QPushButton#danger {{ background: {t['danger']}; color: #ffffff; }}
QPushButton#danger:hover {{ background: {t['danger_hover']}; }}

QTableWidget {{
    background: {t['bg_surface']};
    alternate-background-color: {t['bg_surface_alt']};
    border: 1px solid {t['border']};
    border-radius: {r['md']}px;
    gridline-color: {t['border']};
    selection-background-color: {t['accent_soft']};
    selection-color: {t['text']};
    outline: none;
}}
QTableWidget::item {{ padding: 6px; border: none; }}
QTableWidget::item:hover {{ background: {t['bg_surface_alt']}; }}
QTableWidget::item:selected {{
    background: {t['accent_soft']};
    border-left: 3px solid {t['accent']};
}}
QHeaderView::section {{
    background: {t['bg_surface_alt']};
    color: {t['text_muted']};
    border: none;
    border-bottom: 1px solid {t['border']};
    padding: 9px 10px;
    font-weight: 600;
    text-transform: uppercase;
    font-size: {TYPE['caption']}px;
}}

QProgressBar {{
    background: {t['bg_input']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    text-align: center;
    color: {t['text']};
    height: 14px;
}}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 5px; }}

QLabel#title {{ font-size: {TYPE['title']}px; font-weight: 700; color: {t['text']}; }}
QLabel#subtitle, QLabel#status {{ color: {t['text_muted']}; }}
QLabel#empty, QLabel#placeholder {{
    color: {t['text_faint']};
    font-size: {TYPE['body'] + 1}px;
    padding: 30px;
}}

QStatusBar {{
    background: {t['bg_sidebar']};
    color: {t['text_muted']};
    border-top: 1px solid {t['border']};
}}

QListWidget {{
    background: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: {r['md']}px;
    padding: 4px;
    outline: none;
}}
QListWidget::item {{ padding: 8px; border-radius: {r['sm']}px; }}
QListWidget::item:selected {{ background: {t['accent']}; color: #ffffff; }}

QListWidget#sidebar {{
    background: {t['bg_sidebar']};
    border: none;
    border-right: 1px solid {t['border']};
    outline: none;
}}
QListWidget#sidebar::item {{
    padding: 12px 14px;
    margin: 2px {SPACING}px;
    border-radius: {r['sm']}px;
    border-left: 3px solid transparent;
    color: {t['text_muted']};
}}
QListWidget#sidebar::item:hover {{ background: {t['bg_surface_alt']}; color: {t['text']}; }}
QListWidget#sidebar::item:selected {{
    background: {t['accent_soft']};
    border-left: 3px solid {t['accent']};
    color: {t['text']};
    font-weight: 600;
}}

QWidget#detailsPanel {{
    background: {t['bg_sidebar']};
    border-left: 1px solid {t['border']};
}}
QWidget#miniPlayer {{
    background: {t['bg_sidebar']};
    border-top: 1px solid {t['border']};
}}

QListWidget#cardGrid {{
    background: transparent;
    border: none;
}}
QListWidget#cardGrid::item {{
    background: {t['bg_surface']};
    border: 1px solid {t['border']};
    border-radius: {r['lg']}px;
    padding: 6px;
    color: {t['text']};
}}
QListWidget#cardGrid::item:hover {{
    border: 1px solid {t['accent']};
    background: {t['bg_surface_alt']};
}}
QListWidget#cardGrid::item:selected {{
    border: 2px solid {t['accent']};
    background: {t['accent_soft']};
}}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar::tab {{
    background: transparent;
    color: {t['text_muted']};
    padding: 8px 18px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}}
QTabBar::tab:selected {{ color: {t['text']}; border-bottom: 2px solid {t['accent']}; }}
QTabBar::tab:hover {{ color: {t['text']}; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border-radius: 4px;
    border: 1px solid {t['border_strong']};
    background: {t['bg_input']};
}}
QCheckBox::indicator:checked {{ background: {t['accent']}; border: 1px solid {t['accent']}; }}

QSlider::groove:horizontal {{
    height: 5px;
    background: {t['bg_input']};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: {t['accent']};
    width: 13px; height: 13px;
    margin: -4px 0;
    border-radius: 7px;
}}
QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 3px; }}


QLabel#logo {{
    background: ACCENT;
    color: #ffffff;
    border-radius: 10px;
    padding: 4px 10px;
    font-weight: 800;
    font-size: 16px;
}}
QLabel#daemonPill {{
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {t['border_strong']};
    border-radius: 5px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: {t['text_faint']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""


def _scaled(qss: str, density: str, tv: bool) -> str:
    if tv:
        return qss.replace(f"font-size: {TYPE['body']}px", f"font-size: {TYPE['body'] + 4}px").replace(
            f"font-size: {TYPE['title']}px", f"font-size: {TYPE['title'] + 6}px"
        )
    if density == "compact":
        return qss.replace("padding: 7px 10px", "padding: 4px 8px").replace("padding: 8px 16px", "padding: 5px 12px")
    return qss


def stylesheet(theme: str, accent: str = "#5b8def", density: str = "comfortable", tv: bool = False) -> str:
    return _scaled(_qss(tokens(theme, accent)).replace("ACCENT", accent), density, tv)
