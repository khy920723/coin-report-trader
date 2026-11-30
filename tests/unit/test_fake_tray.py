"""`tests/fakes/tray.py`의 가짜 트레이와 `tests/conftest.py`의 `setQuitOnLastWindowClosed` 되돌리기
장치(M4 명세 3.11). 값은 모두 만든 값이다."""

import threading

from fakes.tray import FakeTray

from coin_report_trader.core import TrayPort


def test_the_fake_keeps_the_port_and_starts_available_and_empty() -> None:
    fake = FakeTray()
    assert isinstance(fake, TrayPort)
    assert fake.available() is True
    assert (fake.shown, fake.tooltip, fake.tooltips) == (0, None, [])
    assert FakeTray(available=False).available() is False


def test_the_test_decides_whether_the_icon_can_be_placed() -> None:
    fake = FakeTray()
    fake.is_available = False
    assert fake.available() is False
    fake.is_available = True
    assert fake.available() is True


def test_the_icon_shows_are_counted_and_the_tooltips_are_recorded_in_order() -> None:
    fake = FakeTray()
    fake.show_icon()
    fake.show_icon()
    fake.set_tooltip("첫 글")
    fake.set_tooltip("둘째 글")
    assert fake.shown == 2
    assert fake.tooltip == "둘째 글"
    assert fake.tooltips == ["첫 글", "둘째 글"]


def test_open_and_quit_call_the_given_functions_and_the_latest_one_wins() -> None:
    fake = FakeTray()
    calls: list[str] = []
    fake.on_open(lambda: calls.append("열기"))
    fake.on_quit(lambda: calls.append("끝내기"))
    fake.open()
    fake.quit()
    fake.on_open(lambda: calls.append("다시 열기"))
    fake.open()
    assert calls == ["열기", "끝내기", "다시 열기"]


def test_open_and_quit_do_nothing_before_a_function_is_given() -> None:
    fake = FakeTray()
    fake.open()
    fake.quit()
    fake.on_open(lambda: None)
    fake.quit()  # 끝내기만 아직 없다
    assert (fake.shown, fake.tooltips) == (0, [])


def test_a_callback_can_use_the_fake_without_a_deadlock() -> None:
    fake = FakeTray()
    fake.on_open(lambda: fake.set_tooltip("열었다"))
    done = threading.Event()

    def press() -> None:
        fake.open()
        done.set()

    thread = threading.Thread(target=press)
    thread.start()
    assert done.wait(5)
    thread.join(5)
    assert fake.tooltips == ["열었다"]


# --- `setQuitOnLastWindowClosed` 되돌리기 장치(conftest의 autouse 픽스처) -------------------------
# 두 시험은 파일의 차례대로 돈다. 앞 시험이 값을 `False`로 두고 끝나면 장치가 되돌려야 뒤 시험이
# `True`를 본다.


def test_a_test_may_leave_quit_on_last_window_closed_false(qapp: object) -> None:
    from PySide6.QtWidgets import QApplication

    assert QApplication.instance() is qapp
    QApplication.setQuitOnLastWindowClosed(False)
    assert QApplication.quitOnLastWindowClosed() is False


def test_the_next_test_sees_it_restored_to_true(qapp: object) -> None:
    from PySide6.QtWidgets import QApplication

    assert QApplication.quitOnLastWindowClosed() is True
