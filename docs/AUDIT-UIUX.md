# Audit UI/UX — Pitare (décembre 2026)

Méthodologie : heuristiques de Nielsen + lois de Krug (skills `ux-heuristics`,
`nielsen-heuristics-audit`, `ui-design-review`, `pyqt6-ui-development-rules`,
`wcag-accessibility-audit`, `ui-ux-design` installés dans `~/.vibe/skills/`).
Audit natif : lecture de `pitare/ui/*.py` + inspection des captures
`docs/screenshots/` + calcul des ratios de contraste WCAG sur `tokens.py`.

**Verdict : 6/10.** Base solide (design tokens centraux, thème sombre/clair,
contraste globalement bon, états loading/erreur/retry présents, raccourcis
clavier de base). Mais plusieurs features mortes ou inaccessibles depuis l'UI,
des incohérences entre onglets, et 2 seuils WCAG AA non tenus.

## Top 3 priorités (impact / effort)

1. **Rendre le favori utilisable** : `_toggle_favorite` (main_window.py:423)
   n'est connecté à aucun bouton — ajouter un bouton ★ sur la fiche détail.
2. **Débloquer la gestion des providers** : cases des providers légaux
   recouvertes par le RowWidget (non cliquables) + aucun bouton pour supprimer
   un provider custom ajouté.
3. **Debounce sur les filtres texte de l'onglet Anime** (année, tag) :
   `textChanged → reload → requête AniList` à chaque touche (rate-limit 90/min).

## Findings par sévérité

### Majeur

| # | Écran | Problème | Fix |
|---|-------|----------|-----|
| M1 | Fiche détail | Bouton favori ★ absent : `_toggle_favorite` jamais connecté à l'UI | Bouton ★ à côté du titre dans `media_detail_page.py`, état reflété |
| M2 | Dialogue Providers | Checkbox des providers légaux visible mais recouverte par `RowWidget` (setItemWidget) → clic ne toggle pas | Checkbox dans le RowWidget lui-même, ou clic sur la ligne toggle |
| M3 | Dialogue Providers | Provider custom ajouté = jamais supprimable depuis l'UI | Bouton "Supprimer" par ligne (ou clic droit) |
| M4 | Onglet Anime | `year_filter`/`tag_filter` : `textChanged → reload` = 1 requête AniList par touche | QTimer debounce 400 ms avant `reload()` |
| M5 | Échap global | `Échap` arrête la lecture (`_on_stop` + mark watched) — surprenant/dangereux | Limiter Échap à fermer overlay/panneau ; stop via bouton dédié |
| M6 | Paramètres | Dialogue 100 % hardcodé FR (`i18n.py` a 0 clé `settings.*`) | Clés i18n FR+EN pour les 16 libellés |
| M7 | Contraste (WCAG AA) | Blanc sur bouton accent = **3.07** (dark) / **4.39** (light) < 4.5 | Assombrir l'accent par défaut (dark `#6c8cff` → ~`#4a6cf7`) |
| M8 | Contraste (WCAG AA) | `faint` (placeholders, labels de section) = **3.91** dark / **2.91** light < 4.5 | Remonter `faint` (dark → `#8a93a6`, light → `#6b7280`) |

### Mineur

