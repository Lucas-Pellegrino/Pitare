# Patches Elementum (daemon) — modèle « sources vendored chez nous »

Pitare ne modifie **jamais** le repo upstream `elgatito/elementum`. À la place :

- `vendor/elementum/` = copie des sources upstream à un SHA épinglé
  (provenance dans `vendor/elementum/UPSTREAM.txt`), **avec nos patches déjà appliqués**.
- `patches/elementum/*.patch` = le diff exact appliqué sur les sources upstream
  (trace de nos modifications, pour régénérer/reviewer facilement).
- La CI (`.github/workflows/build-packages.yml`, job `daemon-windows`) build le daemon
  **depuis `vendor/elementum/`** — plus de clone upstream ni de `git apply` en CI.

## 0001-api-search-torrents.patch

**Quoi :** ajoute `GET /api/search/torrents?query=...` à l'API JSON du daemon
(recherche brute texte libre sur les providers configurés, via le builtin Burst —
fonctionne sans Kodi). Cache sous `xxhash(query)`, partagé avec la route Kodi `/search`.

**Fichiers touchés :**
- `api/json/search_torrents.go` (nouveau) : handler `SearchTorrents`
- `api/json/server.go` : `group.GET("/search/torrents", Server{}.SearchTorrents)`
  dans `Register()`, après `RegisterHandlersWithOptions`

**Pourquoi :** la route legacy `/search?q=` est gatee sur un host Kodi
(`if xbmcHost == nil { return }` dans `api/search.go`), inutilisable headless.
La mécanique interne (`providers.Search` → Burst) marche sans Kodi.

## Maintenance

### Mettre à jour la version upstream (nouveau SHA)

```bash
# 1. Télécharger les sources du nouveau SHA
SHA=<nouveau_sha>
curl -L "https://github.com/elgatito/elementum/archive/$SHA.tar.gz" -o /tmp/elementum-$SHA.tar.gz
mkdir -p /tmp/elementum-new && tar -xzf /tmp/elementum-$SHA.tar.gz -C /tmp/elementum-new --strip-components=1

# 2. Remplacer l'arbre vendoré
cd /c/Users/hz230/dev/Pitare
rm -rf vendor/elementum.new
cp -r /tmp/elementum-new vendor/elementum.new

# 3. Re-appliquer nos patches (ils doivent passer sans conflit)
cd vendor/elementum.new
for p in ../../patches/elementum/*.patch; do
  git apply --check "$p" || { echo "CONFLIT: $p"; exit 1; }
  git apply "$p"
done

# 4. Finaliser
cd /c/Users/hz230/dev/Pitare
rm -rf vendor/elementum && mv vendor/elementum.new vendor/elementum
printf 'upstream: https://github.com/elgatito/elementum\nsha: %s\ndate: %s\npatches: voir patches/elementum/ (deja appliques)\n' "$SHA" "$(date +%F)" > vendor/elementum/UPSTREAM.txt
```

Si un patch entre en conflit : résoudre à la main dans `vendor/elementum/`,
puis régénérer le fichier `.patch` :

```bash
# dans un clone git du SHA upstream :
git clone --depth 1 https://github.com/elgatito/elementum /tmp/e && cd /tmp/e
git fetch --depth 1 origin $SHA && git checkout $SHA
# ... refaire les modifs à la main dans /tmp/e ...
git add -A && git diff --cached > /c/Users/hz230/dev/Pitare/patches/elementum/0001-....patch
```

### Vérifications après chaque changement

1. `git apply --check` de tous les patches sur un clone frais du SHA upstream (exit 0).
2. CI : job `daemon-windows` build depuis `vendor/elementum/` — un daemon cassé
   fait échouer le build (fail-fast).
3. Smoke test sur le daemon buildé :
   `curl "http://127.0.0.1:65220/api/search/torrents?query=ubuntu"` → 200 + JSON
   (404 = daemon non patché, ex. artefact v0.2.0).

## Récupérer le daemon patché (run CI manuel, sans release)

Workflow `build-packages.yml` a un trigger `workflow_dispatch` :
GitHub → Actions → build-packages → **Run workflow** sur `main` → job
`daemon-windows` → artefact `elementum-windows-x64` → remplacer
`%APPDATA%\pitare\bin\elementum.exe` (dev) ou `build\bin\elementum.exe`
(avant rebuild de l'exe).
