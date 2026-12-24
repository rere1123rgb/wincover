# -*- coding: utf-8 -*-
"""코드 편집기."""
import re

from PySide6.QtGui import QColor

from .base import ICONS, caption_buttons, scrollbar


# ───────────────────────── 코드 편집기 ─────────────────────────

CODE = '''"""월별 판매 자료를 읽어 요약표를 만든다."""
import csv
import logging
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path("data")
OUTPUT_DIR = Path("output")
TAX_RATE = 0.1

log = logging.getLogger(__name__)


@dataclass
class Record:
    """판매 기록 한 건."""
    month: str
    category: str
    quantity: int
    unit_price: int

    @property
    def amount(self) -> int:
        return self.quantity * self.unit_price

    @property
    def tax(self) -> int:
        return int(self.amount * TAX_RATE)


def read_records(path: Path) -> list[Record]:
    """CSV 파일을 읽어 기록 목록으로 바꾼다."""
    records = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=2):
            try:
                records.append(Record(
                    month=row["month"],
                    category=row["category"],
                    quantity=int(row["quantity"]),
                    unit_price=int(row["unit_price"]),
                ))
            except (KeyError, ValueError) as e:
                log.warning("%s %d행 건너뜀: %s", path.name, line_no, e)
    return records


def summarize(records: list[Record]) -> dict[str, int]:
    """분류별 합계를 구한다."""
    totals = defaultdict(int)
    for record in records:
        totals[record.category] += record.amount + record.tax
    return dict(sorted(totals.items(), key=lambda x: x[1], reverse=True))


def write_summary(totals: dict[str, int], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["category", "total"])
        for category, total in totals.items():
            writer.writerow([category, total])
        writer.writerow(["sum", sum(totals.values())])


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    files = sorted(DATA_DIR.glob("sales_*.csv"))
    if not files:
        log.error("입력 파일이 없습니다: %s", DATA_DIR)
        return 1

    records = []
    for path in files:
        records.extend(read_records(path))

    totals = summarize(records)
    write_summary(totals, OUTPUT_DIR / "summary.csv")
    log.info("파일 %d개, 기록 %d건 처리 완료", len(files), len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''.split("\n")

_TOKEN = re.compile(r'(?P<c>#.*)|(?P<s>[rf]?"""[^"]*"""|[rf]?"[^"]*")|(?P<d>@\w+)|(?P<n>\b\d+(?:\.\d+)?\b)'
                    r'|(?P<k>\b(?:from|import|def|class|return|for|in|with|as|if|not|try|except|raise|lambda)\b)'
                    r'|(?P<f>\b\w+(?=\())|(?P<t>\b(?:int|str|list|dict|Path|Record|None|True|False)\b)'
                    r'|(?P<u>\b[A-Z][A-Z_]{2,}\b)|(?P<w>\w+)|(?P<o>\s+|.)')
_CODE_COLORS = {"c": "#6a9955", "s": "#ce9178", "d": "#dcdcaa", "n": "#b5cea8", "k": "#c586c0", "f": "#dcdcaa",
                "t": "#4ec9b0", "u": "#4fc1ff", "w": "#9cdcfe", "o": "#cccccc"}


def _tokens(line):
    out = []
    for m in _TOKEN.finditer(line):
        kind, t = m.lastgroup, m.group()
        color = _CODE_COLORS[kind]
        if t in ("def", "class", "lambda"):
            color = "#569cd6"
        out.append((t, color))
    return out


def _activity_icon(p, i, cx, cy, c):
    if i == 0:
        p.box(cx - 4, cy - 11, 14, 17, line=c, lw=1.5)
        p.box(cx - 10, cy - 5, 14, 17, "#181818", c, lw=1.5)
    elif i == 1:
        p.circle(cx + 2, cy - 2, 8, line=c, lw=1.6)
        p.path([(cx - 3.5, cy + 4), (cx - 10, cy + 11)], c, 1.6)
    elif i == 2:
        for x, y in ((-6, -8), (-6, 8), (7, -4)):
            p.circle(cx + x, cy + y, 3, line=c, lw=1.5)
        p.path([(cx - 6, cy - 5), (cx - 6, cy + 5)], c, 1.5)
        p.path([(cx + 7, cy - 1), (cx + 5, cy + 3), (cx - 6, cy + 5)], c, 1.5)
    elif i == 3:
        p.path([(cx - 2, cy - 10), (cx + 11, cy - 1), (cx + 3, cy + 5)], c, 1.5)
        p.path([(cx - 2, cy - 10), (cx - 2, cy - 3)], c, 1.5)
        p.circle(cx - 5, cy + 6, 4.5, line=c, lw=1.5)
        p.path([(cx - 12, cy + 6), (cx + 2, cy + 6)], c, 1.2)
    else:
        for x, y in ((-11, -7), (-11, 2), (-2, 2)):
            p.box(cx + x, cy + y, 9.5, 9.5, line=c, lw=1.5)
        p.box(cx + 2, cy - 11, 9.5, 9.5, line=c, lw=1.5)


def vscode(v):
    p, W, H = v.p, v.W, v.H
    chrome, edit, ink, dim, line = "#181818", "#1f1f1f", "#cccccc", "#858585", "#2b2b2b"
    p.fill(0, 0, W, H, edit)
    fname = v.name
    project = "report_tool"
    y = 0
    if v.caption:
        p.fill(0, 0, W, 35, chrome)
        bw = caption_buttons(v, 35, ink)
        x = 10
        if W >= 220:
            p.icon("vscode", x, 9, 17)
            x += 27
        cw = min(420, W * .32)
        limit = (W - cw) / 2 - 56 if W >= 640 else W - bw - 40
        menus = ("파일", "편집", "선택 영역", "보기", "이동", "실행", "터미널", "도움말")
        shown = 0
        for t in menus:
            tw = p.width(t, 13) + 16
            if x + tw > limit - (30 if shown < len(menus) - 1 else 0):
                break
            p.text(x + 8, 17.5, t, 13, ink)
            x, shown = x + tw, shown + 1
        if shown < len(menus) and x + 30 <= W - bw:
            p.glyph(0xE712 if shown else 0xE700, x + 14, 17.5, 14, ink)
            x += 30
        if W >= 640:
            cx = max((W - cw) / 2, x + 56)
            cw = min(cw, W - bw - cx - 16)
            p.glyph(0xE72B, cx - 40, 17.5, 12, ink)
            p.glyph(0xE72A, cx - 16, 17.5, 12, "#6a6a6a")
            p.box(cx, 7, cw, 22, "#242424", "#3c3c3c", r=6)
            tw = p.width(project, 12)
            p.glyph(0xE721, cx + (cw - tw) / 2 - 10, 18, 12, dim)
            p.text(cx + (cw - tw) / 2 + 4, 18, project, 12, ink, w=cw - 30)
            if W - bw - (cx + cw) >= 90:
                for i in range(3):
                    bx = W - bw - 78 + i * 28
                    p.box(bx, 11, 14, 13, line=ink)
                    if i == 0:
                        p.fill(bx + 1, 12, 4, 11, ink)
                    elif i == 1:
                        p.hline(bx, 19, 14, ink)
                    else:
                        p.vline(bx + 9, 11, 13, ink)
        p.hline(0, 34.4, W, line)
        y = 35
    status = H - 22 if H - y >= 90 else H
    x = 0
    if W >= 340:                                             # 활동 막대
        p.fill(0, y, 48, status - y, chrome)
        p.vline(47, y, status - y, line)
        for i in range(5):
            cy = y + 24 + i * 48
            if cy + 20 > status:
                break
            if i == 0:
                p.fill(0, cy - 24, 2, 48, "#0078d4")
            _activity_icon(p, i, 24, cy, "#d7d7d7" if i == 0 else dim)
        if status - y >= 360:
            p.circle(24, status - 72, 10, line=dim, lw=1.5)
            p.glyph(0xE77B, 24, status - 71.5, 12, dim)
            p.glyph(0xE713, 24, status - 24, 21, dim)
        x = 48
    if W >= 660:                                             # 탐색기
        sw = 240 if W >= 900 else 190
        p.fill(x, y, sw, status - y, chrome)
        p.vline(x + sw - 1, y, status - y, line)
        p.text(x + 20, y + 18, "탐색기", 11, ink)
        p.glyph(0xE712, x + sw - 22, y + 18, 14, ink)
        tree = [(0, "v", project.upper()), (1, ">", ".venv"), (1, "v", "data"), (2, "csv", "sales_10.csv"),
                (2, "csv", "sales_11.csv"), (2, "csv", "sales_12.csv"), (1, "v", "output"),
                (2, "csv", "summary.csv"), (1, "v", "src"), (2, "py", "__init__.py"), (2, "py", "config.py"),
                (2, "py", fname), (2, "py", "utils.py"), (1, ">", "tests"), (1, "txt", ".gitignore"),
                (1, "md", "README.md"), (1, "txt", "requirements.txt")]
        for i, (level, kind, t) in enumerate(tree):
            cy = y + 45 + i * 22
            if cy + 11 > status - 4:
                break
            ix = x + 8 + level * 10
            if t == fname:
                p.fill(x, cy - 11, sw - 1, 22, "#37373d")
            if kind in ("v", ">"):
                p.chevron(ix + 7, cy, ink, 3.5, "down" if kind == "v" else "right")
                p.text(ix + 18, cy, t, 11 if level == 0 else 13, ink, bold=level == 0, w=x + sw - ix - 26)
            else:
                mark, color = {"py": ("Py", "#519aba"), "csv": ("≡", "#89c563"), "md": ("M↓", "#519aba"),
                               "txt": ("≡", "#9aa0a6")}[kind]
                p.text(ix + 1, cy, mark, 10 if kind == "py" else 11, color, bold=True)
                p.text(ix + 20, cy, t, 13, ink, w=x + sw - ix - 28)
        for i, t in enumerate(("개요", "타임라인")):
            cy = status - 33 + i * 22
            if y + 45 + len(tree) * 22 < status - 56:
                p.hline(x, cy - 11, sw, line)
                p.chevron(x + 14, cy, ink, 3.5, "right")
                p.text(x + 24, cy, t, 11, ink, bold=True)
        x += sw
    top = y
    if status - top >= 120:                                  # 탭과 경로
        p.fill(x, top, W - x, 35, chrome)
        p.hline(x, top + 34.4, W - x, line)
        tx = x
        for i, t in enumerate((fname, "config.py", "utils.py")):
            tw = p.width(t, 13) + 70
            if i and tx + tw > W - 70:
                break
            tw = min(tw, W - tx)
            if i == 0:
                p.fill(tx, top, tw, 35, edit)
                p.fill(tx, top, tw, 1.5, "#0078d4")
            p.text(tx + 12, top + 18, "Py", 10, "#519aba", bold=True)
            p.text(tx + 34, top + 18, t, 13, "#ffffff" if i == 0 else "#9d9d9d", w=tw - 58)
            if i == 0:
                p.glyph(0xE8BB, tx + tw - 16, top + 18, 9, ink)
            tx += tw
            p.vline(tx, top, 35, line)
        if W - tx >= 80:
            p.path([(W - 62, top + 12), (W - 53, top + 17.5), (W - 62, top + 23)], ink, 1.2, None, True)
            p.glyph(0xE712, W - 22, top + 18, 14, ink)
        top += 35
        crumbs = x + 16
        for i, t in enumerate(("src", fname, "summarize")):
            tw = p.width(t, 12.5)
            if crumbs + tw > W - 16:
                break
            p.text(crumbs, top + 11, t, 12.5, "#9d9d9d")
            crumbs += tw + 18
            if i < 2:
                p.chevron(crumbs - 9, top + 11, "#9d9d9d", 3, "right")
        top += 22
    bottom = status
    if status - top >= 560:                                  # 아래 터미널 패널
        bottom = status - 190
        p.fill(x, bottom, W - x, 190, chrome)
        p.hline(x, bottom, W - x, line)
        tx = x + 20
        for i, t in enumerate(("문제", "출력", "디버그 콘솔", "터미널", "포트")):
            tw = p.width(t, 11.5)
            if tx + tw > W - 120:
                break
            p.text(tx, bottom + 18, t, 11.5, "#e7e7e7" if i == 3 else "#9d9d9d")
            if i == 3:
                p.hline(tx, bottom + 29, tw, "#0078d4", max(1, int(p.s)))
            tx += tw + 22
        p.glyph(0xE710, W - 68, bottom + 18, 12, ink)
        p.glyph(0xE8BB, W - 22, bottom + 18, 10, ink)
        prompt = f"PS C:\\work\\{project}> "
        for i, t in enumerate((prompt + f"python src\\{fname}", "INFO 파일 3개, 기록 1482건 처리 완료", prompt)):
            used = p.text(x + 20, bottom + 50 + i * 19, t, 13.5, ink, "mono", w=W - x - 40)
        p.box(x + 21 + used, bottom + 80, 7, 16, None, ink)
    # 편집기
    lh, size = 19, 14
    ew = W - x
    mini = 90 if ew >= 560 else 0
    sb = 14 if ew >= 220 else 0
    gutter = 62 if ew >= 360 else 40
    cw = p.width("0" * 20, size, "mono") / 20
    text_x = x + gutter
    avail = ew - gutter - mini - sb - 6
    lines = CODE
    n = max(0, int((bottom - top - 2) / lh))
    first = 0 if n >= 62 else max(0, min(32, len(CODE) - n))
    cur = next((i for i, t in enumerate(lines) if "totals[record.category]" in t), 0)
    cur = min(max(cur, first), first + max(n - 2, 0))
    for row in range(n):
        i = first + row
        if i >= len(lines):
            break
        cy = top + 2 + row * lh + lh / 2
        if i == cur:
            p.hline(text_x - 4, cy - lh / 2, avail + 4, "#303030")
            p.hline(text_x - 4, cy + lh / 2, avail + 4, "#303030")
        p.text(x, cy, str(i + 1), size, "#cccccc" if i == cur else "#6e7681", "mono", w=gutter - 22, align="r")
        t = lines[i]
        indent = len(t) - len(t.lstrip(" "))
        for k in range(0, indent, 4):
            if k * cw < avail:
                p.vline(text_x + k * cw, cy - lh / 2, lh, "#404040")
        col = 0
        for tok, color in _tokens(t):
            used = p.width(tok, size, "mono")
            if col + used > avail:                           # 화면 밖은 가로 스크롤 영역: 글자 단위까지만
                m = len(tok)
                while m and col + p.width(tok[:m], size, "mono") > avail:
                    m -= 1
                if m and not tok[:m].isspace():
                    p.text(text_x + col, cy, tok[:m], size, color, "mono")
                col = avail
                break
            if not tok.isspace():
                p.text(text_x + col, cy, tok, size, color, "mono")
            col += used
        if i == cur:
            p.vline(text_x + min(col, avail) + 1, cy - 9, 18, "#aeafad", max(1, int(p.s)))
    if mini:
        mx = W - sb - mini
        p.fill(mx - 2, top, mini + 2, bottom - top, edit)
        p.fill(mx, top + first * 2, mini, max(n, 1) * 2 if first * 2 + n * 2 < bottom - top else 0, "#2a2a2a")
        for i, t in enumerate(lines):
            my = top + i * 2
            if my + 2 > bottom:
                break
            col = 0
            for tok, color in _tokens(t):
                if not tok.isspace() and col < mini - 6:
                    c = QColor(color)
                    c.setAlpha(150)
                    p.fill(mx + 4 + col, my, min(len(tok), mini - 6 - col), 1.3, c)
                col += len(tok)
    if sb:
        p.vline(W - sb, top, bottom - top, "#2b2b2b")
        scrollbar(p, W - sb + 1, top, bottom - top, min(.9, n / len(lines)), first / max(1, len(lines) - n),
                   edit, "#4a4a4a", sb - 1, False)
    if status < H:                                           # 상태 표시줄
        p.fill(0, status, W, 22, chrome)
        p.hline(0, status, W, line)
        cy = status + 11.5
        lx = 0
        if W >= 320:
            p.fill(0, status, 34, 22, "#0078d4")
            p.text(0, cy, "><", 11, "#ffffff", "mono", True, 34, "c")
            lx = 42
        if W >= 420:
            _activity_icon_branch(p, lx + 5, cy, ink)
            lx += 14 + p.text(lx + 13, cy, "main", 11.5, ink) + 14
            p.circle(lx + 6, cy, 5, line=ink)
            p.text(lx + 14, cy, "0", 11.5, ink)
            p.path([(lx + 30, cy - 5), (lx + 36, cy + 5), (lx + 24, cy + 5)], ink, 1, None, True)
            p.text(lx + 39, cy, "0", 11.5, ink)
            lx += 56
        rx = W - 10
        if W >= 560:
            p.glyph(0xEA8F, rx - 6, cy, 12, ink)
            rx -= 24
        for t in ("3.10 (.venv)", "Python", "CRLF", "UTF-8", "공백: 4", f"줄 {cur + 1}, 열 {len(lines[cur]) + 1}"):
            tw = p.width(t, 11.5)
            if rx - tw < lx + 8:
                break
            rx -= tw
            p.text(rx, cy, t, 11.5, ink)
            rx -= 16


def _activity_icon_branch(p, x, cy, c):
    for dx, dy in ((-3, -4), (-3, 4), (4, -3)):
        p.circle(x + dx, cy + dy, 1.8, line=c)
    p.path([(x - 3, cy - 2), (x - 3, cy + 2)], c, 1)
    p.path([(x + 4, cy - 1), (x + 3, cy + 1), (x - 3, cy + 2)], c, 1)


def _icon(p):
    p.path([(23, 1.5), (30.5, 5), (30.5, 27), (23, 30.5), (8.5, 17), (4, 21), (1.5, 19.5), (1.5, 12.5), (4, 11), (8.5, 15)],
           None, fill="#2aa3ef", close=True)
    p.path([(23, 9.5), (14.5, 16), (23, 22.5)], None, fill="#0b63ad", close=True)


ICONS["vscode"] = _icon
DRAW = {"vscode": vscode}
