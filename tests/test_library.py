from pitare.library import Library


def test_record_and_progress(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:?xt=1", "Film A", 0.42)
    assert lib.get_progress("magnet:?xt=1") == 0.42
    assert lib.history()[0]["title"] == "Film A"


def test_progress_clamped(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("u", "t", 5.0)
    assert lib.get_progress("u") == 1.0


def test_favorites(tmp_path):
    lib = Library(tmp_path / "library.json")
    assert not lib.is_favorite("u1")
    lib.add_favorite("u1", "Film")
    lib.add_favorite("u1", "Film")
    assert lib.is_favorite("u1")
    assert len(lib.favorites()) == 1
    lib.remove_favorite("u1")
    assert not lib.is_favorite("u1")


def test_watched(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.mark_watched("u")
    assert lib.is_watched("u")
    lib.mark_unwatched("u")
    assert not lib.is_watched("u")


def test_persistence(tmp_path):
    path = tmp_path / "library.json"
    lib = Library(path)
    lib.record_play("u", "Film", 0.5)
    lib2 = Library(path)
    assert lib2.get_progress("u") == 0.5


def test_record_play_extra_duration_persisted(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("u", "t", 0.5, extra={"duration": 120.0})
    assert lib.history()[0]["duration"] == 120.0
    lib2 = Library(tmp_path / "library.json")
    assert lib2.history()[0]["duration"] == 120.0
    assert lib2.get_progress("u") == 0.5
