# Design — Refonte de la Bibliothèque (P0 + P1 de l'AUDIT-4)

Date : 2026-12-11 — branche `main`, base `3c49523`.
Références : `docs/AUDIT-4.md` (constats A1–A7, B1–B6), `pitare/library.py`,
`pitare/ui/library_view.py`, `pitare/ui/main_window.py`, `pitare/ui/media_detail_page.py`,
`pitare/ui/search_tab.py`, `pitare/ui/section.py` (CollapsibleSection, ajouté récemment).

**Décisions actées avec l'utilisateur :**
- Scope = P0 + P1 de l'audit en **un seul projet** (un spec, un plan).
- Les torrents bruts (sans fiche TMDB/AniList) ont leur **section « Torrents » à part**.
- Section **« Vus » dédiée** dans la vue.
- **Historique groupé par œuvre** (une carte par œuvre).
- **Breaking change assumé** sur `library.json` : aucune migration, aucune backup.

## 1. Modèle de données v3 (`pitare/library.py`)

- `works` = seule source de vérité. Clé d'œuvre : `media_key` (`tmdb:movie:<id>`,
  `tmdb:tv:<id>`, `anilist:<id>`) ou `local:<uri>` pour un torrent brut sans fiche.
  Champs d'un work : `work_key`, `favorite`, `tracking`, `watched_episodes` (SxxEyy),
  `last_uri`, `last_progress`, `last_season`, `last_episode`, `last_played`,
  `title`, `poster`, `kind`, `tmdb_id`, `anilist_id`, `added`.
- `history` reste indexé par URI (une entrée par lecture) ; chaque entrée porte
  `work_key` quand l'œuvre est connue (ou `local:<uri>`), plus `title`, `progress`,
  `updated`, `last_played`, `season`, `episode`.
- `load()` : schema `version: 3` ; les anciennes clés v1 (`favorites`, `watched`)
  sont **ignorées** (breaking change) et le code v1 est supprimé :
  `add_favorite`, `remove_favorite`, `is_favorite`, `favorites`, `mark_watched`,
  `mark_unwatched`, `is_watched` disparaissent de `Library` et de tous les appelants.
- **« Reprendre » unifié** : `Library.resumable_entries()` retourne les entrées
  history avec `0.02 < progress < 0.98`, triées par `last_played` décroissant.
  Consommé par : home « Reprendre » (`search_tab._load_resume`), toast de
  démarrage (`main_window._offer_resume` via `last_resumable` → remplacé par
  `resumable_entries()[0]`), section « En cours » de la bibliothèque.
