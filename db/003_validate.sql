-- =============================================================
-- 003_validate.sql · 导入后自检
-- 用法: psql -f 003_validate.sql
-- 输出: 每条 check 一行, result = 'PASS' 才可进入开发
-- =============================================================

WITH chk AS (

  -- 1. 知识点编码重复
  SELECT 1 AS seq, '知识点编码唯一' AS check_name,
         coalesce(string_agg(code, ', '), '无重复') AS detail,
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END AS result
  FROM (SELECT code FROM kp GROUP BY code HAVING count(*) > 1) d

  UNION ALL
  -- 2. 知识点编码内的学段与 band 字段一致（如 SCI-5-6-01 必须 band='5-6'）
  SELECT 2, '知识点编码与学段自洽',
         coalesce(string_agg(code || ' 声明 ' || band, ', '), '全部自洽'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM kp
  WHERE coalesce(band::text <> substring(code FROM '\d+-\d+'), true)

  UNION ALL
  -- 3. 每个已发布课题必须三学段齐全
  SELECT 3, '已发布课题三学段齐全',
         coalesce(string_agg(name || ' 缺 ' || miss, ', '), '全部齐全'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM (
    SELECT t.name, b.miss
    FROM topic t
    CROSS JOIN (VALUES ('3-4'), ('5-6'), ('7-9')) AS b(miss)
    WHERE t.status = 'published'
      AND NOT EXISTS (SELECT 1 FROM topic_obj o WHERE o.topic_id = t.id AND o.band::text = b.miss)
  ) x

  UNION ALL
  -- 4. 目标卡 objectives 里引用的 kp_code 必须存在
  SELECT 4, '目标卡知识点引用有效',
         coalesce(string_agg(o.band || ':' || ref, ', '), '全部有效'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM (
    SELECT o.id, o.band::text AS band, e->>'kp_code' AS ref
    FROM topic_obj o, jsonb_array_elements(o.objectives) e
  ) o
  LEFT JOIN kp ON kp.code = o.ref
  WHERE kp.id IS NULL

  UNION ALL
  -- 5. 目标卡引用知识点必须同学段（三年级目标不能挂九年级知识点）
  SELECT 5, '目标卡知识点学段匹配',
         coalesce(string_agg(o.band || ' 引用 ' || kp.code, ', '), '全部匹配'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM (
    SELECT o.band, e->>'kp_code' AS ref
    FROM topic_obj o, jsonb_array_elements(o.objectives) e
  ) o
  JOIN kp ON kp.code = o.ref
  WHERE kp.band <> o.band

  UNION ALL
  -- 6. 每个目标都应有对应知识点（kp_code 非空）
  SELECT 6, '目标均标注知识点',
         coalesce(string_agg(o.band || ':' || coalesce(e->>'content', '?'), '; '), '全部标注'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM topic_obj o, jsonb_array_elements(o.objectives) e
  WHERE coalesce(e->>'kp_code', '') = ''

  UNION ALL
  -- 7. 有任务卡的学段，任务卡必须覆盖该学段全部目标知识点
  SELECT 7, '任务卡覆盖目标知识点',
         coalesce(string_agg(x.band || ' 缺 ' || x.ref, ', '), '全部覆盖'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM (
    SELECT DISTINCT o.topic_id, o.band, e->>'kp_code' AS ref
    FROM topic_obj o, jsonb_array_elements(o.objectives) e
  ) x
  JOIN kp ON kp.code = x.ref
  WHERE EXISTS (SELECT 1 FROM task_card tc WHERE tc.topic_id = x.topic_id AND tc.band = x.band)
    AND NOT EXISTS (
      SELECT 1 FROM task_card tc
      WHERE tc.topic_id = x.topic_id AND tc.band = x.band AND kp.id = ANY (tc.kp_ids)
    )

  UNION ALL
  -- 8. 已审核题目必须有审核人与审核时间（数据库约束的兜底复核）
  SELECT 8, '已审核题目留痕完整',
         coalesce(string_agg(id::text, ', '), '全部完整'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM question
  WHERE status = 'approved' AND (reviewed_by IS NULL OR reviewed_at IS NULL)

  UNION ALL
  -- 9. 题目引用的知识点必须同学段
  SELECT 9, '题目知识点学段匹配',
         coalesce(string_agg(q.id::text, ', '), '全部匹配'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM question q JOIN kp ON kp.id = q.kp_id
  WHERE kp.band <> q.band

  UNION ALL
  -- 10. 术语越界：band_term 声明的最低学段应覆盖目标卡文本
  SELECT 10, '术语学段越界检查',
         coalesce(string_agg(DISTINCT o.band || ' 出现「' || bt.term || '」', '; '), '未发现越界'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM topic_obj o
  JOIN band_term bt ON o.objectives::text LIKE '%' || bt.term || '%'
  WHERE o.band < bt.min_band

  UNION ALL
  -- 11. 隐私审计：blocker 级字段必须为 0
  SELECT 11, '无个人标识字段',
         coalesce(string_agg(table_name || '.' || column_name, ', '), '无'),
         CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END
  FROM v_privacy_audit
  WHERE severity = 'blocker'

  UNION ALL
  -- 12. 完整度概览（不计入通过与否）
  SELECT 12, '题目审核完成率',
         'approved ' || count(*) FILTER (WHERE status = 'approved')
         || ' / draft ' || count(*) FILTER (WHERE status = 'draft')
         || ' / 共 ' || count(*),
         'INFO'
  FROM question
)
SELECT seq, check_name, result, detail
FROM chk
ORDER BY seq;
