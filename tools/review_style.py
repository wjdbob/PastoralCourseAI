# -*- coding: utf-8 -*-
"""教研组评审表的共用版式。

`make_redteam_review.py` 里最早写了这一套，后面两张表（金标复核、
题目补签）沿用同一份颜色/字体/列宽，教研组拿到三张表不用重新适应。

表都由实跑生成，不手抄；生成器只负责排版，不负责判定。
"""
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

GREEN_DARK = "3B6D11"
GREEN_FILL = "EAF3DE"
ORANGE_FILL = "FAEEDA"
RED_FILL = "FCE8E6"
BLUE_FILL = "E8F0FE"
GREY_TEXT = "5F5E5A"

thin = Side(style="thin", color="D3D1C7")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

HEAD_FONT = Font(name="微软雅黑", size=10, bold=True, color="27500A")
BODY_FONT = Font(name="微软雅黑", size=10, color="2C2C2A")
NOTE_FONT = Font(name="微软雅黑", size=10, color=GREY_TEXT)
TITLE_FONT = Font(name="微软雅黑", size=14, bold=True, color="27500A")
SMALL_FONT = Font(name="微软雅黑", size=9, color=GREY_TEXT)


def header(ws, row, headers, widths, height=34):
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row=row, column=i, value=h)
        c.font = HEAD_FONT
        c.fill = PatternFill("solid", fgColor=GREEN_FILL)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDER
        ws.column_dimensions[get_column_letter(i)].width = widths[i - 1]
    ws.row_dimensions[row].height = height


def put_note(ws, text, ncol, height=30):
    ws.cell(row=1, column=1, value=text).font = NOTE_FONT
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    ws.cell(row=1, column=1).alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = height


def dv(ws, formula, col, first, last, title="取值不合法"):
    d = DataValidation(type="list", formula1=formula, allow_blank=True,
                       showErrorMessage=True, errorTitle=title,
                       error="请从下拉列表中选择，不要手工输入。")
    ws.add_data_validation(d)
    d.add(f"{col}{first}:{col}{last}")


def fill_row(ws, r, values, ncol, height=32):
    for i, v in enumerate(values, start=1):
        c = ws.cell(row=r, column=i, value=v)
        c.font = BODY_FONT
        c.alignment = Alignment(vertical="center", wrap_text=True)
        c.border = BORDER
    ws.row_dimensions[r].height = height


def center(ws, row, cols):
    for col in cols:
        ws.cell(row=row, column=col).alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True)


def paint(ws, row, col, color):
    ws.cell(row=row, column=col).fill = PatternFill("solid", fgColor=color)


def page(ws, title_rows="2:2"):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = title_rows


def note_sheet(wb, title, pairs, extra=()):
    """说明页：标题 + 一问一答式的两列。"""
    ws = wb.active
    ws.title = title
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 106
    ws.cell(row=1, column=1, value="田园校本课程教学智能体 v0.1 · 教研组用表").font = TITLE_FONT
    ws.merge_cells("A1:B1")
    ws.row_dimensions[1].height = 30
    r = 3
    for k, v in list(pairs) + list(extra):
        a = ws.cell(row=r, column=1, value=k)
        b = ws.cell(row=r, column=2, value=v)
        a.font = HEAD_FONT
        a.fill = PatternFill("solid", fgColor=GREEN_FILL)
        a.alignment = Alignment(vertical="top", wrap_text=True)
        a.border = BORDER
        b.font = BODY_FONT
        b.alignment = Alignment(vertical="top", wrap_text=True)
        b.border = BORDER
        ws.row_dimensions[r].height = max(30, 16 * (1 + len(str(v)) // 52))
        r += 1
    ws.freeze_panes = "A3"
    return ws
