import io
import zipfile

import pytest

from app.services.dataset_validation import inspect_dataset


def test_csv_preview_reports_rows_and_duplicates():
    report = inspect_dataset(
        "urls.csv", b"url,label\nhttps://a.test,benign\nhttps://a.test,benign\n"
    )
    assert report["row_count"] == 2
    assert report["duplicate_rows"] == 1


def test_archive_traversal_is_rejected():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("../evil.csv", "x,y")
    with pytest.raises(ValueError):
        inspect_dataset("dataset.zip", stream.getvalue())


def test_archive_expansion_limit_is_configurable():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("data.csv", "x" * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match="configured limit"):
        inspect_dataset("dataset.zip", stream.getvalue(), max_archive_unpacked_mb=1)
