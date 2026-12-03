"""按顺序执行 db/*.sql，把出错位置指到具体行。

本机没有 psql，用 pg8000 的简单查询协议整份送进去——这样 `$$ ... $$` 里的
plpgsql 分号不会被误切。出错时从 PG 的报错里取 LINE 号，映射回源文件，
否则 400 行的函数体只知道"某处语法错"，等于没说。

用法：
    python tools/run_sql.py --db garden_ai db/001_schema.sql db/002_seed.sql
    python tools/run_sql.py --db garden_ai --all
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys

import pg8000.native as pg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PORT = int(os.environ.get("PGPORT", "55432"))


def connect(db: str, user="postgres", host="127.0.0.1", port=DEFAULT_PORT):
    return pg.Connection(user=user, host=host, port=port, database=db)


def ensure_db(name: str, **kw) -> None:
    c = connect("postgres", **kw)
    rows = c.run("select 1 from pg_database where datname = :n", n=name)
    if not rows:
        c.run(f'create database "{name}"')
        print(f"建库 {name}")
    else:
        print(f"库已存在 {name}")


def run_file(conn, path: str) -> bool:
    sql = open(path, encoding="utf-8").read()
    try:
        rows = conn.run(sql)
        # 003 这类校验脚本的产出就是结果集（seq/check_name/result/detail），
        # 不打印的话"跑了但没看见"等于没跑。
        if rows:
            for r in rows:
                cells = ["" if v is None else str(v) for v in r]
                print("   " + " | ".join(cells))
        return True
    except Exception as e:  # noqa: BLE001 —— 要把 PG 的原文报给用户
        msg = str(e)
        m = re.search(r"LINE (\d+)", msg)
        where = ""
        if m:
            ln = int(m.group(1))
            lines = sql.splitlines()
            # PG 的 LINE 是从语句开头算的；文件只有一条语句时可直接映射
            for i in range(max(0, ln - 3), min(len(lines), ln + 2)):
                mark = ">>" if i + 1 == ln else "  "
                where += f"\n{mark} {i + 1:4d}| {lines[i]}"
        print(f"\n⛔ {os.path.basename(path)}")
        print(f"   {msg.splitlines()[0]}{where}")
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="garden_ai")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--user", default="postgres")
    ap.add_argument("--all", action="store_true", help="按文件名顺序跑 db/*.sql")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args(argv)

    kw = dict(user=a.user, host=a.host, port=a.port)
    files = a.files
    if a.all:
        files = sorted(glob.glob(os.path.join(ROOT, "db", "0*.sql")))
        # 003 是"导入后自检"，必须在 002/004/005 之后跑，否则它查的是空库，
        # 12 项里"题目审核完成率"会印出 approved 0 / 共 0，看着像没数据。
        files.sort(key=lambda p: (os.path.basename(p).startswith("003"), p))
    if not files:
        ap.print_help()
        return 2

    ensure_db(a.db, **kw)
    conn = connect(a.db, **kw)
    ok = True
    for f in files:
        name = os.path.basename(f)
        good = run_file(conn, f)
        print(("✅ " if good else "❌ ") + name)
        ok = ok and good
        if not good:
            break           # 前一份建表失败，后面跑也是同样的报错，别刷屏
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
