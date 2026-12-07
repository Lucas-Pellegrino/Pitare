from pitare.media import video_files


def test_video_files_filters_non_video():
    files = [
        {"name": "S01E01.mkv", "size": 1},
        {"name": "notes.txt", "size": 2},
        {"name": "S01E02.MP4", "size": 3},
        {"name": "cover.jpg", "size": 4},
    ]
    names = [f["name"] for f in video_files(files)]
    assert names == ["S01E01.mkv", "S01E02.MP4"]
