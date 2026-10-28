# reduce-ai-flavor · 去 AI 味

> 更适合中国大学生宝宝体质的去 AI 味 skill —— 让你的报告不再漏洞百出。

把 AI 参与过的学生文档改到**看不出是 AI 做的**。覆盖实验记录本、实验报告、实习报告、课程论文、读书报告、文献综述、开题报告、毕业论文、实验问答题、汇报与答辩讲稿 —— 凡是署名交给老师、助教或答辩委员会的东西。

---

## 为什么需要它

常见的"去 AI 味"做法是替换套话：把「值得注意的是」删掉、把「综上所述」改掉。这类做法基本无效。

在本技能沉淀的原始案例里，一份 43 条套话的扫描结果是 **0 命中**，句长方差也看起来很像人写的，但文档仍然一眼 AI。真正的泄漏在别的地方：

- **论证层**：每条讨论都以「所以 T4 定律得到了验证」收尾，先自我防御再给结论
- **断言层**：正文说「几乎相同」，自己的表算出来差 6.2%；正文说「积分得到总量」，表里只占 70%
- **物件层**：正文 4 处描述曲线，文件里 `inline_shapes = 0`，一张图都没有
- **叙事层**：0 个时间戳，正文像成品报告而不是过程记录
- **版式层**：文字全 PASS，但 27 个段首加粗标签、每个标题下一条灰线、表格全居中配灰底表头、正文 Cambria 配 Computer Modern 公式、第 7 页只剩两行、7 页没有页码

所以这个技能的判据不是"句子像不像 AI"，而是**每句话能不能对上数据、每个图能不能被正文指认、每个过程能不能对上记录、每一页有没有多余装饰**。

---

## 九层泄漏诊断

| 层 | 查什么 |
|---|---|
| 1 词汇 | 套话、连接词堆叠、四字格 |
| 2 论证 | 预先防御、自造机制、占位符代数 |
| 3 节奏 | 句长分布、段落骨架重复 |
| 4 叙事 | 有无时间戳、有无过程、像记录还是像报告 |
| 5 文件 | Office 元数据指纹、修订痕迹、不可见字符 |
| 6 闭合 | 正文断言与自己的表格是否对得上；正文提到的图是否存在 |
| 7 修辞 | 成对破折号、三段式标记、每段末句收束、镜像段落 |
| 8 版式 | 段首加粗标签、标题下横线、全大写字距 kicker、灰底表头、公式与正文不同族、分页塌方、无页码 |
| 9 管道 | 这份 .docx 在 Word 里编辑过吗：rsid 会话、TotalTime、Application、创建→修改间隔 |

不同文类命中的层不一样，所以有**文类路由**：实验记录本看重 4/6 层，短答题看重 3/7 层，课程论文看重 2/5 层。`flavor_audit.py --genre` 用来选文类。

**第 8 层是唯一完全不看字句的。** 前七层问"这段话像不像模型写的"，第 8 层问"这份文件像不像模板 / 网页打印 / Markdown 导出的"。两者可以完全脱钩：实测一份 7 页实验报告，套话 0 命中、sd/mean 0.75、defence 只有 1 句，文字层几乎全 PASS，但版式一眼 AI。这一层的价值在于——**修它一个字都不用改**。

---

## 三种修法（先判场景，再动手）

| 模式 | 前提 | 允许做什么 |
|---|---|---|
| **A** 只碰过版式 / 翻译 | 句子能逐字对回原稿 | 文字回到原稿，只动版式 |
| **B** 写过正文 | diff 出整段新文字 | 允许删 / 压 / 降调，**不许新增事实** |
| **C** 短答题 | 2–4 分一题 | 只动句法，先砍长度再动修辞 |

铁律：**只有 diff 出来的段落才是嫌疑段。作者自己写的段落，一个字都不要顺手"润色"——润色本身就是 AI 味。**

模式 B 的前提是数据、实验、结论都是作者自己的，只是措辞由机器起草。如果整份文档连内容都不是作者的，本技能不适用。

---

## 四个量化脚本

全部**只读**，输出的是"具体哪句话 / 哪一页有问题"，不是分数。`flavor_audit` / `consistency` / `overlap` 零第三方依赖（纯标准库，自己解析 docx / pdf）；`layout_audit` 读 PDF 时需要 `pymupdf`，读 HTML 时零依赖。

装了 `python-docx` 就用它；没装（离线机器、受限 Python）自动退到 `docxfallback.py`，三个脚本照常出完整报告，包括第 5/6 层。

### flavor_audit.py —— 这份文档像不像模型写的

```bash
python scripts/flavor_audit.py 文档.docx
python scripts/flavor_audit.py 文档.docx --tables        # 连表格单元格一起扫
python scripts/flavor_audit.py 文档.docx --genre 短答题   # 选文类
```

