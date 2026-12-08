# Patches Elementum (daemon)

Pitare build le daemon depuis `elgatito/elementum` à un commit épinglé
(`ELEMENTUM_SHA` dans `.github/workflows/build-packages.yml`, job `daemon-windows`).
Les patches de ce dossier sont appliqués avec `git apply` juste après le checkout,
avant le build. Ils sont appliqués **dans l'ordre alphabétique** des noms de fichiers.

## 0001-api-search-torrents.patch

**Quoi :** ajoute `GET /api/search/torrents?query=...` à l'API JSON du daemon
(recherche brute texte libre sur les providers configurés, via le builtin Burst —
fonctionne sans Kodi). Cache sous `xxhash(query)`, partagé avec la route Kodi `/search`.

**Fichiers touchés :**
- `api/json/search_torrents.go` (nouveau) : handler `SearchTorrents`
- `api/json/server.go` : une ligne `group.GET("/search/torrents", Server{}.SearchTorrents)`
  dans `Register()`, après `RegisterHandlersWithOptions`

**Pourquoi un patch :** la route legacy `/search?q=` est gatee sur un host Kodi
(`if xbmcHost == nil { return }` dans `api/search.go`), donc inutilisable headless.
La mécanique interne (`providers.Search` → Burst) marche sans Kodi ; il manquait
juste une route JSON. Proposition upstream : voir `UPSTREAM-ISSUE.md` (à ouvrir
manuellement sur github.com/elgatito/elementum — l'app GitHub de Vibe n'a pas les
droits d'écriture sur ce repo). Si mergée upstream, supprimer ce patch et re-épingler.

## Maintenance automatique

### 1. Re-épingler le daemon (changement de `ELEMENTUM_SHA`)

Quand on met à jour le commit épinglé :

```bash
# Dans un clone frais d'elgatito/elementum au NOUVEAU sha :
git clone --depth 1 https://github.com/elgatito/elementum /tmp/elementum-new
cd /tmp/elementum-new
git fetch --depth 1 origin <NOUVEAU_SHA>
git checkout <NOUVEAU_SHA>

# Vérifier que les patches s'appliquent encore :
for p in /c/Users/hz230/dev/Pitare/patches/elementum/*.patch; do
  git apply --check "$p" || echo "CONFLIT: $p"
done
```

- Si `git apply --check` passe pour tous les patches → juste mettre à jour
  `ELEMENTUM_SHA` dans `.github/workflows/build-packages.yml`.
- Si un patch entre en conflit → le régénérer (étape 2) contre le nouveau SHA.

### 2. Régénérer un patch après conflit

```bash
cd /tmp/elementum-new   # au nouveau SHA, patches partiellement appliqués
# refaire les changements à la main (voir le diff d'origine ci-dessous), puis :
git add -A
git diff --cached > /c/Users/hz230/dev/Pitare/patches/elementum/0001-api-search-torrents.patch
# re-vérifier :
git apply --check /c/Users/hz230/dev/Pitare/patches/elementum/0001-api-search-torrents.patch \
  && git stash -q  # le patch est régénéré, on remet le arbre propre
```

### 3. Vérifications après chaque changement

1. `git apply --check` de tous les patches sur un clone frais du SHA épinglé (exit 0).
2. CI : le job `daemon-windows` applique les patches puis build — un conflit
   fait échouer le build (fail-fast, pas de daemon silencieusement non patché).
3. Smoke test de l'endpoint sur le daemon buildé :
   `curl "http://127.0.0.1:65220/api/search/torrents?query=ubuntu"` → 200 + liste JSON
   (404 = daemon non patché, ex. artefact v0.2.0 pré-patch).

### 4. Suppression du patch (quand la PR upstream est mergée)

1. Mettre à jour `ELEMENTUM_SHA` sur un commit master contenant l'endpoint.
2. `git rm patches/elementum/0001-api-search-torrents.patch`
3. Vérifier que `curl .../api/search/torrents?query=...` répond 200 sans patch.

## Procédure de run CI manuel (pour récupérer le daemon patché sans release)

Le workflow `build-packages.yml` a un trigger `workflow_dispatch` :
GitHub → Actions → build-packages → **Run workflow** sur `main` → attendre le job
`daemon-windows` → télécharger l'artefact `elementum-windows-x64` → remplacer
`%APPDATA%\pitare\bin\elementum.exe` (dev) ou `build\bin\elementum.exe` (avant
rebuild de l'exe).
