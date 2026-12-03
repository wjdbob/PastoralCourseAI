-- =============================================================
-- 田园校本课程教学智能体 v0.1 · 数据库结构
-- DB: PostgreSQL 14+ / 扩展: pgcrypto, vector
-- 执行顺序: 001_schema.sql -> 002_seed.sql
-- 设计原则:
--   1) 全库不含任何个人标识(姓名/学号/手机号/人脸)。只到"班级-小组-会话"。
--   2) 三种模式共用同一套对象, 不允许各模式自带表。
--   3) 所有 AI 生成物先落 draft, 经审核才可进入学生端。
-- =============================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- -------------------------------------------------------------
-- 枚举
-- band_t 的顺序有意义: '3-4' < '5-6' < '7-9', 用于学段越界比较
-- -------------------------------------------------------------
CREATE TYPE band_t         AS ENUM ('3-4', '5-6', '7-9');
CREATE TYPE subject_t      AS ENUM ('science', 'biology', 'labor', 'chinese', 'math', 'cross');
CREATE TYPE topic_status_t AS ENUM ('draft', 'published', 'archived');
CREATE TYPE qa_type_t      AS ENUM ('fact', 'concept', 'operation', 'safety');
CREATE TYPE risk_t         AS ENUM ('allow', 'confirm', 'block');
CREATE TYPE q_status_t     AS ENUM ('draft', 'approved', 'rejected', 'retired');
CREATE TYPE q_type_t       AS ENUM ('single', 'multi', 'judge', 'sort', 'short', 'image');
CREATE TYPE tier_t         AS ENUM ('base', 'challenge');

-- -------------------------------------------------------------
-- 0. 通用触发器: updated_at
-- -------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_touch_updated_at() RETURNS trigger AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- =============================================================
-- 1. 组织(匿名)
-- =============================================================

CREATE TABLE class (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code       text      NOT NULL UNIQUE,          -- 如 C506-01
  name       text      NOT NULL,                 -- 如 五年级1班
  band       band_t    NOT NULL,
  grade      smallint  NOT NULL CHECK (grade BETWEEN 3 AND 9),
  term       text      NOT NULL,                 -- 如 2026-2027-1
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz,
  -- 学段与年级必须自洽, 防止建错班导致分层错位
  CONSTRAINT class_band_grade_chk CHECK (
       (band = '3-4' AND grade IN (3, 4))
    OR (band = '5-6' AND grade IN (5, 6))
    OR (band = '7-9' AND grade BETWEEN 7 AND 9)
  )
);
COMMENT ON TABLE class IS '班级。无教师姓名、无班主任信息, 教师归属走账号体系不进本库';

CREATE TABLE grp (
  id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  class_id  uuid     NOT NULL REFERENCES class(id) ON DELETE CASCADE,
  code      text     NOT NULL,                   -- 如 G03
  name      text,                                -- 如 第3组
  size      smallint CHECK (size BETWEEN 1 AND 8),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (class_id, code)
);
COMMENT ON TABLE grp IS '小组, 3-5 人。这是完全匿名策略下看板能下钻到的最细粒度';

CREATE TABLE sess (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  class_id   uuid     NOT NULL REFERENCES class(id) ON DELETE CASCADE,
  grp_id     uuid     NOT NULL REFERENCES grp(id)   ON DELETE CASCADE,
  device_tag text,                               -- 设备编号, 用于排查; 不含个人信息
  started_at timestamptz NOT NULL DEFAULT now(),
  ended_at   timestamptz                         -- 退出即清屏, 同时写此字段
);
COMMENT ON TABLE sess IS '一次使用会话。小组共用设备时靠它区分"这一轮是谁在用"';

CREATE INDEX idx_sess_grp ON sess (grp_id, started_at DESC);

-- =============================================================
-- 2. 课题与目标卡
-- =============================================================

