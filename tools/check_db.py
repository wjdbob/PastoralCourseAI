"""在真 PostgreSQL 上验一遍数据层：C13 作答、C14 掌握度、C18 学期末清理。

为什么不是普通 SQL 脚本：这三件事的顺序本身就是要验的东西——
「先聚合后删」如果写反了，明细没了、快照也没落，事后无法发现。
所以这里真的建一份卷、派发、作答、聚合、清理，再逐条核对数字。

全程在一个事务里，最后 ROLLBACK，不留脏数据。任何一步不对就返回非 0。

用法：
    python tools/check_db.py --db garden_ai
"""
from __future__ import annotations

import argparse
import sys

import pg8000.native as pg

TERM = "2026-2027-1"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="garden_ai")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=55432)
    ap.add_argument("--user", default="postgres")
    a = ap.parse_args(argv)

    c = pg.Connection(user=a.user, host=a.host, port=a.port, database=a.db)
    ok = True

    def chk(name: str, cond: bool, got="") -> None:
        nonlocal ok
        ok = ok and cond
        print(("  PASS  " if cond else "  FAIL  ") + name + (f"　→ {got}" if got else ""))

    c.run("begin")

    # ---- 1. 建一份 5-6 的卷 ----
    # fn_issue_paper 会拒发"没覆盖目标知识点"的卷，所以必须按目标卡把 5 个知识点
    # 都覆盖上；主知识点放 3 道，才够 C14 的 n_graded >= 3 门槛。
    c.run("""
        insert into paper(topic_id, band, kind, seed, blueprint, est_sec, status, coverage_ok)
        select id, '5-6', 'baseline', 7, '{"probe":true}'::jsonb, 300, 'approved', true
        from topic limit 1
    """)
    pid = c.run("select id from paper order by created_at desc limit 1")[0][0]
    main_kp = "SCI-5-6-01"
    c.run("""
        insert into paper_item(paper_id, seq, question_id, kp_id, tier, is_anchor, est_sec)
        select :pid, row_number() over (order by q.code), q.id, q.kp_id, 'base', false, 45
        from (select id, code, kp_id from question
              where band = '5-6' and kp_id = (select id from kp where code = :mk)
              order by code limit 3) q
    """, pid=pid, mk=main_kp)
    c.run("""
        insert into paper_item(paper_id, seq, question_id, kp_id, tier, is_anchor, est_sec)
        select :pid, 3 + row_number() over (order by q.code), q.id, q.kp_id, 'base', false, 45
        from (select distinct on (q.kp_id) q.id, q.code, q.kp_id
              from question q
              where q.band = '5-6' and q.kp_id <> (select id from kp where code = :mk)
                and q.kp_id in (select k.id from kp k where k.code in (
                      select distinct e->>'kp_code' from topic_obj o,
                             jsonb_array_elements(o.objectives) e
                      where o.band = '5-6'))
              order by q.kp_id, q.code) q
    """, pid=pid, mk=main_kp)

    n_item = c.run("select count(*) from paper_item where paper_id = :p", p=pid)[0][0]
    chk("建卷：覆盖全部目标知识点（主知识点 3 道 + 其余各 1 道）", n_item >= 6, n_item)
    chk("建卷：恰好 5 个知识点入卷",
        c.run("select count(distinct kp_id) from paper_item where paper_id = :p", p=pid)[0][0] == 5)

    # ---- 2. 派发给某一个组 ----
    cls = c.run("select id from class where code = 'C506-01'")[0][0]
    grp = c.run("select id from grp where class_id = :c order by code limit 1", c=cls)[0][0]
    issue = c.run("select fn_issue_paper(:p, :c, :g)", p=pid, c=cls, g=grp)[0][0]
    chk("派发：返回 issue", bool(issue))
    chk("派发幂等：重复派发返回同一个 issue",
        c.run("select fn_issue_paper(:p, :c, :g)", p=pid, c=cls, g=grp)[0][0] == issue)

    # ---- 3. 作答：主知识点的 3 道里对 2 道 ----
    qids = [r[0] for r in c.run(
        "select question_id from paper_item where paper_id = :p order by seq", p=pid)]
    for i, q in enumerate(qids):
        c.run("select fn_submit_attempt(:i, :q, '[\"A\"]'::jsonb, 30000)",
              i=issue, q=q)
        c.run("select fn_grade_attempt(:i, :q, :ok)", i=issue, q=q, ok=(i < 2))
    n_att = c.run("select count(*) from attempt where issue_id = :i", i=issue)[0][0]
    chk(f"作答：{len(qids)} 条明细落库", n_att == len(qids), n_att)
    c.run("select fn_submit_attempt(:i, :q, '[\"A\"]'::jsonb, 30000)",
          i=issue, q=qids[0])
    dup = c.run("select count(*) from attempt where issue_id = :i and question_id = :q",
                i=issue, q=qids[0])[0][0]
    chk("作答幂等：同一题重复提交不新增行", dup == 1, dup)

    # ---- 4. 掌握度 ----
    m = c.run("select n_answered, n_graded, acc_rate, enough_sample from v_grp_kp_mastery "
              "where grp_id = :g and kp_code = :k", g=grp, k=main_kp)
    chk("掌握度：视图有这一组这个知识点的记录", len(m) == 1, len(m))
    if m:
        n_ans, n_grd, acc, enough = m[0]
        chk("掌握度：作答数 3", n_ans == 3, n_ans)
        chk("掌握度：正确率 2/3", abs(float(acc) - 0.6667) < 0.001, acc)
        chk("掌握度：样本 3 条达到门槛", bool(enough))

    # ---- 5. 学期末清理：先落快照，再删明细 ----
    r = c.run("select * from purge_term_detail(:t)", t=TERM)[0]
    att_del, qa_del, snap = r
    chk(f"清理：删掉 {len(qids)} 条作答", att_del == len(qids), att_del)
    chk("清理：快照落了行（聚合在删之前）", snap > 0, snap)
    chk("清理：明细真的没了",
        c.run("select count(*) from attempt where issue_id = :i", i=issue)[0][0] == 0)
    chk("清理：快照里还留着这组的掌握度",
        c.run("select count(*) from kp_mastery_snapshot where grp_id = :g and term = :t",
              g=grp, t=TERM)[0][0] > 0)

    c.run("rollback")
    chk("回滚：库里没留下测试数据",
        c.run("select count(*) from paper where blueprint ? 'probe'")[0][0] == 0)

    print("\n" + ("全部通过" if ok else "有失败项"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
