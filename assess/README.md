# assess · 自测组卷与埋点（v0.1）

纯标准库，不装依赖。与 `answer/` 同级，共用 `answer` 的答疑服务做埋点来源。

```bash
python -m assess.cli check                      # 题库质检
python -m assess.cli paper --band 5-6 --seed 7   # 组卷，输出学生版/教师版
python -m assess.cli ask "为什么花谢了不结果" --band 5-6   # 答疑并落 qa_log
python -m assess.cli report                     # 看板
python -m assess.cli demo                       # 端到端演一遍
python -m assess.selftest                       # 35 项自检
```

## 组卷的三条硬规则，顺序不能换

**1. 覆盖优先。** 每个知识点至少 1 题。抽不满就写进 `gaps` 并告警，绝不静默少题——
少了题的那个知识点，看板上会显示「未掌握」，教师去补课，补的是不存在的窟窿。

**2. 锚题固定。** 每份卷 2—3 道跨班相同的锚题。全是动态题的话，
「1 班 72 分、2 班 68 分」这种比较毫无意义——卷子都不一样。

**3. 时长封顶。** 课后自测超过 10 分钟弃答率陡增，而弃答会被算进掌握度的作答率项。
超预算时**换短题，不删题**；换不动就告警让教研组精简题干，而不是悄悄砍掉一个知识点。

## 组卷还查一件事：答案键分布

8 道题里 5 道答 B，学生根本不用看题，全选 B 就能拿 62 分。
这不是难度问题，是卷子失效了。所以组卷结束会统计正确答案字母分布，
单一选项占 40% 以上直接告警。

题库原型在初期就是这个毛病（5-6 学段 13 道题里 10 道答 B），
已通过重排选项位置修正，并在自检里加了「答案键不偏向单一选项」的用例盯住。

## 埋点的三个设计

**1. 派发即快照。** `issue.items` 存一份卷内题快照。题库后来改了题干或答案键，
已发出去的卷不受影响——否则学生上周做的卷，这周批改时答案变了。

**2. 幂等键由 (issue, question) 派生。** 同一份卷同一题重复提交只算一次。
这是离线补传能用的前提：田里断网，学生点了三次提交，回来补传三次。

**3. `hint_level` 记「学生看到第几级」，不是「生成了几级」。**
初始写 1，学生点「还是不会」时由 `reveal()` 上调，只增不减。
只写初始值的话，「哪个知识点上全班卡在 L2」这个最有用的信号永远算不出来。

## 口径修正：作答率的分母

原口径用「该知识点全库审核通过的题数」做分母。题库 14 题、卷里只有 8 题时，
全对作答率也只有 8/14，掌握度上限 0.87——**满分的学生永远到不了「已掌握」**。

现在分母是「该组实际被派发的题数」，按 (班级, 小组, 知识点) 跨多次派发累计。
一张 8 题的卷覆盖 7 个知识点，每个知识点只有 1 题，单卷算出来只能是 0.7 或 1.0 两档，
所以看板按档位呈现（已掌握 / 待巩固 / 未掌握 / 样本不足），累计到 3 题以上才给百分比。

## 教学信号：只有 attempt 时看不出的事

单看作答记录，正确率低只有一种解释：学生没掌握。接上 qa_log 之后能分出四种。

| 现象 | 判定 | 该怎么办 |
|---|---|---|
| 反复要提示 + 正确率低 | 概念没讲透 | 下次备课重讲，只加练习题没用 |
| 没人问 + 正确率低 | 疑似题目问题 | 先复核题干与答案键，别先怀疑学生 |
| 问了但大量转人工 | 知识库未覆盖 | 补该知识点的问答条目与同义词 |
| 派发了但一题未答 | 未完成 | 先确认是时间不够还是不会，别判为未掌握 |

信号必须落到**小组**，不能落到班级。班级平均会把「某一个组完全没懂」平均掉：
G01 在子房上 0/3，其余三组全对，班级平均 75%，看着没事，实际有一个组整节课没跟上。
完全匿名的代价是看不到个人，但小组这一级必须看得到。

## 「转人工」和「需教师确认」分开算