CREATE TABLE topic (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code       text          NOT NULL UNIQUE,      -- 如 T-TOM-01
  name       text          NOT NULL,             -- 如 番茄从开花到结果
  crop       text,                               -- 如 番茄
  season     text,                               -- 如 春季/秋季
  term       text,
  status     topic_status_t NOT NULL DEFAULT 'draft',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE topic IS '课题。题目本身不分学段, 分层信息落在 topic_obj';

CREATE TRIGGER topic_touch BEFORE UPDATE ON topic
  FOR EACH ROW EXECUTE FUNCTION trg_touch_updated_at();

CREATE TABLE topic_obj (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  topic_id         uuid     NOT NULL REFERENCES topic(id) ON DELETE CASCADE,
  band             band_t   NOT NULL,
  main_subject     subject_t NOT NULL,
  aux_subjects     subject_t[] NOT NULL DEFAULT '{}',
  periods          smallint NOT NULL CHECK (periods BETWEEN 1 AND 12),
  curriculum_refs  text[]   NOT NULL DEFAULT '{}',   -- 课标条目号, 如 {"3.2.1","5.1.3"}
  -- objectives: [{"verb":"说出","content":"番茄植株由根茎叶花果实种子组成","kp_code":"SCI-3-4-01"}]
  objectives       jsonb    NOT NULL,
  key_points       text[]   NOT NULL DEFAULT '{}',
  difficult_points text[]   NOT NULL DEFAULT '{}',
  field_activity   text,
  assessment_note  text,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (topic_id, band),
  CONSTRAINT topic_obj_objectives_arr_chk CHECK (jsonb_typeof(objectives) = 'array'),
  -- 空目标卡不允许存在: 这是"未填学段不可被调用"的硬保障
  CONSTRAINT topic_obj_objectives_not_empty_chk CHECK (jsonb_array_length(objectives) >= 1)
);
COMMENT ON TABLE topic_obj IS '目标卡。一个课题×一个学段一张, 是备课生成的硬锚点, 模型不得改写';

CREATE TRIGGER topic_obj_touch BEFORE UPDATE ON topic_obj
  FOR EACH ROW EXECUTE FUNCTION trg_touch_updated_at();

CREATE INDEX idx_topic_obj_topic ON topic_obj (topic_id, band);

-- =============================================================
-- 3. 知识点与学段术语白名单
-- =============================================================

CREATE TABLE kp (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code           text      NOT NULL UNIQUE,      -- 如 SCI-5-6-01
  band           band_t    NOT NULL,
  subject        subject_t NOT NULL,
  name           text      NOT NULL,
  curriculum_ref text,                           -- 课标条目号(只引编号与短标题, 不复制正文)
  descr          text,
  bloom          smallint CHECK (bloom BETWEEN 1 AND 6),  -- 布鲁姆认知层级
  embedding      vector(1024),                   -- 维度须与所选 embedding 模型一致
  created_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE kp IS '知识点库。band 是硬过滤条件, 检索时必须先按 band 过滤再算相似度';

CREATE INDEX idx_kp_band_subject ON kp (band, subject);
CREATE INDEX idx_kp_embedding ON kp USING ivfflat (embedding vector_cosine_ops) WITH (lists = 20);

CREATE TABLE band_term (
  id         serial PRIMARY KEY,
  term       text   NOT NULL,                    -- 术语, 如 源库关系
  min_band   band_t NOT NULL,                    -- 最早可出现的学段
  note       text,
  UNIQUE (term, min_band)
);
COMMENT ON TABLE band_term IS 'Guardrail 闸三: 学段越界词表。band_t 的枚举顺序决定大小比较';

-- =============================================================
-- 4. 任务卡
-- =============================================================

CREATE TABLE task_card (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  topic_id      uuid     NOT NULL REFERENCES topic(id) ON DELETE CASCADE,
  band          band_t   NOT NULL,
  seq           smallint NOT NULL,
  title         text     NOT NULL,
  kp_ids        uuid[]   NOT NULL DEFAULT '{}',
  minutes       smallint CHECK (minutes BETWEEN 5 AND 180),
  materials     text[]   NOT NULL DEFAULT '{}',
  safety_note   text     NOT NULL,
  done_criteria text     NOT NULL,               -- 必须可观察, 如"每株主茎绑1处, 结扣不勒茎"
  tier          tier_t   NOT NULL DEFAULT 'base',
  printable     boolean  NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (topic_id, band, seq, tier),
  CONSTRAINT task_card_kp_not_empty_chk CHECK (cardinality(kp_ids) >= 1)
);
COMMENT ON TABLE task_card IS '任务卡。粒度=一次下地一张; 至少挂 1 个知识点';

CREATE TRIGGER task_card_touch BEFORE UPDATE ON task_card
  FOR EACH ROW EXECUTE FUNCTION trg_touch_updated_at();

-- 数组无法建外键, 用触发器保证 kp_ids 全部存在且学段一致
CREATE OR REPLACE FUNCTION trg_check_task_kp() RETURNS trigger AS $$
DECLARE bad int;
BEGIN
  SELECT count(*) INTO bad
  FROM unnest(NEW.kp_ids) AS u(kp_id)
  LEFT JOIN kp ON kp.id = u.kp_id
  WHERE kp.id IS NULL OR kp.band <> NEW.band;
  IF bad > 0 THEN
    RAISE EXCEPTION 'task_card.kp_ids 中存在不存在或学段不匹配的知识点 (% 个)', bad;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER task_card_kp_chk BEFORE INSERT OR UPDATE ON task_card
  FOR EACH ROW EXECUTE FUNCTION trg_check_task_kp();

CREATE INDEX idx_task_card_topic_band ON task_card (topic_id, band, seq);

-- =============================================================
-- 5. 题目
-- =============================================================

CREATE TABLE question (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  topic_id        uuid     NOT NULL REFERENCES topic(id) ON DELETE CASCADE,
  band            band_t   NOT NULL,
  kp_id           uuid     NOT NULL REFERENCES kp(id),
  type            q_type_t NOT NULL,
  stem            text     NOT NULL,
  options         jsonb,                          -- [{"key":"A","text":"..."}]
  answer          jsonb    NOT NULL,              -- ["A"] 或 {"text":"..."}
  distractor_diag jsonb,                          -- {"B":"混淆光照与水分因素"}
  difficulty      smallint CHECK (difficulty BETWEEN 1 AND 5),
  status          q_status_t NOT NULL DEFAULT 'draft',
  source          text DEFAULT 'ai',              -- ai / manual
  reviewed_by     text,
  reviewed_at     timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  -- 核心约束: 未经审核不得 approved, 从数据库层堵住"生成即用"
  CONSTRAINT question_approved_needs_review_chk CHECK (
    status <> 'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
  ),
  CONSTRAINT question_objective_needs_options_chk CHECK (
    type NOT IN ('single','multi') OR (options IS NOT NULL AND jsonb_array_length(options) >= 2)
  )
);
COMMENT ON TABLE question IS '题库。一道题只挂 1 个主知识点, 这是掌握度能按知识点聚合的前提';

CREATE TRIGGER question_touch BEFORE UPDATE ON question
  FOR EACH ROW EXECUTE FUNCTION trg_touch_updated_at();

CREATE INDEX idx_question_topic_band_status ON question (topic_id, band, status);
CREATE INDEX idx_question_kp ON question (kp_id, status);

-- =============================================================
-- 6. 证据: 作答与答疑
-- =============================================================

CREATE TABLE attempt (
  id          bigserial PRIMARY KEY,
  attempt_uid text   NOT NULL UNIQUE,            -- 幂等键: 离线补传防重
  question_id uuid   NOT NULL REFERENCES question(id) ON DELETE CASCADE,
  class_id    uuid   NOT NULL REFERENCES class(id)    ON DELETE CASCADE,
  grp_id      uuid   NOT NULL REFERENCES grp(id)      ON DELETE CASCADE,
  sess_id     uuid   REFERENCES sess(id) ON DELETE SET NULL,
  answer      jsonb  NOT NULL,
  is_correct  boolean NOT NULL,
  duration_ms int CHECK (duration_ms >= 0),
  client_ts   timestamptz,                       -- 学生设备本地时间, 用于离线补传
  created_at  timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE attempt IS '作答证据。学期末由 purge_term_detail() 清理';

CREATE INDEX idx_attempt_kp_agg ON attempt (question_id, grp_id);
CREATE INDEX idx_attempt_class ON attempt (class_id, created_at DESC);

CREATE TABLE qa_log (
  id            bigserial PRIMARY KEY,
  class_id      uuid    NOT NULL REFERENCES class(id) ON DELETE CASCADE,
  grp_id        uuid    NOT NULL REFERENCES grp(id)   ON DELETE CASCADE,
  sess_id       uuid    REFERENCES sess(id) ON DELETE SET NULL,
  topic_id      uuid    REFERENCES topic(id) ON DELETE SET NULL,
  task_card_id  uuid    REFERENCES task_card(id) ON DELETE SET NULL,
  raw_q         text    NOT NULL,
  question_type qa_type_t NOT NULL,
  confidence    numeric(3,2) CHECK (confidence BETWEEN 0 AND 1),
  risk_level    risk_t,
  hint_level    smallint NOT NULL DEFAULT 0 CHECK (hint_level BETWEEN 0 AND 3),
  transferred   boolean  NOT NULL DEFAULT false,
  kb_hit        uuid[]   NOT NULL DEFAULT '{}',
  reply_excerpt text,
  created_at    timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE qa_log IS '答疑记录。hint_level 是比正确率更早的预警: 全班卡在 L2 说明概念没讲透';

CREATE INDEX idx_qa_log_class ON qa_log (class_id, topic_id, created_at DESC);
CREATE INDEX idx_qa_log_type ON qa_log (question_type, transferred);

-- =============================================================
-- 7. 备课存档
-- =============================================================

CREATE TABLE lesson_plan (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  topic_id          uuid NOT NULL REFERENCES topic(id) ON DELETE CASCADE,
  topic_obj_id      uuid NOT NULL REFERENCES topic_obj(id) ON DELETE CASCADE,
  band              band_t NOT NULL,
  periods           smallint,
  design            jsonb  NOT NULL,             -- {objectives,key_points,flow[],board}
  tips              jsonb,                       -- [{when,what,why,cross_subject}]
  task_card_ids     uuid[] NOT NULL DEFAULT '{}',
  is_teacher_edited boolean NOT NULL DEFAULT false,
  version           smallint NOT NULL DEFAULT 1,
  generated_at      timestamptz NOT NULL DEFAULT now(),
  edited_by         text
);
COMMENT ON TABLE lesson_plan IS '教师改过的版本另存一行, 不覆盖 AI 原始生成, 便于回看采纳率';

CREATE INDEX idx_lesson_plan_topic ON lesson_plan (topic_id, band, version DESC);

-- =============================================================
-- 8. 配置与运营
-- =============================================================

CREATE TABLE risk_rule (
  id             serial PRIMARY KEY,
  category       text   NOT NULL,                -- pesticide/electrical/tool/ingest
  pattern        text   NOT NULL,                -- POSIX 正则
  level          risk_t NOT NULL,
  reply_template text,
  enabled        boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE risk_rule IS '三档边界规则。教研组可增补, 不需改代码; 命中即短路, 不经模型判断';

CREATE TABLE uncovered (
  id         bigserial PRIMARY KEY,
  raw_q      text    NOT NULL,
  band       band_t  NOT NULL,
  topic_id   uuid    REFERENCES topic(id) ON DELETE SET NULL,
  reason     text,                               -- no_kb_hit / low_confidence / refused
  qa_log_id  bigint  REFERENCES qa_log(id) ON DELETE SET NULL,
  status     text    NOT NULL DEFAULT 'open',    -- open / resolved / ignored
  created_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE uncovered IS '未覆盖问题清单。这是知识库迭代的输入, 也是教研会的议题来源';

-- =============================================================
-- 9. 聚合视图
-- =============================================================

-- 小组 × 知识点 掌握度: 0.7 × 正确率 + 0.3 × 作答率
CREATE OR REPLACE VIEW v_grp_kp_mastery AS
WITH qn AS (
  SELECT topic_id, band, kp_id, count(*)::numeric AS total_q
  FROM question
  WHERE status = 'approved'
  GROUP BY topic_id, band, kp_id
),
att AS (
  SELECT q.topic_id, q.band, q.kp_id, a.class_id, a.grp_id,
         count(DISTINCT a.question_id)::numeric AS answered,
         avg(CASE WHEN a.is_correct THEN 1.0 ELSE 0.0 END) AS acc
  FROM attempt a
  JOIN question q ON q.id = a.question_id
  GROUP BY q.topic_id, q.band, q.kp_id, a.class_id, a.grp_id
)
SELECT att.topic_id,
       att.band,
       att.kp_id,
       kp.code AS kp_code,
       kp.name AS kp_name,
       att.class_id,
       att.grp_id,
       att.answered::int                        AS n_answered,
       round(att.acc::numeric, 4)               AS acc_rate,
       round(least(att.answered / nullif(qn.total_q, 0), 1)::numeric, 4) AS answer_rate,
       round((0.7 * att.acc
            + 0.3 * least(att.answered / nullif(qn.total_q, 0), 1))::numeric, 4) AS mastery,
       (att.answered >= 3)                      AS enough_sample
FROM att
JOIN qn ON qn.topic_id = att.topic_id AND qn.band = att.band AND qn.kp_id = att.kp_id
JOIN kp ON kp.id = att.kp_id;
COMMENT ON VIEW v_grp_kp_mastery IS 'enough_sample=false 时仅展示不参与薄弱点排序';

-- 班级薄弱点 Top3(n>=3)
CREATE OR REPLACE VIEW v_class_weak_kp AS
SELECT class_id, topic_id, band, kp_id, kp_code, kp_name, mastery, n_answered,
       row_number() OVER (PARTITION BY class_id, topic_id ORDER BY mastery ASC) AS rk
FROM v_grp_kp_mastery
WHERE enough_sample;

-- 班级 × 知识点 班级级掌握度(小组加权平均)
CREATE OR REPLACE VIEW v_class_kp_mastery AS
SELECT class_id, topic_id, band, kp_id, kp_code, kp_name,
       round(avg(mastery), 4)          AS mastery,
       sum(n_answered)::int            AS n_answered,
       count(*) FILTER (WHERE enough_sample) AS n_grp
FROM v_grp_kp_mastery
GROUP BY class_id, topic_id, band, kp_id, kp_code, kp_name;
COMMENT ON VIEW v_class_kp_mastery IS '班级视图。n_grp 为样本充足的小组数, 过小需谨慎解读';

-- 错项分布: 教学价值高于正确率, 指向"错在哪种误解"
CREATE OR REPLACE VIEW v_distractor_dist AS
SELECT a.class_id, q.id AS question_id, q.kp_id, q.band,
       a.answer->>0 AS chosen,
       count(*) AS n
FROM attempt a
JOIN question q ON q.id = a.question_id
WHERE NOT a.is_correct
GROUP BY a.class_id, q.id, q.kp_id, q.band, a.answer->>0;

-- =============================================================
-- 10. 留存与清理
-- =============================================================

-- 聚合快照: 明细删除后唯一留存物, 只到小组粒度, 不含会话号
CREATE TABLE kp_mastery_snapshot (
  id          bigserial PRIMARY KEY,
  term        text   NOT NULL,
  class_id    uuid   NOT NULL,
  grp_id      uuid   NOT NULL,
  kp_id       uuid   NOT NULL,
  kp_code     text,
  n_answered  int,
  acc_rate    numeric(5,4),
  mastery     numeric(5,4),
  snapped_at  timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE kp_mastery_snapshot IS '学期聚合快照。保留 3 年供教研复盘; 不含任何可回溯到会话/设备的字段';

CREATE INDEX idx_snapshot_term ON kp_mastery_snapshot (term, class_id);

-- 学期末: 先落到聚合快照, 再删明细。返回删除条数以便留痕。
CREATE OR REPLACE FUNCTION purge_term_detail(p_term text)
RETURNS TABLE(deleted_attempts bigint, deleted_qa bigint, kept_snapshot bigint)
AS $$
DECLARE
  v_att  bigint;
  v_qa   bigint;
  v_snap bigint;
BEGIN
  INSERT INTO kp_mastery_snapshot
    (term, class_id, grp_id, kp_id, kp_code, n_answered, acc_rate, mastery)
  SELECT p_term, m.class_id, m.grp_id, m.kp_id, m.kp_code, m.n_answered, m.acc_rate, m.mastery
  FROM v_grp_kp_mastery m
  JOIN class c ON c.id = m.class_id
  WHERE c.term = p_term;
  GET DIAGNOSTICS v_snap = ROW_COUNT;

  DELETE FROM attempt a USING class c
  WHERE a.class_id = c.id AND c.term = p_term;
  GET DIAGNOSTICS v_att = ROW_COUNT;

  DELETE FROM qa_log l USING class c
  WHERE l.class_id = c.id AND c.term = p_term;
  GET DIAGNOSTICS v_qa = ROW_COUNT;

  RAISE NOTICE 'purge_term_detail(%): attempts=%, qa_log=%, snapshot=%', p_term, v_att, v_qa, v_snap;
  RETURN QUERY SELECT v_att, v_qa, v_snap;
END;
$$ LANGUAGE plpgsql
SECURITY DEFINER;
COMMENT ON FUNCTION purge_term_detail IS '先聚合后删明细, 顺序不可颠倒。删除前建议先 BEGIN + 校验 snapshot 行数';

-- =============================================================
-- 11. 上线前自检: 全库不得出现个人标识字段
-- =============================================================
CREATE OR REPLACE VIEW v_privacy_audit AS
SELECT table_name, column_name,
       CASE
         WHEN column_name ~* '(phone|mobile|student_no|id_card|realname|avatar|face|wechat|openid)'
           THEN 'blocker'      -- 必须删掉
         ELSE 'review'         -- 命中的是业务名称, 人工确认
       END AS severity
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN ('class','grp','sess','attempt','qa_log','uncovered','kp_mastery_snapshot')
  AND column_name ~* '(name|phone|mobile|student_no|id_card|realname|avatar|face|wechat|openid)'
ORDER BY 1, 2;
COMMENT ON VIEW v_privacy_audit IS 'blocker 必须为 0 行; review 行需人工确认是业务字段(class.name / grp.name 属正常)';
