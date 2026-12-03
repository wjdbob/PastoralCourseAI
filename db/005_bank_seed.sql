-- 由 tools/export_bank_sql.py 自动生成，请勿手改。
-- 来源: assess/questions.json（62 道题）
-- 依赖: 001_schema.sql, 002_seed.sql, 004_paper.sql

BEGIN;

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-01', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'SCI-3-4-01'),
       'single', '一株长成的番茄植株，通常由哪些部分组成？',
       '[{"key": "A", "text": "根、茎、叶"}, {"key": "B", "text": "根、茎、叶、花、果实"}, {"key": "C", "text": "根、茎、叶、花、果实、种子"}, {"key": "D", "text": "根、茎、花、种子"}]'::jsonb, '["C"]'::jsonb, '{"A": "只记住了营养器官，漏掉繁殖器官", "B": "漏掉种子，没把种子看作植株的一部分", "D": "认为叶不是植株的组成部分"}'::jsonb,
       1, 1,
       'approved', 'manual',
       'base', 40,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-02', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'SCI-3-4-01'),
       'judge', '番茄的果实和种子都长在植株上，所以它们也是植物体的一部分。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["T"]'::jsonb, '{"F": "把果实当成植株之外的产品，不认为是器官"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 25,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-03', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'SCI-3-4-02'),
       'single', '长在墙角的番茄又细又高、叶色偏浅；空地上的同一批番茄矮壮、叶色深。墙角这株最可能缺少什么？',
       '[{"key": "A", "text": "水分"}, {"key": "B", "text": "阳光"}, {"key": "C", "text": "土壤"}, {"key": "D", "text": "空气"}]'::jsonb, '["B"]'::jsonb, '{"A": "把「又细又高」误判成缺水", "C": "把光照不足归因于土壤差异", "D": "以为空气不足会让植株长高"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 45,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-04', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'SCI-3-4-02'),
       'single', '连续下雨后，地里的番茄叶片发蔫，根变褐发软。最可能的原因是土壤里缺少什么？',
       '[{"key": "A", "text": "空气"}, {"key": "B", "text": "肥料"}, {"key": "C", "text": "阳光"}, {"key": "D", "text": "水分"}]'::jsonb, '["A"]'::jsonb, '{"B": "以为发蔫就是缺肥", "C": "阴雨天确实光照不足，但不会导致根变褐", "D": "发蔫像缺水，实际是水多把土里的空气挤走了"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-05', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'SCI-3-4-02'),
       'judge', '只要每天浇水，番茄就一定长得好。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["F"]'::jsonb, '{"T": "把「多浇水」当成照顾，忽略了水和空气都要够"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 25,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-06', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'SCI-3-4-03'),
       'single', '要记录一株番茄一周里的变化，下面哪种做法最有用？',
       '[{"key": "A", "text": "一周后凭印象画一张图"}, {"key": "B", "text": "每天同一时间看同一株，写下日期和看到的变化"}, {"key": "C", "text": "每天换一株看，挑好看的记"}, {"key": "D", "text": "只记最后一天的样子"}]'::jsonb, '["B"]'::jsonb, '{"A": "不知道观察要连续记录，靠印象会失真", "C": "没意识到要固定观察对象才能比较", "D": "把结果当成过程，看不出变化"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 45,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-07', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'SCI-3-4-03'),
       'single', '画番茄果实的观察图时，除了形状和颜色，还应该记下什么？',
       '[{"key": "A", "text": "测量的大小和记录的日期"}, {"key": "B", "text": "画得像不像"}, {"key": "C", "text": "用了哪支笔"}, {"key": "D", "text": "别人画得怎么样"}]'::jsonb, '["A"]'::jsonb, '{"B": "把绘画水平当成观察质量", "C": "关注工具，不关注信息", "D": "关注比较，不关注记录"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-08', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'LAB-3-4-01'),
       'single', '用小铲子翻土时，下面哪种做法是对的？',
       '[{"key": "A", "text": "刃口朝上，两手往下压"}, {"key": "B", "text": "举高用力往下砸"}, {"key": "C", "text": "递给同学时刃口对着对方"}, {"key": "D", "text": "刃口朝土里推，不用时刃口朝外放好"}]'::jsonb, '["D"]'::jsonb, '{"A": "握法错，容易打滑伤手", "B": "用力方式危险，土块飞溅", "C": "传递时刃口朝人，最容易伤人"}'::jsonb,
       1, 1,
       'approved', 'manual',
       'base', 35,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q34-09', t.id, '3-4',
       (SELECT id FROM kp WHERE code = 'LAB-3-4-01'),
       'judge', '农具用完随手放在田埂上，下次好找。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["F"]'::jsonb, '{"T": "没意识到绊倒和刃口伤人的风险"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 25,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-01', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-01'),
       'single', '番茄花中间，能产生花粉的结构是？',
       '[{"key": "A", "text": "花瓣"}, {"key": "B", "text": "花萼"}, {"key": "C", "text": "雄蕊"}, {"key": "D", "text": "雌蕊"}]'::jsonb, '["C"]'::jsonb, '{"A": "只注意到最显眼的花瓣", "B": "把花萼当成生殖结构", "D": "混淆雄蕊与雌蕊，花粉产生在雄蕊"}'::jsonb,
       1, 1,
       'approved', 'manual',
       'base', 40,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-02', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-01'),
       'judge', '番茄的花既有雄蕊又有雌蕊，可以自花传粉。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["T"]'::jsonb, '{"F": "以为必须靠昆虫异花传粉"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 30,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-03', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-01'),
       'single', '大棚里种的番茄，开花时几乎没有昆虫，坐果率明显偏低。最可能直接受影响的是？',
       '[{"key": "A", "text": "根的吸水"}, {"key": "B", "text": "传粉"}, {"key": "C", "text": "叶片制造养分"}, {"key": "D", "text": "茎的运输"}]'::jsonb, '["B"]'::jsonb, '{"A": "把产量问题归因到水分吸收", "C": "光合作用不受昆虫影响", "D": "运输与昆虫无关，且坐果率是花的问题"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-04', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'single', '番茄开花后花瓣凋落，花的哪一部分将来发育成果实？',
       '[{"key": "A", "text": "花瓣"}, {"key": "B", "text": "子房"}, {"key": "C", "text": "花药"}, {"key": "D", "text": "花萼"}]'::jsonb, '["B"]'::jsonb, '{"A": "以为花瓣包裹后变成外皮", "C": "混淆花药与子房的位置", "D": "混淆花萼与子房"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 45,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-05', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'single', '番茄果实里红色的果肉，是由花的哪一部分发育来的？',
       '[{"key": "A", "text": "子房壁"}, {"key": "B", "text": "胚珠"}, {"key": "C", "text": "花瓣"}, {"key": "D", "text": "花托"}]'::jsonb, '["A"]'::jsonb, '{"B": "混淆果肉与种子，胚珠发育成种子", "C": "以为花瓣变成外皮", "D": "以为花托膨大成果实"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 60,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-06', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'short', '有的花开了却没结出果。请用 30 字左右说明一个可能的原因。',
       NULL, '{"text": "参考答案：没有完成传粉（缺少昆虫或花粉未落到柱头），子房没有发育成果实。"}'::jsonb, NULL,
       3, 3,
       'approved', 'manual',
       'challenge', 120,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-07', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-03'),
       'single', '同一株番茄，向阳一侧的果实普遍比背阴一侧大，最可能的原因是？',
       '[{"key": "A", "text": "向阳侧浇水更多"}, {"key": "B", "text": "向阳侧光照足，制造的有机物更多"}, {"key": "C", "text": "向阳侧土壤更肥"}, {"key": "D", "text": "向阳侧温度更低"}]'::jsonb, '["B"]'::jsonb, '{"A": "把光照不足误判为缺水", "C": "把光照差异归因为土壤差异", "D": "把温度方向记反"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 50,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-08', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-03'),
       'single', '把一片叶子的一部分用黑纸遮住，光照几小时后用碘液检验，被遮住的部分不变蓝。这个结果能说明什么？',
       '[{"key": "A", "text": "光合作用需要水"}, {"key": "B", "text": "光合作用释放氧气"}, {"key": "C", "text": "光合作用需要二氧化碳"}, {"key": "D", "text": "光合作用需要光"}]'::jsonb, '["D"]'::jsonb, '{"A": "把遮光当成缺水，变量看错", "B": "实验没有检测氧气", "C": "没有单独控制二氧化碳"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 65,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-09', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-04'),
       'single', '两组番茄，甲组搭支架、乙组不搭，但甲组在向阳处、乙组在背阴处。要验证「支架能提高产量」，最需要改进的是？',
       '[{"key": "A", "text": "让两组光照条件相同"}, {"key": "B", "text": "增加每组株数"}, {"key": "C", "text": "改测株高而不是产量"}, {"key": "D", "text": "延长观察时间"}]'::jsonb, '["A"]'::jsonb, '{"B": "以为样本量是主要问题", "C": "回避了变量混淆", "D": "把时间当成了控制手段"}'::jsonb,
       4, 4,
       'approved', 'manual',
       'base', 70,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-10', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-04'),
       'single', '要探究「每天浇水次数」对番茄株高的影响，两组之间必须保持相同的是？',
       '[{"key": "A", "text": "浇水次数"}, {"key": "B", "text": "株高"}, {"key": "C", "text": "光照、土壤和品种"}, {"key": "D", "text": "观察的人"}]'::jsonb, '["C"]'::jsonb, '{"A": "把要探究的因素当成了控制因素", "B": "株高是结果，不是条件", "D": "观察者不影响植株生长"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 50,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-11', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-01'),
       'single', '要表示一株番茄的株高在 4 周内的变化，最合适的呈现方式是？',
       '[{"key": "A", "text": "条形图"}, {"key": "B", "text": "饼图"}, {"key": "C", "text": "只用表格"}, {"key": "D", "text": "折线图"}]'::jsonb, '["D"]'::jsonb, '{"A": "混淆「比较多少」与「变化趋势」", "B": "饼图用于部分与整体", "C": "表格看不出趋势"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-12', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-01'),
       'single', '用折线图记录株高变化，横轴和纵轴分别应该放什么？',
       '[{"key": "A", "text": "横轴日期，纵轴株高"}, {"key": "B", "text": "横轴株高，纵轴日期"}, {"key": "C", "text": "横轴株高，纵轴浇水次数"}, {"key": "D", "text": "随便放，不影响读图"}]'::jsonb, '["A"]'::jsonb, '{"B": "轴放反了，趋势读不出来", "C": "把两个测量量混在一起", "D": "不知道折线图表示随时间变化的趋势"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 50,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-13', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-02'),
       'single', '甲、乙两组的平均株高都是 42 cm。能不能说明两组长得一样好？',
       '[{"key": "A", "text": "能，平均数相同就一样"}, {"key": "B", "text": "能，平均数是最可靠的数据"}, {"key": "C", "text": "不能，还要看每组株高的差异有多大"}, {"key": "D", "text": "不能，因为平均数算不出来"}]'::jsonb, '["C"]'::jsonb, '{"A": "把平均数当成唯一指标", "B": "高估了平均数的作用", "D": "误解了平均数的含义"}'::jsonb,
       4, 4,
       'approved', 'manual',
       'challenge', 70,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-14', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'LAB-5-6-01'),
       'single', '番茄整枝时要摘掉一些侧枝（打杈），主要目的是？',
       '[{"key": "A", "text": "让植株变矮好打理"}, {"key": "B", "text": "防止植株倒伏"}, {"key": "C", "text": "让花开得更多"}, {"key": "D", "text": "减少养分消耗，让更多养分供应果实"}]'::jsonb, '["D"]'::jsonb, '{"A": "把目的理解成方便管理", "B": "防倒伏靠搭架绑蔓，不靠打杈", "C": "打杈不会增加花的数量"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 45,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-15', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'LAB-5-6-01'),
       'single', '给番茄搭架绑蔓，最主要的作用是？',
       '[{"key": "A", "text": "让茎直立、叶片受光更好，果实不接触地面"}, {"key": "B", "text": "让根扎得更深"}, {"key": "C", "text": "减少浇水次数"}, {"key": "D", "text": "让花的颜色更好看"}]'::jsonb, '["A"]'::jsonb, '{"B": "混淆地上部分与地下部分的作用", "C": "支架不保水", "D": "支架与花色无关"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 45,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-01', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'BIO-7-9-01'),
       'single', '番茄在夜间不进行光合作用，但仍然在消耗有机物，原因是？',
       '[{"key": "A", "text": "夜间也在进行光合作用"}, {"key": "B", "text": "呼吸作用昼夜都在进行"}, {"key": "C", "text": "蒸腾作用产生有机物"}, {"key": "D", "text": "根系能从土壤吸收有机物"}]'::jsonb, '["B"]'::jsonb, '{"A": "以为呼吸作用必须有光", "C": "混淆蒸腾作用与有机物合成", "D": "以为根能直接吸收有机物"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 50,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-02', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'BIO-7-9-01'),
       'single', '大棚番茄白天制造有机物，夜间适当降低温度能提高产量，主要原因是？',
       '[{"key": "A", "text": "低温使呼吸作用减弱，消耗的有机物减少"}, {"key": "B", "text": "低温使光合作用增强"}, {"key": "C", "text": "低温促进蒸腾作用"}, {"key": "D", "text": "低温使土壤释放更多养分"}]'::jsonb, '["A"]'::jsonb, '{"B": "降温不会增强光合作用", "C": "蒸腾与有机物积累无直接关系", "D": "与养分释放无关，考的是净积累"}'::jsonb,
       4, 4,
       'approved', 'manual',
       'challenge', 75,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-03', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'BIO-7-9-01'),
       'judge', '只要白天有光照，番茄就一定会积累有机物并长大。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["F"]'::jsonb, '{"T": "只看光合制造，不算昼夜呼吸消耗，净积累可能为负"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 35,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-04', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'BIO-7-9-02'),
       'single', '番茄根吸收的水和无机盐，通过什么结构向上运输？',
       '[{"key": "A", "text": "筛管"}, {"key": "B", "text": "导管"}, {"key": "C", "text": "气孔"}, {"key": "D", "text": "叶表皮"}]'::jsonb, '["B"]'::jsonb, '{"A": "混淆导管与筛管的运输内容", "C": "气孔是气体进出的通道", "D": "表皮细胞不承担长距离运输"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 45,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-05', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'BIO-7-9-02'),
       'single', '叶片制造的有机物运输到果实，经过的结构和方向是？',
       '[{"key": "A", "text": "导管，自上而下"}, {"key": "B", "text": "筛管，由叶到果实"}, {"key": "C", "text": "导管，自下而上"}, {"key": "D", "text": "筛管，由果实到叶"}]'::jsonb, '["B"]'::jsonb, '{"A": "把水分通道当成有机物通道", "C": "结构与方向都错", "D": "方向反了，果实是消耗端"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-06', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'BIO-7-9-03'),
       'judge', '同一品种的番茄，结出的果实大小不同，这属于变异现象。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["T"]'::jsonb, '{"F": "把同种个体间的差异当成遗传"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 30,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-07', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'BIO-7-9-03'),
       'single', '想选出果实更大的番茄留种，下一季继续种。最合理的做法是？',
       '[{"key": "A", "text": "随便留几株的种子"}, {"key": "B", "text": "把所有种子混在一起种"}, {"key": "C", "text": "选果实大的植株留种，并记录后代表现"}, {"key": "D", "text": "选叶片最大的植株留种"}]'::jsonb, '["C"]'::jsonb, '{"A": "没有选择依据，等于不选", "B": "混种后无法判断选择是否有效", "D": "把营养器官当成目标性状的指标"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 60,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-08', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'CROSS-7-9-01'),
       'single', '番茄坐果过多时，摘掉一部分幼果后，叶片的光合速率往往会下降。用源库关系解释，最合理的是？',
       '[{"key": "A", "text": "摘果后叶片面积变小"}, {"key": "B", "text": "摘果后根系吸水减少"}, {"key": "C", "text": "摘果后呼吸作用停止"}, {"key": "D", "text": "果实减少，对有机物的需求下降，叶片输出受阻"}]'::jsonb, '["D"]'::jsonb, '{"A": "摘果不改变叶面积", "B": "吸水减少不是光合下降的主因", "C": "呼吸作用不会因摘果停止"}'::jsonb,
       4, 4,
       'approved', 'manual',
       'challenge', 80,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-09', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'CROSS-7-9-01'),
       'single', '在「源—库」关系中，番茄的叶片和果实分别属于？',
       '[{"key": "A", "text": "源、库"}, {"key": "B", "text": "库、源"}, {"key": "C", "text": "都是源"}, {"key": "D", "text": "都是库"}]'::jsonb, '["A"]'::jsonb, '{"B": "方向记反", "C": "忽略果实是消耗端", "D": "忽略叶片是制造端"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 45,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-10', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'MAT-7-9-01'),
       'single', '甲、乙两组番茄平均单果重都是 150 g。甲组数据在 145—155 g 之间，乙组在 110—190 g 之间。判断正确的是？',
       '[{"key": "A", "text": "两组水平一样，品质也一样"}, {"key": "B", "text": "乙组平均水平更高"}, {"key": "C", "text": "平均水平相同，但乙组个体差异更大"}, {"key": "D", "text": "甲组数据不可信"}]'::jsonb, '["C"]'::jsonb, '{"A": "只看平均数，不看离散程度", "B": "平均数相同", "D": "不理解离散程度的含义"}'::jsonb,
       4, 4,
       'approved', 'manual',
       'challenge', 70,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-11', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'MAT-7-9-01'),
       'single', '要比较两组番茄果实大小的「整齐程度」，最合适的统计量是？',
       '[{"key": "A", "text": "平均数"}, {"key": "B", "text": "最大值"}, {"key": "C", "text": "方差（或标准差）"}, {"key": "D", "text": "总数"}]'::jsonb, '["C"]'::jsonb, '{"A": "平均数反映集中趋势，不反映整齐程度", "B": "极值不能代表整体", "D": "与整齐程度无关"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 50,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-12', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'CHN-7-9-01'),
       'single', '写番茄观察报告时，「结论」部分最应该建立在什么之上？',
       '[{"key": "A", "text": "自己的印象"}, {"key": "B", "text": "网上查到的说法"}, {"key": "C", "text": "同学的看法"}, {"key": "D", "text": "记录的数据和观察事实"}]'::jsonb, '["D"]'::jsonb, '{"A": "印象不可复核", "B": "缺少本组证据", "C": "他人观点不能替代证据"}'::jsonb,
       4, 4,
       'approved', 'manual',
       'challenge', 60,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q79-13', t.id, '7-9',
       (SELECT id FROM kp WHERE code = 'CHN-7-9-01'),
       'single', '观察报告里写「株高约 42 cm」，其中的「约」字能否删去？',
       '[{"key": "A", "text": "不能删，测量有误差，删去会显得绝对"}, {"key": "B", "text": "能删，更准确"}, {"key": "C", "text": "能删，反正差不多"}, {"key": "D", "text": "不能删，因为字数不够"}]'::jsonb, '["A"]'::jsonb, '{"B": "忽略测量误差", "C": "把「约」当成口语习惯", "D": "误解说明性语言的作用"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 50,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-16', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-01'),
       'single', '番茄花里，将来发育成果实的是哪一部分？',
       '[{"key": "A", "text": "雌蕊下面膨大的子房"}, {"key": "B", "text": "花瓣"}, {"key": "C", "text": "雄蕊顶端的花药"}, {"key": "D", "text": "花萼"}]'::jsonb, '["A"]'::jsonb, '{"B": "把花瓣当成果实的外皮，以为花谢了花瓣变成皮", "C": "混淆雄蕊与果实，把产生花粉的地方当成结果的地方", "D": "把花萼当成包裹果实的结构"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-17', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-01'),
       'judge', '花粉从雄蕊顶端落到雌蕊顶端的柱头上，这个过程叫传粉。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["T"]'::jsonb, '{"F": "认为花粉要落到花瓣上才算传粉"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 25,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-18', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-01'),
       'single', '大棚里种的番茄开花很多，结果却很少，最可能缺的是什么？',
       '[{"key": "A", "text": "浇水太多"}, {"key": "B", "text": "昆虫或风帮忙传粉"}, {"key": "C", "text": "光照太强"}, {"key": "D", "text": "土壤太松"}]'::jsonb, '["B"]'::jsonb, '{"A": "把不结果归因到水分，没考虑传粉这一步", "C": "把光照当成结果多少的唯一条件", "D": "把土松当成不结果的原因"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-19', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-01'),
       'single', '一朵番茄花里，雄蕊和雌蕊的位置关系是：',
       '[{"key": "A", "text": "雌蕊长在最外面，包住雄蕊"}, {"key": "B", "text": "雄蕊长在花瓣背面"}, {"key": "C", "text": "雄蕊围在雌蕊外围，花药高过柱头"}, {"key": "D", "text": "两者在同一高度并紧贴在一起"}]'::jsonb, '["C"]'::jsonb, '{"A": "把雌蕊的位置记反了，以为雌蕊像花瓣一样在外层", "B": "把雄蕊的位置记到花瓣上", "D": "以为两者等高，忽略了花药高过柱头才好落粉"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-20', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'single', '剥开一个番茄，发现里面种子很少，最可能发生在哪一步？',
       '[{"key": "A", "text": "开花之前"}, {"key": "B", "text": "果实变红的时候"}, {"key": "C", "text": "采摘以后"}, {"key": "D", "text": "传粉受精的时候"}]'::jsonb, '["D"]'::jsonb, '{"A": "把种子少归到开花前，忽略了受精决定胚珠能否发育", "B": "以为转色期会影响种子数量", "C": "以为采摘后种子会消失"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-21', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'judge', '一个番茄里有许多种子，说明这朵花里原来有许多个子房。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["F"]'::jsonb, '{"T": "把胚珠和子房混为一谈，实际上一个子房里可以有很多胚珠"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 30,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-22', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'single', '花谢以后，花托上留下的那点绿色小疙瘩是什么？',
       '[{"key": "A", "text": "正在发育的幼果"}, {"key": "B", "text": "新长出来的花苞"}, {"key": "C", "text": "没有掉干净的花瓣"}, {"key": "D", "text": "一段茎"}]'::jsonb, '["A"]'::jsonb, '{"B": "把幼果当成下一茬的花苞", "C": "以为花瓣没掉干净", "D": "把膨大的子房当成茎的一部分"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-23', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'single', '同一株番茄上，有的花开完留下果，有的开完什么也没留下，最可能的原因是：',
       '[{"key": "A", "text": "整株缺水"}, {"key": "B", "text": "这朵花没有完成传粉受精"}, {"key": "C", "text": "果实被虫子吃了"}, {"key": "D", "text": "花期太短"}]'::jsonb, '["B"]'::jsonb, '{"A": "把个别花不结果归到整株缺水，解释不了同一株上的差别", "C": "把没结果当成结果后丢失", "D": "把花期长短当成决定因素"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-24', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-02'),
       'single', '番茄的果实是由花的哪一部分发育来的？',
       '[{"key": "A", "text": "花瓣"}, {"key": "B", "text": "花萼"}, {"key": "C", "text": "子房"}, {"key": "D", "text": "花柄"}]'::jsonb, '["C"]'::jsonb, '{"A": "以为花瓣包起来变成外皮", "B": "把花萼当成发育成幼果的部分", "D": "把连接处当成子房"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-25', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-04'),
       'single', '要验证「搭支架能不能让番茄结更多果」，两畦地应该怎么安排？',
       '[{"key": "A", "text": "品种不同，管理相同"}, {"key": "B", "text": "品种和支架都不相同"}, {"key": "C", "text": "哪畦方便就怎么安排"}, {"key": "D", "text": "品种相同，只让支架不同"}]'::jsonb, '["D"]'::jsonb, '{"A": "改了品种，说不清是品种还是支架起的作用", "B": "同时改了两个条件，比出来的差别无法归因", "C": "没有控制条件，结果只能算观察不能算实验"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 60,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-26', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-04'),
       'judge', '两畦番茄只差在支架，但一畦多浇了水，结果搭架那畦果更多，可以断定是支架的作用。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["F"]'::jsonb, '{"T": "忽略了两畦浇水量不同，把两个条件的差别都算到支架头上"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 30,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-27', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-04'),
       'single', '实验里被故意改动的那一个条件，叫作：',
       '[{"key": "A", "text": "变量"}, {"key": "B", "text": "对照"}, {"key": "C", "text": "结论"}, {"key": "D", "text": "样本"}]'::jsonb, '["A"]'::jsonb, '{"B": "把「拿来比较的另一组」和「被改的条件」搞混", "C": "把实验结论当成条件名称", "D": "把样本量当成变量"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 50,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-28', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-04'),
       'single', '两组都搭了架、浇一样的水，但一组在向阳处、一组在墙角，结果差别很大。这个实验的问题在于：',
       '[{"key": "A", "text": "样本太少"}, {"key": "B", "text": "同时改动了两个条件"}, {"key": "C", "text": "没有做测量"}, {"key": "D", "text": "观察时间太短"}]'::jsonb, '["B"]'::jsonb, '{"A": "把归因错误当成样本问题", "C": "以为只要测量了就没问题", "D": "以为时间够长就能弥补条件没控住"}'::jsonb,
       4, 4,
       'approved', 'manual',
       'challenge', 65,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-29', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-04'),
       'single', '要让「只改一个条件」真正成立，其余条件应该：',
       '[{"key": "A", "text": "尽量不一样，方便比较"}, {"key": "B", "text": "随各组方便安排"}, {"key": "C", "text": "保持相同"}, {"key": "D", "text": "只保持品种相同"}]'::jsonb, '["C"]'::jsonb, '{"A": "以为差别越多越容易看出效果", "B": "没有控制意识，把实验做成随机观察", "D": "只控住品种，漏掉浇水、光照等条件"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 50,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-30', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'LAB-5-6-01'),
       'single', '从叶子和主茎之间长出来的那根枝，叫作：',
       '[{"key": "A", "text": "主茎"}, {"key": "B", "text": "花柄"}, {"key": "C", "text": "根"}, {"key": "D", "text": "侧枝"}]'::jsonb, '["D"]'::jsonb, '{"A": "把侧枝当主茎，整枝时就会把主干剪掉", "B": "把结果的那根柄当成侧枝", "C": "把地下的部分混进来"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-31', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'LAB-5-6-01'),
       'judge', '整枝时把侧枝摘掉，是为了让主茎和果实多分到养分。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["T"]'::jsonb, '{"F": "以为摘侧枝只是为了好看或方便走路"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 25,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-32', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'LAB-5-6-01'),
       'single', '绑蔓时绳子应该怎么系？',
       '[{"key": "A", "text": "留一指宽，不勒住主茎"}, {"key": "B", "text": "勒紧一点，防止滑下来"}, {"key": "C", "text": "系在果柄上"}, {"key": "D", "text": "系在叶片上"}]'::jsonb, '["A"]'::jsonb, '{"B": "以为越紧越牢，实际会勒伤茎、断了运输", "C": "系在果柄上会把果坠掉", "D": "系在叶片上会扯坏叶片"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 45,
       true,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-33', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'LAB-5-6-01'),
       'single', '整枝安排在上午比下午更合适，主要因为：',
       '[{"key": "A", "text": "上午虫子少"}, {"key": "B", "text": "上午温度低，伤口容易收干"}, {"key": "C", "text": "下午不能碰植株"}, {"key": "D", "text": "上午光线好"}]'::jsonb, '["B"]'::jsonb, '{"A": "把整枝当成防虫措施", "C": "把时间禁忌记成了绝对规定", "D": "以为光线好便于看清"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 50,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-34', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'LAB-5-6-01'),
       'single', '给番茄绑蔓，最主要的作用是：',
       '[{"key": "A", "text": "让果长得更大"}, {"key": "B", "text": "防止虫子爬上来"}, {"key": "C", "text": "让主茎站直、不被果压弯"}, {"key": "D", "text": "给植株保温"}]'::jsonb, '["C"]'::jsonb, '{"A": "把绑蔓当成增产措施", "B": "把支架当成防虫设施", "D": "把支架当成保温材料"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-35', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-01'),
       'single', '记录番茄四周来的株高变化，最适合用哪种方式？',
       '[{"key": "A", "text": "饼图"}, {"key": "B", "text": "照片"}, {"key": "C", "text": "一段文字"}, {"key": "D", "text": "折线图"}]'::jsonb, '["D"]'::jsonb, '{"A": "把表示变化的数据画成表示占比的图", "B": "照片看不出具体数值的变化", "C": "文字难以比较四周之间的差别"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 40,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-36', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-01'),
       'judge', '折线图主要用来看数值随时间变化的趋势，而不是看某一天多多少。',
       '[{"key": "T", "text": "正确"}, {"key": "F", "text": "错误"}]'::jsonb, '["T"]'::jsonb, '{"F": "把折线图当成逐点读数表，忽略了整条线的走向"}'::jsonb,
       2, 2,
       'approved', 'manual',
       'base', 25,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-37', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-01'),
       'single', '折线中间有一段明显下降，最该做的是：',
       '[{"key": "A", "text": "先看整条线的走向，再查这一段发生了什么"}, {"key": "B", "text": "把这一天擦掉，让线看起来顺"}, {"key": "C", "text": "换成饼图重新画"}, {"key": "D", "text": "直接下结论说植株变差了"}]'::jsonb, '["A"]'::jsonb, '{"B": "为了图好看删数据，把真实情况盖掉", "C": "换图不解决疑问，饼图也看不出变化", "D": "单点异常就下结论，没排除测量或天气原因"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-38', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-01'),
       'single', '画折线图时，横轴一般放什么？',
       '[{"key": "A", "text": "数量"}, {"key": "B", "text": "时间"}, {"key": "C", "text": "名称"}, {"key": "D", "text": "颜色"}]'::jsonb, '["B"]'::jsonb, '{"A": "把横纵轴放反，线就画成了横向的", "C": "把分类名称放进连续的轴上", "D": "把颜色当成一个量"}'::jsonb,
       1, 1,
       'approved', 'manual',
       'base', 35,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-39', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'SCI-5-6-03'),
       'single', '同一株番茄上，向阳面的果比背阴面的大，最可能的原因是：',
       '[{"key": "A", "text": "向阳面温度高，果熟得快"}, {"key": "B", "text": "背阴面浇水少"}, {"key": "C", "text": "向阳面叶片光照足，制造的养分多"}, {"key": "D", "text": "向阳面虫子少"}]'::jsonb, '["C"]'::jsonb, '{"A": "把果的大小归因到成熟快慢", "B": "把同一株当成两边浇水不同", "D": "把虫害当成大小差别的原因"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'base', 55,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

