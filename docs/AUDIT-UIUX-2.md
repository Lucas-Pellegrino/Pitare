# Audit UI/UX n°2 — Pitare (déc. 2026, post-lot next-improvements)

Méthode : revue des 19 captures `docs/screenshots/` écran par écran + lecture ciblée du code
(`toasts.py`, `media_detail_page.py`, `downloads_view.py`, `episode_dialog.py`, `search_tab.py`,
`anime_tab.py`, `providers_dialog.py`) + grep i18n.

Verdict global : la base Nocturne tient bien (tokens, thèmes, états loading, mini-lecteur propre,
overlay de chargement avec stats live). Il reste des **fuites de texte brut anglais/non i18n**,
deux **redondances d'UI**, et des **débordements** à corriger.

## Findings par écran

| # | Écran (capture) | Sévérité | Problème | Fix |
|---|---|---|---|---|
| A1 | Recherche (01, 09, 15, 17, 19) | Majeur | **Double champ de recherche** : champ global en topbar + champ interne de l'onglet côte à côte | Supprimer le champ interne de `SearchTab` ; Ctrl+F focus la recherche globale |
| A2 | Toasts (13, 14, 15, 17) | Majeur | Le toast « Reprendre … » **déborde à droite hors fenêtre** (texte tronqué) malgré `setFixedWidth(380)` + wrap | Caper largeur + wrap + test de non-débordement (`x + w <= parent.width()`) ; vérifier l'ordre resize/push |
| A3 | Fiche détail (03, 07b) | Majeur | Meta affiche `movie` / `show` **en anglais brut** (`media_type` non traduit) | Clés i18n `kind.movie`/`kind.show` |
| A4 | Fiche détail (07b) | Mineur | Chip « 1 saisons » — **pas de singulier** (`{n} saisons` pour n=1) | Gestion singulier/pluriel FR+EN |
| A5 | Fiche détail (03) | Mineur | Chip `status` brut (TMDB anglais : Released/Ended…) | Mapping de traduction |
| A6 | Fiche détail (03) | Mineur | Année en double : meta « 2008 · movie » + chip « 2008 » | Retirer l'année de la meta si chip présent |
| A7 | Téléchargements (11) | Majeur | Colonne Progression = texte « 42% » **sans barre visuelle** | QProgressBar en cellWidget |
| A8 | Téléchargements (11) | Mineur | Colonne État en anglais brut (`downloading`, `seeding`…) | Mapping i18n des états |
| A9 | Episode picker (08) | Mineur | « N fichier(s) video dans ce torrent » + sous-titre « fichier video » **en dur FR** (pas d'EN) | Clés i18n |
| A10 | Onglet Anime (07c, 18) | Mineur | Champ Année tronqué (« ex… », 80px) dans la barre de filtres dense | Placeholder « 2024 », largeur 90px |
| A11 | Providers (04) | Mineur | Liste custom vide sans **état vide** (« Aucun provider tiers ») | Label empty state |
| A12 | Catalogue (14) | Mineur | Compteur « 5 titres » **rogné à droite** quand la barre de filtres est longue | Compacter les filtres ou déplacer le compteur |
| A13 | Thème light (06) | Polish | Titres blancs sur placeholders de cards très clairs : contraste limite | Foncer le dégradé bas des placeholders (`thumbnails.py`) |
| A14 | Settings (05) | Info | Port « 7070 » affiché = artefact du stub de capture (migration 7070→65220 OK en vrai) | Rien |

## Points positifs constatés

- Overlay de chargement (16) : spinner + stats live (buffer %, débit, peers/seeds) — très pro.
- Mini-lecteur (10) : % volume, tooltips, bouton Stop avec tooltip — complet.
- Cards (19) : hover avec bordure accent bien visible ; badges année lisibles.
- Settings (05) : sections + scroll + Parcourir… + validation accent — abouti.
- Bibliothèque (12) : badge de progression 42% sur la card « En cours ».
- Providers (04) : cases légaux enfin cliquables, dialogue propre.
