from gerber_ocr.dnd import split_drop_data, uris_to_paths


def test_split_drop_data_braces_and_file_uri():
    assert split_drop_data("{/tmp/a x.csv} /tmp/b.xlsx") == ["/tmp/a x.csv", "/tmp/b.xlsx"]
    assert split_drop_data("file:///tmp/foo.xls") == ["/tmp/foo.xls"]
    assert split_drop_data("") == []


def test_split_drop_data_newlines():
    assert split_drop_data("/tmp/a.csv\n/tmp/b.xls") == ["/tmp/a.csv", "/tmp/b.xls"]


def test_uris_to_paths_crlf_list():
    assert uris_to_paths("file:///tmp/a.csv\r\nfile:///tmp/b.xls\r\n") == ["/tmp/a.csv", "/tmp/b.xls"]


def test_uris_to_paths_file_list():
    paths = uris_to_paths(["file:///tmp/a.gbx"])
    assert paths[0].endswith("a.gbx")
