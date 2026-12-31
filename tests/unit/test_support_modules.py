"""The small support modules: secret key names, atomic writes, HAR run folders and the base class."""

import json
import os
import sys
from pathlib import Path

import pytest

from rf_httpx import _har_lifecycle as lifecycle
from rf_httpx._base import BaseLibrary
from rf_httpx._fsio import atomic_write, write_text, write_with
from rf_httpx._keys import REDACTED, is_secret_field, is_secret_key, mask
from rf_httpx.httpy import HTTPX

# ── secret key names ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "name",
    [
        "password",
        "Password",
        "x-api-key",
        "api_key",
        "accessToken",
        "client_secret",
        "Authorization",
    ],
)
def test_core_secret_names_are_secret_without_the_extended_list(name):
    assert is_secret_key(name)


@pytest.mark.parametrize("name", ["name", "id", "page", "email", "status"])
def test_ordinary_names_are_not_secret(name):
    assert not is_secret_key(name, extended=True)


@pytest.mark.parametrize("name", ["sessionid", "X-CSRF-Token", "private_key", "pin", "cvv", "card"])
def test_the_extended_list_adds_session_csrf_and_short_whole_words(name):
    assert is_secret_key(name, extended=True)


@pytest.mark.parametrize("name", ["pin", "card", "otp"])
def test_short_words_are_secret_only_when_extended(name):
    assert not is_secret_key(name)


def test_a_short_word_inside_another_word_is_not_secret():
    assert not is_secret_key("shipping", extended=True)
    assert not is_secret_key("discard", extended=True)


@pytest.mark.parametrize("label", ["Password", "Confirm password", "Card number", "CVV"])
def test_secret_form_field_labels_are_recognised(label):
    assert is_secret_field(label)


def test_a_plain_form_field_label_is_not_secret():
    assert not is_secret_field("First name")


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
        ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
        ("password=hunter2&name=ann", "hunter2"),
        ('{"api_key": "k-123456"}', "k-123456"),
        ("https://user:s3cret@example.test/x", "s3cret"),
        ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJl", "c2lnbmF0dXJl"),
    ],
)
def test_mask_hides_credentials_in_free_text(text, hidden):
    assert hidden not in mask(text)
    assert REDACTED in mask(text)


def test_mask_leaves_text_without_credentials_alone():
    assert mask("GET /users?page=2 returned 200") == "GET /users?page=2 returned 200"


def test_mask_can_keep_the_quotes_around_a_quoted_value():
    masked = mask('{"password": "hunter2"}', keep_quotes=True)
    assert "hunter2" not in masked
    assert f'"{REDACTED}"' in masked


# ── atomic writes ────────────────────────────────────────────────────────────


def test_write_text_creates_parent_folders_and_the_file(tmp_path):
    target = tmp_path / "a" / "b" / "out.txt"
    write_text(target, "hello")
    assert target.read_text(encoding="utf-8") == "hello"


def test_a_failed_write_leaves_the_existing_file_untouched_and_no_temp_file(tmp_path):
    target = tmp_path / "out.txt"
    target.write_text("original", encoding="utf-8")

    def explode(handle):
        handle.write("partial")
        raise RuntimeError("disk full")

    with pytest.raises(RuntimeError):
        write_with(target, explode)
    assert target.read_text(encoding="utf-8") == "original"
    assert [p.name for p in tmp_path.iterdir()] == ["out.txt"]


def test_a_binary_write_keeps_the_bytes(tmp_path):
    target = tmp_path / "blob.bin"
    with atomic_write(target, mode="wb", encoding=None) as handle:
        handle.write(b"\x00\xff\x10")
    assert target.read_bytes() == b"\x00\xff\x10"


def test_fsync_writes_are_supported(tmp_path):
    target = tmp_path / "durable.txt"
    with atomic_write(target, fsync=True) as handle:
        handle.write("x")
    assert target.read_text(encoding="utf-8") == "x"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_keep_mode_copies_the_permissions_of_an_existing_file(tmp_path):
    target = tmp_path / "script.sh"
    target.write_text("old", encoding="utf-8")
    target.chmod(0o640)
    with atomic_write(target, keep_mode=True) as handle:
        handle.write("new")
    assert target.stat().st_mode & 0o777 == 0o640


def test_newline_translation_follows_the_argument(tmp_path):
    target = tmp_path / "lines.txt"
    write_text(target, "a\nb\n", newline="\r\n")
    assert target.read_bytes() == b"a\r\nb\r\n"


# ── HAR run folders ──────────────────────────────────────────────────────────


def test_execution_ids_are_32_hex_characters_and_unique():
    first, second = lifecycle.new_execution_id(), lifecycle.new_execution_id()
    assert first != second
    assert lifecycle.valid_execution_id(first)


@pytest.mark.parametrize("value", ["", "abc", "../" + "a" * 29, "G" * 32, "A" * 32, "a" * 33])
def test_a_malformed_execution_id_is_rejected(value, tmp_path):
    assert not lifecycle.valid_execution_id(value)
    with pytest.raises(ValueError, match="Invalid HAR execution identifier"):
        lifecycle.owned_directory(tmp_path, value)


