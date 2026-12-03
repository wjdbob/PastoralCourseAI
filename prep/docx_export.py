# -*- coding: utf-8 -*-
"""C06 教案导出 Word（.docx）。

为什么不挂 python-docx：这个项目从 S1 起就是纯标准库，部署到教研组机器上
不该先让人装依赖。docx 本质是 zip + OOXML，写一个够用的最小集就够了。

版式与 a4.py 的折算保持一致：A4、15mm 边距、正文五号、1.5 倍行高。
这里不追求"能改样式"，追求"打开就是能打印的教案"：
标题居中、三张表、板书分条、页脚带页码。
"""
from __future__ import annotations

import io
import os
import re
import zipfile
from xml.sax.saxutils import escape

from .models import BAND_LABEL, PLACE_LABEL, LessonPlan

# A4 = 11906 × 16838 twips；1mm ≈ 56.7 twips，15mm ≈ 850
PAGE_W, PAGE_H = 11906, 16838
MARGIN = 850
CONTENT_W = PAGE_W - 2 * MARGIN          # 10206

FONT_SONG, FONT_HEI, FONT_EN = "宋体", "黑体", "Times New Roman"

SZ_TITLE = 36      # 小二 18pt
SZ_SUB = 21        # 五号 10.5pt
SZ_H2 = 24         # 小四 12pt
SZ_BODY = 21       # 五号
SZ_TABLE = 18      # 小五 9pt
SZ_FOOT = 18

# 行距 360 = 1.5 倍（240 是单倍）
LINE_BODY = 360
LINE_TABLE = 260

GREY = "808080"
SHADE_HEAD = "EDEDED"


