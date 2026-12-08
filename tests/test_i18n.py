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
