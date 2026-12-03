-- =============================================================
-- 田园校本课程教学智能体 v0.1 · 组卷与埋点
-- 依赖: 001_schema.sql, 002_seed.sql
-- 执行: psql -f 004_paper.sql
--
-- 本文件做三件事:
--   1) 补 paper / paper_item / paper_issue 三张表 —— 没有"发了什么卷"，
--      作答率就没有分母，掌握度算不准。
--   2) 重建掌握度视图，分母改为"该组实际被派发的题数"。
--      原口径用"该知识点全库审核通过的题数"做分母: 题库有 14 题、
--      卷里只有 8 题时, 就算全对作答率也只有 8/14, 掌握度最高 0.87,
--      满分的学生永远到不了"已掌握"。这是必须修的口径错误。
--   3) qa_log 增加 confirm_flagged / pii_hit，并提供 hint 解锁与幂等提交函数。
-- =============================================================

CREATE TYPE paper_status_t AS ENUM ('draft', 'approved', 'retired');
CREATE TYPE paper_kind_t   AS ENUM ('baseline', 'dynamic', 'recheck');

-- =============================================================
-- 0. 题库的组卷属性
--    tier / est_sec / is_anchor 属于题目本身, 不是某一份卷的属性:
--    同一道题在不同卷里还是基础题, 还是 45 秒, 还是不是锚题。
-- =============================================================

ALTER TABLE question ADD COLUMN tier      tier_t   NOT NULL DEFAULT 'base';
ALTER TABLE question ADD COLUMN est_sec   smallint NOT NULL DEFAULT 45
  CHECK (est_sec BETWEEN 10 AND 600);
ALTER TABLE question ADD COLUMN is_anchor boolean  NOT NULL DEFAULT false;
-- 题目编码: 题库导出/教研沟通用的稳定业务键。没有它, 每次导出都会重复插
ALTER TABLE question ADD COLUMN code      text;
-- 布鲁姆层级。kp 表有这个字段, question 一直漏了, 而 005 的题库种子按它插入,
-- 组卷也要按它配比(记忆/理解/应用各占多少)。2026-12-03 实机跑 005 才暴露
ALTER TABLE question ADD COLUMN bloom     smallint CHECK (bloom BETWEEN 1 AND 6);

COMMENT ON COLUMN question.bloom IS '布鲁姆认知层级 1—6。组卷按此配比, 不能只靠难度';
COMMENT ON COLUMN question.is_anchor IS '锚题: 每份卷都出现的固定题。
  没有锚题, 各班平均分不可比, 因为卷子不一样';
COMMENT ON COLUMN question.est_sec IS '预估用时(秒)。组卷用它卡住 10 分钟上限';

CREATE INDEX idx_question_anchor ON question (band, is_anchor) WHERE is_anchor;
-- 不加 WHERE code IS NOT NULL: 部分唯一索引不能当 ON CONFLICT (code) 的仲裁者,
-- 005 用 code 做 UPSERT 会直接报 42P10。PG 里 NULL 互不相等, 完整唯一索引
-- 照样允许任意多行 code 为空, 存量数据不受影响。
CREATE UNIQUE INDEX uq_question_code ON question (code);

-- =============================================================
-- 1. 试卷
-- =============================================================

CREATE TABLE paper (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  topic_id     uuid  NOT NULL REFERENCES topic(id) ON DELETE CASCADE,
  band         band_t NOT NULL,
  kind         paper_kind_t NOT NULL DEFAULT 'dynamic',
  seed         int   NOT NULL DEFAULT 0,          -- 组卷随机种子, 保证可复现
  -- blueprint: {"kp_codes":[...],"total_items":8,"anchors":3,"base_ratio":0.7,"budget":480}
  blueprint    jsonb NOT NULL,
  est_sec      int   NOT NULL DEFAULT 0,
  status       paper_status_t NOT NULL DEFAULT 'draft',
  coverage_ok  boolean NOT NULL DEFAULT false,    -- 组卷时算好, 不让学生端去猜
  gaps         jsonb NOT NULL DEFAULT '[]',       -- 未覆盖的知识点及原因
  created_by   text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz
);
COMMENT ON TABLE paper IS '试卷。kind=baseline 的卷跨班共用, 班级间才有可比性';

