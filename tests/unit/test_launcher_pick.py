"""`packaging/launcher.py`가 실행 파일 이름으로 지우기 모드와 앱을 고른다(지우기 명세 3.7).

launcher.py를 파일 경로로 읽는다(packaging은 패키지가 아니다). 만든 exe는 시험하지 않고(Windows
검사의 몫), 고르는 함수와 `.spec`의 모양만 본다.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from coin_report_trader.__main__ import main as app_main
from coin_report_trader.app.uninstall_main import main as uninstall_main

ROOT = Path(__file__).resolve().parents[2]


def _launcher() -> ModuleType:
    path = ROOT / "packaging" / "launcher.py"
    spec = importlib.util.spec_from_file_location("launcher_under_test", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "executable",
    [r"C:\x\uninstall.exe", "/opt/app/uninstall", "uninstall.exe", "/opt/app/UNINSTALL.EXE"],
)
def test_uninstall_name_picks_the_uninstall_mode(executable: str) -> None:
    assert _launcher().pick_main(executable) is uninstall_main


@pytest.mark.parametrize(
    "executable",
    [
        r"C:\x\coin-report-trader.exe",
        "/opt/app/coin-report-trader",
        "python",
        "uninstall-old.exe",
        "my-uninstall.exe",
        "/opt/uninstall/coin-report-trader.exe",
    ],
)
def test_any_other_name_runs_the_app(executable: str) -> None:
    assert _launcher().pick_main(executable) is app_main


def test_the_spec_builds_both_exes_in_one_folder_from_one_analysis() -> None:
    text = (ROOT / "packaging" / "coin-report-trader.spec").read_text(encoding="utf-8")
    assert text.count("Analysis(") == 1
    assert text.count("COLLECT(") == 1
    assert 'EXE(pyz, a.scripts, [], name="coin-report-trader"' in text
    assert 'EXE(pyz, a.scripts, [], name="uninstall"' in text
    assert 'UNINSTALL_NAME = "uninstall"' in text
    collect = text[text.index("coll = COLLECT(") :].split(")", 1)[0]
    assert "\n    exe,\n" in collect
    assert "\n    uninstall_exe,\n" in collect
