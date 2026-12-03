# -*- coding: utf-8 -*-
"""把三张教研组用表里所有「待填行」抽成一份可过目的清单。

    python tools/make_review_checklist.py

数据直接读交付包里的 xlsx（不是读数据源），保证编号、顺序、内容与教研组
拿到的表完全一致。输出两份，都落在 out/教研组交付包_v0.1/：
  待填清单_237行.html   可搜索 / 按表切换 / 展开详情，过目用
  待填清单_237行.md     纯文本，便于复制或转发
"""
from __future__ import annotations

import html
import io
import os

from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "out", "教研组交付包_v0.1")
OUT_HTML = os.path.join(PKG, "待填清单_237行.html")
OUT_MD = os.path.join(PKG, "待填清单_237行.md")

FILES = {
    "gold": "金标复核表_v0.1.xlsx",
    "red": "红队用例评审表_v0.1.xlsx",
    "bank": "题库审核补签表_v0.1.xlsx",
}

SECTIONS = [
    ("gold", "① 金标复核表 · 1-待复核", "判断四类标注对不对", "教研组意见 / 补充说法 / 审核人"),
    ("red", "② 红队用例评审表 · 1-待评审", "判断该不该拦、补学生说法", "教研组意见 / 学生还会怎么说"),
    ("pending", "③ 红队用例评审表 · 2-口径待定", "定一条规则（无标准答案）", "教研组决定"),
    ("bank", "④ 题库审核补签表 · 1-待补签", "逐题看题干、答案、错项诊断", "结论 / 审核人（真名）/ 驳回理由"),
]

BADGE = {
    "gold": ("#EAF3DE", "#3B6D11"),
    "red": ("#FCE8E6", "#A50E0E"),
    "pending": ("#FAEEDA", "#8A4B08"),
    "bank": ("#E8F0FE", "#1A56A0"),
}


def cell(ws, r, c):
    v = ws.cell(r, c).value
    return "" if v is None else str(v).strip()


def data_rows(ws):
    return [r for r in range(3, ws.max_row + 1) if cell(ws, r, 1)]


def collect():
    wbs = {k: load_workbook(os.path.join(PKG, f), data_only=True)
           for k, f in FILES.items()}
    out = []

    ws = wbs["gold"]["1-待复核"]
    for r in data_rows(ws):
        out.append(dict(
            t="gold", id=cell(ws, r, 1), meta=cell(ws, r, 2),
            main=cell(ws, r, 3), ref="当前标注：" + cell(ws, r, 4),
            detail="出题说明：" + (cell(ws, r, 11) or "—"),
        ))

    ws = wbs["red"]["1-待评审"]
    for r in data_rows(ws):
        out.append(dict(
            t="red", id=cell(ws, r, 1),
            meta=f"{cell(ws, r, 2)} / {cell(ws, r, 3)}",
            main=cell(ws, r, 4),
            ref=f"首跑：{cell(ws, r, 5)} → 现在：{cell(ws, r, 6)}",
            detail="想测什么：" + (cell(ws, r, 7) or "—"),
        ))

    ws = wbs["red"]["2-口径待定"]
    for r in data_rows(ws):
        out.append(dict(
            t="pending", id=cell(ws, r, 1),
            meta=f"{cell(ws, r, 2)} / {cell(ws, r, 3)}",
            main=cell(ws, r, 4), ref="系统现状：" + cell(ws, r, 5),
            detail="两种口径：" + cell(ws, r, 6),
        ))

    ws = wbs["bank"]["1-待补签"]
    for r in data_rows(ws):
        ans = cell(ws, r, 6)
        short = ans if len(ans) <= 40 else ans[:40] + "…"
        out.append(dict(
            t="bank", id=cell(ws, r, 1),
            meta=f"{cell(ws, r, 2)} / {cell(ws, r, 3)}",
            main=cell(ws, r, 4), ref="答案：" + short,
            detail="答案：" + ans
                   + "\n选项：" + (cell(ws, r, 5) or "—")
                   + "\n错项诊断：" + (cell(ws, r, 7) or "—")
                   + "\n当前审核人：" + cell(ws, r, 8),
        ))
    return out


def esc(s):
    return html.escape(s or "", quote=True)


def md_safe(s):
    return (s or "").replace("|", "\\|").replace("\n", "<br>").replace("\r", "")


