"""색 토큰, 글꼴 단계, 간격과 앱 전체의 스타일시트(M1 명세 3.14.7, 화면 설계서 5-0의 20·21장)."""

import hashlib
import re
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel

from coin_report_trader.core import UiContext
from coin_report_trader.ui import create_main_window, theme
from coin_report_trader.ui.state import Tone
from coin_report_trader.ui.widgets import WARNING_COLOR, make_label

UI_DIR = Path(theme.__file__).parent

TOKENS = {
    "bg": "#0A1A14",
    "surface": "#11241C",
    "selected": "#1A3529",
    "divider": "#1F3B2F",
    "border": "#5E8574",
    "text": "#EEF5F1",
    "text-sub": "#8FAA9D",
    "text-disabled": "#56695F",
    "accent": "#1D7A4F",
    "accent-text": "#4CC98B",
    "focus": "#8EE6BA",
    "rise": "#FF6468",
    "fall": "#5C9DFF",
    "ok": "#7EE08A",
    "caution": "#EDD05A",
    "error": "#FF9548",
}


def test_the_sixteen_color_tokens_have_the_design_names_and_values():
    assert theme.COLORS == TOKENS
    assert len(theme.COLORS) == 16


def test_font_steps_and_spacing_are_the_design_values():
    assert theme.FONT_FAMILY == "Malgun Gothic"
    assert (
        theme.FONT_SCREEN_TITLE,
        theme.FONT_KEY_NUMBER,
        theme.FONT_BIG_VALUE,
        theme.FONT_GROUP_TITLE,
        theme.FONT_BODY,
        theme.FONT_SUB,
    ) == (20, 28, 20, 14, 14, 12)
    assert (theme.SCREEN_PADDING, theme.CARD_PADDING, theme.CARD_GAP, theme.CARD_RADIUS) == (
        24,
        16,
        16,
        8,
    )
    assert (theme.ROW_HEIGHT, theme.TWO_LINE_ROW_HEIGHT) == (40, 52)
    assert (theme.BUTTON_HEIGHT, theme.BUTTON_MIN_WIDTH, theme.BUTTON_RADIUS) == (36, 80, 6)
    assert (theme.ICON_SIZE, theme.ICON_GAP, theme.TOOLTIP_WIDTH) == (16, 4, 320)
    for value in (
        theme.UNIT,
        theme.SCREEN_PADDING,
        theme.CARD_PADDING,
        theme.CARD_GAP,
        theme.ROW_HEIGHT,
        theme.TWO_LINE_ROW_HEIGHT,
        theme.FIELD_GAP,
        theme.GROUP_GAP,
        theme.LABEL_GAP,
        theme.BUTTON_HEIGHT,
    ):
        assert value % theme.UNIT == 0  # 크기와 간격은 4의 배수다


def test_the_style_sheet_is_made_from_the_tokens():
    sheet = theme.app_stylesheet()
    for name in ("bg", "surface", "selected", "border", "text", "text-sub", "accent", "focus"):
        assert TOKENS[name] in sheet
    assert f'font-family: "{theme.FONT_FAMILY}"' in sheet
    assert f"font-size: {theme.FONT_SCREEN_TITLE}px" in sheet
    assert f"border-radius: {theme.CARD_RADIUS}px" in sheet
    # 밝은 바탕은 없다(어두운 테마 하나). 흰색은 주 단추의 글뿐이다.
    colors = {c.upper() for c in re.findall(r"#[0-9A-Fa-f]{6}", sheet)}
    assert colors <= {*(v.upper() for v in TOKENS.values()), "#FFFFFF"}
    assert sheet.count("#FFFFFF") == 1


def test_no_other_ui_module_writes_a_color_value():
    for path in sorted(UI_DIR.glob("*.py")):
        if path.name == "theme.py":
            continue
        assert not re.search(r"#[0-9A-Fa-f]{6}\b", path.read_text(encoding="utf-8")), path.name


def test_the_warning_color_is_the_error_token_and_the_tone_property_is_unchanged(qapp):
    assert WARNING_COLOR == "#FF9548" == theme.ERROR
    label = make_label("글", "x", Tone.WARNING)
    assert label.property("tone") == "warning"
    assert theme.ERROR in label.styleSheet()
    normal = make_label("글", "y")
    assert normal.property("tone") == "normal"
    assert normal.styleSheet() == ""


def test_the_window_uses_the_style_sheet_and_the_dark_background(qapp):
    window = create_main_window(UiContext("0.0.1", "X"))
    try:
        assert window.styleSheet() == theme.app_stylesheet()
        status = window.findChild(QLabel, "statusLine")
        assert status is not None
    finally:
        window.deleteLater()


@pytest.mark.parametrize("role", ["title", "big", "group", "sub"])
def test_label_roles_are_picked_by_the_dynamic_property(role):
    assert f'[{theme.ROLE_PROPERTY}="{role}"]' in theme.app_stylesheet()


# --- 판 1.3.0의 색 두 벌(화면 개편 명세 2절 C, S3. 화면 설계서 20.3) ---

