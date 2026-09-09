from gerber_ocr.dnd import split_drop_data


def test_split_drop_data_braces_and_file_uri():
    assert split_drop_data("{/tmp/a x.csv} /tmp/b.xlsx") == ["/tmp/a x.csv", "/tmp/b.xlsx"]
    assert split_drop_data("file:///tmp/foo.xls") == ["/tmp/foo.xls"]
    assert split_drop_data("") == []


def test_split_drop_data_newlines():
    assert split_drop_data("/tmp/a.csv\n/tmp/b.xls") == ["/tmp/a.csv", "/tmp/b.xls"]