CREATE TABLE paper_item (
  paper_id    uuid     NOT NULL REFERENCES paper(id) ON DELETE CASCADE,
  seq         smallint NOT NULL,
  question_id uuid     NOT NULL REFERENCES question(id),
  kp_id       uuid     NOT NULL REFERENCES kp(id),
  tier        tier_t   NOT NULL DEFAULT 'base',
  is_anchor   boolean  NOT NULL DEFAULT false,
  est_sec     smallint NOT NULL DEFAULT 45,
  PRIMARY KEY (paper_id, seq),
  UNIQUE (paper_id, question_id)                  -- 同一份卷内不许重题
);
COMMENT ON TABLE paper_item IS '卷内题。is_anchor 的题跨班相同, 是班级间比较的锚';

-- 覆盖面自检: 目标卡要求的知识点必须都在卷内, 否则不发布
CREATE OR REPLACE FUNCTION fn_paper_gaps(p_paper uuid) RETURNS text[] AS $$
  SELECT coalesce(array_agg(o.kp), '{}')
  FROM (
    SELECT DISTINCT x->>'kp_code' AS kp
    FROM topic_obj t, jsonb_array_elements(t.objectives) x
    WHERE t.topic_id = (SELECT topic_id FROM paper WHERE id = p_paper)
      AND t.band     = (SELECT band     FROM paper WHERE id = p_paper)
      AND x ? 'kp_code'
  ) o
  WHERE NOT EXISTS (
    SELECT 1 FROM paper_item pi JOIN kp ON kp.id = pi.kp_id
    WHERE pi.paper_id = p_paper AND kp.code = o.kp
  );
$$ LANGUAGE sql STABLE;
COMMENT ON FUNCTION fn_paper_gaps IS '返回该卷未覆盖的目标知识点。非空则不得发布';

-- =============================================================
-- 2. 派发: 卷内题快照
-- =============================================================

CREATE TABLE paper_issue (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  paper_id   uuid NOT NULL REFERENCES paper(id) ON DELETE CASCADE,
  class_id   uuid NOT NULL REFERENCES class(id) ON DELETE CASCADE,
  grp_id     uuid NOT NULL REFERENCES grp(id)   ON DELETE CASCADE,
  sess_id    uuid REFERENCES sess(id) ON DELETE SET NULL,
  -- 快照: 题库后来改了题干或答案键, 已发出去的卷不受影响
  items      jsonb NOT NULL,
  issued_at  timestamptz NOT NULL DEFAULT now(),
  due_at     timestamptz,
  closed_at  timestamptz,
  UNIQUE (paper_id, class_id, grp_id)
);
COMMENT ON TABLE paper_issue IS '一次派发。items 是快照, 这是历史可复现的前提';

CREATE INDEX idx_issue_class_grp ON paper_issue (class_id, grp_id, issued_at DESC);

CREATE OR REPLACE FUNCTION fn_issue_paper(p_paper uuid, p_class uuid, p_grp uuid,
                                          p_sess uuid DEFAULT NULL)
RETURNS uuid AS $$
DECLARE
  v_id    uuid;
  v_band  band_t;
  v_gaps  text[];
  v_items jsonb;
BEGIN
  SELECT band INTO v_band FROM paper WHERE id = p_paper AND status = 'approved';
  IF v_band IS NULL THEN
    RAISE EXCEPTION '试卷不存在或未审核通过: %', p_paper;
  END IF;

  v_gaps := fn_paper_gaps(p_paper);
  IF array_length(v_gaps, 1) > 0 THEN
    RAISE EXCEPTION '试卷未覆盖目标知识点 %, 不允许派发', v_gaps;
  END IF;

  -- 学段必须与班级一致, 否则学生会看到超出学段的内容
  IF NOT EXISTS (SELECT 1 FROM class WHERE id = p_class AND band = v_band) THEN
    RAISE EXCEPTION '班级学段与试卷学段不一致';
  END IF;

  SELECT jsonb_agg(jsonb_build_object(
           'seq', pi.seq, 'qid', pi.question_id, 'kp_id', pi.kp_id,
           'kp_code', kp.code, 'tier', pi.tier, 'anchor', pi.is_anchor,
           'est_sec', pi.est_sec) ORDER BY pi.seq)
  INTO v_items
  FROM paper_item pi JOIN kp ON kp.id = pi.kp_id
  WHERE pi.paper_id = p_paper;

  INSERT INTO paper_issue (paper_id, class_id, grp_id, sess_id, items)
  VALUES (p_paper, p_class, p_grp, p_sess, v_items)
  ON CONFLICT (paper_id, class_id, grp_id) DO UPDATE
    SET sess_id = coalesce(EXCLUDED.sess_id, paper_issue.sess_id)
  RETURNING id INTO v_id;

  RETURN v_id;