INSERT INTO question
  (code, topic_id, band, kp_id, type, stem, options, answer, distractor_diag,
   difficulty, bloom, status, source, tier, est_sec, is_anchor,
   reviewed_by, reviewed_at)
SELECT 'Q56-40', t.id, '5-6',
       (SELECT id FROM kp WHERE code = 'MAT-5-6-02'),
       'single', '两组果重：甲组平均 120 克、但有一个 210 克；乙组平均 118 克、最重 130 克。比较时要注意什么？',
       '[{"key": "A", "text": "只看平均数就够了"}, {"key": "B", "text": "乙组一定更好"}, {"key": "C", "text": "数据不可用"}, {"key": "D", "text": "那个特别大的值把甲组平均拉高了"}]'::jsonb, '["D"]'::jsonb, '{"A": "只看平均会掩盖个别极端值的影响", "B": "平均只差 2 克就断定谁更好，忽略了波动", "C": "因为有一个大值就否定整组数据，是过度反应"}'::jsonb,
       3, 3,
       'approved', 'manual',
       'challenge', 60,
       false,
       '教研组',
       now() - interval '7 day'
FROM topic t WHERE t.code = 'T-TOM-01'
ON CONFLICT (code) DO UPDATE SET
  stem = EXCLUDED.stem, options = EXCLUDED.options, answer = EXCLUDED.answer,
  distractor_diag = EXCLUDED.distractor_diag, bloom = EXCLUDED.bloom,
  status = EXCLUDED.status, tier = EXCLUDED.tier, est_sec = EXCLUDED.est_sec,
  is_anchor = EXCLUDED.is_anchor, updated_at = now();

COMMIT;

-- 共 62 条