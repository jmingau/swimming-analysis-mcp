import logging

import pytest

from swim_mcp.services.cloud.local import LocalStorageDriver


def make_driver(source_dir, raw_file_layer_dir, **options):
    return LocalStorageDriver(
        {
            "source_dir": str(source_dir),
            "raw_file_layer_dir": str(raw_file_layer_dir),
            **options,
        },
        logging.getLogger("test-local-storage-driver"),
    )


def test_local_driver_lists_reads_and_archives_files(tmp_path):
    source_dir = tmp_path / "incoming"
    raw_file_layer_dir = tmp_path / "raw"
    source_dir.mkdir()
    raw_file_layer_dir.mkdir()
    source_file = source_dir / "session.fit"
    source_file.write_bytes(b"fit-data")

    driver = make_driver(source_dir, raw_file_layer_dir)
    driver.authorize()
    remote_file = next(driver.list_files())[0]

    assert remote_file.name == "session.fit"
    assert driver.download_file(remote_file) == b"fit-data"

    result = driver.archive_file(remote_file, "synced")

    assert result.success
    assert not source_file.exists()
    assert (source_dir / "archive" / "synced" / "session.fit").read_bytes() == b"fit-data"


def test_local_driver_rejects_raw_layer_and_children(tmp_path):
    raw_file_layer_dir = tmp_path / "raw"
    raw_file_layer_dir.mkdir()
    nested_source_dir = raw_file_layer_dir / "incoming"
    nested_source_dir.mkdir()

    with pytest.raises(ValueError, match="raw file layer"):
        make_driver(raw_file_layer_dir, raw_file_layer_dir)
    with pytest.raises(ValueError, match="raw file layer"):
        make_driver(nested_source_dir, raw_file_layer_dir)
