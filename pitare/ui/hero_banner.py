"""Hero banner de la fiche détail : backdrop TMDB + scrim dégradé (pattern Netflix/Plex).

Hauteur MINIMALE 340 px : le hero grandit avec son contenu (synopsis complet lisible,
pas de troncature) — la fiche est dans une zone scrollable. paintEvent peint le backdrop
(KeepAspectRatioByExpanding) puis un scrim linéaire sur TOUTE la hauteur (transparent en
haut -> couleur de fond opaque en bas) pour la lisibilité du texte. Les widgets (poster,
titre, meta, chips, synopsis, actions) sont des enfants positionnés par-dessus. Sans
backdrop ni poster : placeholder dégradé + même scrim — SANS initiales pour le backdrop
(N1 : un vrai backdrop n'en a pas), AVEC initiales pour le poster (placeholder_pixmap,
comme les cartes).
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QVBoxLayout, QWidget

from .flow_layout import FlowLayout
from .thumbnails import placeholder_pixmap

HERO_HEIGHT = 340
POSTER_W, POSTER_H = 120, 180


class HeroBanner(QWidget):
    def __init__(self, parent=None, height: int = HERO_HEIGHT, theme: str = "dark") -> None:
        super().__init__(parent)
        self._backdrop: QPixmap | None = None
        self._fallback: QPixmap | None = None  # placeholder dégradé quand pas de backdrop
        self._fallback_key = None  # (titre, w, h) du dernier placeholder de fond
        self._poster_fallback: QPixmap | None = None  # placeholder du poster (cache, comme _fallback)
        self._poster_fallback_key = None  # (titre, w, h) du dernier placeholder de poster
        self._poster_is_placeholder = False
        self._theme = theme  # theme des placeholders de repli (F12)
        self._scaled_backdrop: QPixmap | None = None  # cache du backdrop scalé (paintEvent)
        self._scaled_key = None  # (id(source), w, h) du dernier scaling mis en cache
        self.setMinimumHeight(height)  # le hero grandit avec le synopsis (plus de hauteur fixe)
        self.setObjectName("heroBanner")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 16)
        outer.setSpacing(10)

        # rangée du haut PLEINE LARGEUR et alignée à gauche : bouton retour (inséré
        # en index 0 par la page détail) puis fil d'Ariane — plus au-dessus du seul
        # bloc texte (qui la décalait vers le centre)
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.top_row = top_row  # rangée du haut (breadcrumb + bouton retour) : remplie par la page détail
        self.breadcrumb = QLabel("")
        self.breadcrumb.setObjectName("heroBreadcrumb")
        top_row.addWidget(self.breadcrumb)
        top_row.addStretch(1)
        self.lib_badge = QLabel("")  # « Dans ma bibliothèque » : favori / suivi / en cours
        self.lib_badge.setObjectName("heroLibBadge")
        top_row.addWidget(self.lib_badge)
        self.lib_badge.setVisible(False)  # texte vide par défaut -> badge caché (N2)
        outer.addLayout(top_row)

        row = QHBoxLayout()
        row.setSpacing(16)
        outer.addLayout(row, 1)

        self.poster = QLabel()
        self.poster.setFixedSize(POSTER_W, POSTER_H)
        self.poster.setObjectName("heroPoster")
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Colonne du poster : le stretch pousse le poster en HAUT de la rangée,
        # aligné sur le titre (avant : centré verticalement dans le hero, il
        # démarrait bien en dessous du titre)
        poster_col = QVBoxLayout()
        poster_col.setContentsMargins(0, 0, 0, 0)
        poster_col.addWidget(self.poster)
        poster_col.addStretch(1)
        row.addLayout(poster_col)

        right = QVBoxLayout()
        right.setSpacing(8)
        row.addLayout(right, 1)
        self.title_label = QLabel("")
        self.title_label.setObjectName("heroTitle")
        self.title_label.setWordWrap(True)
        right.addWidget(self.title_label)
        # F6 : ligne « barre de progression fine + % » sous le titre (hero « Reprendre »)
        self.progress_row = QWidget()
        self.progress_row.setObjectName("heroProgressRow")
        progress_layout = QHBoxLayout(self.progress_row)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        progress_layout.setSpacing(8)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("heroProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        progress_layout.addWidget(self.progress_bar, 1)
        self.progress_label = QLabel("")
        self.progress_label.setObjectName("heroProgressLabel")
        progress_layout.addWidget(self.progress_label)
        right.addWidget(self.progress_row)
        self.progress_row.setVisible(False)  # visible seulement via set_progress(ratio >= 0)
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("heroMeta")
        self.meta_label.setWordWrap(True)
        right.addWidget(self.meta_label)
        self.tagline_label = QLabel("")
        self.tagline_label.setObjectName("heroTagline")
        self.tagline_label.setWordWrap(True)
        right.addWidget(self.tagline_label)
        self.chips_widget = QWidget()
        # FlowLayout : les chips passent à la ligne au lieu de forcer une largeur
        # minimale = somme des chips (qui remonterait jusqu'à la fenêtre -> overflow H)
        self.chips_row = FlowLayout(self.chips_widget)
        self.chips_row.setContentsMargins(0, 0, 0, 0)
        self.chips_row.setSpacing(8)
        right.addWidget(self.chips_widget)
        self.overview_label = QLabel("")
        self.overview_label.setObjectName("heroOverview")
        self.overview_label.setWordWrap(True)
        # wordWrap + hauteur max contrainte : le minimumSizeHint du QLabel devient la
        # largeur du texte complet -> overflow horizontal de toute la fiche. Ignored
        # horizontal = le layout peut le rétrécir, il wrape à la largeur disponible.
        self.overview_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.overview_label.setMinimumWidth(0)
        # PAS de hauteur max : le synopsis s'affiche en entier (la fiche scrolle) —
        # il était tronqué à 2 lignes (crop illisible)
        right.addWidget(self.overview_label)
        # casting en badges (comme les chips de tags) : rempli par la page détail
        # (préfixe « Avec : » + un chip par acteur, lien person:<id> cliquable)
        self.cast_widget = QWidget()
        self.cast_widget.setObjectName("heroCastRow")
        self.cast_row = FlowLayout(self.cast_widget)
        self.cast_row.setContentsMargins(0, 0, 0, 0)
        self.cast_row.setSpacing(6)
        right.addWidget(self.cast_widget)
        self.cast_widget.setVisible(False)  # aucun acteur -> rangée cachée
        right.addStretch(1)
        self.actions_row = QHBoxLayout()  # back / fav / track / lire remplis par la page détail
        self.actions_row.setSpacing(8)
        right.addLayout(self.actions_row)

    def set_backdrop(self, pix: QPixmap | None) -> None:
        self._backdrop = pix if (pix is not None and not pix.isNull()) else None
        self._scaled_key = None  # invalide le cache du backdrop scalé
        self._apply_placeholder()
        self.update()

    def set_progress(self, ratio: float) -> None:
        """F6 : fine barre de progression + « 42% » sous le titre (hero « Reprendre »).

        ratio < 0 -> ligne cachée (pas de reprise en cours).
        """
        if ratio < 0:
            self.progress_row.setVisible(False)
            return
        v = max(0, min(100, int(round(ratio * 100))))
        self.progress_bar.setValue(v)
        self.progress_label.setText(f"{v}%")
        self.progress_row.setVisible(True)

    def set_theme(self, theme: str) -> None:
        """Theme des placeholders de repli (F12: contraste des initiales en light)."""
        self._theme = theme
        self._fallback_key = None  # force le recalcul du placeholder de fond
        self._poster_fallback_key = None  # idem pour le placeholder du poster
        self._scaled_key = None  # invalide le cache du backdrop scalé
        self._apply_placeholder()

    def set_poster(self, pix: QPixmap | None) -> None:
        if pix is not None and not pix.isNull():
            self.poster.setPixmap(pix)
            self._poster_is_placeholder = False
        else:
            self._apply_placeholder()

    def set_lib_badge(self, text: str) -> None:
        """Badge « dans ma bibliothèque » (favori / suivi / en cours) en haut à droite :
        caché quand le texte est vide (N2 : plus de carré arrondi vide), visible sinon."""
        self.lib_badge.setText(text)
        self.lib_badge.setVisible(bool(text))

    def _apply_placeholder(self) -> None:
        """Sans backdrop/poster (et un titre connu) : placeholder dégradé.
        Le backdrop n'a PAS d'initiales (N1 : initials=False, un vrai backdrop n'en
        a pas) ; le poster garde les initiales, comme les cartes (placeholder_pixmap)."""
        title = self.title_label.text().strip()
        if not title:
            return
        if self._backdrop is None:
            w, h = self.width(), self.height()
            if w < 8 or h < 8:
                w, h = 1200, h or HERO_HEIGHT
            key = (title, w, h)
            if self._fallback_key != key:
                # backdrop = dégradé seul, SANS initiales (N1)
                self._fallback = placeholder_pixmap(title, QSize(w, h), theme=self._theme, initials=False)
                self._fallback_key = key
        current = self.poster.pixmap()
        if current is None or current.isNull() or self._poster_is_placeholder:
            # cache single-slot keyed (titre, w, h) comme _fallback : un repaint ne
            # regénère pas le placeholder du poster (u14). Taille FIXE POSTER_W x
            # POSTER_H (et pas la taille courante du widget, 640x480 au 1er paint) :
            # sinon le sizeHint du QLabel (taille du pixmap) pollue le QHBoxLayout
            # et décale le poster quand un alignement est posé sur l'item.
            pw, ph = POSTER_W, POSTER_H
            pkey = (title, pw, ph)
            if self._poster_fallback_key != pkey:
                self._poster_fallback = placeholder_pixmap(title, QSize(pw, ph), theme=self._theme)
                self._poster_fallback_key = pkey
            self.poster.setPixmap(self._poster_fallback)
            self._poster_is_placeholder = True

    def _scaled_backdrop_for(self, size: QSize) -> QPixmap | None:
        """Backdrop (réel ou placeholder) scalé à `size`, mis en cache par
        (pixmap source, taille) : paintEvent ne re-scale plus l'image 1920x1080
        à chaque repaint (fondu de navigation, barre de progression indéterminée)."""
        backdrop = self._backdrop if self._backdrop is not None else self._fallback
        if backdrop is None:
            return None
        key = (id(backdrop), size.width(), size.height())
        if self._scaled_key != key or self._scaled_backdrop is None:
            self._scaled_backdrop = backdrop.scaled(
                size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation)
            self._scaled_key = key
        return self._scaled_backdrop

    def paintEvent(self, event) -> None:
        self._apply_placeholder()  # le titre peut arriver après set_backdrop(None)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scaled = self._scaled_backdrop_for(self.size())
        if scaled is not None:
            p.drawPixmap(self.rect(), scaled)
        else:
            g = QLinearGradient(0, 0, 0, self.height())
            g.setColorAt(0.0, QColor(26, 30, 40))
            g.setColorAt(1.0, QColor(15, 17, 21))
            p.fillRect(self.rect(), g)
        # scrim TOUJOURS sombre (même en thème clair, pattern Netflix) : le texte du hero reste blanc.
        # Dégradé sur TOUTE la hauteur avec des paliers renforcés : le bloc texte (meta -> cast)
        # garde un contraste >= 4.5:1 (WCAG AA) même sur un backdrop clair/lumineux.
        bg = QColor(15, 17, 21)  # fond sombre fixe
        scrim = QLinearGradient(0, 0, 0, self.height())
        scrim.setColorAt(0.0, QColor(bg.red(), bg.green(), bg.blue(), 110))
        scrim.setColorAt(0.35, QColor(bg.red(), bg.green(), bg.blue(), 200))
        scrim.setColorAt(0.70, QColor(bg.red(), bg.green(), bg.blue(), 240))
        scrim.setColorAt(1.0, QColor(bg.red(), bg.green(), bg.blue(), 253))
        p.fillRect(self.rect(), scrim)
        p.end()
