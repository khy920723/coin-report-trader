"""화면의 보기 기준을 한곳에 둔다(M1 명세 3.14.7. 화면 설계서 5-0 판 3의 20장, 21장, 20.3).

색 토큰, 글꼴 단계, 간격을 여기에만 적고, 다른 모듈은 이 이름으로 읽는다(색 값을 글로 박지 않는다).
앱 전체의 스타일시트(`app_stylesheet`)도 이 값으로 만든다.

색은 세 벌이다.
- `LEGACY`: 판 1.2.x의 어두운 초록 테마(판 3). 지금 화면이 쓰는 것이고, 모듈 맨 위의 토큰
  (`BG`, `TEXT` …)이 이 값이다. 판 1.3.0의 새 틀(상태 머리·메뉴 줄)로 바꿀 때 없앤다.
- `DARK`, `LIGHT`: 판 1.3.0의 두 벌(화면 개편 명세 2절 C, 화면 설계서 20.3의 표).
  `palette(mode)`로 Windows 앱 모드(`"light"`/`"dark"`)에 맞는 벌을 고른다.
"""

from dataclasses import asdict, dataclass
from typing import Final, Literal

Mode = Literal["light", "dark"]
"""Windows 앱 모드. 백엔드의 앱 모드 포트가 주는 값과 같다(명세 3.1 B5)."""

# --- 색 토큰 열여섯(21장) ---
BG: Final = "#0A1A14"
SURFACE: Final = "#11241C"
SELECTED: Final = "#1A3529"
DIVIDER: Final = "#1F3B2F"
BORDER: Final = "#5E8574"
TEXT: Final = "#EEF5F1"
TEXT_SUB: Final = "#8FAA9D"
TEXT_DISABLED: Final = "#56695F"
ACCENT: Final = "#1D7A4F"
ACCENT_TEXT: Final = "#4CC98B"
FOCUS: Final = "#8EE6BA"
RISE: Final = "#FF6468"
FALL: Final = "#5C9DFF"
OK: Final = "#7EE08A"
CAUTION: Final = "#EDD05A"
ERROR: Final = "#FF9548"

COLORS: Final = {
    "bg": BG,
    "surface": SURFACE,
    "selected": SELECTED,
    "divider": DIVIDER,
    "border": BORDER,
    "text": TEXT,
    "text-sub": TEXT_SUB,
    "text-disabled": TEXT_DISABLED,
    "accent": ACCENT,
    "accent-text": ACCENT_TEXT,
    "focus": FOCUS,
    "rise": RISE,
    "fall": FALL,
    "ok": OK,
    "caution": CAUTION,
    "error": ERROR,
}
"""토큰 이름과 값(5-0 판 3의 21장)."""


@dataclass(frozen=True)
class Palette:
    """색 한 벌. 앞의 열여섯은 판 3의 토큰 이름이고, 뒤는 판 1.3.0에서 더한 쓰임이다."""

    bg: str
    """바탕."""
    surface: str
    """타일(판 3의 카드) 바탕."""
    selected: str
    """고른 줄·고른 칸과 보통 단추의 바탕."""
    divider: str
    """구분선."""
    border: str
    """타일 테두리와 입력 칸 테두리."""
    text: str
    """본문 글. 바탕과 타일에서 7:1 이상."""
    text_sub: str
    """보조 글. 4.5:1 이상."""
    text_disabled: str
    """누를 수 없는 것의 글(대비 기준 없음)."""
    accent: str
    """강조: 고른 메뉴 바탕, 주 단추 바탕."""
    accent_text: str
    """강조 글: 링크, 보통 단추의 글. 4.5:1 이상."""
    focus: str
    """포커스 테두리."""
    rise: str
    """오름. 4.5:1 이상."""
    fall: str
    """내림. 4.5:1 이상."""
    ok: str
    """잘 됨. 4.5:1 이상."""
    caution: str
    """주의. 4.5:1 이상."""
    error: str
    """오류·경고. 4.5:1 이상."""
    accent_on: str
    """강조 바탕 위의 글(고른 메뉴 글, 주 단추 글). 4.5:1 이상."""
    text_name: str
    """타일 안의 작은 이름 글. 4.5:1 이상."""
    text_group: str
    """메뉴 줄의 묶음 제목과 바닥 글. 4.5:1 이상."""
    progress: str
    """진행 막대의 찬 부분."""
    progress_track: str
    """진행 막대의 빈 부분."""
    danger_bg: str
    """위험 단추 바탕."""
    danger_border: str
    """위험 단추 테두리."""
    danger_text: str
    """위험 단추 글. 위험 단추 바탕에서 4.5:1 이상."""
    button_bg: str
    """보통 단추 바탕(판 1.3.0)."""
    button_border: str
    """보통 단추 테두리(판 1.3.0)."""

    def as_dict(self) -> dict[str, str]:
        """쓰임 이름(밑줄 대신 '-')과 값."""
        return {name.replace("_", "-"): value for name, value in asdict(self).items()}