END;
$$ LANGUAGE plpgsql;
COMMENT ON FUNCTION fn_issue_paper IS '派发。重复调用返回同一 issue, 不重复建卷';

-- =============================================================
-- 3. 作答埋点
-- =============================================================

ALTER TABLE attempt ADD COLUMN issue_id uuid REFERENCES paper_issue(id) ON DELETE CASCADE;
ALTER TABLE attempt ADD COLUMN item_seq smallint;
ALTER TABLE attempt ADD COLUMN graded   boolean NOT NULL DEFAULT true;
ALTER TABLE attempt ADD COLUMN graded_at timestamptz;

-- 幂等性第二道: 即使客户端生成的 attempt_uid 变了, 同一卷同一题也只算一次
CREATE UNIQUE INDEX uq_attempt_issue_q ON attempt (issue_id, question_id)
  WHERE issue_id IS NOT NULL;

ALTER TABLE attempt ADD CONSTRAINT attempt_correct_needs_grade_chk CHECK (
  is_correct IS NOT TRUE OR graded
);
COMMENT ON COLUMN attempt.graded IS '主观题未批改前置 false。未批改不得计入正确率,
  否则"没批"会被算成"答错", 直接污染掌握度';

-- 幂等提交 + 服务端判卷
CREATE OR REPLACE FUNCTION fn_submit_attempt(p_issue uuid, p_question uuid,
                                             p_answer jsonb,
                                             p_duration_ms int DEFAULT 0,
                                             p_client_ts timestamptz DEFAULT NULL)
RETURNS TABLE (attempt_id bigint, is_correct boolean, graded boolean, deduped boolean) AS $$
DECLARE
  v_qid      uuid;
  v_type     q_type_t;
  v_key      jsonb;
  v_ok       boolean;
  v_graded   boolean;
  v_existing attempt;
  v_uid      text;
BEGIN
  -- 从派发快照里认这道题。paper_issue 没有 question_id 列（题目在 items JSON 里），
  -- 原来写的是 SELECT question_id，一调用就报 42703——实机跑之前没人发现。
  SELECT (e->>'qid')::uuid INTO v_qid FROM paper_issue, jsonb_array_elements(items) e
  WHERE paper_issue.id = p_issue AND (e->>'qid')::uuid = p_question LIMIT 1;
  IF v_qid IS NULL THEN
    RAISE EXCEPTION '该题不在本次派发的卷内: %', p_question;
  END IF;

  SELECT * INTO v_existing FROM attempt
  WHERE issue_id = p_issue AND question_id = p_question;
  IF FOUND THEN
    RETURN QUERY SELECT v_existing.id, v_existing.is_correct,
                        v_existing.graded, true;
    RETURN;
  END IF;

  SELECT type, answer INTO v_type, v_key FROM question WHERE id = p_question;

  IF v_type IN ('single', 'multi', 'judge', 'sort') THEN
    -- 顺序无关的集合比较, 多选题不会因为选项顺序被误判
    v_ok := (
      SELECT array_agg(x ORDER BY x) FROM jsonb_array_elements_text(p_answer) x
    ) IS NOT DISTINCT FROM (
      SELECT array_agg(y ORDER BY y) FROM jsonb_array_elements_text(v_key) y
    );
    v_graded := true;
  ELSE
    v_ok := false;        -- 主观题: 先记未批改, 由教师 fn_grade_attempt 给分
    v_graded := false;
  END IF;

  v_uid := encode(digest(p_issue::text || '|' || p_question::text, 'sha1'), 'hex');

  RETURN QUERY
  INSERT INTO attempt (attempt_uid, issue_id, question_id, class_id, grp_id,
                       sess_id, item_seq, answer, is_correct, graded,
                       duration_ms, client_ts)
  SELECT v_uid, p_issue, p_question, i.class_id, i.grp_id, i.sess_id,
         (e->>'seq')::smallint, p_answer, v_ok, v_graded,
         p_duration_ms, p_client_ts
  FROM paper_issue i, jsonb_array_elements(i.items) e
  WHERE i.id = p_issue AND (e->>'qid')::uuid = p_question
  RETURNING attempt.id, attempt.is_correct, attempt.graded, false;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION fn_grade_attempt(p_issue uuid, p_question uuid,
                                           p_correct boolean)
