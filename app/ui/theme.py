"""Дизайн-система EduPulse «Ink».

Идея: рабочий инструмент аналитика, а не витрина. Светлая бумажная поверхность для длительной работы,
глубокая хвойная боковая панель как «якорь» навигации, один основной цвет (бирюзово-хвойный) и
строго функциональные цвета состояний. Янтарный акцент используется только для текущего пункта
навигации; бордовый — только для критического риска. Состояния всегда дублируются знаком и текстом.

Все цвета, размеры и общие стили живут здесь. Остальные модули импортируют токены, а не пишут hex.
"""

# ------------------------------------------------------------------ палитра: поверхности и текст
BG = "#F3F4F0"            # фон окна
CARD = "#FFFFFF"          # карточки, таблицы, диалоги
SURFACE_ALT = "#F7F8F5"   # заголовки таблиц, поля ввода
SUNKEN = "#E8EBE4"        # треки индикаторов, неактивные области
BORDER = "#DADED5"        # границы и разделители
BORDER_STRONG = "#BCC4B6"  # границы полей ввода
TEXT = "#18211D"          # основной текст
TEXT_2 = "#44514A"        # второстепенный текст в таблицах и подписях
MUTED = "#5B6860"         # подписи, подсказки (контраст ≥ 5:1 на белом)
INPUT = SURFACE_ALT

# ------------------------------------------------------------------ основной цвет
PRIMARY = "#0B6B63"
PRIMARY_HOVER = "#095A53"
PRIMARY_PRESSED = "#07463F"
PRIMARY_SOFT = "#DCEFEB"   # выделение строк, активная вкладка, hover контурных кнопок
ON_PRIMARY = "#FFFFFF"
FOCUS = "#5DB3A8"

# ------------------------------------------------------------------ боковая панель
SIDE = "#10302D"
SIDE_TEXT = "#E2EEEA"
SIDE_MUTED = "#9DB7B0"
SIDE_HOVER = "#17403B"
SIDE_ACTIVE = "#1E4D46"
SIDE_LINE = "#2A524C"
ACCENT = "#E0B64A"         # только индикатор текущего раздела

# ------------------------------------------------------------------ состояния: (фон, текст, насыщенный)
SUCCESS = ("#DFF1E6", "#17673F", "#238653")
WARNING = ("#FBEDC8", "#7A4E00", "#B47506")
DANGER = ("#FBE1DE", "#A5231B", "#C0392F")
CRITICAL = ("#F6DCE6", "#8A1B45", "#8A1B45")   # критический риск — отдельный от «ошибки» бордовый тон
INFO = ("#DFEAF7", "#1B4F8C", "#2F6DB5")
NEUTRAL = ("#E9ECE5", "#44514A", "#8A958E")

# уровни риска: (фон бейджа, цвет текста/значка, насыщенный цвет для диаграмм)
LEVEL_COLORS = {"high": CRITICAL, "medium": WARNING, "low": SUCCESS}
LEVEL_GLYPH = {"high": "▲", "medium": "●", "low": "✓"}   # знак дублирует цвет

# статусы записей: (фон, текст)
STATUS_COLORS = {"новое": INFO[:2], "просмотрено": NEUTRAL[:2], "в работе": WARNING[:2], "закрыто": SUCCESS[:2],
                 "ожидает": WARNING[:2], "отправлено": SUCCESS[:2], "ошибка": DANGER[:2], "открыт": DANGER[:2],
                 "погашен": SUCCESS[:2], "нет": NEUTRAL[:2]}

# посещаемость (тепловая карта): цвет клетки и знак
ATT_COLORS = {1: "#A9DBBE", 0: DANGER[2], 2: "#F1CF7A", None: SUNKEN}
ATT_GLYPH = {1: "✓", 0: "✕", 2: "У", None: ""}

# категориальные цвета для графиков (разные по светлоте — различимы и в оттенках серого)
CHART = {"primary": PRIMARY, "high": CRITICAL[2], "medium": WARNING[2], "low": SUCCESS[2], "grid": BORDER, "track": SUNKEN}