LEGACY: Final = Palette(
    bg=BG,
    surface=SURFACE,
    selected=SELECTED,
    divider=DIVIDER,
    border=BORDER,
    text=TEXT,
    text_sub=TEXT_SUB,
    text_disabled=TEXT_DISABLED,
    accent=ACCENT,
    accent_text=ACCENT_TEXT,
    focus=FOCUS,
    rise=RISE,
    fall=FALL,
    ok=OK,
    caution=CAUTION,
    error=ERROR,
    accent_on="#FFFFFF",
    text_name=TEXT_SUB,
    text_group=TEXT_SUB,
    progress=ACCENT_TEXT,
    progress_track=DIVIDER,
    danger_bg=BG,
    danger_border=ERROR,
    danger_text=ERROR,
    button_bg=SELECTED,
    button_border=SELECTED,
)
"""판 1.2.x의 어두운 초록 테마(판 3). 지금 화면이 쓴다."""

DARK: Final = Palette(
    bg="#121417",
    surface="#1F2329",
    selected="#343A43",
    divider="#343A43",
    border="#3A414B",
    text="#F1F3F5",
    text_sub="#C3CAD2",
    text_disabled="#6E7681",
    accent="#A9C7FF",
    accent_text="#A9C7FF",
    focus="#A9C7FF",
    rise="#FF8080",
    fall="#86B6FF",
    ok="#7EE08A",
    caution="#EDD05A",
    error="#FF9548",
    accent_on="#121417",
    text_name="#A6AFB9",
    text_group="#98A2AD",
    progress="#8AB4FF",
    progress_track="#3A414B",
    danger_bg="#33191C",
    danger_border="#FF7B82",
    danger_text="#FF9AA0",
    button_bg="#272C33",
    button_border="#4A525D",
)
"""판 1.3.0 다크(화면 설계서 20.3). 표에 없는 쓰임(`selected`, `text-disabled`, `focus`, `ok`,
`caution`, `error`)은 화면 팀이 정했다: `selected`는 구분선 색, `focus`와 `accent-text`는 강조 색,
`ok`·`caution`·`error`는 판 3의 값이다."""

LIGHT: Final = Palette(
    bg="#EDEFF2",
    surface="#FFFFFF",
    selected="#DADFE6",
    divider="#DADFE6",
    border="#BCC4CF",
    text="#16191D",
    text_sub="#3A424D",
    text_disabled="#8E98A6",
    accent="#1F4FA8",
    accent_text="#1F4FA8",
    focus="#1F4FA8",
    rise="#B3161F",
    fall="#1657B8",
    ok="#186B2E",
    caution="#7A5A00",
    error="#A84300",
    accent_on="#FFFFFF",
    text_name="#525B67",
    text_group="#4A535F",
    progress="#2660C4",
    progress_track="#D8DEE7",
    danger_bg="#FCE9EB",
    danger_border="#B3161F",
    danger_text="#8F0E18",
    button_bg="#FFFFFF",
    button_border="#8E98A6",
)
"""판 1.3.0 밝은(화면 설계서 20.3). 표에 없는 쓰임은 다크와 같은 방법으로 화면 팀이 정했고,
`ok`·`caution`·`error`는 밝은 바탕과 타일에서 4.5:1을 넘는 어두운 값이다."""

PALETTES: Final[dict[str, Palette]] = {"dark": DARK, "light": LIGHT}


def palette(mode: Mode) -> Palette:
    """Windows 앱 모드에 맞는 판 1.3.0의 색 한 벌. 모르는 모드는 `ValueError`다.

    앱 모드를 읽지 못했을 때 다크로 두는 것은 앱 모드 포트의 몫이다(명세 3.1 B5).
    """
    try:
        return PALETTES[mode]
    except KeyError:
        raise ValueError(f"모르는 앱 모드: {mode!r}") from None


