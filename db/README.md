# db · v0.1 数据层

## 执行顺序

```bash
createdb garden_ai
psql -d garden_ai -f 001_schema.sql   # 表、视图、触发器、留存函数
psql -d garden_ai -f 002_seed.sql     # 番茄课题：目标卡、知识点、任务卡、三档规则
psql -d garden_ai -f 004_paper.sql    # 组卷三表 + 埋点字段 + 重建掌握度视图
psql -d garden_ai -f 005_bank_seed.sql # 题库（由 assess/questions.json 导出）
psql -d garden_ai -f 003_validate.sql # 自检，全部 PASS 才可进开发
```

**顺序不能换**：005 依赖 004 新增的 `question.code` 列做 UPSERT；003 要在题库导入后跑。

依赖：PostgreSQL 14+，扩展 `pgcrypto`、`vector`（pgvector）。
`kp.embedding` 暂定 `vector(1024)`，须与所选 embedding 模型维度一致，不一致要改列并重建索引。

### 没有 psql 的机器怎么建库（2026-12-03 首次实机跑通）

开发机上没有 psql、没有 docker、也没有包管理器，但库必须真建起来才算数——
"设计上应该对"和"跑过一遍"是两回事，这一轮就靠实机跑出了四个 bug（见下节）。
仓库里留了两条路：

```bash
# 1. 一份嵌入式 PG（16.2，含 pgvector），不装系统服务
#    python -m pip install pg8000 之后：
python tools/run_sql.py --db garden_ai --all        # 001/002/004/005，最后跑 003
python tools/check_db.py                            # C13/C14/C18 全链路，事务内跑完回滚
```

`tools/run_sql.py` 用简单查询协议整份送 SQL，所以 `$$ ... $$` 里的分号不会被切；
出错时把 PG 的 `LINE n` 映射回源文件行号。`--all` 会把 `003_validate.sql` 排到最后，
否则它查的是空库，印出 `approved 0 / 共 0`。

## 实机跑出来的四个 bug（都是"没跑过就发现不了"的那类）

| # | 报错 | 真实原因 | 修法 |
|---|---|---|---|
| 1 | `extension "vector" is not available` | 环境里没装 pgvector | 装 pgvector 0.8.7 的 Windows 预编译包；不是改 SQL |
| 2 | `column "bloom" of relation "question" does not exist` | 005 按 `bloom` 插入，但 001 和 004 都没建这列（`kp` 表有，`question` 漏了） | 004 补 `ADD COLUMN bloom` |
| 3 | `there is no unique or exclusion constraint matching the ON CONFLICT` | 004 建的是**部分唯一索引**（`WHERE code IS NOT NULL`），PG 不认它当 `ON CONFLICT (code)` 的仲裁者 | 去掉 WHERE，改完整唯一索引（PG 里 NULL 互不冲突） |
| 4 | `column "question_id" does not exist`（`fn_submit_attempt`） | 函数里写 `SELECT question_id FROM paper_issue`，可题目在 `items` JSON 里 | 改 `SELECT (e->>'qid')::uuid` |

第 4 个最险：`fn_submit_attempt` 是学生交卷的唯一入口，从来没被执行过，
一调就报错。前面三个是建库就会炸，第四个要等有人交卷才炸——`check_db.py` 就是为它写的。

## 004 修了一个口径错误

原 `v_grp_kp_mastery` 的作答率分母是「该知识点全库审核通过的题数」。题库 14 题、卷里只有 8 题时，
全对作答率也只有 8/14，掌握度上限 0.87 —— 满分的学生永远到不了「已掌握」。

004 把分母改成「该组实际被派发的题数」，因此必须先有 `paper_issue` 的卷内题快照。
`DROP VIEW ... CASCADE` 后重建，四个视图（小组掌握度、班级掌握度、薄弱点、错项分布）都更新了。

## 三张新表

| 表 | 作用 | 关键点 |
|---|---|---|
| `paper` | 一份卷 | `seed` 保证可复现；`coverage_ok` / `gaps` 在组卷时算好 |
| `paper_item` | 卷内题 | `is_anchor` 是跨班比较的锚；`(paper_id, question_id)` 唯一，同卷不重题 |
| `paper_issue` | 一次派发 | `items` 存快照，题库改题不影响已发出去的卷 |