| # | Écran | Problème | Fix |
|---|-------|----------|-----|
| m1 | Tous onglets | Ouverture incohérente : Recherche = double-clic, Catalogue/Anime = simple clic | Uniformiser (double-clic partout, ou simple partout) |
| m2 | Historique/Téléchargements | Titre de page en double (top bar `page_title` + titre dans le contenu) | Supprimer le titre interne |
| m3 | Catalogue/Anime | Compteur "N résultats" affiché 2 fois (haut droite + bas gauche) | Un seul |
| m4 | Fiche détail | Bouton retour toujours « Retour aux résultats » même depuis Saisons/Épisodes | Libellé dynamique selon la pile |
| m5 | Fiche détail | Meta « 2008 · movie » + chip « 2008 » en double | Retirer l'année de la meta si chip présent |
| m6 | Historique | Bouton « Reprendre » affiché aussi dans Favoris/Vus | Libellé « Lire » hors onglet Reprendre |
| m7 | Historique | Vignettes = placeholders uniquement (pas de loader) | ThumbnailLoader comme ailleurs |
| m8 | Téléchargements | Bouton « Supprimer » perd son style `danger` (objectName écrasé par `secondary` dans la boucle) | Setter `danger` après la boucle |
| m9 | Téléchargements | Colonne « État » étirée sur toute la largeur (`stretchLastSection`) | `ResizeToContents` sur la dernière colonne |
| m10 | Mini-player | Boutons ⏮ ⏸ ⏭ Stop sans tooltip ni accessibleName (seuls fullscreen/queue en ont) | Tooltips + `setAccessibleName` sur tous les boutons icon-only |
| m11 | Fenêtre | Taille/position non persistées (pas de `saveGeometry`/`restoreGeometry`) | Persister dans `main.py` / `config.py` |
| m12 | Raccourcis | Ctrl+L/D/H non mnémotechniques (L=Recherche, D=Anime, H=Téléchargements) | Ctrl+1..5 + Ctrl+, pour les paramètres |
| m13 | Paramètres | Chemins (daemon, cache, lecteur, install) en saisie texte sans « Parcourir » | `QFileDialog.getOpenFileName/getExistingDirectory` |
| m14 | Paramètres | Couleur d'accent en texte libre, sans validation ni aperçu | Validation `#RRGGBB` + pastille d'aperçu |
| m15 | Paramètres | Option `ask_subtitle_language` (« demander la langue à chaque lecture ») jamais exposée → irrécupérable après « ne plus demander » | Checkbox dans le dialogue |
| m16 | Paramètres | 16 lignes plates, aucun groupement | QGroupBox : Daemon / Lecteur / Sous-titres / Apparence |
| m17 | Catalogue/Anime | Pendant le chargement, l'ancienne grille reste affichée, seul un texte en bas change | Skeleton ou vidage + loader centré (comme Search) |
| m18 | Toastr | Couleurs hardcodées dark-only, hors tokens ; pas de limite de pile | Tokens + plafond (ex. 5 toasts) |

### Polish

| # | Écran | Problème |
|---|-------|----------|
| p1 | Sidebar / empty states | Emojis (🔍🎬🌠⬇️🕒, loupe 44px) — style peu « pro », remplacer par icônes vectorielles ou rien |
| p2 | Overlay chargement | Label texte plein écran, pas d'indicateur animé (spinner) |
| p3 | Mini-player | Volume : pas de bouton muet, pas d'affichage du % |
| p4 | Fiche détail série | Pas de CTA « Lire S01E01 » direct (il faut cliquer saison → épisode) |
| p5 | File d'attente | Simple menu `☰` sans vue dédiée (plan file d'attente déjà acté par ailleurs) |
| p6 | Sidebar | Logo « P » + nom « Pitare » en double ; bouton Paramètres texte+icône encombrant |

## Points positifs constatés

- Design tokens centraux (`tokens.py`) + QSS généré, thèmes dark/light cohérents.
- Contraste principal excellent : texte/bg = 17:1 (dark), 16:1 (light) ; `muted` ≥ 5.6:1.
- États loading/erreur/retry avec bouton « Réessayer » sur la fiche détail ; résultats
  torrent NDJSON affichés au fur et à mesure avec barre de progression.
- Tri numérique des seeders/tailles (`NumericTableItem`) — le « 9 > 88 > 777 » est réglé.
- Raccourcis Ctrl+F / Échap / Espace avec garde sur les champs texte.
- Pas de gel UI : toutes les requêtes longues en QThread avec annulation coopérative.