# --- 글꼴 단계(20장). 단위는 px ---
FONT_FAMILY: Final = "Malgun Gothic"
FONT_SCREEN_TITLE: Final = 20
FONT_KEY_NUMBER: Final = 28
FONT_BIG_VALUE: Final = 20
FONT_GROUP_TITLE: Final = 14
FONT_BODY: Final = 14
FONT_SUB: Final = 12

# --- 간격(20장). 단위는 px ---
UNIT: Final = 4
SCREEN_PADDING: Final = 24
CARD_PADDING: Final = 16
CARD_GAP: Final = 16
CARD_RADIUS: Final = 8
ROW_HEIGHT: Final = 40
FIELD_MIN_HEIGHT: Final = 36
"""입력 위젯(칸, 내림 목록, 콤보 상자, 날짜 고르기)의 최소 높이(처음 설정 명세 3.9)."""
TABLE_ROW_HEIGHT: Final = 44
MIN_WINDOW: Final = (1024, 720)
"""창이 줄어들 수 있는 가장 작은 크기(가로, 세로. 처음 설정 명세 3.9)."""
"""코인 표(S1)의 줄 높이. 한글명과 코드명의 두 줄이다(처음 설정 명세 3.9)."""
TWO_LINE_ROW_HEIGHT: Final = 52
FIELD_GAP: Final = 12
GROUP_GAP: Final = 24
LABEL_GAP: Final = 4
BUTTON_HEIGHT: Final = 36
BUTTON_MIN_WIDTH: Final = 80
BUTTON_RADIUS: Final = 6
TAG_RADIUS: Final = 12
"""상태 띠 칸의 꼬리표 모서리(M3 명세 3.17.1)."""
DANGER_BORDER: Final = 2
"""위험한 동작의 단추 테두리 굵기(px. M3 명세 3.17.1)."""
ICON_SIZE: Final = 16
ICON_GAP: Final = 4
TOOLTIP_WIDTH: Final = 320
SCROLLBAR_WIDTH: Final = 8

# --- 라벨과 단추의 모양을 고르는 동적 속성(스타일시트가 읽는다) ---
ROLE_PROPERTY: Final = "role"
ROLE_TITLE: Final = "title"
ROLE_BIG: Final = "big"
ROLE_GROUP: Final = "group"
ROLE_SUB: Final = "sub"
ROLE_PRIMARY: Final = "primary"
TREND_PROPERTY: Final = "trend"
TREND_RISE: Final = "rise"
TREND_FALL: Final = "fall"
CARD_PROPERTY: Final = "card"
OK_PROPERTY: Final = "ok"