- **« Vu » unifié** : `Library.work_watched(work_key, seasons=None)` — film :
  `last_progress >= 0.98` ; série : si `seasons` fourni, tous les épisodes des
  saisons > 0 sont dans `watched_episodes`, sinon `watched_episodes` non vide
  et `last_progress >= 0.98`. Le stop manuel ne marque plus rien comme vu
  (`main_window._on_stop` : supprimer l'appel à `mark_watched`).
- `remove_work(work_key)` supprime le work **et** les entrées history rattachées
  (cascade complète, toutes zones).
- `make_media_key()` inchangé ; nouveau helper `work_key_of(result)` dans
  `library.py` : retourne `make_media_key(...)` ou `local:<uri>`.

## 2. Nouvelle vue Bibliothèque (`pitare/ui/library_view.py` refondue)

- Sections en `CollapsibleSection` (importé de `.section`), ordre :
  **En cours, Favoris, Suivi, Vus, Torrents, Historique**.
  - En cours : works avec `last_uri` et `0.02 <= last_progress < 0.98` (tous works, y compris `local:`).
  - Favoris / Suivi : flags sur works (toutes clés).
  - Vus : `work_watched(...)` vrai.
  - Torrents : works dont la clé commence par `local:` (bruts sans fiche).
  - Historique : groupé par `work_key` (une carte par œuvre, dernière lecture),
    tri `last_played` ; les œuvres sans work (history seule) apparaissent comme
    entrées `local:<uri>`.
- Chaque section : carrousel horizontal par défaut (comme la recherche),
  bouton grille, chevron replier. Barre de résumé en haut avec les compteurs
  par section (comme `count_label` de la recherche).
- **Recherche interne** : champ en haut de la vue, filtre par titre sur toutes
  les sections (réponses live). Tri : « Récents » (défaut) / « Titre ».
- **Menu contextuel par carte** : Reprendre (si `last_uri`) / Ouvrir la fiche /
  Lire l'épisode suivant / Ajouter·Retirer des favoris / Suivre·Arrêter le suivi /
  Marquer comme vu·non vu / Supprimer (œuvre + history rattachée, ou entrée
  history seule) — chaque suppression avec `QMessageBox.question`.
- **« Lire l'épisode suivant » réparé** : la vue lance un worker
  (`client.show(tmdb_id)` → saisons → `next_unwatched_episode`) au besoin ;
  le `_seasons_cache` externe est supprimé. Le menu affiche l'action dès que
  le work a un `tmdb_id` (résolution AniList→TMDB via `anime_tab.resolver` si
  besoin, comme `_play_next_episode`).
- « Tout supprimer » (bouton discret en haut à droite, visible si la biblio
  est non vide) avec confirmation globale.
- État vide global conservé (icône + texte), affiché quand toutes les
  sections sont vides.

## 3. Fiche détail (`pitare/ui/media_detail_page.py`)

- Chaque épisode de la liste a un **badge « vu »** si
  `library.is_episode_watched(media_key, saison, épisode)`.
- **Menu contextuel sur un épisode** : Lire / Marquer comme vu /
  Marquer comme non vu (appelle `mark_episode_watched` / `mark_episode_unwatched`,
  puis re-render de la liste).
- Boutons favori/suivi : actifs aussi pour les œuvres `local:` (clé fallback
  `local:<uri>` quand pas de media_key) — remplace la branche v1 morte.

## 4. Home + toast (`search_tab.py`, `toasts.py`, `main_window.py`)

- `_load_resume` utilise `library.resumable_entries()` (exclut ≥ 98 % et ≤ 2 %).
- `ToastStack.push(message, kind, timeout_ms, action=None, action_label=None)` :
  si `action` est fourni, le corps du toast est cliquable et appelle le callback.
  `_offer_resume` envoie le toast « Reprendre « {title} » » avec action =
  reprise de la lecture (`_play_entry(entry)`).

## 5. Nettoyage i18n

- Supprimer les clés orphelines : `history.tab.*`, `history.action.*`,
  `history.flag.*` (sauf si réutilisées par le badge vu — réutiliser
  `history.flag.watched`), `history.empty`, `history.previous`,
  `history.resume_at`, `watched.mark`, `favorite.add`, `favorite.remove`,
  `queue.empty`, `copy.magnet`.
- Nouvelles clés FR/EN : `library.section.watched`, `library.section.torrents`,
  `library.search.placeholder`, `library.sort.recent`, `library.sort.title`,
  `library.clear_all`, `library.ctx.mark_watched`, `library.ctx.mark_unwatched`,
  `library.ctx.add_fav`, `library.ctx.track`, `confirm.clear_library`,
  `toast.resume_action`, `episode.ctx.mark_watched`, `episode.ctx.mark_unwatched`,
  `episode.badge.watched`.
- Parité FR/EN testée (`test_i18n.py`).

## 6. Tests & vérification

- `tests/test_library.py` : schema v3, `work_key_of`, `resumable_entries`
  (bornes 0.02/0.98 exclues), `work_watched` (film/season), `remove_work` cascade
  complète, load ignore v1 (fichier v1 → defaults v3, pas de crash).
- `tests/test_ui_library_view.py` refondu : sections présentes/dédup, carrousel,
  recherche interne filtre, menu « épisode suivant » **sans cache préalable**
  (worker saisons mocké), marquer vu/non vu, tout supprimer.
- `tests/test_ui_detail_library.py` : badge vu sur épisode, menu contextuel épisode.
- `tests/test_ui_tabs.py` / nouveau : toast cliquable (`push` avec action),
  home resume exclut 100 %.
- i18n parité + `test_design_tokens` verts.
- Captures offscreen (`scripts/capture_screenshots.py`) revues visuellement
  avant chaque commit significatif : `01-main-window.png` (home), `12-library.png`
  (nouvelle vue), `03-search-detail.png` / `07d-detail-episodes.png` (badges vu).

## Hors scope (P2, plus tard)
Téléchargements terminés → bibliothèque ; file d'attente persistée ;
notification « épisode marqué vu » à l'auto-next.