# ------------------------------------------------------------------ шрифты, размеры, ритм
FONT_FAMILY = "'Segoe UI Variable Text', 'Segoe UI', 'Inter', 'Noto Sans', 'Helvetica Neue', Arial"
FS_BASE, FS_SMALL, FS_H2, FS_H1, FS_KPI = 13, 12, 15, 22, 28
RADIUS, RADIUS_CARD, RADIUS_PILL = 8, 12, 10
SP = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24}   # шаг отступов
SIDEBAR_W = 232
PAGE_MARGINS = (SP["xl"], SP["lg"] + 4, SP["xl"], SP["lg"] + 4)


def badge_css(bg, fg, padding="3px 10px"):
    """Единый стиль бейджей/чипов состояния."""
    return f"background:{bg};color:{fg};border-radius:{RADIUS_PILL}px;padding:{padding};font-weight:600;"


QSS = f"""
* {{ font-family: {FONT_FAMILY}; font-size: {FS_BASE}px; color: {TEXT}; }}
QMainWindow, QDialog, QWidget#root {{ background: {BG}; }}
QWidget {{ background: transparent; }}
QDialog, QMessageBox {{ background: {BG}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: {RADIUS_CARD}px; }}
QFrame#card[tone="info"] {{ background: {INFO[0]}; border: 1px solid #B9CFEA; }}
QFrame#sidebar {{ background: {SIDE}; border: none; }}
QFrame#sidebar QLabel {{ color: {SIDE_TEXT}; }}
QFrame#sidebar QLabel#muted {{ color: {SIDE_MUTED}; }}
QFrame#sidebar QLabel#navsection {{ color: {SIDE_MUTED}; font-size: 11px; font-weight: 600; padding: 12px 12px 4px 12px; }}
QFrame#topbar {{ background: {CARD}; border: none; border-bottom: 1px solid {BORDER}; }}
QLabel#h1 {{ font-size: {FS_H1}px; font-weight: 700; }}
QLabel#h2 {{ font-size: {FS_H2}px; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: {FS_SMALL}px; }}
QLabel#kpi {{ font-size: {FS_KPI}px; font-weight: 700; }}
QLabel#error {{ color: {DANGER[1]}; }}
QLabel#chip {{ background: {SURFACE_ALT}; border: 1px solid {BORDER}; border-radius: {RADIUS_PILL}px; padding: 2px 10px; color: {TEXT_2}; }}
QLabel#empty {{ color: {MUTED}; padding: 18px; }}
QLabel#explain {{ background: {SURFACE_ALT}; border: 1px solid {BORDER}; border-radius: {RADIUS}px; padding: 12px 14px; color: {TEXT}; }}

QPushButton {{ background: {PRIMARY}; color: {ON_PRIMARY}; border: 1px solid {PRIMARY}; border-radius: {RADIUS}px;
  padding: 7px 16px; font-weight: 600; }}
QPushButton:hover {{ background: {PRIMARY_HOVER}; border-color: {PRIMARY_HOVER}; }}
QPushButton:pressed {{ background: {PRIMARY_PRESSED}; border-color: {PRIMARY_PRESSED}; }}
QPushButton:focus {{ border: 2px solid {FOCUS}; padding: 6px 15px; }}
QPushButton:disabled {{ background: {SUNKEN}; border-color: {SUNKEN}; color: #8A958E; }}
QPushButton[kind="ghost"] {{ background: {CARD}; border: 1px solid {BORDER_STRONG}; color: {TEXT}; }}
QPushButton[kind="ghost"]:hover {{ background: {PRIMARY_SOFT}; border-color: {PRIMARY}; color: {PRIMARY}; }}
QPushButton[kind="ghost"]:disabled {{ background: {SURFACE_ALT}; border-color: {BORDER}; color: #8A958E; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {PRIMARY}; padding: 2px 4px; text-decoration: underline; }}
QPushButton[kind="link"]:hover {{ background: transparent; color: {TEXT}; }}
QPushButton[kind="danger"] {{ background: {CARD}; border: 1px solid {DANGER[2]}; color: {DANGER[1]}; }}
QPushButton[kind="danger"]:hover {{ background: {DANGER[0]}; }}
QPushButton[kind="nav"] {{ background: transparent; border: none; border-left: 3px solid transparent; color: {SIDE_MUTED};
  text-align: left; padding: 9px 12px; font-weight: 500; border-radius: {RADIUS}px; }}
QPushButton[kind="nav"]:hover {{ background: {SIDE_HOVER}; color: {SIDE_TEXT}; }}
QPushButton[kind="nav"]:checked {{ background: {SIDE_ACTIVE}; color: #FFFFFF; font-weight: 600; border-left: 3px solid {ACCENT}; }}
QPushButton[kind="tab"] {{ background: transparent; color: {MUTED}; border: none; border-bottom: 2px solid transparent;
  border-radius: 0; padding: 9px 4px; margin-right: 14px; font-weight: 600; }}
QPushButton[kind="tab"]:hover {{ color: {TEXT}; background: transparent; }}
QPushButton[kind="tab"]:checked {{ color: {PRIMARY}; border-bottom: 2px solid {PRIMARY}; background: transparent; }}
QPushButton[kind="seg"] {{ background: {CARD}; color: {TEXT_2}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS}px;
  padding: 6px 14px; font-weight: 600; }}
QPushButton[kind="seg"]:hover {{ background: {SURFACE_ALT}; color: {TEXT}; }}
QPushButton[kind="seg"]:checked {{ background: {PRIMARY_SOFT}; color: {PRIMARY}; border: 1px solid {PRIMARY}; }}
QFrame#sidebar QPushButton[kind="ghost"] {{ background: transparent; border: 1px solid {SIDE_LINE}; color: {SIDE_TEXT}; }}
QFrame#sidebar QPushButton[kind="ghost"]:hover {{ background: {SIDE_HOVER}; color: #FFFFFF; border-color: {SIDE_MUTED}; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTextEdit {{
  background: {CARD}; border: 1px solid {BORDER_STRONG}; border-radius: {RADIUS}px; padding: 6px 10px;
  selection-background-color: {PRIMARY}; selection-color: {ON_PRIMARY}; min-height: 20px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QTextEdit:focus {{ border: 1px solid {PRIMARY}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ background: {SURFACE_ALT}; color: #8A958E; }}
QLineEdit:read-only {{ background: {SURFACE_ALT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER_STRONG}; selection-background-color: {PRIMARY_SOFT};
  selection-color: {TEXT}; outline: none; }}
QCheckBox {{ spacing: 8px; }}

QTableWidget {{ background: {CARD}; alternate-background-color: {SURFACE_ALT}; border: 1px solid {BORDER};
  border-radius: {RADIUS_CARD}px; gridline-color: {BORDER}; selection-background-color: {PRIMARY_SOFT}; selection-color: {TEXT}; outline: none; }}
QTableWidget::item {{ padding: 4px 8px; border-bottom: 1px solid {BORDER}; }}
QTableWidget::item:selected {{ background: {PRIMARY_SOFT}; color: {TEXT}; }}
QHeaderView::section {{ background: {SURFACE_ALT}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER_STRONG};
  padding: 9px 8px; font-weight: 600; font-size: {FS_SMALL}px; }}
QListWidget {{ background: {SURFACE_ALT}; border: 1px solid {BORDER}; border-radius: {RADIUS_CARD}px; padding: 6px; outline: none; }}
QListWidget::item {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: {RADIUS}px; padding: 10px; margin: 4px 2px; color: {TEXT}; }}
QListWidget::item:selected {{ border: 1px solid {PRIMARY}; background: {PRIMARY_SOFT}; color: {TEXT}; }}

QProgressBar {{ background: {SUNKEN}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ border-radius: 4px; background: {PRIMARY}; }}
QProgressBar[level="high"]::chunk {{ background: {LEVEL_COLORS['high'][2]}; }}
QProgressBar[level="medium"]::chunk {{ background: {LEVEL_COLORS['medium'][2]}; }}
QProgressBar[level="low"]::chunk {{ background: {LEVEL_COLORS['low'][2]}; }}

QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #C3CABD; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #A9B2A2; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #C3CABD; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QStatusBar {{ background: {CARD}; color: {SUCCESS[1]}; border-top: 1px solid {BORDER}; }}
QCalendarWidget QWidget {{ background: {CARD}; color: {TEXT}; }}
QCalendarWidget QAbstractItemView {{ background: {CARD}; selection-background-color: {PRIMARY}; selection-color: {ON_PRIMARY}; }}
QToolTip {{ background: {TEXT}; color: #FFFFFF; border: none; padding: 4px 8px; }}
"""