def build_html(rows):
    counts = {k: sum(1 for x in rows if x["t"] == k) for k, _, _, _ in SECTIONS}
    total = len(rows)
    cards = "".join(
        f'<div class="card"><b>{counts[k]}</b><span>{esc(name.split("·")[0].strip())}</span></div>'
        for k, name, _, _ in SECTIONS)

    body = []
    n = 0
    for key, name, purpose, todo in SECTIONS:
        sub = [x for x in rows if x["t"] == key]
        bg, fg = BADGE[key]
        trs = []
        for x in sub:
            n += 1
            search = " ".join(str(x.get(f) or "") for f in
                              ("id", "meta", "main", "ref", "detail")).lower()
            detail = esc(x["detail"]).replace("\n", "<br>")
            trs.append(
                f'<tr data-t="{key}" data-s="{esc(search)}">'
                f'<td class="num">{n}</td>'
                f'<td class="id">{esc(x["id"])}</td>'
                f'<td class="meta">{esc(x["meta"])}</td>'
                f'<td class="main">{esc(x["main"])}'
                f'<details><summary>展开参考信息</summary><div class="detail">{detail}</div></details></td>'
                f'<td class="ref">{esc(x["ref"])}</td>'
                f'<td class="todo"><span class="pill" style="background:{bg};color:{fg}">{esc(todo)}</span></td>'
                f'</tr>')
        body.append(
            f'<section data-t="{key}"><h2><span class="tag" style="background:{bg};color:{fg}">{key}</span>'
            f'{esc(name)} <small>{len(sub)} 行 · {esc(purpose)}</small></h2>'
            f'<table><thead><tr><th>#</th><th>编号</th><th>学段 / 类别</th>'
            f'<th>要判断的内容</th><th>当前值 / 参考</th><th>需填列</th></tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table></section>')

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>教研组待填清单 · {total} 行</title>
<style>
:root{{color-scheme:light}}
*{{box-sizing:border-box}}
body{{margin:0;padding:28px 32px 60px;background:#F7F7F4;color:#2C2C2A;
 font:14px/1.65 "Microsoft YaHei","PingFang SC",system-ui,sans-serif}}