def app_stylesheet(mode: Mode | None = None) -> str:
    """앱 전체의 스타일시트. 색과 크기는 모두 이 모듈의 값이다.

    `mode`를 주지 않으면 판 1.2.x의 색(`LEGACY`)이고, `"dark"`/`"light"`면 판 1.3.0의 두 벌이다.
    """
    p = LEGACY if mode is None else palette(mode)
    return f"""
QWidget {{
    color: {p.text};
    font-family: "{FONT_FAMILY}";
    font-size: {FONT_BODY}px;
}}
QWidget:disabled {{ color: {p.text_disabled}; }}
QMainWindow, QDialog, QMessageBox {{ background: {p.bg}; }}
QScrollArea {{ background: {p.bg}; border: 0; }}
QScrollArea > QWidget > QWidget {{ background: {p.bg}; }}
QLabel, QRadioButton, QCheckBox {{ background: transparent; }}
QLabel[{ROLE_PROPERTY}="{ROLE_TITLE}"] {{
    font-size: {FONT_SCREEN_TITLE}px; font-weight: bold;
}}
QLabel[{ROLE_PROPERTY}="{ROLE_BIG}"] {{ font-size: {FONT_BIG_VALUE}px; font-weight: bold; }}
QLabel[{ROLE_PROPERTY}="{ROLE_GROUP}"] {{ font-size: {FONT_GROUP_TITLE}px; font-weight: bold; }}
QLabel[{ROLE_PROPERTY}="{ROLE_SUB}"] {{ color: {p.text_sub}; font-size: {FONT_SUB}px; }}
QLabel[{ROLE_PROPERTY}="{ROLE_SUB}"]:disabled {{ color: {p.text_disabled}; }}
QLabel[{TREND_PROPERTY}="{TREND_RISE}"] {{ color: {p.rise}; }}
QLabel[{TREND_PROPERTY}="{TREND_FALL}"] {{ color: {p.fall}; }}
QLabel[{OK_PROPERTY}="true"] {{ color: {p.ok}; }}
QFrame[{CARD_PROPERTY}="true"] {{
    background: {p.surface}; border: 0; border-radius: {CARD_RADIUS}px;
}}
QFrame[{CARD_PROPERTY}="true"] QScrollArea,
QFrame[{CARD_PROPERTY}="true"] QScrollArea > QWidget > QWidget {{ background: {p.surface}; }}
QPushButton {{
    background: {p.selected}; color: {p.accent_text}; border: 2px solid transparent;
    border-radius: {BUTTON_RADIUS}px; min-height: {BUTTON_HEIGHT - 4}px;
    min-width: {BUTTON_MIN_WIDTH - 4}px; padding: 0 {FIELD_GAP}px;
}}
QPushButton[{ROLE_PROPERTY}="{ROLE_PRIMARY}"] {{ background: {p.accent}; color: {p.accent_on}; }}
QPushButton:disabled, QPushButton[{ROLE_PROPERTY}="{ROLE_PRIMARY}"]:disabled {{
    background: {p.surface}; color: {p.text_disabled};
}}
QFrame[{CARD_PROPERTY}="true"][clickable="true"]:focus {{ border: 2px solid {p.focus}; }}
QPushButton:flat {{ background: transparent; border-radius: 0; }}
QPushButton[tab="true"] {{
    background: transparent; color: {p.text_sub}; border: 0; border-bottom: 2px solid transparent;
    border-radius: 0; padding: 0 {FIELD_GAP}px;
}}
QPushButton[tab="true"][selected="true"] {{
    color: {p.text}; border-bottom: 2px solid {p.accent};
}}
QPushButton[tab="true"]:focus {{ border: 2px solid {p.focus}; }}
QWidget[alertRow="true"] {{ border-bottom: 1px solid {p.divider}; }}
QLabel[alertLine="true"]:focus {{ border: 2px solid {p.focus}; }}
QLabel[cell="true"] {{ border-bottom: 1px solid {p.divider}; min-height: {ROW_HEIGHT - 1}px; }}
QPushButton:focus, QLineEdit:focus, QComboBox:focus, QRadioButton:focus, QCheckBox:focus,
QListWidget:focus {{ border: 2px solid {p.focus}; }}
QLineEdit, QComboBox {{
    background: {p.surface}; border: 1px solid {p.border}; border-radius: {BUTTON_RADIUS}px;
    min-height: {FIELD_MIN_HEIGHT}px; padding: 0 {FIELD_GAP}px;
    selection-background-color: {p.accent};
}}
QComboBox QAbstractItemView {{
    background: {p.selected}; border: 1px solid {p.border}; selection-background-color: {p.accent};
}}
QRadioButton {{
    border: 1px solid {p.border}; border-radius: {BUTTON_RADIUS}px;
    padding: 6px {FIELD_GAP}px; min-height: {BUTTON_HEIGHT - 14}px;
}}
QRadioButton::indicator {{ width: 0px; height: 0px; }}
QRadioButton:checked {{ border: 1px solid {p.accent}; background: {p.selected}; color: {p.text}; }}
QRadioButton:disabled {{ border-color: {p.divider}; }}
QCheckBox {{ spacing: 8px; }}
QListWidget {{
    background: {p.surface}; border: 1px solid {p.border}; border-radius: {BUTTON_RADIUS}px;
    outline: 0;
}}
QListWidget::item:selected {{ background: {p.selected}; color: {p.text}; }}
QListWidget#screenNav {{ background: {p.bg}; border: 0; color: {p.text_sub}; }}
QListWidget#screenNav::item {{
    height: {ROW_HEIGHT}px; border-radius: {BUTTON_RADIUS}px; padding-left: {UNIT * 2}px;
}}
QListWidget#screenNav::item:selected {{ background: {p.selected}; color: {p.text}; }}
QStatusBar {{ background: {p.surface}; border-top: 1px solid {p.divider}; }}
QStatusBar QLabel {{ color: {p.text_sub}; font-size: {FONT_SUB}px; }}
QToolTip {{
    background: {p.selected}; color: {p.text}; border: 1px solid {p.border};
    padding: 8px; border-radius: {BUTTON_RADIUS}px; font-size: {FONT_SUB}px;
}}
QScrollBar:vertical {{ background: transparent; width: {SCROLLBAR_WIDTH}px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: {SCROLLBAR_WIDTH}px; margin: 0; }}
QScrollBar::handle {{ background: {p.border}; border-radius: {UNIT}px; min-height: 24px;
    min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