RETURNS void AS $$
  UPDATE attempt
     SET is_correct = p_correct, graded = true, graded_at = now()
   WHERE issue_id = p_issue AND question_id = p_question;
$$ LANGUAGE sql;

-- =============================================================
-- 4. 答疑埋点
-- =============================================================

ALTER TABLE qa_log ADD COLUMN kp_id uuid REFERENCES kp(id) ON DELETE SET NULL;
ALTER TABLE qa_log ADD COLUMN confirm_flagged boolean NOT NULL DEFAULT false;
ALTER TABLE qa_log ADD COLUMN pii_hit smallint NOT NULL DEFAULT 0;
ALTER TABLE qa_log ADD COLUMN hint_revealed_at timestamptz;

COMMENT ON COLUMN qa_log.hint_level IS '学生实际看到的最深层级, 不是系统生成了几级。
  只写初始值的话, "哪个知识点上全班卡在 L2" 永远算不出来';
COMMENT ON COLUMN qa_log.transferred IS '真正转人工(安全拦截/认不出/无知识点)。
  操作类的"请与教师确认"记 confirm_flagged, 不能混进转人工率';
COMMENT ON COLUMN qa_log.pii_hit IS '入库前脱敏命中次数。持续偏高说明学生习惯在提问里带姓名';

-- 学生点"还是不会"时上调层级。只增不减, 防止前端重发把层级刷低
CREATE OR REPLACE FUNCTION fn_reveal_hint(p_qa bigint, p_level smallint)
RETURNS smallint AS $$
DECLARE v_level smallint;
BEGIN
  IF p_level NOT BETWEEN 1 AND 3 THEN
    RAISE EXCEPTION 'hint level 只能是 1/2/3, 收到 %', p_level;
  END IF;
  UPDATE qa_log
     SET hint_level = greatest(hint_level, p_level),
         hint_revealed_at = now()
   WHERE id = p_qa
  RETURNING hint_level INTO v_level;
  RETURN v_level;
END;
$$ LANGUAGE plpgsql;

-- =============================================================
-- 5. 重建聚合视图(口径修正)
-- =============================================================

DROP VIEW IF EXISTS v_class_weak_kp CASCADE;
DROP VIEW IF EXISTS v_class_kp_mastery CASCADE;
DROP VIEW IF EXISTS v_grp_kp_mastery CASCADE;

-- 小组 × 知识点。分母 = 该组被派发的题数, 不是题库总题数
CREATE OR REPLACE VIEW v_grp_kp_mastery AS
WITH it AS (
  SELECT i.id AS issue_id, i.class_id, i.grp_id, p.topic_id, p.band,
         e->>'qid' AS qid, e->>'kp_code' AS kp_code
  FROM paper_issue i
  JOIN paper p ON p.id = i.paper_id,
       jsonb_array_elements(i.items) e
),
agg AS (
  SELECT it.topic_id, it.band, it.class_id, it.grp_id, it.kp_code,
         count(*)::numeric                                   AS n_assigned,
         count(a.id)::numeric                                AS n_answered,
         count(a.id) FILTER (WHERE a.graded)::numeric        AS n_graded,
         count(*) FILTER (WHERE a.graded AND a.is_correct)::numeric AS n_correct
  FROM it
  LEFT JOIN attempt a
         ON a.issue_id = it.issue_id
        AND a.question_id::text = it.qid
  GROUP BY 1, 2, 3, 4, 5
)
SELECT agg.topic_id, agg.band, agg.class_id, agg.grp_id,
       kp.id AS kp_id, kp.code AS kp_code, kp.name AS kp_name,
       agg.n_answered::int,
       agg.n_graded::int,
       round(agg.n_correct / nullif(agg.n_graded, 0), 4)                    AS acc_rate,
       round(agg.n_answered / nullif(agg.n_assigned, 0), 4)                 AS answer_rate,
       round(0.7 * (agg.n_correct / nullif(agg.n_graded, 0))
           + 0.3 * (agg.n_answered / nullif(agg.n_assigned, 0)), 4)         AS mastery,
       (agg.n_graded >= 3)                                                  AS enough_sample