`fn_issue_paper` 三个前置检查：卷已审核、覆盖全部目标知识点、班级学段与卷学段一致。
任一不满足直接 `RAISE EXCEPTION`，不允许「先发下去再说」。

## 埋点字段为什么这么设计

- `attempt.graded`：主观题批改前置 false。未批改不得进正确率分母，否则「没批」会被算成「答错」。
- `uq_attempt_issue_q`：同一卷同一题唯一。离线补传时客户端会重发，靠这个兜住。
- `fn_submit_attempt` 服务端判卷，不接受客户端传 `is_correct`。多选题用排序后集合比较，避免顺序影响。
- `qa_log.hint_level`：学生**实际看到**的最深层级，由 `fn_reveal_hint` 单调上调。
  只写生成层级的话，「哪个知识点上全班卡在 L2」永远算不出来。
- `qa_log.confirm_flagged`：与 `transferred` 分开。操作类的「请与教师确认」不是系统答不了，
  混在一起算会把转人工率撑高，看不出知识库到底缺不缺内容。
- `qa_log.pii_hit`：入库前脱敏命中次数。持续偏高说明学生习惯在提问里带姓名。

## 表与标注模板的对应

| 模板工作表 | 目标表 | 说明 |
|---|---|---|
| 1-课题信息 | `topic` | 一行一课题 |
| 2-目标卡 | `topic_obj` | 一行 = 课题 × 学段；目标列拆成 `objectives` jsonb |
| 3-知识点 | `kp` | 编码是后面几张表的引用键，必须先定 |
| 4-任务卡 | `task_card` | `kp_ids` 用触发器校验存在性与学段 |
| 5-自测题 | `question` | 默认 `status='draft'`，审核后才可进卷 |

导入时的三条映射规则：

1. 「目标对应知识点编码」用分号拆分，与目标顺序一一对应，拼成
   `objectives = [{"verb":..,"content":..,"kp_code":..}]`。
2. 模板里的中文「是/否」映射为 `boolean`，中文「科学/生物…」映射为 `subject_t` 代码。
3. 导入后所有 `question` 一律 `draft`，`reviewed_by`/`reviewed_at` 留空，等审核。

## 几个约束不是装饰

- `question_approved_needs_review_chk`：`approved` 必须有审核人与时间。数据库层堵住"生成即用"。
- `topic_obj` 的 `objectives` 非空：空目标卡的课题无法被该学段调用。
- `task_card` 的 `kp_ids` 触发器：挂不存在的知识点、或挂别学段的知识点，直接报错。
- `class_band_grade_chk`：学段与年级不自洽（如五年级挂到 7-9）建不了班。
- `uq_question_code`：题目编码唯一，题库导出靠它做 UPSERT，重跑不会插重复。
- `v_privacy_audit`：上线前须 `blocker` 为 0 行。

## 掌握度怎么来的

`v_grp_kp_mastery` = `0.7 × 正确率 + 0.3 × 作答率`，
正确率分母是**已批改数**，作答率分母是**该组被派发数**（不是题库总题数）。
`n_graded < 3` 标 `enough_sample=false`，只展示不参与 `v_class_weak_kp` 排序。

一个知识点在单份卷里通常只有 1—2 题，所以单卷算出来的百分比是假精度。
看板按档位呈现（已掌握 / 待巩固 / 未掌握 / 样本不足），跨 3 次以上作答才给百分比。

## 清理

`SELECT * FROM purge_term_detail('2026-2027-1');`
先写 `kp_mastery_snapshot`，再删 `attempt` / `qa_log` 明细。顺序不可颠倒，建议事务内执行并核对快照行数。
`paper` / `paper_item` 不随学期删除（题目与卷面是教研资产），只清明细。

## 本地那套嵌入式 PG 放在哪

`.pgbn/`（二进制，145M）与 `.pgdata/`（数据目录，74M）都在仓库根，**不进版本库**，
换机器重新拉一遍即可（`postgres-windows-x86_64.txz` + pgvector 0.8.7 的 pg16 包）。
这两样加起来 219M，不该提交。

重启（端口 55432，只监听本机）：

```bash
.pgbn/pg/bin/postgres -D .pgdata -p 55432 -c listen_addresses=127.0.0.1
```

注意别用 `pg_ctl start`：它是把进程甩到后台就返回，在这个环境里会被回收掉，
要以前台方式跑、交给任务管理托管。
