# -*- coding: utf-8 -*-
"""把 assess/questions.json 导出成 SQL 种子，避免题库要维护两份。

    python tools/export_bank_sql.py > db/005_bank_seed.sql

按 question.code 做 UPSERT：重跑不会重复插，改题干重跑会覆盖。
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def q(text) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def j(obj) -> str:
    if obj is None:
        return "NULL"
    return q(json.dumps(obj, ensure_ascii=False)) + "::jsonb"


def main() -> int:
    src = os.path.join(ROOT, "assess", "questions.json")
    data = json.load(open(src, encoding="utf-8"))
    topic = data["meta"]["topic"]

    out = [
        "-- 由 tools/export_bank_sql.py 自动生成，请勿手改。",
        f"-- 来源: assess/questions.json（{len(data['questions'])} 道题）",
        "-- 依赖: 001_schema.sql, 002_seed.sql, 004_paper.sql",
        "",
        "BEGIN;",
        "",
    ]

    for x in data["questions"]:
        ans = x["answer"]
        bloom = int(x.get("bloom") or 2)
        approved = x["status"] == "approved"
        out.append(f"""INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT {q(x['id'])}, t.id, {q(x['band'])},
       (SELECT id FROM kp WHERE code = {q(x['kp'])}),
       {q(x['type'])}, {q(x['stem'])},
       {j(x.get('options'))}, {j(ans)}, {j(x.get('distractor_diag'))},
       {min(5, max(1, bloom))}, {bloom},
       {q(x['status'])}, {q(x.get('source', 'manual'))},
       {q(x.get('tier', 'base'))}, {int(x.get('est_sec') or 45)},
       {'true' if x.get('anchor') else 'false'},
       {q('教研组') if approved else 'NULL'},
       {'now() - interval \'7 day\'' if approved else 'NULL'}
FROM topic t WHERE t.code = {q(topic)}
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();""")
        out.append("")

    out.append("COMMIT;")
    out.append("")
    out.append(f"-- 共 {len(data['questions'])} 条")
    sys.stdout.write("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
