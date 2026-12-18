from pitare import i18n


def test_default_french():
    i18n.set_language("fr")
    assert i18n.tr("nav.search") == "Recherche"


def test_english():
    i18n.set_language("en")
    assert i18n.tr("nav.search") == "Search"
    assert i18n.tr("play") == "Play"


def test_unknown_language_falls_back_to_french():
    i18n.set_language("de")
    assert i18n.tr("nav.search") == "Recherche"


def test_unknown_key_returned_as_is():
    i18n.set_language("fr")
    assert i18n.tr("no.such.key") == "no.such.key"


def test_fr_en_key_parity():
    """Toute cle FR a sa traduction EN et inversement."""
    assert set(i18n.STRINGS["fr"]) == set(i18n.STRINGS["en"])


def test_all_ui_strings_are_translated():
    """Aucune chaine FR en dur dans les widgets UI (hors tr())."""
    import pathlib
    import re

    from pitare import i18n

    ui_dir = pathlib.Path(__file__).resolve().parent.parent / "pitare" / "ui"
    motifs = ["Precedent", "Suivant", "Toutes qualites", "Pertinence", "Rafraichir",
              "Telechargements", "Parametres", "Aucun telechargement", "Saison {", "Tous les types",
              "} seeds"]  # u14 : plus de « {n} seeds » en dur (passe par tr)
    for f in ui_dir.glob("*.py"):
        texte = f.read_text(encoding="utf-8")
        for m in motifs:
            assert m not in texte, f"chaine en dur '{m}' dans {f.name}"
    # toutes les cles utilisees existent en FR et EN
    for lang in ("fr", "en"):
        i18n.set_language(lang)
        for key in ("raw.col.title", "search.section.media", "search.section.torrents", "pager.prev", "pager.page",
                    "catalog.list.movies.popular", "filter.quality.all", "filter.sort.relevance",
                    "downloads.title", "downloads.col.eta",
                    "detail.season_label", "detail.episode_label", "search.cancel"):
            assert i18n.tr(key) != key, f"cle manquante: {key} ({lang})"
    i18n.set_language("fr")


def test_tr_plural_singular_and_plural():
    from pitare.i18n import set_language, tr_plural

    set_language("fr")
    assert tr_plural("detail.seasons_count", 1) == "1 saison"
    assert tr_plural("detail.seasons_count", 2) == "2 saisons"
    set_language("en")
    assert tr_plural("detail.seasons_count", 1) == "1 season"
    assert tr_plural("detail.seasons_count", 5) == "5 seasons"
    set_language("fr")


def test_panel_streams_is_flux_in_french_streams_in_english():
    """F7 : « panel.streams » = « Flux » en fr (breadcrumb fiche detail), « Streams » en en."""
    i18n.set_language("fr")
    assert i18n.tr("panel.streams") == "Flux"
    i18n.set_language("en")
    assert i18n.tr("panel.streams") == "Streams"
    i18n.set_language("fr")


def test_no_s_suffix_plural_in_strings():
    """u14 : plus de « (s) » dans les chaînes fr/en — singulier/pluriel géré via tr_plural."""
    for lang in ("fr", "en"):
        for key, val in i18n.STRINGS[lang].items():
            assert "(s)" not in val, f"{lang}:{key} = {val!r}"


def test_count_keys_have_singular_and_plural_forms():
    """u14 : les compteurs utilisent tr_plural (formes singulier ET pluriel fr+en)."""
    from pitare.i18n import set_language, tr_plural

    set_language("fr")
    assert tr_plural("downloads.count", 1) == "1 torrent"
    assert tr_plural("downloads.count", 3) == "3 torrents"
    assert tr_plural("search.count", 1) == "1 résultat"
    assert tr_plural("search.count", 2) == "2 résultats"
    assert tr_plural("confirm.clear_queue", 1) == "Vider la file d'attente (1 élément) ?"
    assert tr_plural("confirm.clear_queue", 4) == "Vider la file d'attente (4 éléments) ?"
    set_language("en")
    assert tr_plural("downloads.count", 1) == "1 torrent"
    assert tr_plural("downloads.count", 5) == "5 torrents"
    assert tr_plural("search.count", 2) == "2 results"
    assert tr_plural("confirm.clear_queue", 2) == "Clear the queue (2 items)?"
    set_language("fr")


def test_count_filtered_plural_agrees_in_french():
    """N5 : accord séparé affiché/chargé — « 1 affiché sur 500 chargés », « 2 affichés sur 1 chargé »."""
    from pitare.i18n import set_language, tr, tr_plural

    set_language("fr")
    assert tr_plural("catalog.count.shown", 1) == "1 affiché"
    assert tr_plural("catalog.count.shown", 2) == "2 affichés"
    assert tr_plural("catalog.count.loaded", 1) == "1 chargé"
    assert tr_plural("catalog.count.loaded", 500) == "500 chargés"
    # la clé de jonction n'a plus de « (s) » : c'est juste « {shown} sur {loaded} »
    assert tr("catalog.count.filtered") == "{shown} sur {loaded}"
    txt = tr("catalog.count.filtered").format(
        shown=tr_plural("catalog.count.shown", 1),
        loaded=tr_plural("catalog.count.loaded", 500),
    )
    assert txt == "1 affiché sur 500 chargés"
    txt = tr("catalog.count.filtered").format(
        shown=tr_plural("catalog.count.shown", 2),
        loaded=tr_plural("catalog.count.loaded", 1),
    )
    assert txt == "2 affichés sur 1 chargé"

    set_language("en")
    assert tr_plural("catalog.count.shown", 1) == "1 shown"
    assert tr_plural("catalog.count.shown", 2) == "2 shown"
    assert tr_plural("catalog.count.loaded", 1) == "1 loaded"
    assert tr_plural("catalog.count.loaded", 500) == "500 loaded"
    assert tr("catalog.count.filtered") == "{shown} of {loaded}"
    txt = tr("catalog.count.filtered").format(
        shown=tr_plural("catalog.count.shown", 1),
        loaded=tr_plural("catalog.count.loaded", 500),
    )
    assert txt == "1 shown of 500 loaded"

    set_language("fr")


def test_resume_preheat_messages_exist_in_french_and_english():
    for lang in ("fr", "en"):
        i18n.set_language(lang)
        assert i18n.tr("play.preheating") != "play.preheating"
        assert i18n.tr("play.preheat_timeout") != "play.preheat_timeout"
    i18n.set_language("fr")
