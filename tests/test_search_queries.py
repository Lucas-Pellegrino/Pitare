"""Tests de construction des queries de recherche de FILMS (titre + année + alternatifs + ascii)."""

from pitare.search_queries import build_movie_queries, fold_ascii


def test_fold_ascii_strips_accents():
    assert fold_ascii("Opération Apagan, exfiltrer Kaboul!") == "operation apagan exfiltrer kaboul"
    assert fold_ascii("Sárkányok Kabul felett") == "sarkanyok kabul felett"
    assert fold_ascii("Dune: Part Two") == "dune part two"
    assert fold_ascii("") == ""


def test_year_first_then_bare_title():
    qs = build_movie_queries("Dune", 2021)
    assert qs[0] == "Dune 2021"
    assert "Dune" in qs


def test_alt_titles_with_year_then_bare():
    qs = build_movie_queries("Opération Apagan, exfiltrer Kaboul", 2024,
                             alt_titles=["Operation Apagan"])
    assert qs[0] == "Opération Apagan, exfiltrer Kaboul 2024"
    assert "Operation Apagan 2024" in qs
    assert "Operation Apagan" in qs


def test_ascii_variant_of_primary_added_when_different():
    qs = build_movie_queries("Opération Kaboul", 2024)
    assert "Operation Kaboul 2024" in qs  # variante sans accents du titre principal
    assert qs[0] == "Opération Kaboul 2024"  # le titre original reste en premier


def test_no_duplicates_and_primary_excluded_from_alt():
    qs = build_movie_queries("Dune", 2021, alt_titles=["Dune", "Dune: Part Two"])
    assert len(qs) == len(set(qs))
    assert qs.count("Dune 2021") == 1
    assert "Dune: Part Two 2021" in qs


def test_no_year_no_year_queries():
    qs = build_movie_queries("Dune", None, alt_titles=["Dune EN"])
    assert all(" 20" not in q for q in qs)
    assert qs[0] == "Dune"
    assert "Dune EN" in qs


def test_empty_title_returns_empty():
    assert build_movie_queries("", 2024) == []
    assert build_movie_queries("   ") == []