# ----------------------------------------------------------------------
# 基本零件
# ----------------------------------------------------------------------
def _run(text: str, *, size: int = SZ_BODY, bold: bool = False,
         font: str = FONT_SONG, color: str = "") -> str:
    rpr = (f'<w:rFonts w:ascii="{FONT_EN}" w:hAnsi="{FONT_EN}" w:eastAsia="{font}"/>'
           f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    if bold:
        rpr += "<w:b/><w:bCs/>"
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    return (f'<w:r><w:rPr>{rpr}</w:rPr>'
            f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r>')


def _para(runs, *, align: str = "", before: int = 0, after: int = 0,
          line: int = LINE_BODY, indent_first: int = 0,
          border_bottom: bool = False) -> str:
    ppr = f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="auto"/>'
    if align:
        ppr += f'<w:jc w:val="{align}"/>'
    if indent_first:
        ppr += f'<w:ind w:firstLine="{indent_first}"/>'
    if border_bottom:
        ppr += (f'<w:pBdr><w:bottom w:val="single" w:sz="8" w:space="4" '
                f'w:color="{GREY}"/></w:pBdr>')
    body = "".join(runs) if isinstance(runs, (list, tuple)) else runs
    return f'<w:p><w:pPr>{ppr}</w:pPr>{body}</w:p>'


def _cell(text: str, width: int, *, bold: bool = False, size: int = SZ_TABLE,
          shade: str = "", align: str = "") -> str:
    tcpr = f'<w:tcW w:w="{width}" w:type="dxa"/>'
    if shade:
        tcpr += f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>'
    tcpr += '<w:vAlign w:val="center"/>'
    p = _para([_run(text, size=size, bold=bold)], align=align, line=LINE_TABLE)
    return f'<w:tc><w:tcPr>{tcpr}</w:tcPr>{p}</w:tc>'


def _table(widths: list, rows: list, *, header: bool = True) -> str:
    """rows 里每格是 (text, ) 或 (text, {"bold":…})。"""
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    borders = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="{GREY}"/>'
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
    trs = []
    for i, row in enumerate(rows):
        is_head = header and i == 0
        tcs = []
        for j, cell in enumerate(row):
            text, opt = (cell, {}) if isinstance(cell, str) else cell
            tcs.append(_cell(text, widths[j],
                             bold=opt.get("bold", is_head),
                             shade=opt.get("shade", SHADE_HEAD if is_head else ""),
                             align=opt.get("align", "")))
        trpr = "<w:trPr><w:tblHeader/></w:trPr>" if is_head else ""
        trs.append(f'<w:tr>{trpr}{"".join(tcs)}</w:tr>')
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
            f'<w:tblBorders>{borders}</w:tblBorders>'
            f'<w:tblLayout w:type="fixed"/>'
            f'<w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/>'
            f'</w:tblCellMar></w:tblPr><w:tblGrid>{grid}</w:tblGrid>'
            f'{"".join(trs)}</w:tbl>')


def _h2(text: str) -> str:
    return _para([_run(text, size=SZ_H2, bold=True, font=FONT_HEI)],
                 before=200, after=80)


def _bullet(text: str, *, size: int = SZ_BODY, mono: bool = False) -> str:
    run = _run(text, size=size, font=FONT_HEI if mono else FONT_SONG)
    return _para([_run("· ", size=size), run], indent_first=0, after=40)


# ----------------------------------------------------------------------
# 教案正文
# ----------------------------------------------------------------------
OBJ_SOURCE_TEXT = {
    "teacher": "教师勾选",
    "declared": "课时模板声明（本节未勾选，按模板默认承接）",
    "inferred": "系统推断（本节未勾选，上课前请核对）",
    "llm": "模型挑选（本节未勾选，上课前请核对）",
}


def _obj_source(plan: LessonPlan) -> str:
    label = OBJ_SOURCE_TEXT.get(plan.objective_source, plan.objective_source)
    codes = "、".join(plan.selected_kp or [o.kp_code for o in plan.objectives])
    return f"{label}：{codes}" if codes else label


def plan_blocks(plan: LessonPlan) -> list:
    """教案的段落序列。抽出来是为了让自检能直接断言版式，
    不必去解 zip 里的 XML。"""
    band = BAND_LABEL.get(plan.band, plan.band)
    pts_head = ("二、重点与难点（本课时）" if plan.points_scope == "period"
                else "二、重点与难点（本课题，跨课时）")
    blocks = [
        _para([_run(f"{plan.topic_name} · 教学设计", size=SZ_TITLE, bold=True,
                    font=FONT_HEI)], align="center", after=60),
        _para([_run(f"{band}　第 {plan.period_no} 课时｜{plan.period_title}",
                    size=SZ_SUB, color="404040")], align="center", after=160),
        _table([2400, CONTENT_W - 2400], [
            ["项目", "内容"],
            ["授课学段", f"{band}（{plan.period_no} / {plan.minutes} 分钟一课时）"],
            ["课时时长", f"{plan.minutes} 分钟，其中基地 {plan.field_minutes} 分钟"
                        f"（{plan.field_ratio:.0%}）"],
            ["目标来源", _obj_source(plan)],
        ]),
        _para([], after=0),

        _h2("一、教学目标"),
        _table([700, 5106, 2400, CONTENT_W - 700 - 5106 - 2400], [
            ["#", "目标（动词＋内容）", "知识点", "课标条目"],
            *[[str(i), o.text(), o.kp_code, o.ref or "（缺）"]
              for i, o in enumerate(plan.objectives, 1)],
        ]),
        _para([], after=0),

        _h2(pts_head),
        _bullet("重点：" + ("；".join(plan.key_points) or "（未填）")),
        _bullet("难点：" + ("；".join(plan.difficult_points) or "（未填）")),

        _h2("三、教学流程"),
        _table([800, 2400, 700, 700, 2800, CONTENT_W - 800 - 2400 - 700 - 700 - 2800], [
            ["环节", "名称", "场所", "分钟", "学生做什么", "教师怎么带"],
            *[[p.id, p.name, PLACE_LABEL.get(p.place, p.place), str(p.minutes),
               p.activity, p.teacher] for p in plan.phases],
            ["", "合计", "", str(plan.total_minutes), "", ""],
        ]),
        _para([], after=0),

        _h2("四、板书要点"),
        *[_bullet(b, mono=True) for b in plan.board_notes],

        _h2("五、材料与安全"),
        _bullet("材料：" + ("、".join(plan.materials) or "（未填）")),
        _bullet("安全：" + (plan.safety or "（未填）")),
    ]
    if plan.issues:
        blocks += [_h2("六、生成自检")]
        for i in plan.issues:
            tag = "阻断" if i.level == "blocker" else "提示"
            blocks.append(_bullet(f"[{tag}] {i.msg}"))
    return blocks


def _document_xml(plan: LessonPlan) -> str:
    body = "".join(plan_blocks(plan))
    sect = (f'<w:sectPr><w:footerReference w:type="default" r:id="rId2"/>'
            f'<w:pgSz w:w="{PAGE_W}" w:h="{PAGE_H}"/>'
            f'<w:pgMar w:top="{MARGIN}" w:right="{MARGIN}" w:bottom="{MARGIN}" '
            f'w:left="{MARGIN}" w:header="0" w:footer="454" w:gutter="0"/>'
            f'</w:sectPr>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<w:body>{body}{sect}</w:body></w:document>')


def _styles_xml() -> str:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:docDefaults><w:rPrDefault><w:rPr>'
            f'<w:rFonts w:ascii="{FONT_EN}" w:eastAsia="{FONT_SONG}" w:hAnsi="{FONT_EN}"/>'
            f'<w:sz w:val="{SZ_BODY}"/><w:szCs w:val="{SZ_BODY}"/>'
            '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
            f'<w:spacing w:line="{LINE_BODY}" w:lineRule="auto"/>'
            '</w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
            '<w:name w:val="Normal"/><w:qFormat/></w:style>'
            '</w:styles>')