逐层打印命中数和**携带该模式的原文句子**，方便直接删或压。

### consistency.py —— 说的和表对不对得上

```bash
python scripts/consistency.py 定稿.docx
python scripts/consistency.py 定稿.docx --max-claims 15
```

输出六张清单：正文断言、近似恒定的数值行及其相对偏差、正文里表格中不存在的数字、命名句与一次性希腊符号、表格清单与所有「of Table N」交叉引用、正文需要但文件缺失的图。

### overlap.py —— 像不像抄参考稿

```bash
python scripts/overlap.py 我的定稿.docx 参考稿.pdf --baseline 我的原稿.docx
```

给三个数：散文重合率（25 字 shingle）、逐字相同的句子、共享小标题。`--baseline` 实际上不是可选项 —— 它在你最初那版稿子上跑同一个测量，用来区分"这个数字是你改出来的"还是"本来就长这样"。

实测：正文散文与参考稿重合 **3.2% → 0.6%**。

### layout_audit.py —— 这份文件的版式像不像模板

```bash
python scripts/layout_audit.py 定稿.pdf
python scripts/layout_audit.py report.html
```

八项体检，逐项 PASS / REVIEW / STRIP：加粗密度与段首标签、字体家族与公式字体、逐页页底留白、页码、图数、词距、灰底块。docx 先导出 PDF 再跑 —— 版式问题只有渲染后才看得见。

实测同一份报告 v1 → v2（文字一个没改）：加粗 8.8%→3.2%、段首标签 6→0、最大页底留白 91%→23%、页码 0/7→7/7、灰底块 21→0；整体由 **5 STRIP / 2 PASS** 转为 **1 REVIEW / 6 PASS**。

### docx_provenance.py —— 这份 .docx 在 Word 里编辑过吗

```bash
python scripts/docx_provenance.py 定稿.docx
python scripts/docx_provenance.py 定稿.docx --json
```

跟前四个脚本问的不是同一件事。前四个看**内容**，这个看**文件是怎么产生的**：Word 每次保存会话会在 run 上盖一个 `w:rsid`、在 `settings.xml` 的 `<w:rsids>` 里记一条会话，`app.xml` 的 `TotalTime` 记累计编辑分钟，`modified` 每晚一次保存就更新。脚本生成的 .docx 这四样全空。

| | rsid 会话 | run 标记 | TotalTime | 创建→修改 | 判定 |
|---|---|---|---|---|---|
| Word 手打 1200 词报告 | 7 | 201 | 6 min | 20 min | **TYPED 13/13** |
| 脚本生成的同题报告 | 0 | 0 | 无 | **0.001 s** | **CONVERTED 0/13** |

**读数三条，缺一条就会用错：**

1. **CONVERTED 不是指控。** 用计算脚本排版生成实验报告完全合理——公式、图表、表格用脚本比手打靠谱。它只排除"在 Word 里一个字一个字敲出来"这个假设。
2. **TYPED 不是清白。** 把 AI 写的段落粘进 Word 再改两处，rsid 照样几百个。它只说明这份文件经过 Word 编辑器。
3. **UNKNOWN 很常见。** 文件过一遍转换器就丢光 `docProps`，这时候这层不提供任何信息。

`flavor_audit.py` 会自动顺带跑这一层（`.docx` 才有），单独跑它只是为了看 `--json` 里的明细。

### pdftext.py —— 顺手带的 PDF 取文

```bash
python scripts/pdftext.py input.pdf [output.txt]
```

处理 Word / LibreOffice 导出的 Identity-H 子集字体，走 `/ToUnicode` CMap 还原 Unicode。

---

## v1.4 更新（2026-10-28）

新增**第 9 层：文件管道**——问的不是"文字像不像 AI"，而是"这份 .docx 到底在 Word 里编辑过吗"。

来源是一次实测对比，两份文档来自同一门课：

| | rsid 会话 | run 标记 | TotalTime | Application | 创建→修改 | 判定 |
|---|---|---|---|---|---|---|
| `LAB BOOK.docx`（手打） | 7 | 201 | 6 min | Microsoft Office Word | 20 min | **TYPED 13/13** |
| 排版精良的报告导出件 | 0 | 0 | 无 | 无 | **0.001 s** | **CONVERTED 0/13** |

前八层对这个差别一无所知——那份导出件的文字层拿到了"倾向人工撰写 10.3%"。

**新增**

- `scripts/docx_provenance.py`：纯标准库，三态判定（TYPED / CONVERTED / UNKNOWN）+ 加权得分。
- `flavor_audit.py` 自动顺带跑第 9 层（`.docx` 才有）。
- `tests/test_smoke.py` 增加 7 个用例（共 23 个）。

**修了一个真 bug**

