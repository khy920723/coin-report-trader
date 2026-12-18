"""지우기 파일의 진입(프로그램 지우기 명세 3.7). 진짜 지우기를 부르지 않는 부분만 시험한다."""

from pathlib import Path
from typing import Any

import pytest

from coin_report_trader.app import uninstall as core
from coin_report_trader.app import uninstall_main as main_mod
from coin_report_trader.core.texts import UNINSTALL_LIVE_ON_LINE, UNINSTALL_SETTINGS_UNREAD_LINE
from coin_report_trader.storage.database import migrate, open_database


def test_parser_rejects_unknown_options() -> None:
    assert main_mod.main(["--nope"]) == 2


def test_protected_folders_include_user_dirs_and_localappdata(tmp_path: Path) -> None:
    home = tmp_path / "u"
    folders = main_mod.protected_folders({"LOCALAPPDATA": str(tmp_path / "local")}, home=home)
    assert home in folders
    assert home / "Downloads" in folders
    assert tmp_path / "local" in folders


def test_read_only_warning_without_a_database_is_none(tmp_path: Path) -> None:
    assert main_mod.read_only_warning(tmp_path / "none.db") is None


def test_read_only_warning_on_a_fresh_paper_database_is_none(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    conn = open_database(db)
    migrate(conn)
    conn.close()
    assert main_mod.read_only_warning(db) is None


def test_read_only_warning_for_live_mode(tmp_path: Path) -> None:
    from coin_report_trader.core import Mode
    from coin_report_trader.storage.settings import write_trade_mode

    db = tmp_path / "app.db"
    conn = open_database(db)
    migrate(conn)
    write_trade_mode(conn, Mode.LIVE)
    conn.close()
    assert main_mod.read_only_warning(db) == UNINSTALL_LIVE_ON_LINE


def test_read_only_warning_for_an_unreadable_database(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    db.write_text("not a database")
    assert main_mod.read_only_warning(db) == UNINSTALL_SETTINGS_UNREAD_LINE


def test_result_text_lists_removed_and_kept() -> None:
    result = core.UninstallResult(
        (
            core.UninstallStep("vault", "removed", "보관소 지움"),
            core.UninstallStep("data", "kept", "자료 그대로"),
            core.UninstallStep("program", "removed", "폴더 맡김"),
        )
    )
    text = main_mod.result_text(result, delete_data=False)
    assert "보관소 지움" in text
    assert "자료 그대로" in text
    assert "남았습니다" in text


def test_confirm_dialog_has_the_fixed_widgets(qapp: Any, tmp_path: Path) -> None:
    paths = core.UninstallPaths(tmp_path / "p", tmp_path / "d")
    plain = main_mod.build_confirm_dialog(paths, None)
    assert plain.findChild(object, "uninstallDataCheck").isChecked() is False
    assert plain.findChild(object, "uninstallLiveAck") is None
    live = main_mod.build_confirm_dialog(paths, "경고")
    ack = live.findChild(object, "uninstallLiveAck")
    assert ack is not None
    confirm = live.findChild(object, "uninstallConfirm")
    assert confirm.isEnabled() is False
    ack.setChecked(True)
    assert confirm.isEnabled() is True


def test_dry_run_prints_the_plan_and_returns_zero(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert main_mod.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert out.count("vault: ") == 8
    assert "program: refused" in out  # 개발 실행이라 프로그램 폴더는 지우지 않는다


def test_the_log_does_not_bring_back_a_missing_data_folder(tmp_path: Path) -> None:
    paths = core.UninstallPaths(tmp_path / "p", tmp_path / "gone")
    result = core.UninstallResult((core.UninstallStep("vault", "removed", "x"),))
    main_mod._write_log(paths, result, delete_data=False)
    assert not (tmp_path / "gone").exists()
