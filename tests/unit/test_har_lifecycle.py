import json

from rf_httpx._har_lifecycle import OWNER, finalize_hars, owned_directory


def test_retention_zero_keeps_current_and_retires_previous(tmp_path):
    first_id, second_id = "1" * 32, "2" * 32
    first = owned_directory(tmp_path, first_id)
    (first / "attempt-1.har").write_text("evidence")
    finalize_hars(tmp_path / "output.xml", {first_id}, "report-1", set())
    assert first.is_dir()
    second = owned_directory(tmp_path, second_id)
    finalize_hars(tmp_path / "output.xml", {second_id}, "report-2", set())
    assert second.is_dir()
    assert not first.exists()


def test_cleanup_preserves_retained_active_and_unowned_directories(tmp_path):
    retained_id, active_id, invalid_id, current_id = (char * 32 for char in "3456")
    retained = owned_directory(tmp_path, retained_id)
    finalize_hars(tmp_path / "output.xml", {retained_id}, "report-kept", {"report-kept"})
    active = owned_directory(tmp_path, active_id)
    invalid = owned_directory(tmp_path, invalid_id)
    (invalid / OWNER).write_text(json.dumps("not an ownership manifest"))
    user_folder = tmp_path / "har" / "runs" / ("7" * 32)
    user_folder.mkdir()
    (user_folder / "my.har").write_text("manual recording")
    current = owned_directory(tmp_path, current_id)
    finalize_hars(
        tmp_path / "output.xml", {current_id}, "report-current", {"report-kept", "report-current"}
    )
    assert all(
        directory.is_dir() for directory in (retained, active, invalid, user_folder, current)
    )
