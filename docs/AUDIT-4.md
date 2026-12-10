# AUDIT-4 — Fonctionnalités « bibliothèque » (main @ ac386c1)

Audit lecture seule + relecture croisée par 2 agents indépendants. Périmètre :
`pitare/library.py`, `pitare/ui/library_view.py`, et toutes les intégrations
(`main_window.py`, `media_detail_page.py`, `search_tab.py`, `downloads_view.py`,
`queue_panel.py`, `toasts.py`, `i18n.py`, tests).

## 1. Modèle de données actuel (faits)

`library.json` (schema v2) contient 4 zones :

| Zone | Clé | Alimentée par | Lue par |
|---|---|---|---|
| `history` | URI de torrent | `record_play` (timer 2 s, `main_window.py:766`) | home « Reprendre », recherche globale, vue Historique |
| `works` | `media_key` (tmdb:…/anilist:…) | `record_play` (si media_key), `set_favorite`, `set_tracking`, `set_tmdb_id` | vue Bibliothèque (En cours/Favoris/Suivi), recherche globale |
| `favorites` (v1) | URI | **rien** (branche morte, cf. A2) | recherche globale uniquement |
| `watched` (v1) | URI | `mark_watched` au stop (`main_window.py:876`) | **aucune vue** (`is_watched` lu seulement dans les tests) |

`works[]` porte : `favorite`, `tracking`, `watched_episodes` (liste SxxEyy),
`last_uri`, `last_progress`, `last_season/episode`, métadonnées (title, poster…).

## 2. Constats — code mort et bugs (sévérité haute)

- **A1 — « Épisode suivant » est un deadlock dans la vue Bibliothèque.**
  `_seasons_cache` n'est rempli que dans `_play_next_episode` (`main_window.py:785`),
  qui ne peut être déclenché que depuis le menu contextuel de la bibliothèque
  (`library_view.py:264`), lequel n'existe que si le cache est déjà rempli
  (`library_view.py:210`). Résultat : `library.ctx.next_episode` n'apparaît jamais
  en production (les tests injectent le cache à la main).
- **A2 — Favoris v1 (par URI) : branche morte.** `add_favorite`/`remove_favorite`
  ne sont appelés que dans `_toggle_favorite` (`main_window.py:579-582`), or la
  fiche détail désactive le bouton favori sans `media_key`
  (`media_detail_page.py:520-521`). Aucune action UI ne crée de favori v1.
- **A3 — Épisodes « vus » écrits mais jamais affichés.** `mark_episode_watched` à
  98 % (`main_window.py:749`) ; `is_episode_watched` n'est lu dans aucune vue
  (seulement `next_unwatched_episode`). Aucun badge « vu » dans la liste des
  épisodes de la fiche, aucun menu marquer vu/non vu.
- **A4 — `watched` v1 et clés i18n orphelines.** `mark_watched(uri)` écrit au
  stop manuel (même à 5 % de progression), jamais lu. Clés jamais utilisées :
  `history.tab.*`, `history.action.*`, `history.flag.*`, `history.empty`,
  `history.previous`, `history.resume_at`, `watched.mark`, `favorite.add/remove`,
  `queue.empty`, `copy.magnet` (restes d'une ancienne vue historique).
- **A5 — Téléchargements et bibliothèque sont disjoints.** Un téléchargement
  terminé (100 %/seeding) n'est jamais ajouté à Library (`downloads_view.py`
  ne touche pas Library ; aucun mécanisme de fin côté client).
- **A6 — File d'attente non persistée.** `self.queue` en mémoire
  (`main_window.py:83`), perdue à la fermeture, sans lien avec Library.
- **A7 — Toast « reprendre » non cliquable.** `toasts.push()` n'a pas d'action
  (`toasts.py:51`) ; `toast.resume` (`main_window.py:277`) est purement informatif.

## 3. Constats — incohérences d'UX (sévérité moyenne)

- **B1 — Deux systèmes de favoris** (v1 par URI, v2 par media_key) ; la
  recherche globale mélange `history() + favorites() + works()` avec dédup
  maison (`main_window.py:370-393`).
- **B2 — Doublons dans la vue Bibliothèque.** `_entries()` (`library_view.py:120`)
  liste les works (En cours/Favoris/Suivi) ET `history()` brut par URI
  (Historique) : une même œuvre apparaît dans les deux ; le même média lu via
  2 torrents = 2 cartes Historique. Aucune dédup par œuvre.