def _footer_xml(plan: LessonPlan) -> str:
    left = f"田园校本课程 · {plan.topic_name} · 第 {plan.period_no} 课时"
    ppr = '<w:pPr><w:jc w:val="center"/></w:pPr>'
    run = _run(left + "　　第 ", size=SZ_FOOT, color="666666")
    field = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
             '<w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
             '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
             + _run("1", size=SZ_FOOT, color="666666")
             + '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
             + _run(" 页", size=SZ_FOOT, color="666666"))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:p>{ppr}{run}{field}</w:p></w:ftr>')


def _content_types() -> str:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
            '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
            '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
            '</Types>')


def _root_rels() -> str:
    base = "http://schemas.openxmlformats.org"
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{base}/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            f'<Relationship Id="rId2" Type="{base}/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            f'<Relationship Id="rId3" Type="{base}/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
            '</Relationships>')


def _doc_rels() -> str:
    base = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{base}/styles" Target="styles.xml"/>'
            f'<Relationship Id="rId2" Type="{base}/footer" Target="footer1.xml"/>'
            '</Relationships>')


def _core_xml(plan: LessonPlan) -> str:
    title = escape(f"{plan.topic_name} 教学设计 第 {plan.period_no} 课时")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:title>{title}</dc:title>'
            '<dc:creator>田园校本课程教学智能体</dc:creator>'
            '</cp:coreProperties>')


def _app_xml() -> str:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
            '<Application>prep.docx_export</Application></Properties>')


def render_plan_docx(plan: LessonPlan) -> bytes:
    """返回 .docx 字节。写成 bytes 而不是写文件，便于自检直接读。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _content_types())
        z.writestr("_rels/.rels", _root_rels())
        z.writestr("word/document.xml", _document_xml(plan))
        z.writestr("word/styles.xml", _styles_xml())
        z.writestr("word/footer1.xml", _footer_xml(plan))
        z.writestr("word/_rels/document.xml.rels", _doc_rels())
        z.writestr("docProps/core.xml", _core_xml(plan))
        z.writestr("docProps/app.xml", _app_xml())
    return buf.getvalue()


def export_plan_docx(plan: LessonPlan, path: str) -> str:
    data = render_plan_docx(plan)
    with open(path, "wb") as f:
        f.write(data)
    return path


def inspect_docx(path: str) -> dict:
    """复核一个 .docx 是否成形：zip 没坏、XML 能解析、表格与段落都在。

    没有 Word 的环境里，这是唯一能自动做的检查——打不开的 docx
    往往是少了一个 rels 或 Content_Types 里漏了 override，
    这两种错在字节层面完全看不出来。
    """
    from xml.dom import minidom
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(f"zip 内 {bad} 校验失败")
        names = z.namelist()
        for n in names:
            if n.endswith((".xml", ".rels")):
                minidom.parseString(z.read(n))
        doc = z.read("word/document.xml").decode("utf-8")
    text_len = sum(len(x) for x in _texts(doc))
    return {
        "parts": len(names),
        "tables": doc.count("<w:tbl>"),
        "paragraphs": doc.count("<w:p>"),
        "chars": text_len,
        "size_kb": round(os.path.getsize(path) / 1024, 1),
    }


def _texts(xml: str) -> list:
    """取所有 <w:t> 的文字。必须带上结束标签一起匹配：
    只找 "<w:t"，会把 <w:tbl>、<w:tc>、<w:tblPr> 全当成文本节点，
    字数统计于是从 700 多变成两万多，看着像内容翻了几十倍。
    """
    return re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", xml, re.S)
