# -*- coding: utf-8 -*-
"""把 answer/rules.json 的 risk_rule 同步进 db/002_seed.sql。

`rules.json` 是唯一真源，SQL 是它的一份投影。以前靠人手两边改，
这轮就漏了 3 条（ingest / injury / 新增 chem）。改成脚本之后：

    python tools/sync_rules.py            # 重写 SQL 区块
    python tools/sync_rules.py --check    # 只校验，不同步则退出码 1（给 CI 用）

`--check` 比较的是**生成结果**，不是逐个 pattern 在全文里搜——
后者查不出 SQL 里多了一条、少了一条、或者顺序错位。
"""
from __future__ import annotations

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(ROOT, "answer", "rules.json")
SEED = os.path.join(ROOT, "db", "002_seed.sql")
MARK = "INSERT INTO risk_rule"


def _q(s: str) -> str:
    """SQL 单引号字符串转义。"""
    return "'" + s.replace("'", "''") + "'"


def render(rule_rows: list) -> str:
    """按 rules.json 顺序生成整段 INSERT。"""
    lines = ["INSERT INTO risk_rule (category, pattern, level, reply_template) VALUES"]
    for i, r in enumerate(rule_rows):
        last = i == len(rule_rows) - 1
        if r.get("sql_comment"):
            lines.append("-- " + r["sql_comment"])
        lines.append(f"({_q(r['category'])},{_q(r['pattern'])},{_q(r['level'])},")
        lines.append(" " + _q(r["reply"]) + (");" if last else "),"))
    return "\n".join(lines)


def _split(sql: str) -> tuple:
    """返回 (前缀, 旧区块, 后缀)。区块以 MARK 行起、以 `');` 行止。"""
    start = sql.index(MARK)
    lines = sql[start:].split("\n")
    end_i = None
    for i, ln in enumerate(lines):
        if i > 0 and ln.strip().endswith(");"):
            end_i = i
            break
    if end_i is None:
        raise ValueError("找不到 risk_rule 区块结尾（'); 行）")
    block = "\n".join(lines[: end_i + 1])
    return sql[:start], block, "\n".join(lines[end_i + 1:])


def main(check: bool = False) -> int:
    rules = json.load(io.open(RULES, encoding="utf-8"))["risk_rules"]
    sql = io.open(SEED, encoding="utf-8").read()
    head, old, tail = _split(sql)
    new = render(rules)

    if old.strip() == new.strip():
        print(f"risk_rule 已同步：{len(rules)} 条，SQL 与 rules.json 逐字一致")
        return 0
    if check:
        old_lines = old.strip().split("\n")
        new_lines = new.strip().split("\n")
        diff = [(i + 1, a, b) for i, (a, b) in
                enumerate(zip(old_lines + [""] * 99, new_lines + [""] * 99))
                if a != b and i < max(len(old_lines), len(new_lines))]
        print(f"不同步：rules.json {len(rules)} 条，SQL 区块 {len(old_lines)} 行，"
              f"差异 {len(diff)} 行")
        for i, a, b in diff[:8]:
            print(f"  行{i} SQL: {a[:100]}")
            print(f"  行{i} 期望: {b[:100]}")
        return 1

    io.open(SEED, "w", encoding="utf-8", newline="\n").write(head + new + "\n" + tail)
    print(f"已同步 {len(rules)} 条规则到 db/002_seed.sql")
    return 0


if __name__ == "__main__":
    sys.exit(main(check="--check" in sys.argv))