- `transferred`：系统答不了——安全拦截、认不出实物、没有可挂的知识点。
- `confirm_flagged`：回答可用，但操作参数要教师拍板（打杈从哪节开始、施多少肥）。

混在一起算，转人工率会被操作类的正常兜底撑高，就看不出知识库到底缺不缺内容。

## C11 未覆盖清单：把「答不了」落成能派活的单子

看板只说"有 N 次提问没挂上知识点"，教研组要的是逐条能勾的单子。进清单的只有两种情形，
都是系统自己承认答不好：

| 情形 | 含义 | 该补什么 |
|---|---|---|
| 未挂知识点 | 连知识库哪个条目都没找到 | 同义词没写全，或确实缺条目 |
| 转人工 | 挂上了，但没有可直接用的答复/提示 | 补问答条目与三级提示 |

**安全拦截不进清单。** 那是闸门正常工作的证据，不是知识库缺口；把它算进来，
清单会被"农药兑多少水"这类该拦的问题撑满，真正缺的内容反而被淹掉（`--include-blocked` 可逆）。

聚合口径是「学段 + 课题 + 归一化问法」：去掉标点空白后相同的算一条，记次数、首次时间、涉及小组。
建议动作按题型分——事实类缺的是名词表里的叫法，概念类缺的是知识点提示，
给成同一句"补同义词"等于没给。

```bash
python -m assess.cli --data data/demo uncovered       # 默认读 data/
python -m assess.cli --data data/demo uncovered --out out/uncovered --min-n 2
```

产出 `uncovered.md`（人看）与 `uncovered.csv`（`utf-8-sig`，Excel 双击不乱码）。
端到端 `python -m app.cli run` 的最后一步就是它，跑完直接有单子。

## C17 题目审核：三个数字，别混成一个

题库 JSON 里 `status=approved` 不等于审过。库里 `question_approved_needs_review_chk`
要求 approved 必须有 `reviewed_by` + `reviewed_at`，而 JSON 侧原本 62 道全是
"approved、零审核人"——**真导库会被整批拒掉，报错还指向 SQL，不指向那条题**。所以入口补在写题库这一侧。

```bash
python -m assess.cli review                 # 待审 / 缺入库凭据 / 未实名 三个数
python -m assess.cli review --approve Q56-01 --by 王老师 --note 复核无误
python -m assess.cli review --reject  Q56-02 --by 王老师 --note 答案键标错
python -m assess.cli review --sign    Q56-03 --by 王老师     # 迁移题补签实名
python -m assess.cli review --drift                        # 审核后被改过？
```

三个数分开是有意的，混起来会出现"迁移完 62 道、清单显示 0 道待审"的假象：

- **待审**：`draft` / `rejected`，还没进过审核。
- **缺入库凭据**：approved 但连审核人和时间都没有，导库必挂。`--adopt` 消的是这一类。
- **未实名**：approved 但没有**实名**审核人（`bootstrap:v0.1` 也算）。只能靠 `--sign` 一条条消。

`--adopt` 是存量迁移，只补凭据、不改状态：`reviewed_by` 写 `bootstrap:v0.1` 而不是编一个老师名字，
`reviewed_at` 取题库文件修改时间并在 `review_note` 里写明。**迁移不是审核**，这两件事在清单里必须分得开。

每次动作追加一行 `review_log.jsonl`，带内容指纹（题干+选项+答案+错项诊断的 sha1）。
`--drift` 用它查"审核之后被改过"的题——没有这一条，"修改留痕"就只是留了个状态变更。

## C19 离线：零丢失的判据是「只有一份」

验收口径是「断网 10 分钟后恢复，作答零丢失」。三件事缺一不可，少一件这条就不成立：

| 环节 | 没有它会怎样 |
|---|---|
| 预取 | 断网连题都打不开，"作答零丢失"无从谈起 |
| 本地队列 | 提交依赖网络成功，断网时学生点了也白点 |
| 补传重试 | 恢复了但没补上，等于丢了 |

```bash
python -m assess.cli offline --prefetch 5-6 --pack out/offline/prefetch_5-6.json
python -m assess.cli offline --enqueue <issue_id> <qid> --answer A   # 模拟断网作答
python -m assess.cli offline --flush                                 # 恢复后补传
python tools/offline_drill.py                                        # 完整演习
```

