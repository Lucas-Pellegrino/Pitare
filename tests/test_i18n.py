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
              "Telechargements", "Parametres", "Aucun telechargement", "Saison {", "Tous les types"]
    for f in ui_dir.glob("*.py"):
        texte = f.read_text(encoding="utf-8")
        for m in motifs:
            assert m not in texte, f"chaine en dur '{m}' dans {f.name}"
    # toutes les cles utilisees existent en FR et EN
    for lang in ("fr", "en"):
        i18n.set_language(lang)
        for key in ("raw.col.title", "search.section.media", "search.section.torrents", "pager.prev", "pager.page",
                    "catalog.list.movies.popular", "filter.quality.all", "filter.sort.relevance",
                    "downloads.title", "downloads.col.eta", "sidebar.nav",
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
