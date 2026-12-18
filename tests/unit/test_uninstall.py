"""프로그램 지우기의 논리(프로그램 지우기 명세 3.3, 3.4, 3.10). 가짜 포트만 쓴다."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fakes.autostart import FakeAutostart
from fakes.uninstall import FakeFolderCleaner, FakeInstanceProbe, FakeProcessWaiter, FakeTrash
from fakes.vault import FakeVault

from coin_report_trader.app import uninstall as core
from coin_report_trader.core import AlertCategory
from coin_report_trader.vault import all_secret_names, webhook_secret_name


class Rig:
    def __init__(self, tmp: Path) -> None:
        self.program = tmp / "prog"
        self.program.mkdir()
        (self.program / core.APP_EXE_NAME).write_text("x")
        (self.program / core.UNINSTALL_EXE_NAME).write_text("x")
        self.data = tmp / "data"
        self.data.mkdir()
        (self.data / "app.db").write_text("x")
        self.paths = core.UninstallPaths(self.program, self.data)
        self.vault = FakeVault(dict.fromkeys(all_secret_names(), "v"))
        self.autostart = FakeAutostart(registered=f'"{self.program / core.APP_EXE_NAME}"')
        self.trash = FakeTrash()
        self.cleaner = FakeFolderCleaner()
        self.waiter = FakeProcessWaiter()
        self.probe = FakeInstanceProbe()
        self.protected = [tmp / "home"]

    def run(self, **kw: object) -> core.UninstallResult:
        args: dict[str, object] = {
            "vault": self.vault,
            "autostart": self.autostart,
            "trash": self.trash,
            "cleaner": self.cleaner,
            "waiter": self.waiter,
            "probe": self.probe,
            "paths": self.paths,
            "protected": self.protected,
            "frozen": True,
            "delete_data": False,
            "sleep": lambda _s: None,
        }
        args.update(kw)
        return core.run(**args)  # type: ignore[arg-type]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def status(result: core.UninstallResult) -> dict[str, str]:
    return {step.item: step.status for step in result.steps}


def test_secret_names_cover_keys_and_every_webhook_category() -> None:
    names = all_secret_names()
    assert len(names) == 8
    assert {webhook_secret_name(c) for c in AlertCategory} <= set(names)
    assert len(set(names)) == len(names)


def test_everything_is_removed_and_data_is_kept_by_default(rig: Rig) -> None:
    result = rig.run()
    assert status(result) == {
        "vault": "removed",
        "autostart": "removed",
        "data": "kept",
        "program": "removed",
    }
    assert rig.vault.values == {}
    assert rig.autostart.registered is None
    assert rig.trash.trashed == []
    assert rig.cleaner.scheduled == [rig.program]


def test_data_goes_to_the_trash_when_chosen(rig: Rig) -> None:
    result = rig.run(delete_data=True)
    assert status(result)["data"] == "removed"
    assert rig.trash.trashed == [rig.data]


def test_trash_failure_leaves_data_and_still_removes_the_program(rig: Rig) -> None:
    rig.trash.error = OSError("busy")
    result = rig.run(delete_data=True)
    assert status(result)["data"] == "failed"
    assert status(result)["program"] == "removed"


def test_a_vault_failure_does_not_stop_the_next_steps(rig: Rig) -> None:
    rig.vault.fail_delete(times=None)
    result = rig.run()
    assert status(result)["vault"] == "failed"
    assert status(result)["autostart"] == "removed"
    assert status(result)["program"] == "removed"


def test_autostart_pointing_elsewhere_is_kept(rig: Rig, tmp_path: Path) -> None:
    rig.autostart.registered = f'"{tmp_path / "other" / core.APP_EXE_NAME}"'
    result = rig.run()
    assert status(result)["autostart"] == "kept"
    assert rig.autostart.deletes == 0
    assert rig.autostart.registered is not None


def test_autostart_delete_error_is_a_failure(rig: Rig) -> None:
    rig.autostart.delete_error = OSError("denied")
    assert status(rig.run())["autostart"] == "failed"


def test_missing_autostart_value_counts_as_done(rig: Rig) -> None:
    rig.autostart.registered = None
    assert status(rig.run())["autostart"] == "removed"


@pytest.mark.parametrize(
    "setup",
    [
        lambda r: (r.program / core.UNINSTALL_EXE_NAME).unlink(),
        lambda r: (r.program / ".git").mkdir(),
    ],
)
def test_unsafe_program_folders_are_not_removed(rig: Rig, setup: Callable[[Rig], None]) -> None:
    setup(rig)
    result = rig.run()
    assert status(result)["program"] == "failed"
    assert rig.cleaner.scheduled == []


def test_a_data_folder_inside_the_program_folder_blocks_the_removal(rig: Rig) -> None:
    inner = rig.program / "data"
    inner.mkdir()
    rig.paths = core.UninstallPaths(rig.program, inner)
    assert status(rig.run())["program"] == "failed"
    assert rig.cleaner.scheduled == []


def test_protected_folders_and_the_data_folder_are_refused(rig: Rig, tmp_path: Path) -> None:
    for folder in (tmp_path / "home", rig.data):
        (folder).mkdir(exist_ok=True)
        (folder / core.APP_EXE_NAME).write_text("x")
        (folder / core.UNINSTALL_EXE_NAME).write_text("x")
        paths = core.UninstallPaths(folder, rig.data)
        assert core.check_program_folder(paths, rig.protected, frozen=True) is not None


def test_not_frozen_never_removes_the_program(rig: Rig) -> None:
    assert status(rig.run(frozen=False))["program"] == "failed"
    assert rig.cleaner.scheduled == []


def test_cleaner_failure_is_reported(rig: Rig) -> None:
    rig.cleaner.error = OSError("no")
    assert status(rig.run())["program"] == "failed"


def test_a_running_app_stops_everything_when_started_directly(rig: Rig) -> None:
    rig.probe = FakeInstanceProbe((True,))
    result = rig.run()
    assert not result.started
    assert rig.vault.values != {}
    assert rig.cleaner.scheduled == []


def test_wait_pid_waits_then_works(rig: Rig) -> None:
    rig.probe = FakeInstanceProbe((True, True, False))
    result = rig.run(wait_pid=77)
    assert rig.waiter.waited == [(77, core.WAIT_SECONDS)]
    assert result.started
    assert status(result)["program"] == "removed"


def test_wait_pid_times_out_when_the_process_does_not_exit(rig: Rig) -> None:
    rig.waiter.exits = False
    result = rig.run(wait_pid=77)
    assert not result.started
    assert rig.vault.values != {}


def test_wait_pid_times_out_when_the_lock_stays(rig: Rig) -> None:
    rig.probe = FakeInstanceProbe((True,))
    ticks = iter(range(0, 1000, 10))
    result = rig.run(wait_pid=77, monotonic=lambda: float(next(ticks)))
    assert not result.started


def test_plan_lists_names_and_touches_nothing(rig: Rig) -> None:
    lines = core.plan(
        autostart=rig.autostart, paths=rig.paths, protected=rig.protected, frozen=True
    )
    assert sum(line.startswith("vault: ") for line in lines) == 8
    assert "autostart: registered here" in lines
    assert "program: ok" in lines
    assert "data: present" in lines
    assert rig.vault.calls == []
    assert rig.autostart.deletes == 0


def test_no_step_text_carries_a_secret_or_user_path(rig: Rig) -> None:
    rig.vault.fail_delete(times=None)
    result = rig.run()
    for step in result.steps:
        assert step.reason != "v"
        assert str(rig.program.parent) not in step.reason


def test_a_folder_containing_a_protected_folder_is_refused(rig: Rig, tmp_path: Path) -> None:
    home = tmp_path / "up" / "home"
    home.mkdir(parents=True)
    parent = home.parent
    (parent / core.APP_EXE_NAME).write_text("x")
    (parent / core.UNINSTALL_EXE_NAME).write_text("x")
    paths = core.UninstallPaths(parent, rig.data)
    assert core.check_program_folder(paths, [home], frozen=True) == "사용자 폴더"