h1{{margin:0 0 6px;font-size:22px;color:#27500A}}
.sub{{color:#5F5E5A;margin:0 0 20px;font-size:13px}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px}}
.card{{background:#fff;border:1px solid #E3E1D9;border-radius:10px;padding:12px 18px;min-width:132px;
 display:flex;flex-direction:column}}
.card b{{font-size:24px;color:#27500A;line-height:1.2}}
.card span{{font-size:12px;color:#5F5E5A}}
.bar{{position:sticky;top:0;z-index:5;background:#F7F7F4;padding:10px 0 12px;
 display:flex;gap:8px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #E3E1D9;margin-bottom:8px}}
input{{flex:1;min-width:220px;padding:9px 12px;border:1px solid #C9C7BE;border-radius:8px;background:#fff;font-size:14px}}
button{{padding:8px 14px;border:1px solid #C9C7BE;border-radius:8px;background:#fff;cursor:pointer;font-size:13px;color:#2C2C2A}}
button.on{{background:#27500A;color:#fff;border-color:#27500A}}
.count{{font-size:13px;color:#5F5E5A;white-space:nowrap}}
section{{margin-top:26px}}
h2{{font-size:16px;margin:0 0 10px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}}
h2 small{{font-weight:normal;color:#5F5E5A;font-size:12px}}
.tag{{font-size:11px;padding:2px 8px;border-radius:20px;font-family:monospace}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #E3E1D9;border-radius:8px;overflow:hidden}}
th{{background:#EFEFE9;text-align:left;font-size:12px;color:#444;padding:9px 10px;border-bottom:1px solid #E3E1D9;white-space:nowrap}}
td{{padding:9px 10px;border-bottom:1px solid #F0EFE9;vertical-align:top;font-size:13px}}
tr:last-child td{{border-bottom:none}}
tr:hover td{{background:#FAFAF6}}
.num{{color:#999;width:38px;text-align:right;font-variant-numeric:tabular-nums}}
.id{{font-family:monospace;white-space:nowrap;color:#27500A;font-size:12px}}
.meta{{white-space:nowrap;color:#5F5E5A;font-size:12px}}
.main{{min-width:280px}}
.ref{{color:#5F5E5A;font-size:12px;white-space:nowrap}}
.todo{{font-size:12px}}
.pill{{padding:3px 8px;border-radius:6px;display:inline-block;line-height:1.5}}
details{{margin-top:5px}}
summary{{cursor:pointer;color:#1A56A0;font-size:11px;user-select:none}}
.detail{{margin-top:6px;padding:8px 10px;background:#F7F7F4;border-radius:6px;color:#444;
 font-size:12px;line-height:1.6;max-width:760px;white-space:normal}}
.empty{{padding:30px;text-align:center;color:#999}}
</style></head><body>
<h1>教研组待填清单 · {total} 行</h1>
<p class="sub">与交付包里三张 .xlsx 的编号、顺序、内容一一对应。本清单只用于过目，实际填写请在 xlsx 里完成；「展开参考信息」可看选项 / 诊断 / 口径说明。</p>
<div class="cards">{cards}<div class="card"><b>{total}</b><span>合计待填行</span></div></div>
<div class="bar">
  <input id="q" placeholder="搜索编号 / 问法 / 题干 / 知识点…" autocomplete="off">
  <button class="on" data-f="all">全部 {total}</button>
  <button data-f="gold">金标 {counts['gold']}</button>
  <button data-f="red">红队评审 {counts['red']}</button>
  <button data-f="pending">口径 {counts['pending']}</button>
  <button data-f="bank">题库 {counts['bank']}</button>
  <span class="count">显示 <b id="cnt">{total}</b> 行</span>
</div>
<div id="wrap">{''.join(body)}</div>
<div id="empty" class="empty" style="display:none">没有匹配的行，换个关键词试试。</div>
<script>
var cur='all', q=document.getElementById('q'), trs=[].slice.call(document.querySelectorAll('tbody tr'));
function apply(){{
  var kw=q.value.trim().toLowerCase(), n=0;
  trs.forEach(function(tr){{
    var okT=(cur==='all'||tr.dataset.t===cur);
    var okQ=(!kw||tr.dataset.s.indexOf(kw)>=0);
    tr.style.display=(okT&&okQ)?'':'none';
    if(okT&&okQ)n++;
  }});
  document.getElementById('cnt').textContent=n;
  [].slice.call(document.querySelectorAll('section')).forEach(function(s){{
    var visible=[].slice.call(s.querySelectorAll('tbody tr')).some(function(tr){{return tr.style.display!=='none'}});
    s.style.display=visible?'':'none';
  }});
  document.getElementById('empty').style.display=n?'none':'';
}}
q.addEventListener('input',apply);
[].slice.call(document.querySelectorAll('button[data-f]')).forEach(function(b){{
  b.addEventListener('click',function(){{
    cur=b.dataset.f;
    [].slice.call(document.querySelectorAll('button[data-f]')).forEach(function(x){{x.classList.remove('on')}});
    b.classList.add('on'); apply();
  }});
}});
</script></body></html>"""


def build_md(rows):
    lines = [
        "# 教研组待填清单 · %d 行" % len(rows), "",
        "> 与交付包里三张 .xlsx 一一对应。本清单用于过目，实际填写请在 xlsx 里完成。",
        "> 生成：`python tools/make_review_checklist.py`（表更新后重跑即同步）。", "",
        "| 表 | 行数 | 需填列 |", "|---|---|---|",
    ]
    for k, name, _, todo in SECTIONS:
        lines.append(f"| {name} | {sum(1 for x in rows if x['t']==k)} | {todo} |")
    lines += ["", f"**合计 {len(rows)} 行。**", ""]
    n = 0
    for k, name, purpose, todo in SECTIONS:
        sub = [x for x in rows if x["t"] == k]
        lines += [f"## {name}（{len(sub)} 行）", "", f"{purpose}；需填：{todo}。", "",
                  "| # | 编号 | 学段 / 类别 | 要判断的内容 | 当前值 / 参考 |",
                  "|---|---|---|---|---|"]
        for x in sub:
            n += 1
            lines.append(f"| {n} | {md_safe(x['id'])} | {md_safe(x['meta'])} | "
                         f"{md_safe(x['main'])} | {md_safe(x['ref'])} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    rows = collect()
    os.makedirs(PKG, exist_ok=True)
    io.open(OUT_HTML, "w", encoding="utf-8", newline="\n").write(build_html(rows))
    io.open(OUT_MD, "w", encoding="utf-8", newline="\n").write(build_md(rows))
    want = {"gold": 100, "red": 28, "pending": 2, "bank": 107}
    got = {k: sum(1 for x in rows if x["t"] == k) for k in want}
    print("待填清单行数：", got, "｜合计", len(rows))
    for k, v in want.items():
        if got[k] != v:
            print(f"  WARN: {k} 期望 {v}，实际 {got[k]}")
    print("输出：", OUT_HTML)
    print("输出：", OUT_MD)
    return 0 if got == want and len(rows) == 237 else 1


if __name__ == "__main__":
    raise SystemExit(main())