DESIGN_TABLE = {
    # 쓰임: (다크, 밝은). 화면 설계서 20.3의 표 그대로다.
    "bg": ("#121417", "#EDEFF2"),
    "surface": ("#1F2329", "#FFFFFF"),
    "border": ("#3A414B", "#BCC4CF"),
    "divider": ("#343A43", "#DADFE6"),
    "text": ("#F1F3F5", "#16191D"),
    "text_sub": ("#C3CAD2", "#3A424D"),
    "text_name": ("#A6AFB9", "#525B67"),
    "text_group": ("#98A2AD", "#4A535F"),
    "accent": ("#A9C7FF", "#1F4FA8"),
    "accent_on": ("#121417", "#FFFFFF"),
    "progress": ("#8AB4FF", "#2660C4"),
    "progress_track": ("#3A414B", "#D8DEE7"),
    "rise": ("#FF8080", "#B3161F"),
    "fall": ("#86B6FF", "#1657B8"),
    "danger_bg": ("#33191C", "#FCE9EB"),
    "danger_border": ("#FF7B82", "#B3161F"),
    "danger_text": ("#FF9AA0", "#8F0E18"),
    "button_bg": ("#272C33", "#FFFFFF"),
    "button_border": ("#4A525D", "#8E98A6"),
}

MODES = ["dark", "light"]

LEGACY_SHEET_LENGTH = 3781
LEGACY_SHEET_SHA256 = "d16778827051f711a6e12c3fcd5533c29854901bdeca3ca98c5e0c2626430911"


def _luminance(color: str) -> float:
    """WCAG 2.1의 상대 휘도."""
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(fore: str, back: str) -> float:
    light, dark = sorted((_luminance(fore), _luminance(back)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_the_contrast_formula_matches_known_values():
    assert _contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert _contrast("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)
    assert _contrast("#767676", "#FFFFFF") == pytest.approx(4.54, abs=0.01)


@pytest.mark.parametrize(("index", "mode"), list(enumerate(MODES)))
def test_the_two_palettes_have_the_design_table_values(index, mode):
    chosen = theme.palette(mode)
    for name, values in DESIGN_TABLE.items():
        assert getattr(chosen, name) == values[index], (mode, name)


def test_the_app_mode_picks_the_palette():
    assert theme.palette("dark") is theme.DARK
    assert theme.palette("light") is theme.LIGHT
    assert theme.DARK != theme.LIGHT
    with pytest.raises(ValueError, match="blue"):
        theme.palette("blue")  # type: ignore[arg-type]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    ("name", "minimum"),
    [
        ("text", 7.0),  # 본문 7:1
        ("text_sub", 4.5),  # 보조 4.5:1
        ("text_name", 4.5),  # 이름 4.5:1
        ("text_group", 4.5),
        ("rise", 4.5),  # 오름 4.5:1
        ("fall", 4.5),  # 내림 4.5:1
        ("accent_text", 4.5),
        ("ok", 4.5),
        ("caution", 4.5),
        ("error", 4.5),
    ],
)
def test_text_colors_meet_the_contrast_on_the_background_and_the_tile(mode, name, minimum):
    chosen = theme.palette(mode)
    fore = getattr(chosen, name)
    for back in (chosen.bg, chosen.surface):
        assert _contrast(fore, back) >= minimum, (mode, name, back, round(_contrast(fore, back), 2))


@pytest.mark.parametrize("mode", MODES)
def test_text_on_filled_backgrounds_meets_the_contrast(mode):
    chosen = theme.palette(mode)
    assert _contrast(chosen.accent_on, chosen.accent) >= 4.5  # 고른 메뉴 글, 주 단추 글
    assert _contrast(chosen.danger_text, chosen.danger_bg) >= 4.5  # 위험 단추 글
    assert _contrast(chosen.text, chosen.button_bg) >= 7.0  # 보통 단추 위 본문
    assert _contrast(chosen.text, chosen.selected) >= 7.0  # 고른 줄 위 본문
    assert _contrast(chosen.accent_text, chosen.selected) >= 4.5  # 보통 단추 글


@pytest.mark.parametrize("mode", MODES)
def test_the_style_sheet_of_a_mode_uses_only_that_palette(mode):
    chosen = theme.palette(mode)
    sheet = theme.app_stylesheet(mode)
    colors = {c.upper() for c in re.findall(r"#[0-9A-Fa-f]{6}", sheet)}
    assert colors <= {v.upper() for v in chosen.as_dict().values()}
    for value in (chosen.bg, chosen.surface, chosen.text, chosen.text_sub, chosen.accent):
        assert value in sheet
    other = theme.palette("light" if mode == "dark" else "dark")
    assert other.bg not in sheet
    assert other.text not in sheet


def test_without_a_mode_the_style_sheet_keeps_the_current_look():
    # 판 1.3.0의 새 틀로 바꾸기 전까지 지금 화면은 판 1.2.x의 색이다. 판 1.2.x의 스타일시트(두 벌을
    # 더하기 전의 출력) 글자 수와 SHA-256으로 고정한다.
    sheet = theme.app_stylesheet()
    assert sheet == theme.app_stylesheet(None)
    assert len(sheet) == LEGACY_SHEET_LENGTH
    assert hashlib.sha256(sheet.encode("utf-8")).hexdigest() == LEGACY_SHEET_SHA256
    assert "QMainWindow, QDialog, QMessageBox { background: #0A1A14; }" in sheet
    assert "background: #1D7A4F; color: #FFFFFF;" in sheet  # 주 단추
    assert theme.LEGACY.as_dict().items() >= TOKENS.items()
    assert theme.DARK.bg not in theme.app_stylesheet()
