"""Windows 앱 모드(밝게/어둡게) 읽기(판 1.3.0 명세 3.1의 B5). `AppearancePort`를 지킨다.

`HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize`의 `AppsUseLightTheme`를
읽는다(1이면 밝게, 0이면 어둡게). 읽기만 하고 쓰지 않는다. Windows가 아니거나 값이 없거나 읽지
못하면 어둡게로 본다. `winreg`는 메서드 안에서 import한다(`--self-test`의 import 점검이 Linux에서도
모든 모듈을 import한다).
"""

import sys
from typing import Final

from coin_report_trader.core import AppMode

PERSONALIZE_KEY: Final = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
VALUE_NAME: Final = "AppsUseLightTheme"
DEFAULT_MODE: Final[AppMode] = "dark"


class WindowsAppearance:
    """`AppearancePort`의 진짜."""

    def read(self) -> AppMode:
        if sys.platform != "win32":
            return DEFAULT_MODE
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY, 0, winreg.KEY_READ
            ) as key:
                value, _kind = winreg.QueryValueEx(key, VALUE_NAME)
        except Exception:  # 키나 값이 없거나 읽지 못한다: 어둡게로 본다
            return DEFAULT_MODE
        return "light" if value == 1 and not isinstance(value, bool) else DEFAULT_MODE

    def __repr__(self) -> str:
        return "WindowsAppearance()"