def test_an_owned_directory_gets_one_marker_and_keeps_it_on_reuse(tmp_path):
    run_id = lifecycle.new_execution_id()
    first = lifecycle.owned_directory(tmp_path, run_id)
    marker = first / lifecycle.OWNER
    stamp = marker.read_text(encoding="utf-8")
    again = lifecycle.owned_directory(tmp_path, run_id)
    assert first == again
    assert marker.read_text(encoding="utf-8") == stamp
    assert json.loads(stamp)["execution_id"] == run_id


def _make_run(output_dir: Path, state="completed", report_run="r1", marker=True) -> str:
    run_id = lifecycle.new_execution_id()
    directory = lifecycle.owned_directory(output_dir, run_id)
    (directory / "x.har").write_text("{}", encoding="utf-8")
    if marker:
        (directory / lifecycle.OWNER).write_text(
            json.dumps(
                {"schema": 1, "execution_id": run_id, "state": state, "report_run": report_run}
            ),
            encoding="utf-8",
        )
    return run_id


def _finalize(output_dir, current=(), report_run="now", retained=()):
    lifecycle.finalize_hars(output_dir / "output.xml", set(current), report_run, set(retained))


def test_finalize_without_a_har_folder_does_nothing(tmp_path):
    _finalize(tmp_path)


def test_a_completed_run_outside_the_retained_history_is_removed(tmp_path):
    old = _make_run(tmp_path, report_run="old")
    _finalize(tmp_path, retained={"newer"})
    assert not (tmp_path / "har" / "runs" / old).exists()


def test_a_completed_run_inside_the_retained_history_is_kept(tmp_path):
    old = _make_run(tmp_path, report_run="old")
    _finalize(tmp_path, retained={"old"})
    assert (tmp_path / "har" / "runs" / old).exists()


def test_an_active_run_is_never_removed(tmp_path):
    active = _make_run(tmp_path, state="active", report_run="old")
    _finalize(tmp_path)
    assert (tmp_path / "har" / "runs" / active).exists()


def test_the_current_run_is_marked_completed_and_kept(tmp_path):
    current = _make_run(tmp_path, state="active")
    _finalize(tmp_path, current={current}, report_run="now")
    marker = tmp_path / "har" / "runs" / current / lifecycle.OWNER
    assert json.loads(marker.read_text(encoding="utf-8"))["state"] == "completed"


@pytest.mark.parametrize(
    "content",
    ["not json", "[]", json.dumps({"schema": 2}), json.dumps({"schema": 1, "execution_id": "x"})],
)
def test_a_marker_that_is_not_ours_protects_the_folder(tmp_path, content):
    run_id = _make_run(tmp_path, report_run="old")
    folder = tmp_path / "har" / "runs" / run_id
    (folder / lifecycle.OWNER).write_text(content, encoding="utf-8")
    _finalize(tmp_path)
    assert folder.exists()


def test_a_folder_without_a_marker_is_left_alone(tmp_path):
    run_id = _make_run(tmp_path, marker=False)
    (tmp_path / "har" / "runs" / run_id / lifecycle.OWNER).unlink()
    _finalize(tmp_path)
    assert (tmp_path / "har" / "runs" / run_id).exists()


def test_a_folder_with_an_unexpected_name_is_left_alone(tmp_path):
    runs = tmp_path / "har" / "runs"
    (runs / "mine").mkdir(parents=True)
    (runs / "mine" / "keep.har").write_text("{}", encoding="utf-8")
    _finalize(tmp_path)
    assert (runs / "mine" / "keep.har").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_symlinked_run_folder_is_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("keep", encoding="utf-8")
    runs = tmp_path / "out" / "har" / "runs"
    runs.mkdir(parents=True)
    link = runs / lifecycle.new_execution_id()
    os.symlink(outside, link, target_is_directory=True)
    (outside / lifecycle.OWNER).write_text(
        json.dumps(
            {"schema": 1, "execution_id": link.name, "state": "completed", "report_run": "o"}
        ),
        encoding="utf-8",
    )
    lifecycle.finalize_hars(tmp_path / "out" / "output.xml", set(), "now", set())
    assert (outside / "precious.txt").exists()


# ── base class ───────────────────────────────────────────────────────────────


def test_instance_returns_the_library_the_suite_imported(monkeypatch):
    marker = object()

    class FakeBuiltIn:
        def get_library_instance(self, name):
            if name == "RFHTTPX":
                return marker
            raise RuntimeError(name)

    monkeypatch.setattr("robot.libraries.BuiltIn.BuiltIn", FakeBuiltIn)
    assert HTTPX.instance() is marker


def test_instance_says_how_to_import_the_library_when_none_is_loaded(monkeypatch):
    class FakeBuiltIn:
        def get_library_instance(self, name):
            raise RuntimeError(name)

    monkeypatch.setattr("robot.libraries.BuiltIn.BuiltIn", FakeBuiltIn)
    with pytest.raises(RuntimeError, match=r"Library\s+RFHTTPX"):
        HTTPX.instance()


def test_the_base_class_is_not_a_keyword_source():
    assert BaseLibrary.ROBOT_LIBRARY_DOC_FORMAT == "MARKDOWN"
