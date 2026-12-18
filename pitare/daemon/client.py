"""Client HTTP/JSON pour l'API locale du daemon Elementum (127.0.0.1 uniquement).

Contrat : l'API JSON du daemon vit sous /api (voir api/json/openapi.yaml du depot
elgatito/elementum) : /api/system/info, /api/search (TMDB), /api/movies/{id}/streams,
/api/shows/.../streams, /api/playback, /api/torrents, /api/providers.
"""

from __future__ import annotations

import datetime
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import requests

log = logging.getLogger("pitare")


class DaemonError(Exception):
    """Erreur de communication avec le daemon (absent, indisponible, reponse invalide).

    `status` = code HTTP de l'erreur quand elle vient du daemon (None sinon, ex.
    daemon injoignable) — ex. 404 sur /discover signale un daemon non patche.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


_BTIH_RE = re.compile(r"[0-9a-fA-F]{40}")
_MAGNET_RE = re.compile(r"magnet:\?[^\"'\s<>]+")

# --- xxhash64 (seed 0), pour les id TMDB bidons des torrents bruts -------------
# Identique a github.com/cespare/xxhash/v2 Sum64String utilise par la route Kodi
# /search (fakeTmdbID = xxhash(query)) : /api/playback exige tmdb_id >= 1.
_XXH_P1 = 0x9E3779B185EBCA87
_XXH_P2 = 0xC2B2AE3D27D4EB4F
_XXH_P3 = 0x165667B19E3779F9
_XXH_P4 = 0x85EBCA77C2B2AE63
_XXH_P5 = 0x27D4EB2F165667C5
_M64 = 0xFFFFFFFFFFFFFFFF


def _rotl64(x: int, r: int) -> int:
    return ((x << r) | (x >> (64 - r))) & _M64


def _xxh64_round(acc: int, lane: int) -> int:
    return (_rotl64((acc + lane * _XXH_P2) & _M64, 31) * _XXH_P1) & _M64


def _xxh64_merge(acc: int, val: int) -> int:
    return ((acc ^ _xxh64_round(0, val)) * _XXH_P1 + _XXH_P4) & _M64


def _xxh64(data: bytes, seed: int = 0) -> int:
    """XXH64(data, seed) — vecteurs de reference : '' -> 0xEF46DB3751D8E999, 'abc' -> 0x44BC2CF5AD770999."""
    length = len(data)
    i = 0
    if length >= 32:
        v1 = (seed + _XXH_P1 + _XXH_P2) & _M64
        v2 = (seed + _XXH_P2) & _M64
        v3 = seed & _M64
        v4 = (seed - _XXH_P1) & _M64
        while i + 32 <= length:
            v1 = _xxh64_round(v1, int.from_bytes(data[i : i + 8], "little"))
            v2 = _xxh64_round(v2, int.from_bytes(data[i + 8 : i + 16], "little"))
            v3 = _xxh64_round(v3, int.from_bytes(data[i + 16 : i + 24], "little"))
            v4 = _xxh64_round(v4, int.from_bytes(data[i + 24 : i + 32], "little"))
            i += 32
        h = (_rotl64(v1, 1) + _rotl64(v2, 7) + _rotl64(v3, 12) + _rotl64(v4, 18)) & _M64
        h = _xxh64_merge(h, v1)
        h = _xxh64_merge(h, v2)
        h = _xxh64_merge(h, v3)
        h = _xxh64_merge(h, v4)
    else:
        h = (seed + _XXH_P5) & _M64
    h = (h + length) & _M64
    while i + 8 <= length:
        h = ((_rotl64((h ^ _xxh64_round(0, int.from_bytes(data[i : i + 8], "little"))), 27) * _XXH_P1) + _XXH_P4) & _M64
        i += 8
    if i + 4 <= length:
        h = (h ^ (int.from_bytes(data[i : i + 4], "little") * _XXH_P1)) & _M64
        h = ((_rotl64(h, 23) * _XXH_P2) + _XXH_P3) & _M64
        i += 4
    while i < length:
        h = (h ^ (data[i] * _XXH_P5)) & _M64
        h = (_rotl64(h, 11) * _XXH_P1) & _M64
        i += 1
    h ^= h >> 33
    h = (h * _XXH_P2) & _M64
    h ^= h >> 29
    h = (h * _XXH_P3) & _M64
    h ^= h >> 32
    return h


def _extract_magnet(html_text: str) -> str:
    """Extrait le premier magnet valide (btih 40 hex ou 32 base32) d'une page HTML.

    Les pages Burst echappent le HTML (&#x3D;, &amp;) : on unescape avant.
    """
    import html as _html

    for raw in _MAGNET_RE.findall(html_text or ""):
        m = _html.unescape(raw)
        mm = re.search(r"xt=urn:btih:([0-9a-fA-F]{40}|[A-Za-z2-7]{32})", m)
        if mm:
            return f"magnet:?xt=urn:btih:{mm.group(1)}"
    return ""


# --- SSRF : une URI fournie par un provider ne doit pas pouvoir interroger
# n'importe quoi (métadonnées cloud 169.254.169.254, réseau interne...) — constat #9.
# Les IP privées/boucle locale RESTENT autorisées : indexeurs locaux légitimes
# (ex. Jackett sur 127.0.0.1 ou le LAN). Bloquées : link-local, multicast,
# unspecified, reserved ; schémas autres que http(s) ; userinfo dans l'URL.
_MAX_PROVIDER_REDIRECTS = 5
_MAX_PROVIDER_PAGE_BYTES = 5 * 1024 * 1024


def _provider_url_safe(url: str) -> bool:
    """Valide une URL de provider (anti-SSRF) : schéma http(s), pas d'userinfo,
    hôte (IP littérale ou résolue) ni link-local, ni multicast, ni unspecified/reserved."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if parts.username or parts.password:
        return False
    try:
        candidates = [ipaddress.ip_address(parts.hostname)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(parts.hostname, None, proto=socket.IPPROTO_TCP)
        except socket.gaierror:
            return False
        candidates = [ipaddress.ip_address(sa[0]) for _f, _t, _p, _c, sa in infos]
    return not any(ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved
                   for ip in candidates)


def _fetch_provider_page(session, url: str, headers: dict, timeout: float = 20.0) -> str:
    """Télécharge une page HTML de provider : redirects suivis MANUELLEMENT
    (chacun revalidé, max _MAX_PROVIDER_REDIRECTS) et taille plafonnée — constat #9."""
    current = url
    for _ in range(_MAX_PROVIDER_REDIRECTS + 1):
        if not _provider_url_safe(current):
            return ""
        resp = session.get(current, headers=headers, timeout=timeout, allow_redirects=False, stream=True)
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("Location")
            resp.close()
            if not loc:
                return ""
            current = urljoin(current, loc)
            continue
        if resp.status_code != 200:
            resp.close()
            return ""
        chunks, total = [], 0
        for chunk in resp.iter_content(65536):
            chunks.append(chunk)
            total += len(chunk)
            if total >= _MAX_PROVIDER_PAGE_BYTES:
                break
        resp.close()
        return b"".join(chunks)[:_MAX_PROVIDER_PAGE_BYTES].decode("utf-8", errors="replace")
    return ""


def _title_tokens(text: str) -> list:
    """Tokens ascii d'un texte, dans l'ordre, TOUS conservés (meme < 3 car. :
    'It', 'Us', 'Her' sont des titres valides). Liste ordonnée : l'acronyme
    des initiales dépend de l'ordre ('Game of Thrones' -> 'got')."""
    from ..search_queries import fold_ascii

    # fraction collée : 'Ranma1/2' et 'Ranma 1/2' doivent donner les mêmes tokens
    text = re.sub(r"(?<=[A-Za-z])(?=[1-9]/[2-9])", " ", text or "")
    seen = set()
    out = []
    for t in fold_ascii(text).split():
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


_QUALITY_TIER_RANK = {"4k": 3, "1080p": 2, "720p": 1, "other": 0}


def _quality_tier(quality: str) -> str:
    """Normalise une chaîne qualité en '4k' | '1080p' | '720p' | 'other'
    (même règles que ui.rows.quality_tier, dupliqué ici pour garder le client
    daemon indépendant de la couche UI)."""
    q = (quality or "").lower()
    if "2160" in q or "4k" in q:
        return "4k"
    if "1080" in q:
        return "1080p"
    if "720" in q:
        return "720p"
    return "other"


def _quality_rank(r) -> int:
    return _QUALITY_TIER_RANK.get(_quality_tier(getattr(r, "quality", "") or ""), 0)


def _title_score(title: str, torrent_name: str) -> float:
    """Fraction des tokens du titre presents COMME TOKENS dans le nom du torrent,
    accents-insensibles (repli ascii des deux cotes : 'Opération' matche 'Operation').
    Match par token et non par sous-chaîne : 'The' ne matche plus 'Another'.
    Bonus acronyme : 'GoT' matche 'Game of Thrones' (initiales des tokens, >= 2 tokens).
    0.0 = aucun rapport, 1.0 = titre entier retrouve."""
    # les chiffres isolés ('1', '2' de 'Ranma 1/2' ou '[eztv]1') sont du bruit :
    # ils matcheraient n'importe quel nom de release -> exclus des deux côtés
    toks = [t for t in _title_tokens(title) if not (len(t) == 1 and t.isdigit())]
    if not toks:
        return 0.0
    name_toks = {t for t in _title_tokens(torrent_name) if not (len(t) == 1 and t.isdigit())}
    score = sum(1 for t in toks if t in name_toks) / len(toks)
    if len(toks) >= 2:
        acronym = "".join(t[0] for t in toks)
        if acronym in name_toks:
            score = max(score, 0.8)
    return score


_SXXEYY_ALL_RE = re.compile(r"[Ss](\d{1,2})[Ee](\d{1,3})")
# numéro d'épisode "nu" : précédé d'un tiret ou de "E" isolé ("- 27", " E27") —
# exclut les années (19xx/20xx > 999), les dates ("2014-05-04" : le tiret est
# précédé d'un chiffre), les résolutions ("1080p" collé), les tailles ("1.3 Go" :
# le chiffre est suivi d'un point). Le lookbehind ne bloque que les CHIFFRES :
# "Witch E34" (lettre avant l'espace) doit matcher.
_EP_TOKEN_RE = re.compile(r"(?<![0-9])(?:-\s*(\d{1,3})(?![0-9.])|\s[Ee]\s*(\d{1,3})\b)")
# format fansub anime : "[34]" / "(34)" — 1 à 3 chiffres suivis du délimiteur
# fermant, donc ni "(1080p)", ni "[2024]" (4 chiffres), ni "[01-12]" (pack)
_ANIME_BRACKET_EP_RE = re.compile(r"[\[(]\s*(\d{1,3})(?!\d)\s*[\])]")


def _episode_candidates(name: str) -> list:
    """Numéros d'épisode 'nus' d'un nom de release : '- 27', ' E27', puis en
    repli le format fansub anime '[34]' / '(34)' quand aucun autre marqueur."""
    name = name or ""
    found = [int(a or b) for a, b in _EP_TOKEN_RE.findall(name)]
    if not found:
        found = [int(v) for v in _ANIME_BRACKET_EP_RE.findall(name)]
    return found


def _mentioned_season(name: str, last_season: int | None = None) -> int | None:
    """Saison explicitement mentionnée dans le titre : 'Saison 2', 'Season 2',
    'S2' isolé, ou 'Final/Last Season' (résolue via last_season). None sinon.
    Un SxxEyy n'est PAS une mention de saison (géré à part)."""
    low = (name or "").lower()
    m = re.search(r"(?:saison|season|temporada|cour)\s*(\d{1,2})\b", low)
    if m:
        return int(m.group(1))
    if "final season" in low or "last season" in low:
        return last_season
    # "S2" isolé (pas "S02E03" : le chiffre est suivi d'une lettre/chiffre)
    m = re.search(r"(?<![0-9a-z])s(\d{1,2})(?![0-9a-z])", low)
    if m:
        return int(m.group(1))
    return None


def episode_cell_label(name: str, season: int, episode: int, absolute: int | None = None,
                       last_season: int | None = None, season_episode_count: int | None = None) -> tuple[str, bool]:
    """Label de la colonne Épisode de la table des streams :
    ('S02E03', True) si le torrent correspond exactement à l'épisode demandé
    (SxxEyy identique, ou numéro isolé égal à l'épisode ou au numéro absolu),
    sinon le marqueur brut ('S03E01', '#27') avec exact=False, et ('', False)
    pour les packs sans marqueur d'épisode."""
    name = name or ""
    m = _SXXEYY_ALL_RE.search(name)
    if m:
        s, e = int(m.group(1)), int(m.group(2))
        return f"S{s:02d}E{e:02d}", (s, e) == (season, episode)
    ms = _mentioned_season(name, last_season)
    cands = _episode_candidates(name)
    if cands:
        c = cands[0]
        if ms is not None and ms != season:
            # autre saison mentionnée (ex: "Final Season - 27" pour S02E02) :
            # le numéro est relatif à CETTE saison, jamais exact ici
            return f"#{c}", False
        if ms == season:
            # numéro relatif à la saison demandée (ex: "S2 - 28") : exact si c'est
            # l'épisode, ou si c dépasse le nb d'épisodes de la saison (alors c'est
            # un numéro absolu, ex: "S2 - 28" = absolu 28)
            if c == episode:
                return f"S{season:02d}E{episode:02d}", True
            if season_episode_count is not None and c > season_episode_count and (c == absolute or c == episode):
                return f"S{season:02d}E{episode:02d}", True
            return f"#{c}", False
        exact = c == episode or c == absolute
        return (f"S{season:02d}E{episode:02d}" if exact else f"#{c}", exact)
    return "", False


def _episode_conflict(name: str, season: int, episode: int, absolute: int | None,
                      last_season: int | None = None, season_episode_count: int | None = None,
                      title: str = "", alt_titles: list | None = None) -> bool:
    """True si le titre du torrent désigne CLAIREMENT un autre épisode que
    (season, episode) :
    - un SxxEyy présent mais différent de (season, episode) ;
    - une saison explicitement mentionnée ("Saison 3", "S2", "Final Season")
      différente de la saison demandée (ex: "The Final Season - 27" pour S02E02) ;
    - un numéro isolé ("- 27", " E27") qui ne correspond ni à l'épisode ni au numéro
      absolu — sauf si la saison est mentionnée et que le numéro est relatif à
      cette saison (alors il ne compte que s'il == episode, ou si > episode_count
      de la saison auquel cas c'est un numéro absolu) ;
    - AUTRE SÉRIE : un marqueur d'épisode (SxxEyy ou numéro isolé) présent mais
      AUCUN token du titre (ni des titres alternatifs) dans le nom — ex.
      "Cougar Town S01E18" pour une recherche "Ranma 1/2 S01E18". Sans title
      fourni, ce filtre n'est pas appliqué (comportement historique).
    Les packs de saison sans marqueur ("Saison 2 Complete") ne sont pas des conflits."""
    name = name or ""
    pairs = _SXXEYY_ALL_RE.findall(name)
    if pairs and all((int(s), int(e)) != (season, episode) for s, e in pairs):
        return True
    ms = _mentioned_season(name, last_season)
    if ms is not None and ms != season:
        # anime : une mention bare "S2" + numéro == absolu -> numérotation absolue, pas un
        # conflit (ex. "RANMA S2 - 18" pour S01E18, absolute=18). Une mention par mot
        # ("Season 2", "The Final Season") reste un vrai conflit de saison.
        bare_s = re.search(r"(?<![0-9a-z])s(\d{1,2})(?![0-9a-z])", (name or "").lower())
        cands0 = _episode_candidates(name)
        is_absolute_form = (bare_s is not None and absolute is not None
                            and cands0 and cands0[0] == absolute)
        if not is_absolute_form:
            return True
    cands = _episode_candidates(name)
    if cands:
        c = cands[0]
        if ms == season:
            if c == episode:
                return False
            if season_episode_count is not None and c > season_episode_count:
                return c != absolute and c != episode
            return True
        if c != episode and c != absolute:
            return True
    if title:
        titles = [title] + [t for t in (alt_titles or []) if t and t != title]
        if max((_title_score(t, name) for t in titles), default=0.0) == 0.0:
            # marqueur d'épisode présent (SxxEyy ou numéro isolé) mais aucun token
            # du titre : c'est une autre série, pas l'épisode demandé
            if pairs or _episode_candidates(name):
                return True
    return False


def _sort_episode_streams(results: list, season: int, episode: int, title: str = "",
                          absolute: int | None = None,
                          last_season: int | None = None,
                          season_episode_count: int | None = None,
                          alt_titles: list | None = None) -> list:
    """Filtre + tri de pertinence pour un episode : on écarte les torrents qui
    désignent un autre épisode (SxxEyy différent, autre saison mentionnée, numéro
    isolé différent — voir _episode_conflict), puis on trie : SxxEyy de l'épisode
    demandé d'abord, puis le numéro absolu si fourni (anime : "Titre - 27",
    "Titre E27"), puis pertinence par rapport au titre de la serie, puis seeders.

    Sans cela, les providers renvoient les memes packs de saison ou des contenus
    sans rapport en tete pour chaque episode. Si le filtre éliminait tout, on
    garde la liste d'origine (mieux vaut du bruit que rien).
    """
    pat = re.compile(rf"S{season:02d}E{episode:02d}", re.IGNORECASE)

    def _is_exact(r) -> bool:
        name = r.title or ""
        if pat.search(name):
            return True
        # numéro isolé / fansub '[34]' / absolu : même logique que la colonne Épisode
        _label, exact = episode_cell_label(name, season, episode, absolute,
                                          last_season=last_season,
                                          season_episode_count=season_episode_count)
        return exact

    filtered = [r for r in results if not _episode_conflict(r.title, season, episode, absolute,
                                                            last_season=last_season,
                                                            season_episode_count=season_episode_count,
                                                            title=title, alt_titles=alt_titles)]
    if filtered:
        results = filtered
    score_titles = ([title] if title else []) + [t for t in (alt_titles or []) if t and t != title]

    def _tscore(r) -> float:
        if not score_titles:
            return 0.0
        return max(_title_score(t, r.title or "") for t in score_titles)

    return sorted(
        results,
        key=lambda r: (
            -_tscore(r),                   # 1. correspondance au titre (ou alt) d'abord :
            0 if _is_exact(r) else 1,      #    un SxxEyy exact d'une AUTRE série ne passe plus devant
            -_quality_rank(r),             # 2. à pertinence égale : qualité (4K > 1080p > 720p)
            -(r.seeders or 0),             # 3. puis seeders
        ),
    )


def pick_autoplay_stream(results: list, title: str, season: int, episode: int,
                         min_title_score: float = 0.5) -> object | None:
    """Garde de l'auto-next : ne JAMAIS lire automatiquement un stream dont le nom ne
    correspond pas au média (score de titre < seuil) ou qui ne porte pas le marqueur
    SxxEyy de l'épisode demandé. Retourne None plutôt qu'un mauvais candidat."""
    if not results:
        return None
    best = results[0]
    if _title_score(title, best.title or "") < min_title_score:
        return None
    if not re.search(rf"S{season:02d}E{episode:02d}", best.title or "", re.IGNORECASE):
        return None
    return best


def _sort_movie_streams(results: list, title: str, alt_titles: list | None = None,
                        year: int | str | None = None) -> list:
    """Tri de pertinence film : score = max du score de titre (accents-insensible)
    sur le titre principal et chaque titre alternatif (original/anglais) ; +0.25 si
    l'année du film apparait dans le nom du torrent. Le contenu sans rapport
    (score 0, reponses junk des providers) est repousse en bas, jamais supprime."""
    titles = [title] + [t for t in (alt_titles or []) if t and t != title]
    y = str(year).strip()[:4] if year else ""

    def _score(r) -> float:
        s = max((_title_score(t, r.title) for t in titles), default=0.0)
        # bonus année UNIQUEMENT si le titre matche déjà (sinon un junk seedé
        # avec la bonne année passerait devant le bon résultat peu seedé)
        if s > 0 and y and re.search(rf"\b{re.escape(y)}\b", r.title or ""):
            s += 0.25
        return s

    return sorted(results, key=lambda r: (-_score(r), -_quality_rank(r), -(r.seeders or 0)))


def rank_torrents(query: str, results: list) -> list:
    """Tri de pertinence d'une recherche BRUTE (texte libre) : score de tokens de la
    requête dans le nom du torrent, bonus année/SxxEyy détecté dans la requête,
    puis seeders. Le contenu sans rapport (score 0) est repoussé en bas, jamais supprimé."""
    q = query or ""
    m = re.search(r"\b(19|20)\d{2}\b", q)
    year = m.group(0) if m else ""
    sxey = re.search(r"[Ss]\d{1,2}[Ee]\d{1,3}", q)

    def _score(r) -> float:
        s = _title_score(q, r.title)
        if s > 0:
            if year and re.search(rf"\b{re.escape(year)}\b", r.title or ""):
                s += 0.25
            if sxey and sxey.group(0).lower() in (r.title or "").lower():
                s += 0.25
        return s

    return sorted(results, key=lambda r: (-_score(r), -_quality_rank(r), -(r.seeders or 0)))


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def dedup_streams(results: list) -> list:
    """Agrege les doublons : le meme torrent remonte souvent par plusieurs
    providers (Burst). Cle = info-hash btih si dispo, sinon (titre normalise,
    taille). On garde le resultat le plus seedé et on memorise les autres
    providers dans extra['also_on']. L'ordre d'apparition est conserve."""
    best: dict[tuple, object] = {}
    order: list[tuple] = []
    for r in results:
        ih = str(getattr(r, "extra", {}).get("info_hash") or "").lower()
        key = ("hash", ih) if len(ih) == 40 else ("name", _norm_title(r.title), r.size)
        if key in best:
            cur = best[key]
            sources = list(cur.extra.get("also_on") or [])
            for src in (r.source, cur.source):
                if src and src not in sources:
                    sources.append(src)
            if r.seeders > cur.seeders:
                r.extra["also_on"] = [s for s in sources if s != r.source]
                best[key] = r
            else:
                cur.extra["also_on"] = [s for s in sources if s != cur.source]
        else:
            best[key] = r
            order.append(key)
    return [best[k] for k in order]


def to_magnet_uri(uri: str, info_hash: str = "", title: str = "") -> str:
    """Normalise une URI de stream en magnet:?xt=urn:btih:... (exige par POST /api/playback).

    Burst renvoie selon les providers une page web (https://.../torrent/<hash>#...),
    une URL de .torrent ou un magnet. Le daemon refuse tout ce qui n'est pas un
    magnet ("uri is not a playable stream") : on reconstruit le magnet depuis le
    hash btih (info_hash ou extrait de l'URI).
    """
    uri = (uri or "").strip()
    if uri.startswith("magnet:"):
        return uri
    btih = ""
    for candidate in (info_hash, uri):
        m = _BTIH_RE.search(candidate or "")
        if m:
            btih = m.group(0).lower()
            break
    if not btih:
        return uri
    dn = f"&dn={quote(title)}" if title else ""
    return f"magnet:?xt=urn:btih:{btih}{dn}"


@dataclass
class TorrentResult:
    title: str
    uri: str
    quality: str = ""
    size: int = 0
    seeders: int = 0
    source: str = ""
    media_type: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class MediaPage:
    """Une page de résultats TMDB (list/search/discover) avec ses métadonnées de pagination."""

    items: list
    page: int = 1
    limit: int = 0
    total_pages: int = 0
    total_results: int = 0


# TMDB : combo qui isole les animés (mesuré 2026-12-13 : discover/tv genres=16 + kw=210024
# -> 4444 séries 100 % original_language=ja ; genre 16 seul -> pollué par Simpsons & co).
ANIME_TMDB_GENRE = "16"        # genre TMDB Animation
ANIME_TMDB_KEYWORD = "210024"  # keyword TMDB « anime »


def anime_tmdb_params(air_days: int = 0, sort: str = "popularity.desc", origins: list | None = None) -> dict:
    """Params /api/{movies,shows}/discover pour isoler les animés TMDB. `with_keywords=210024`
    (keyword « anime » = productions japonaises) ; `anime_pool=<codes pays>` (patch daemon 0006)
    élargit en OR : genre 16 (Animation) + with_origin_country=<codes> — un daemon plus ancien
    ignore anime_pool silencieusement (retombe sur le keyword seul, détecté via
    ElementumClient.discover_params). `air_days` filtre sur la date du dernier épisode diffusé
    (air_date.gte/lte = last_air_date côté TMDB, patch 0004). Aucun vote_count.gte : les listes
    TMDB anime ne filtrent plus sur le nombre de votes (2026-12-14)."""
    params = {"with_genres": ANIME_TMDB_GENRE, "with_keywords": ANIME_TMDB_KEYWORD, "sort_by": sort}
    if origins:
        codes = ",".join(str(o).upper() for o in origins if o)
        if codes:
            params["anime_pool"] = codes
    if air_days:
        today = datetime.date.today()
        params["air_date.gte"] = str(today - datetime.timedelta(days=air_days))
        params["air_date.lte"] = str(today)
    return params


class ElementumClient:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 65220,
        api_prefix: str = "",
        timeout: float = 30.0,
        session: requests.Session | None = None,
        lang: str = "",
    ) -> None:
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("le client ne communique qu'avec une adresse locale (127.0.0.1)")
        self.host = host
        self.port = port
        self.api_prefix = api_prefix.strip("/")
        self.timeout = timeout
        self._session = session or requests.Session()
        self.lang = lang or ""

    def set_lang(self, lang: str) -> None:
        """Langue TMDB envoyee en param `lang` sur toutes les requetes GET api/*
        (titres, synopsis, genres localises ; images/logos/videos demandes d'abord
        dans cette langue, puis la 2e langue du daemon, puis anglais).
        Chaîne vide = langue par defaut du daemon."""
        self.lang = (lang or "").strip()[:8]

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _url(self, path: str) -> str:
        prefix = f"/{self.api_prefix}" if self.api_prefix else ""
        return f"{self.base_url}{prefix}/{path.lstrip('/')}"

    def _request(self, method: str, path: str, params: dict | None = None, payload: dict | None = None,
                 timeout: float | None = None) -> Any:
        if method == "GET" and self.lang and path.startswith("api/"):
            params = dict(params or {})
            params.setdefault("lang", self.lang)
        try:
            resp = self._session.request(method, self._url(path), params=params, json=payload,
                                         timeout=timeout if timeout is not None else self.timeout)
        except requests.RequestException as exc:
            raise DaemonError(f"daemon injoignable sur {self.base_url}: {exc}") from exc
        if resp.status_code == 204:
            return {}
        if resp.status_code >= 400:
            detail = ""
            try:
                body = resp.json()
                err = body.get("error") if isinstance(body, dict) else None
                if isinstance(err, dict):
                    detail = f": {err.get('message')}"
                elif err:
                    detail = f": {err}"
            except ValueError:
                pass
            raise DaemonError(f"erreur daemon ({resp.status_code}) sur /{path}{detail}", status=resp.status_code)
        try:
            return resp.json()
        except ValueError:
            return {}

    def _get(self, path: str, params: dict[str, Any] | None = None, timeout: float | None = None) -> Any:
        return self._request("GET", path, params=params, timeout=timeout)

    def _get_fast(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET de polling (health/status/ping) : timeouts courts connect 2 s / read 5 s
        pour ne jamais bloquer longtemps le thread appelant si le daemon rame."""
        return self._request("GET", path, params=params, timeout=(2.0, 5.0))

    def _post(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        return self._request("POST", path, payload=payload or {})

    def _put(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        return self._request("PUT", path, payload=payload or {})

    def _delete(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("DELETE", path, params=params)

    def build_info(self) -> dict:
        """GET /api/build_info (patch daemon 0008) : identité du build {"patches_digest": ...}.
        Daemon sans la route -> 404 -> {} (daemon trop ancien pour être identifié)."""
        try:
            data = self._get_fast("api/build_info")
        except DaemonError as exc:
            if getattr(exc, "status", None) == 404:
                return {}
            raise
        return data if isinstance(data, dict) else {}

    def ping(self) -> bool:
        try:
            self._get_fast("api/system/info")
            return True
        except DaemonError:
            try:
                self._get_fast("status")
                return True
            except DaemonError:
                return False

    def system_info(self) -> dict:
        return self._get("api/system/info")

    def health(self) -> dict:
        """Snapshot de sante du daemon : version, providers actifs, torrents actifs.

        Champs verifies en live : /api/system/info -> "version",
        /api/providers -> "enabled", /api/torrents -> liste. online=False si
        le daemon ne repond pas.
        """
        try:
            info = self._get_fast("api/system/info")
            providers = self.list_providers(fast=True)
            torrents = self.status(fast=True).get("torrents", [])
        except DaemonError:
            return {"online": False, "version": "", "providers_enabled": 0,
                    "providers_total": 0, "torrents_active": 0}
        return {
            "online": True,
            "version": str(info.get("version") or ""),
            "providers_enabled": sum(1 for p in providers if p.get("enabled")),
            "providers_total": len(providers),
            "torrents_active": len(torrents) if isinstance(torrents, list) else 0,
        }

    def search_page(self, query: str, media_type: str | None = None, page: int = 1,
                    limit: int | None = None) -> MediaPage:
        """Un seul type par appel côté daemon (/api/search?type=movie|show)."""
        api_type = {"film": "movie", "serie": "show", "tv": "show", "show": "show", "movie": "movie"}.get(media_type or "movie", "movie")
        if api_type not in ("movie", "show"):
            api_type = "movie"
        params: dict[str, Any] = {"query": query, "type": api_type, "page": int(page)}
        if limit:
            params["limit"] = int(limit)
        return self._page_of(self._get("api/search", params=params))

    def search(self, query: str, media_type: str | None = None, page: int = 1) -> list[TorrentResult]:
        """Recherche TMDB (/api/search) : retourne des medias (uri vide, tmdb_id dans extra).
        `page` permet de paginer les resultats TMDB (PageParam). Sans `media_type`,
        interroge movie ET show et fusionne les résultats."""
        wanted = [media_type] if media_type else ["movie", "show"]
        mapping = {"film": "movie", "movie": "movie", "serie": "show", "tv": "show", "show": "show"}
        items: list[TorrentResult] = []
        for t in wanted:
            api_type = mapping.get(t, t)
            if api_type not in ("movie", "show"):
                continue
            items += self.search_page(query, media_type=api_type, page=page).items
        return items

    def search_torrents(self, query: str, progress_cb=None, streams_cb=None, providers_cb=None) -> list[TorrentResult]:
        """Recherche brute (texte libre) sur les providers de torrents du daemon.

        Endpoint ajoute par le patch Pitare (patches/elementum/) :
        GET /api/search/torrents?query=...

        Daemon patche : reponse NDJSON streamee — events {"type":"progress",
        "done", "total", "waiting"}, puis un event {"type":"streams","streams":[...]}
        PARTIEL par provider des qu'il repond, puis l'event final
        {"type":"results","streams":[...]} avec tous les streams.
        Patch 0009 : events {"type":"provider_result","id","status","count","error"}
        (status ok/empty/timeout) par provider + {"type":"providers_summary",...}
        final -> providers_cb(evt) si fourni.
        progress_cb(done, total, waiting) et streams_cb(streams_partiels) sont
        appeles a chaque event (streams_cb recoit des TorrentResult).
        Daemon non patche (reponse JSON classique) : repli sans progression.
        """
        try:
            resp = self._session.request(
                "GET", self._url("api/search/torrents"), params={"query": query},
                timeout=180.0, stream=True,
            )
        except requests.RequestException as exc:
            raise DaemonError(f"daemon injoignable sur {self.base_url}: {exc}") from exc
        if resp.status_code >= 400:
            raise DaemonError(f"erreur daemon ({resp.status_code}) sur /api/search/torrents", status=resp.status_code)
        content_type = (getattr(resp, "headers", {}) or {}).get("Content-Type", "")
        if "x-ndjson" in content_type:
            items: list = []
            for line in resp.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(evt, dict):
                    continue
                if evt.get("type") == "progress" and progress_cb is not None:
                    progress_cb(int(evt.get("done") or 0), int(evt.get("total") or 1), list(evt.get("waiting") or []))
                elif evt.get("type") in ("provider_result", "providers_summary") and providers_cb is not None:
                    providers_cb(evt)
                elif evt.get("type") == "streams" and streams_cb is not None:
                    partial = [self._stream_to_result(s, 0, "torrent") for s in evt.get("streams") or [] if isinstance(s, dict)]
                    streams_cb(partial)
                elif evt.get("type") == "results":
                    items = evt.get("streams") or []
            return dedup_streams([self._stream_to_result(s, 0, "torrent") for s in items if isinstance(s, dict)])
        data = resp.json()
        items = data if isinstance(data, list) else data.get("streams", data.get("items", []))
        return dedup_streams([self._stream_to_result(s, 0, "torrent") for s in items if isinstance(s, dict)])

    def list_page(self, media_kind: str, list_name: str, genre: int | None = None, year: int | None = None,
                  page: int = 1, limit: int | None = None) -> MediaPage:
        """Listes TMDB paginées : /api/movies/lists/{list} ou /api/shows/lists/{list}.
        `list_name="by_genre"` filtre côté serveur (genre requis, year optionnel)."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        params: dict[str, Any] = {"page": int(page)}
        if genre:
            params["genre"] = int(genre)
        if year:
            params["year"] = int(year)
        if limit:
            params["limit"] = int(limit)
        data = self._get(f"api/{kind}/lists/{quote(str(list_name), safe='')}", params=params, timeout=60.0)
        return self._page_of(data)

    def list(self, media_kind: str, list_name: str, genre: int | None = None, year: int | None = None,
             page: int = 1, limit: int | None = None) -> list[TorrentResult]:
        """Listes TMDB : /api/movies/lists/{list} ou /api/shows/lists/{list} (voir list_page)."""
        return self.list_page(media_kind, list_name, genre=genre, year=year, page=page, limit=limit).items

    def discover_page(self, media_kind: str, params: dict, page: int = 1, limit: int = 100) -> MediaPage:
        """GET /api/{movies|shows}/discover (patch daemon 0003). Daemon non patché -> 404
        -> DaemonError(status=404), utilisé par l'UI comme signal de fallback."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        q = {str(k): str(v) for k, v in params.items() if v not in (None, "", [])}
        q["page"] = int(page)
        q["limit"] = int(limit)
        data = self._get(f"api/{kind}/discover", params=q, timeout=60.0)
        return self._page_of(data)

    def discover_params(self) -> dict:
        """GET /api/discover/params (patch daemon 0004) : {"movies": [...], "shows": [...]} des
        query params supportés par /api/{movies|shows}/discover. Un daemon sans le patch 0004
        répond 404 -> {} (le client traite with_keywords/air_date comme non supportés)."""
        try:
            data = self._get("api/discover/params", timeout=10.0)
        except DaemonError as exc:
            if getattr(exc, "status", None) == 404:
                return {}
            raise
        return data if isinstance(data, dict) else {}

    def show(self, tmdb_id: int, lang: str | None = None) -> dict:
        """Fiche serie : GET /api/shows/{id} (details + resume des saisons).
        `lang` force la langue TMDB de la fiche (ex. "en" pour le titre anglais,
        que les trackers indexent) et surcharge le lang global du client."""
        params = {"lang": lang} if lang else None
        return self._get(f"api/shows/{int(tmdb_id)}", params=params, timeout=60.0)

    def season(self, tmdb_id: int, season_number: int) -> dict:
        """Saison avec ses episodes : GET /api/shows/{id}/seasons/{s}."""
        return self._get(f"api/shows/{int(tmdb_id)}/seasons/{int(season_number)}", timeout=60.0)

    def movie(self, tmdb_id: int, lang: str | None = None) -> dict:
        """Fiche film : GET /api/movies/{id} (details + cast/crew/videos/images comme les shows).
        `lang` force la langue TMDB de la fiche (ex. "en" pour le titre anglais,
        que les trackers indexent) et surcharge le lang global du client."""
        params = {"lang": lang} if lang else None
        return self._get(f"api/movies/{int(tmdb_id)}", params=params, timeout=60.0)

    def person(self, tmdb_id: int) -> dict:
        """Fiche personne (acteur/réalisateur) : GET /api/people/{id}."""
        return self._get(f"api/people/{int(tmdb_id)}", timeout=60.0)

    def person_credits(self, tmdb_id: int) -> dict:
        """Filmographie : GET /api/people/{id}/credits -> {"movies": [MediaItem...], "shows": [...]}."""
        return self._get(f"api/people/{int(tmdb_id)}/credits", timeout=60.0)

    def genres(self, media_kind: str) -> list[dict]:
        """Genres TMDB localises (param lang) : /api/movies/genres ou /api/shows/genres."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        data = self._get(f"api/{kind}/genres", timeout=30.0)
        return [g for g in data if isinstance(g, dict)] if isinstance(data, list) else []

    def trakt_page(self, media_kind: str, chart: str, page: int = 1, limit: int | None = None) -> MediaPage:
        """Chart Trakt public paginé : /api/trakt/{movies|shows}/lists/{chart} -> MediaItemPage."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        params: dict[str, Any] = {"page": int(page)}
        if limit:
            params["limit"] = int(limit)
        data = self._get(f"api/trakt/{kind}/lists/{quote(str(chart), safe='')}",
                         params=params, timeout=60.0)
        return self._page_of(data)

    def trakt(self, media_kind: str, chart: str, page: int = 1) -> list[TorrentResult]:
        """Chart Trakt public (sans compte) : voir trakt_page (pagination conservée)."""
        return self.trakt_page(media_kind, chart, page=page).items

    def library_list(self, media_kind: str, page: int = 1) -> list[TorrentResult]:
        """Bibliothèque Elementum : /api/library/movies ou /api/library/shows."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        data = self._get(f"api/library/{kind}", params={"page": int(page)}, timeout=60.0)
        items = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise DaemonError(f"format de reponse inattendu pour library/{kind}")
        return [self._media_to_result(i) for i in items if isinstance(i, dict)]

    def library_add(self, media_kind: str, tmdb_id: int) -> None:
        """Ajoute un film/serie a la bibliothèque Elementum : POST /api/library/{kind}/{id} (204)."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        self._post(f"api/library/{kind}/{int(tmdb_id)}")

    def library_remove(self, media_kind: str, tmdb_id: int) -> None:
        """Retire un film/serie de la bibliothèque Elementum : DELETE /api/library/{kind}/{id} (204)."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        self._delete(f"api/library/{kind}/{int(tmdb_id)}")

    def mark_watched(self, kind: str, tmdb_id: int, season: int | None = None, episode: int | None = None) -> None:
        """POST /api/watched/{movie|show|season|episode} — 'season' exige season, 'episode' exige season+episode."""
        payload: dict[str, Any] = {"tmdb_id": int(tmdb_id)}
        if season is not None:
            payload["season"] = int(season)
        if episode is not None:
            payload["episode"] = int(episode)
        self._post(f"api/watched/{quote(str(kind), safe='')}", payload=payload)

    def mark_unwatched(self, kind: str, tmdb_id: int, season: int | None = None, episode: int | None = None) -> None:
        """DELETE /api/watched/{kind} avec le meme body que mark_watched."""
        payload: dict[str, Any] = {"tmdb_id": int(tmdb_id)}
        if season is not None:
            payload["season"] = int(season)
        if episode is not None:
            payload["episode"] = int(episode)
        self._request("DELETE", f"api/watched/{quote(str(kind), safe='')}", payload=payload)

    def next_up(self, page: int = 1) -> list[dict]:
        """GET /api/tracker/shows/progress — 'next up' par série. DaemonError(409) sans tracker."""
        data = self._get("api/tracker/shows/progress", params={"page": int(page)}, timeout=60.0)
        items = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
        return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []

    def streams(
        self,
        tmdb_id: int,
        media_type: str = "movie",
        season: int | None = None,
        episode: int | None = None,
        title: str = "",
        last_season: int | None = None,
        season_episode_count: int | None = None,
    ) -> list[TorrentResult]:
        """Streams (torrents) d'un media via /api/movies/{id}/streams ou /api/shows/.../streams.

        `title` (titre du film / de la serie) sert au tri de pertinence : les
        torrents correspondant au media ouvert passent en premier.
        """
        if media_type in ("show", "serie", "tv", "episode") or (season is not None and episode is not None):
            if season is None or episode is None:
                raise DaemonError("saison et episode requis pour les series")
            path = f"api/shows/{tmdb_id}/seasons/{int(season)}/episodes/{int(episode)}/streams"
            kind = "episode"
        else:
            path = f"api/movies/{int(tmdb_id)}/streams"
            kind = "movie"
        # Burst agrege des dizaines de providers : la reponse peut depasser
        # largement 30 s (mesure : ~31 s pour un film populaire).
        data = self._get(path, timeout=180.0)
        items = data if isinstance(data, list) else data.get("streams", data.get("results", []))
        if not isinstance(items, list):
            raise DaemonError(f"format de reponse {path} inattendu")
        results = [self._stream_to_result(s, tmdb_id, kind) for s in items if isinstance(s, dict)]
        results = dedup_streams(results)
        if kind == "episode" and season is not None and episode is not None:
            results = _sort_episode_streams(results, int(season), int(episode), title,
                                            last_season=last_season, season_episode_count=season_episode_count)
        elif kind == "movie" and title:
            results = _sort_movie_streams(results, title)
        return results

    def streams_progressive(
        self,
        tmdb_id: int,
        media_type: str = "movie",
        season: int | None = None,
        episode: int | None = None,
        title: str = "",
        progress_cb=None,
        streams_cb=None,
        providers_cb=None,
        last_season: int | None = None,
        season_episode_count: int | None = None,
    ) -> list[TorrentResult]:
        """Streams d'un media via la recherche brute NDJSON (patch daemon) : les
        resultats arrivent provider par provider, dedupliques et tries a chaque
        event, et sont pousses via streams_cb(liste_courante). Retourne la liste
        finale. Query construite depuis le titre : episode -> 'titre SxxEyy' ;
        film -> délègue à search_movies_progressive (multi-query titre+année/alternatifs
        + route native /api/movies/{id}/streams par imdb, fusion dedup + tri)."""
        if media_type in ("show", "serie", "tv", "episode") or (season is not None and episode is not None):
            if season is None or episode is None:
                raise DaemonError("saison et episode requis pour les series")
            query = f"{title} S{int(season):02d}E{int(episode):02d}".strip()
            kind = "episode"
        else:
            # film : multi-query + route native (titres alternatifs lus dans la fiche TMDB)
            if not title:
                return []
            return self.search_movies_progressive(tmdb_id, title, progress_cb=progress_cb,
                                                  streams_cb=streams_cb, providers_cb=providers_cb)
        if not query:
            return []
        seen: list = []

        def _sort(current: list) -> list:
            current = dedup_streams(current)
            if kind == "episode":
                return _sort_episode_streams(current, int(season), int(episode), title,
                                             last_season=last_season, season_episode_count=season_episode_count)
            if title:
                return _sort_movie_streams(current, title)
            return current

        def on_partial(partial: list) -> None:
            seen.extend(partial)
            if streams_cb is not None:
                streams_cb(_sort(list(seen)))

        results = self.search_torrents(query, progress_cb=progress_cb, streams_cb=on_partial if streams_cb else None,
                                       providers_cb=providers_cb)
        return _sort(results)

    def streams_progressive_multi(self, title: str, season: int, episode: int,
                                    alt_titles: list[str] | None = None,
                                    absolute: int | None = None,
                                    progress_cb=None, streams_cb=None,
                                    cancel_event: "threading.Event | None" = None,
                                    last_season: int | None = None,
                                    season_episode_count: int | None = None,
                                    anime: bool = False,
                                    providers_cb=None) -> list[TorrentResult]:
        """Lance build_episode_queries(...) en parallèle (un thread par query),
        merge au fur et à mesure via streams_cb, dedup + tri épisode au final.
        anime=True : variantes en numérotation absolue pour tous les titres.
        La query SxxEyy est toujours incluse (première).

        cancel_event : si posé, aucun streams_cb n'est émis après annulation et
        les threads sont rejoints sans timeout (ils ont leur propre timeout HTTP),
        pour ne jamais émettre sur un QThread terminé côté UI."""
        from ..episode_queries import build_episode_queries

        def _cancelled() -> bool:
            return cancel_event is not None and cancel_event.is_set()

        queries = build_episode_queries(title, season, episode, alt_titles=alt_titles, absolute=absolute,
                                        anime=anime)
        if not queries:
            return []
        lock = threading.Lock()
        seen: list = []
        errors: list[str] = []
        answered = 0  # queries ayant répondu (même vide) : une query qui plante ne fait pas échouer les autres

        def _sort_current() -> list:
            return _sort_episode_streams(dedup_streams(list(seen)), int(season), int(episode), title,
                                           absolute=absolute, last_season=last_season,
                                           season_episode_count=season_episode_count,
                                           alt_titles=alt_titles)

        def _emit() -> None:
            """Accumule + émet l'état courant (dedup + filtre + tri) via streams_cb."""
            if streams_cb is not None and not _cancelled():
                streams_cb(_sort_current())

        def _run(q: str) -> None:
            nonlocal answered
            # streams_cb en local : search_torrents émet les partiels NDJSON provider
            # par provider -> l'UI les recoit au fur et a mesure, pas qu'à la fin
            def _on_partial(partial: list) -> None:
                with lock:
                    if _cancelled():
                        return
                    seen.extend(partial)
                    _emit()
            try:
                res = self.search_torrents(q, streams_cb=_on_partial if streams_cb is not None else None,
                                            providers_cb=providers_cb)
            except Exception as exc:  # DaemonError ou autre : cette query échoue, les autres continuent
                with lock:
                    errors.append(str(exc))
                return
            with lock:
                if _cancelled():
                    return  # ne rien émettre ni accumuler après annulation
                answered += 1
                seen.extend(res)
                _emit()

        threads = [threading.Thread(target=_run, args=(q,), daemon=True) for q in queries]
        for t in threads:
            t.start()
        for t in threads:
            t.join()  # sans timeout : search_torrents a son propre timeout (180 s)
        if answered == 0 and errors:
            raise DaemonError(errors[0])  # aucune query n'a répondu
        return _sort_current()

    def search_movies_progressive(self, tmdb_id: int, title: str, year=None,
                                  extra: dict | None = None,
                                  progress_cb=None, streams_cb=None,
                                  cancel_event: "threading.Event | None" = None,
                                  providers_cb=None) -> list[TorrentResult]:
        """Streams d'un film depuis la fiche : multi-query raw (build_movie_queries :
        titre+année, variante ascii, titres alternatifs original/EN lus dans la fiche
        TMDB) EN PARALLÈLE de la route native /api/movies/{id}/streams (Burst par imdb —
        trouve les films que la recherche texte rate, ex. « Operation Kabul »), fusion
        dedup + tri de pertinence (_sort_movie_streams multi-titres + bonus année), émis
        au fur et à mesure via streams_cb.

        cancel_event : si posé, aucun streams_cb n'est émis après annulation et les
        threads sont rejoints sans timeout (ils ont leur propre timeout HTTP)."""
        from ..search_queries import build_movie_queries
        from ..episode_queries import alt_titles_for

        def _cancelled() -> bool:
            return cancel_event is not None and cancel_event.is_set()

        alt = alt_titles_for(title, extra or {})
        if tmdb_id:
            for lang in (None, "en"):
                try:
                    detail = self.movie(tmdb_id, lang=lang)
                except Exception:  # fiche détail best-effort : la recherche continue sans
                    continue
                if not isinstance(detail, dict):
                    continue
                if lang is None and year is None:
                    year = detail.get("year") or detail.get("release_date")
                alt += alt_titles_for(title, detail)
                if lang == "en" and detail.get("title"):
                    alt += alt_titles_for(title, {"title_english": detail["title"]})
        queries = build_movie_queries(title, year, alt_titles=alt)
        lock = threading.Lock()
        seen: list = []
        errors: list[str] = []
        answered = 0
        total = len(queries) + (1 if tmdb_id else 0)  # +1 pour la route native

        def _sort_current() -> list:
            return _sort_movie_streams(dedup_streams(list(seen)), title, alt_titles=alt, year=year)

        def _emit() -> None:
            if streams_cb is not None and not _cancelled():
                streams_cb(_sort_current())

        def _progress() -> None:
            if progress_cb is not None and not _cancelled():
                progress_cb(answered, total, [])

        def _run_query(q: str) -> None:
            nonlocal answered
            def _on_partial(partial: list) -> None:
                with lock:
                    if _cancelled():
                        return
                    seen.extend(partial)
                    _emit()
            try:
                res = self.search_torrents(q, streams_cb=_on_partial if streams_cb is not None else None,
                                            providers_cb=providers_cb)
            except Exception as exc:  # cette query échoue, les autres continuent
                with lock:
                    errors.append(str(exc))
                return
            with lock:
                if _cancelled():
                    return
                answered += 1
                seen.extend(res)
                _emit()
                _progress()

        def _run_native() -> None:
            nonlocal answered
            try:
                res = self.streams(tmdb_id, "movie", title=title)
            except Exception as exc:
                with lock:
                    errors.append(str(exc))
                return
            with lock:
                if _cancelled():
                    return
                answered += 1
                seen.extend(res)
                _emit()
                _progress()

        threads = [threading.Thread(target=_run_query, args=(q,), daemon=True) for q in queries]
        if tmdb_id:
            threads.append(threading.Thread(target=_run_native, daemon=True))
        for t in threads:
            t.start()
        for t in threads:
            t.join()  # sans timeout : search_torrents a son propre timeout (180 s)
        if answered == 0 and errors:
            raise DaemonError(errors[0])  # aucune source n'a répondu
        return _sort_current()

    def _resolve_uri(self, uri: str, info_hash: str = "", title: str = "") -> str:
        """URI prete pour POST /api/playback : magnet avec un btih valide exigé.

        - magnet deja valide -> tel quel
        - btih 40 hex connu (info_hash / uri) -> magnet reconstruit
        - sinon, page HTML (Burst, ex. bitsearch.to avec headers |Key=Value) :
          on la telecharge et on extrait le magnet embarque.
        """
        m = to_magnet_uri(uri, info_hash, title)
        if m.startswith("magnet:"):
            return m
        if m.startswith(("http://", "https://")):
            parts = m.split("|")
            url, headers = parts[0].split("#")[0], {}
            for p in parts[1:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    headers[k] = v
            try:
                text = _fetch_provider_page(self._session, url, headers)
                if text:
                    found = _extract_magnet(text)
                    if found:
                        return found
            except requests.RequestException:
                pass
        return m

    def play(
        self,
        uri: str,
        tmdb_id: int,
        media_type: str = "movie",
        season: int | None = None,
        episode: int | None = None,
        file_index: int | None = None,
        wait_seconds: float = 180.0,
        info_hash: str = "",
        progress_cb=None,
        start_percent: float | None = None,
    ) -> dict:
        """POST /api/playback puis poll GET /api/playback/{id} jusqu'a ready (stream_url dispo).

        Retourne la session. Si state == 'choosing_file' et aucun file_index fourni,
        la session est retournee telle quelle (files dedans) pour choix par le client.

        `progress_cb(session_dict)` est appele a chaque poll avec l'etat courant
        (buffer_progress, download_rate, peers, seeds) pour alimenter un indicateur.

        Sans tmdb_id (torrent brut, recherche providers), un id bidon xxhash64(uri)
        est envoye : /api/playback exige tmdb_id >= 1 (sert de cle de cache, comme
        la route Kodi /search qui utilise xxhash(query)).
        """
        if int(tmdb_id) < 1:
            # xxhash64 rend un uint64 : borner a 63 bits, sinon > int64 max et
            # /api/playback repond 400 "cannot unmarshal ... into int".
            tmdb_id = (_xxh64(uri.encode("utf-8")) & 0x7FFFFFFFFFFFFFFF) or 1
        payload: dict[str, Any] = {"uri": self._resolve_uri(uri, info_hash), "type": "episode" if media_type == "episode" else "movie", "tmdb_id": int(tmdb_id)}
        if media_type == "episode":
            payload["season"] = int(season or 0)
            payload["episode"] = int(episode or 1)
        if file_index is not None:
            payload["file_index"] = int(file_index)
        if start_percent is not None and start_percent > 0:
            payload["start_percent"] = float(start_percent)
        session = self._post("api/playback", payload)
        if not isinstance(session, dict) or not session.get("id"):
            raise DaemonError("le daemon n'a pas renvoye de session de lecture")
        if session.get("state") == "choosing_file":
            if file_index is None:
                return session
            session = self._post("api/playback", payload)
        sid = session.get("id")
        log.info("play: session %s creee (state=%s) uri=%.90s file_index=%s tmdb_id=%s",
                 sid, session.get("state"), uri, file_index, tmdb_id)
        if session.get("state") == "ready" and session.get("stream_url"):
            return session
        if progress_cb is not None:
            try:
                progress_cb(session)
            except Exception:
                pass
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            session = self._get(f"api/playback/{sid}")
            if progress_cb is not None:
                try:
                    progress_cb(session)
                except Exception:
                    pass
            state = session.get("state")
            log.debug("play: poll %s state=%s buffer=%.0f%% peers=%s seeds=%s rate=%s",
                      sid, state, float(session.get("buffer_progress") or 0),
                      session.get("peers"), session.get("seeds"), session.get("download_rate"))
            if state == "choosing_file" and file_index is None:
                return session
            if state == "ready" and session.get("stream_url"):
                return session
            if state in ("error", "stopped"):
                err = session.get("error") or {}
                msg = err.get("message") if isinstance(err, dict) else str(err)
                log.warning("play: session %s en etat %s: %s", sid, state, msg or state)
                raise DaemonError(f"lecture echouee: {msg or state}")
            time.sleep(1.0)
        log.warning("play: delai d'attente depasse pour %s (dernier etat: state=%s buffer=%.0f%% peers=%s seeds=%s)",
                    sid, session.get("state"), float(session.get("buffer_progress") or 0),
                    session.get("peers"), session.get("seeds"))
        raise DaemonError("delai d'attente du flux depasse")

    def playback_status(self, session_id: str, fast: bool = False) -> dict:
        if fast:
            return self._get_fast(f"api/playback/{quote(str(session_id), safe='')}")
        return self._get(f"api/playback/{quote(str(session_id), safe='')}")

    def stop_playback(self, session_id: str) -> None:
        log.info("stop_playback: DELETE api/playback/%s", session_id)
        self._delete(f"api/playback/{quote(str(session_id), safe='')}")

    def status(self, fast: bool = False) -> dict:
        """Torrents actifs (/api/torrents), presente comme {'torrents': [...]} pour les vues."""
        data = self._get_fast("api/torrents") if fast else self._get("api/torrents")
        torrents = data if isinstance(data, list) else data.get("torrents", [])
        return {"torrents": torrents}

    def control_torrent(self, action: str, info_hash: str) -> dict:
        h = quote(str(info_hash), safe="")
        if action == "pause":
            return self._post(f"api/torrents/{h}/pause")
        if action == "resume":
            return self._post(f"api/torrents/{h}/resume")
        if action == "delete":
            log.info("control_torrent: DELETE api/torrents/%s (delete_files=true)", info_hash)
            return self._delete(f"api/torrents/{h}", params={"delete_files": "true"})
        raise DaemonError(f"action inconnue: {action}")

    def list_providers(self, fast: bool = False) -> list[dict]:
        data = self._get_fast("api/providers") if fast else self._get("api/providers")
        items = data if isinstance(data, list) else data.get("providers", [])
        return [p for p in items if isinstance(p, dict)]

    def enable_provider(self, provider_id: str) -> dict:
        return self.set_provider_enabled(provider_id, True)

    def set_provider_enabled(self, provider_id: str, enabled: bool) -> dict:
        return self._put(f"api/providers/{quote(str(provider_id), safe='')}", {"enabled": bool(enabled)})

    @staticmethod
    def _page_of(data: Any) -> MediaPage:
        """Mappe une réponse paginée du daemon ({items|results, page, limit, total_pages,
        total_results}) en MediaPage. Clés absentes -> page=1, limit/totals=len(items)."""
        raw = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
        if not isinstance(raw, list):
            raw = []
        items = [ElementumClient._media_to_result(i) for i in raw if isinstance(i, dict)]
        if isinstance(data, dict):
            page = int(data.get("page") or 1)
            limit = int(data.get("limit") or len(items))
            total_pages = int(data.get("total_pages") or len(items))
            total_results = int(data.get("total_results") or len(items))
        else:
            page, limit = 1, len(items)
            total_pages = total_results = len(items)
        return MediaPage(items=items, page=page, limit=limit, total_pages=total_pages, total_results=total_results)

    @staticmethod
    def _media_to_result(item: dict) -> TorrentResult:
        return TorrentResult(
            title=str(item.get("title") or item.get("name") or ""),
            uri="",
            media_type=str(item.get("type") or ""),
            extra=dict(item),
        )

    @staticmethod
    def _stream_to_result(stream: dict, tmdb_id: int, kind: str) -> TorrentResult:
        title = str(stream.get("name") or stream.get("title") or "")
        uri = to_magnet_uri(
            str(stream.get("uri") or ""),
            info_hash=str(stream.get("info_hash") or ""),
            title=title,
        )
        return TorrentResult(
            title=title,
            uri=uri,
            quality=str(stream.get("resolution") or ""),
            size=int(stream.get("size_bytes") or 0),
            seeders=int(stream.get("seeds") or 0),
            source=str(stream.get("provider") or ""),
            media_type=kind,
            extra={**stream, "tmdb_id": tmdb_id},
        )