FROM agg
JOIN kp ON kp.code = agg.kp_code;
COMMENT ON VIEW v_grp_kp_mastery IS 'n_graded<3 时 enough_sample=false, 只展示不参与薄弱点排序。
  一个知识点在单份卷里通常只有 1-2 题, 单卷算出来的百分比是假精度';

CREATE OR REPLACE VIEW v_class_kp_mastery AS
SELECT topic_id, band, class_id, kp_id, kp_code, kp_name,
       round(avg(mastery), 4)                 AS mastery,
       sum(n_graded)::int                     AS n_graded,
       count(*) FILTER (WHERE enough_sample)  AS n_grp
FROM v_grp_kp_mastery
GROUP BY topic_id, band, class_id, kp_id, kp_code, kp_name;

CREATE OR REPLACE VIEW v_class_weak_kp AS
SELECT topic_id, band, class_id, kp_id, kp_code, kp_name, mastery, acc_rate, n_graded,
       row_number() OVER (PARTITION BY class_id, topic_id
                          ORDER BY acc_rate ASC, mastery ASC) AS rk
FROM v_grp_kp_mastery
WHERE enough_sample;

-- 错项分布: 教学价值高于正确率
DROP VIEW IF EXISTS v_distractor_dist CASCADE;
CREATE OR REPLACE VIEW v_distractor_dist AS
SELECT a.class_id, q.id AS question_id, q.kp_id, q.band,
       a.answer->>0 AS chosen,
       q.distractor_diag->>(a.answer->>0) AS diagnosis,
       count(*) AS n
FROM attempt a
JOIN question q ON q.id = a.question_id
WHERE a.graded AND NOT a.is_correct
GROUP BY 1, 2, 3, 4, 5, 6;

-- 答疑卡点: 按小组, 不按班级。班级平均会把"某一组全没懂"平均掉
CREATE OR REPLACE VIEW v_qa_stuck AS
SELECT class_id, grp_id, kp_id,
       count(*)                                                            AS n,
       round(count(*) FILTER (WHERE hint_level >= 2)::numeric / count(*), 3) AS l2plus_rate,
       round(count(*) FILTER (WHERE transferred)::numeric / count(*), 3)     AS transfer_rate,
       round(avg(hint_level), 2)                                           AS avg_hint
FROM qa_log
GROUP BY 1, 2, 3;
COMMENT ON VIEW v_qa_stuck IS 'l2plus_rate 高 = 第一级提示没指到点子上, 该重讲而不是加练习题';

-- 题目体检: 全错且用时极短, 先怀疑题, 不要先怀疑学生
CREATE OR REPLACE VIEW v_item_health AS
SELECT q.id AS question_id, q.kp_id, q.type,
       count(*)::int                       AS n,
       round(avg(a.is_correct::int), 3)    AS acc,
       round(avg(a.duration_ms) / 1000.0, 1) AS avg_sec,
       round(pi.est_sec, 0)                AS est_sec,
       CASE
         WHEN avg(a.is_correct::int) <= 0.2 AND avg(a.duration_ms) < pi.est_sec * 400
           THEN '疑似题干歧义或答案键错误'
         WHEN avg(a.is_correct::int) = 1.0 AND avg(a.duration_ms) < pi.est_sec * 300
           THEN '过于简单, 无区分度'
       END AS flag
FROM attempt a
JOIN question q ON q.id = a.question_id
-- 一道题可能出现在多份卷里, 先把 est_sec 收敛成一行再 join, 否则 attempt 会被放大
LEFT JOIN (
  SELECT question_id, avg(est_sec)::numeric AS est_sec
  FROM paper_item GROUP BY question_id
) pi ON pi.question_id = q.id
WHERE a.graded
GROUP BY q.id, q.kp_id, q.type, pi.est_sec
HAVING count(*) >= 3;

-- =============================================================
-- 6. 上线前自检
-- =============================================================
-- 1) 有 attempt 但没有 issue 的脏数据(应为 0, 否则说明有绕过派发的入口)
--    SELECT count(*) FROM attempt WHERE issue_id IS NULL;
-- 2) 已发布但覆盖不全的卷(应为 0)
--    SELECT id FROM paper WHERE status='approved'
--     AND array_length(fn_paper_gaps(id),1) > 0;
-- 3) 未批改却已判对(应为 0, 约束保证)
--    SELECT count(*) FROM attempt WHERE is_correct AND NOT graded;