`rsidRoot` 查错了文件：`<w:rsids>` 会话表和 `w:rsidRoot` 在 **`settings.xml`**，
不在 `document.xml`（后者只有 run 上的 `w:rsid`）。修之前真手打文档也被判
"无 rsidRoot"，得分 11/13；修之后 13/13。

**三条读数纪律**（写进 SKILL.md，因为这层最容易用错）

1. **CONVERTED 不是指控** —— 脚本排版生成报告完全合理，它只排除"手打"。
2. **TYPED 不是清白** —— AI 段落粘进 Word 后 rsid 照样几百个。
3. **UNKNOWN 很常见** —— 过了转换器就丢光 `docProps`。

## v1.3 更新（2026-10-23）

这一版主要修“真实报告上的误报”，并补了一份实验报告案例。

**修了 8 类误报**

- 公式排版表被算成“无题注表”：`content_tables()` 跳过 1 行无边框表。
- 中文“表 1 / 图 1”认不出：题注/引用正则增加中文，支持 A1/A2。
- 题注被算成加粗引导：以 `Table/Figure/表/图` 开头的段落不计。
- 中文“我”不计第一人称：增加 `我(?:们)?`。
- 编号步骤被当成镜像段：跳过 `^\d+[.、]`，少于 3 句的段不参与。
- 小写 `only` 触发假倒装：倒装正则改为大小写敏感。
- `TimesNewRomanPS-BoldMT` 被拆成 `TimesNew`：字体名归一化修正。
- 页脚“标题 + 页码”不算页码：`is_page_number_line()` 识别；排除 `Table 2`。

**三处精度改进**：表头加粗不计入正文加粗；12 pt 节标题不计入；`OpenSymbol` 归为数学字体。

**新增**

- `tests/test_smoke.py`：16 个用例，锁住上面的行为。
- `SKILL.md §15`：实验报告专用清单 + 密立根油滴报告实测。

实测（同一份中英双版实验报告）：段首加粗 14→0，分号 9→3 / 21→5，第一人称 0→3 / 1→18，[6] 10 表 0 题注 → 4 表 4 题注，8.2 5 字体名 → 2 家族 + 数学字体，8.4 1/5 → 5/5。

---

## 目录结构

```
reduce-ai-flavor/
├── SKILL.md                  # 主体：九层诊断、文类路由、改写配方、HTML→PDF 重排配方、陷阱表、交付清单
├── scripts/
│   ├── flavor_audit.py       # 像不像模型写的（1–7 层，顺带报第 9 层）
│   ├── layout_audit.py       # 版式像不像模板/网页导出（第 8 层，读 PDF 或 HTML）
│   ├── consistency.py        # 断言与表格/图是否闭合（第 6 层）
│   ├── overlap.py            # 与参考稿的相似度
│   ├── docx_provenance.py    # 这份 .docx 在 Word 里编辑过吗（第 9 层）
│   ├── docxfallback.py       # 无 python-docx 时的标准库 docx 读取
│   └── pdftext.py            # 无依赖 PDF 取文
└── tests/
    └── test_smoke.py         # 误报回归（23 个用例）
```

`SKILL.md` 是主体，脚本只是量尺。先读第 0 节判场景，别上来就跑脚本。

---

## 怎么用

**方式一：作为 Agent Skill 安装**

把整个目录放进你的 skills 目录即可，例如：

```bash
git clone https://github.com/y9mkvfmm72-tech/reduce-ai-flavor.git ~/.agents/skills/reduce-ai-flavor
```

WorkBuddy / Claude Code 之类的 agent 会自动读取 `SKILL.md` 的 `name` 与 `description` 字段，在你提到"降 AI 味 / 去 AI 感 / 像不像 AI 写的 / 查重 / 和参考稿太像"时触发。

**方式二：当文档读**

直接读 `SKILL.md`，里面的诊断清单、改写配方、陷阱表和交付前 checklist 都是可以手动执行的。

**方式三：只用脚本**

```bash
git clone https://github.com/y9mkvfmm72-tech/reduce-ai-flavor.git
cd reduce-ai-flavor
python scripts/flavor_audit.py 你的文档.docx
```

Python 3.9+。`layout_audit.py` 读 PDF 时需要 `pip install pymupdf`（读 HTML 不需要）。

---

## 边界

- 它不生成内容，只判断和删改。写作本身不在范围内。
- 它不替你做实验、不替你编数据。断言对不上表的时候，改的是句子，不是表。
- 内容层面的错误会单独列给你，不会被"顺手改掉"。
- 它面向的是"作者本人写了内容、措辞被机器润过"的场景。整份文档都不是作者写的，那是代写，不适用。

---

## 配套

文档读写走 `office-docx`，导出走 `office-export-pdf`，逐页看图走 `office-render`。本技能只负责"内容像不像作者本人"，不重复 OOXML 细节。

---

## License

未指定。