- **B3 — Trois définitions de « reprendre ».** Home « Reprendre » = history
  `progress > 0` (inclut 100 %, `search_tab.py:656`) ; toast démarrage =
  `last_resumable()` `0.02 < p < 0.98` (`library.py:193`) ; « En cours » =
  `works.last_progress` (`library_view.py:122`). Trois sources, trois filtres.
- **B4 — Torrents bruts invisibles dans « En cours ».** Sans `media_key`,
  `record_play` crée une entrée `history` mais pas de `work` → la lecture en
  cours n'apparaît que dans la home, pas dans la bibliothèque ; la fiche
  désactive favori/suivi pour ces médias.
- **B5 — La vue Bibliothèque n'a ni sections repliables/carrousel (ajouté
  récemment à la recherche), ni recherche interne, ni tri, ni « tout vider ».**
- **B6 — `remove_work` ne nettoie ni `watched` v1 ni `favorites` v1.**

## 4. Modèle cible proposé

**La bibliothèque = des œuvres, une seule source de vérité (`works`), plus un
historique de lectures rattaché aux œuvres quand c'est possible.**

Règles :
1. Toute lecture crée une entrée `history` (par URI) ; si `media_key` connu,
   l'œuvre est mise à jour (position, dernier épisode, métadonnées).
2. Favoris, suivi, « vu » vivent **uniquement au niveau œuvre** (`media_key`).
   Les torrents bruts sans fiche deviennent des œuvres « locales » (titre +
   URI, `media_key` vide autorisé) pour ne plus disparaître de la bibliothèque.
3. « Vu » = `progress ≥ 0.98` (calculé) pour les films, épisode dans
   `watched_episodes` pour les séries. Un seul endroit calcule ça.
4. « Reprendre » = un seul critère partout (`0.02 < p < 0.98`), via
   `Library.resumable_entries()` : home, toast cliquable, section « En cours ».
5. Historique **groupé par œuvre** dans la vue (une carte par œuvre), le
   détail par URI accessible en sous-menu.

## 5. Recommandations (priorisées)

### P0 — corriger les morts/incohérences fortes
1. **Fix « épisode suivant »** : la vue bibliothèque calcule les saisons
   elle-même dans un worker au besoin (plus de `_seasons_cache` externe) ;
   test : le menu apparaît sans cache préalable.
2. **Unifier « reprendre »** : `Library.resumable_entries()` (0.02–0.98) pour
   home + toast + « En cours » ; la home exclut désormais les lectures à 100 %.
3. **Un seul système de favoris** : supprimer la branche v1 de `_toggle_favorite` ;
   migrer `favorites` v1 → `works` au `load()` (compat lecture seule ensuite).
4. **Nettoyer** : `watched` v1 et les ~15 clés i18n orphelines (ou les utiliser,
   cf. P1-1), `remove_work` nettoie toutes les zones.

### P1 — rendre la bibliothèque complète et cohérente
5. **Badge « vu » sur les épisodes** de la fiche détail + menu contextuel
   marquer vu / non vu (consomme enfin `watched_episodes`, `is_episode_watched`,
   `mark_episode_unwatched` et les clés `history.flag.watched`).
6. **Section « Vus »** (ou filtre) dans la bibliothèque : œuvres terminées.
7. **« En cours » inclut les lectures sans media_key** (via history), avec
   dédup par œuvre (B2/B4).
8. **Historique groupé par œuvre** dans la vue ; suppression par œuvre ou par
   lecture individuelle.
9. **Vue bibliothèque en sections repliables + carrousel** (réutiliser
   `CollapsibleSection` de la recherche) + champ de recherche interne + tri
   (récent/titre) + « Tout supprimer » avec confirmation.
10. **Toast « reprendre » cliquable** (action → reprend la dernière lecture).

### P2 — compléments
11. **Téléchargement terminé** → toast/bouton « Ajouter à la bibliothèque ».
12. **File d'attente persistée** dans `library.json`.
13. Auto-next épisode : notifier « épisode marqué vu ».

## 6. Questions ouvertes

- Section « Vus » dédiée ou simple filtre sur la vue existante ?
- Les torrents bruts (sans fiche TMDB/AniList) doivent-ils apparaître comme
  œuvres « locales » dans la bibliothèque ?
- Téléchargements terminés : ajout auto ou manuel ?