三个实现上的判断：

- **预取包不下发答案。** 离线包要放在学生设备上，带上 `answer` 等于把答案发到每台机器。
  只给题干、选项 key 与文本、题型、预估用时。
- **队列主键与服务端 `attempt_uid` 同源**（`sha1(issue|qid)`）。服务端 `submit` 本来就幂等，
  所以重复补传不会多出一条作答——这是"零丢失"的另一半，光有队列不够。
- **成功只打 `synced` 标记，不删行。** 删了就没法回答"这条到底传没传"；
  失败的保留 `error` 与 `tries`，下一轮接着试，不静默跳过。

演习有两套，别混：

- `tools/offline_drill.py`（注入式）：`flush(network=down)` 往代码里注入一个抛异常的回调，
  存取层始终在同一进程里，验的是**逻辑**。8 题：断网新增 0 条 → 重启队列仍 8 条 →
  恢复补传 8 条 → 再传仍是 8 条。
- `tools/offline_network_drill.py`（**真实 TCP 断连**）：起独立 HTTP 网关进程
  `tools/offline_gateway.py`，杀掉它后用 `socket.connect` 证明端口已无监听，
  `urllib` 提交真的在网络层失败；重启同端口补传，并专门重放
  「服务端已收、客户端没收到 200」这一最容易翻车的场景。10/10 断言通过，
  作业单落 `out/弱网验收作业单.md`。

**局限照旧要讲清**：后者仍是本机回环，不是拔网线 / 4G 切换 / 高延迟丢包；
客户端是 Python 脚本不是浏览器，浏览器侧离线缓存与重放未验。

## CI 与教研组用表

```bash
python tools/ci.py                       # 全部验收：11 个命令 + 7 项静态检查
python tools/sync_rules.py --check       # rules.json 与 002_seed.sql 逐字同步
python tools/check_papers.py             # 3 学段 × 8 卷的覆盖验收
python tools/make_signoff_review.py      # 题库审核补签表（107 道）
python tools/apply_signoff_review.py --dry
```

`tools/ci.py` 零第三方依赖，GitHub Actions 跑的是同一条命令（`.github/workflows/ci.yml`）。
补签表与金标复核表、红队评审表共用 `tools/review_style.py` 一套版式，都由实跑生成。

## 已知短板

- **题库 107 道**（3—4 24 / 5—6 47 / 7—9 36），由 `tools/add_questions.py` 与
  `tools/add_questions_bands.py` 分批补齐，**每个知识点 ≥6 道**、答案键六档均衡。
  但 8 份连卷里复用仍有 29 / 34 / 44 次（平均每题约 2 次）：6 道/知识点是
  「能轮一轮」的下限，不是零复用。要接近零复用需每点 12—16 道。
- **知识点检索仍靠同义词表**，学生换个说法就落空。落空的会进 `uncovered.md` / `.csv`
  （端到端跑完就有），但教研组得每周过一遍、补进词表，召回才上得去。
  清单只解决"看见"，不解决"补上"。
- **组卷算法只有 Python 一份实现**。SQL 侧只做覆盖校验（`fn_paper_gaps`）和持久化，
  不在数据库里再写一遍抽题逻辑——两份实现一定会走偏。
- **没有防作弊**。小组共用设备、完全匿名，本质上是「小组共同作答」。
  如果学校需要个人成绩，这个前提要重新讨论。

## 与 db 的对应

| 代码 | 表/视图 |
|---|---|
| `Store.issue()` | `paper_issue` + `fn_issue_paper()` |
| `Store.submit()` | `attempt` + `fn_submit_attempt()`（幂等+服务端判卷） |
| `Store.grade()` | `fn_grade_attempt()` |
| `Store.reveal()` | `fn_reveal_hint()` |
| `report.mastery()` | `v_grp_kp_mastery` |
| `report.weak_kp()` | `v_class_weak_kp` |
| `report.distractor()` | `v_distractor_dist` |
| `report.qa_by_grp_kp()` | `v_qa_stuck` |
| `report.item_health()` | `v_item_health` |

本地用 JSONL 跑通逻辑，上线换 Postgres 时按上表替换存取层即可，
聚合口径与视图一致，数字应当对得上。
