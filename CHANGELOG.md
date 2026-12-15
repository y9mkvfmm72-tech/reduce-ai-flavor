# Changelog

## 1.10.0 — 2026-12-15

- 新增[中文技术报告校订指南](references/zh-report-revisions.md)，说明如何接续作者手改稿、处理正文中的彩色标注、核对阈值和不同工况的数值，并保留 Word 原生公式。
- `flavor_audit.py` 在 `report`、`paper` 和 `thesis` 模式下增加 `[zh-review]` 提示，按原位置显示行内公式占位符，帮助定位句式混用、数值后断句、区间依据和中英文衔接问题。提示仅供复核。
- 取消按单个案例的删减比例和修改轮数判断校订是否完成的做法。
- 新增 3 项回归测试，覆盖中文数值句、合理限定语、跨文本片段的公式位置、只读行为和两种 DOCX 读取方式。现有 74 项测试。

## 1.9.0 — 2026-12-06

来自迈克尔逊干涉仪中文汇报 PPT 的多轮逐页批注。核心问题不是继续替换“AI 词”，而是修改者没有继承上一轮约束、混淆页面功能，并把总结擅自扩写成新讨论。

### Added

- **`references/talk-revisions.md` 与 `SKILL.md §0.7`**：多轮批注先锁约束；当前批注和用户指定原句优先；区分内容、文字、结构和版式反馈；按原理、操作、数据、讨论、总结的页面功能修改；总结要求自然段时删除正文列表、编号和小标题。
- **PPT 专项验收**：逐条核对批注、旧句删除、新句存在、页数页序、未授权页面 diff 和实际渲染。`flavor_audit.py` 只检查文本，不能替代批注和视觉验收。
- **中文汇报回归测试**：新增 4 项，覆盖无空格中文自然段、短标题排除、英文阈值不变和 4 类导航式元话语；总数由实际基线 67 项增至 71 项。

### Fixed

- **无空格中文长段被排除在正文分析之外**：`is_prose_paragraph()` 改为英文 ≥15 个空格词或中文 ≥30 个 CJK 字符，保留原有参考文献和附录排除规则。
- **纯中文长度显示为 1 词**：长度统计改为英文按空格词、中文按 CJK 字符；英文文档计数不变。
- **导航式元话语漏检**：`META_ZH` 新增 `自然引出`、`为下一节`、`为下一部分`、`为后续分析作准备`，命中仍只作 REVIEW 提示。
- **`META_ZH` 相邻词拼接**：补上 `工作簿中` 后缺失的逗号，避免它与 `从整体数据来看` 连成一个无效词项。
- **文本文件句柄未关闭**：TXT/MD 读取改用上下文管理器。

## 1.8.0 — 2026-12-02

- 文档 AI 味审查从原文件的来源和编辑历史开始。DOCX/DOCM 核对应用、生成工具、版本、计时、篇幅及修订标记。补充 PDF 和旧版 Word/WPS 文件的读取方式。
- 识别 python-docx 默认模板和显式生成工具线索。区分 0 分钟、字段缺失与无效值，提示复核正文较长但累计编辑时间为 0–1 分钟的情况。
- 通用文风审查和单独来源审查使用同一份证据输出。

## 1.7.0 — 2026-12-02

来自一次**中文**迈克尔逊干涉仪正式报告的返修实战（与所有英文案例不同，它暴露的是"还没写成句"而非"像 AI"的问题）。

### Added

- **`flavor_audit.py [2]` 新增数量级断言自检 `magnitude_claims()`**：抓"相差 N 个量级"这类可复算声明，自动算实际比值并比对。实战抓出"11.5 nm vs 0.001 nm 称两个量级"（实际 $1.15\times10^4$，四个量级）。取数优先绑定比较动词（"比…高X"），避免抓到无关的标题数字；支持跨句、同单位回退、中文数字。
- **中文证据库扩词**（`DEFENCE_ZH` / `META_ZH` / `MECHANISM_ZH`）：`即可解释`、`不足以解释`、`在可接受范围内`、`从整体数据来看`、`由此可见`、`更可能是`、`有可能是` 等本次实战命中的句式。
- **`SKILL.md §17`**：迈克尔逊中文版实战复盘——先修人味（残缺句/量词/悬空等号/数量级）再谈 AI 味；语域断层作为指认"哪段 AI 哪段人"的可复核证据；给作者补算数依据的三条纪律（只算落回他自己数据的、每数可脚本复验、新增单独报）；反向提醒"别默认加改进建议"。

### Fixed

- **字体家族检查对 CJK 豁免**：SimSun + Times New Roman + Cambria Math 这一中文正常组合不再报"3 个家族=拼接"。只有 ≥3 个 **Latin** 家族才是拼接信号。`fonts_in_use` 计数处新增 CJK 家族识别。

### 仍待办（已知误报，未在本次修）

- `[6] text cites Table 7`：命中的是参考文献条目里的"表 7.4"（Ma & Kanda 的 NBS TN1099），不是正文交叉引用错误。修法是排除以 `［N］` / `[N]` 开头的参考文献条目后再做表引用核对。
- 残缺句/量词语病/悬空等号目前只能靠 `dump.py` 肉眼扫，没有进脚本。这是下一版"人味自检"该自动化的方向。

## 1.6.0 — 2026-11-26

这一版来自一次**配对实测**：同一份显微镜正式报告的 AI 版（1226 词）和作者手改版
（1152 词）。以前所有阈值都是我给出的建议，这一次有一个真实本科生用一整轮时间
做了他认为该做的全部修改，于是第一次有了**反向标定**——他的行为就是上限。

### Added

- **`scripts/edit_diff.py`：新脚本，回答"作者的手改到底动了什么"。** 输出
  改动总量 / `shape:`（纯删还是加字）/ 删了什么（9 类 + 每类的处理建议）/
  加了什么 / 数字多重集是否守恒 / 表格逐格变化。实测这一对是
  **纯删减 12 处 79 词、独立新增 0 词、数字 108→108 全同、表格 0 格变化**。
- **`SKILL.md §0.6` 场景 E「手上同时有 AI 版和手改版」**：先量改动，再读文档。
  附完整的 9 类删除分布表和"回答区别时该按什么顺序讲"。
- **`SKILL.md §16` 显微镜配对案例**：§16.3 的三条反向标定（删得不够是伪命题 /
  改完还不够自然是版式问题 / 数字守恒是作者本能）、§16.4 作者没删掉的那处
  整段重复、§16.5 删而不猜的示范。
- **`flavor_audit.py [3c]` 新增 `duplicated_paragraphs()`**：两段 ≥40 词、
  相似度 ≥0.80 报"同一段文字出现两次"。全库 40 份校准，除这一对外最高 0.52。
- **`flavor_audit.py [2]` 新增 `ADMIN` 行政句 bank**：报讲义出处、图注套话、
  划范围免责。实测 AI 版 5 句、作者手改后 0 句、未动过的记录本 2 句。
  这五句正是作者删减里最划算的那 40 词。
- **`consistency.py [7] cut scars`：删词型语病。** 规则 `the <数字><单位> of the`，
  全库 85 份只命中 1 处——正是作者删 `interval` 留下的 `the 160 mm of the theory`。
- `SKILL.md §10` 从"五个脚本"改为"六个脚本"，补 `edit_diff.py` 的读法表。
- `SKILL.md §12` 交付前清单新增 6 条（`edit_diff` 的 shape / numbers / `other` 类、
  cut scars）。
- `tests/test_smoke.py` 新增 22 个用例（共 57 个，全通过）。

### Fixed

- **`Paragraph.text` 丢 OMML 公式。** 整段是公式的段落 `p.text == ""`（显微镜
  报告有 4 段），被 `if p.text.strip()` 直接丢掉；行内公式会在句中挖洞
  （`a multiple of <e>.` 抽成 `a multiple of .`）。新增 `para_text()` 把 `m:t`
  折回段尾。**折回后词数 1226→1281、prose 段落 19→20：不折公式，所有词数偏低约 4%。**
- **引用记号贴句号导致切句失败。** `condition.[2] In the scale method` 被当成
  一句 57 词长句；A 版句数 56→59，**防御句 1→5**（旧脚本只报出 1/5）。新增
  `_destick_citations()` 在切句前删 `[N]`。
- **`Not to scale.` 被 ≥4 词过滤器丢掉。** ADMIN 改用 `raw_sentences()` 扫。
- **WPS 文件系统性被扣 3 分。** 旧版把"run 上有 rsid"记 3 分，而 WPS 从不给 run
  盖 rsid：本机 51 份 WPS 文件 run rsid 全是 0，13 份 Word 是 89–1744。
  一份 WPS 手打文档最高只到 8/10，贴着 TYPED 门槛 7 分过。修法：WPS 的 rsid
  检查权重归零（不是"没通过"，是"对它不适用"），TotalTime 降到 1 分。
- **TYPED / CONVERTED 门槛写死分数。** `>= 7` 和 `<= 2` 在权重变动后错位。
  改为占可得分比例：TYPED ≥55%、CONVERTED ≤18%。全库判定不变（WPS 51 全
  TYPED、Word 22 全 TYPED、无元数据 22 全 CONVERTED）。
- **`itertext()` 在 python-docx 元素上文本翻倍。** `CT_P.text` 是属性、返回整段
  文本，lxml 的 `itertext()` 把它当元素自身 text 再递归一遍：13 词表题算出
  37 词，`find_caption()` 的"≥15 词算正文"守卫于是放弃所有表题，两表报告报
  `MISSING-TABLE: prose cites Table 1, captions only none`。新增
  `paragraph_text()` 直接拼 `w:t`。
- **`TimesNewRomanPS-BoldItal` 被拆成第三个字体家族。** 样式后缀会叠加
  （`BoldItal` / `BoldItalic` / `SemiBoldItalic`），`family_of()` 改为循环剥离；
  一份两字体文档 8.2 由 STRIP 转 PASS。**同时保住 `Roman`**——它是家族名的一部分。
- **`overall` 当套话。** `The overall magnification is …` 在光学报告里是正常定语。
  从 `CLICHE_EN` 移除，改由 `CLICHE_RE` 只认句首 `Overall,`。
- **摘要和结论被算进"重复 3 段"。** `repeated_numbers()` 新增 `skip_ends`，
  默认只看正文。摘要功能就是复述、结论就是再报一次，算进去几乎每份报告都亮。

### Changed

- `SKILL.md` 版本号 1.6.0，`verified` 更新到 2026-11-26。
- 第 2 层可靠性说明补 admin；第 3c 层说明补 skip_ends 与整段重复；
  第 6 层说明补 cut scars 与 OMML 陷阱。
- `scripts/consistency.py` 的 `load()` 同步折 OMML（两个脚本保持同一口径）。

## 1.5.0 — 2026-11-13

这一版来自一次**两轮修改**的实测：一份 7 页英文实验记录本（33 段、1629 词），
第一轮删了 8 句防御、把 `The` 开头从 42% 压到 27%，第二轮回来问"还像吗"。
两轮暴露的问题都不是"文档像 AI"，而是**检测器本身**和**修改者自己**。

### Added

- **第 3b 层：段落级均匀 + 相邻同词开头。** 句长 sd/mean 0.50（第 3 层 PASS），
  但 21 段里 19 段都是 2–3 句（90%）。模型在句和段两个尺度上都规律，句长有人在看、
  段落没人看。`uniform_paragraphs()` / `adjacent_same_opener()`。
- **第 3c 层：主结果复述。** `28.4` 在 4 个段落出现，讨论节开头几乎逐字重复数据节。
  `repeated_numbers()` 会排除声明为常量的数（`δ = 0.10 mm`、`250 mm` 近点距），
  只报非恒定的主结果。
- **`SKILL.md §0` 新增场景 D「已改过一轮」。** 配 `§0.5`：先审自己的 `+` 行，
  再谈文档。本轮最像 AI 的一句正是上一轮改出来的。
- `SKILL.md §9.1` zip 层部件级重组（python-docx 保存会重写全部 XML 部件，
  只有正文该变时才用这个救回来）、`§9.2` 页码域、`§9.3` Word COM 导出 PDF
  （含 `0x800706BE` 假失败、`ComputeStatistics(2)` 页码核查）。
- `SKILL.md §11` 新增 11 条陷阱，其中 4 条是"修改者自己造成的"。
- `tests/test_smoke.py` 新增 12 个用例（共 35 个）。

### Fixed

- **防御句召回率 1/13 → 12/13。** 旧 bank 只认"解释掉一个数"（`cannot explain` /
  `not larger than the reading`）。学生保护结果的词汇是另一套：不确定性记账
  （`describes repeatability only`、`does not include all`）、"数据不足以说明"
  （`the data do not establish`、`alone cannot`）、"这不是一致性检验"
  （`not uncertainty-normalised tests of agreement`）。全部补进 `DEFENCE`。
- **镜像段 62 对噪音 → 0 对。** 旧实现拿每句第一个词比骨架，而这份文档 42% 的句子
  以 `The` 开头，任意两段都"共享骨架"。第一次尝试用固定停用词表，结果把真镜像
  （`In the equilibrium method … / In the dynamic method …`）也过滤掉了——
  `In` 和 `The` 一样是虚词。正确做法是**从本文统计学嗓音**：某词开头超过 25%
  段落（且 ≥3 段）才算嗓音，不参与匹配。真镜像仍然检出。
- **相邻两句同词开头 17 处噪音 → 1 处。** 同一套嗓音过滤，`The objective… /
  The eyepiece…` 不再算信号。
- **`consistency.py` 表题误报。** `MISSING-TABLE: prose cites Table 3` 是假的——
  Table 3 的题注在表下方，中间隔了一段。旧的 `find_caption` 遇到第一个非题注段落
  就 `break`，永远看不到。新实现 `find_caption()` **先前向扫（最多 4 段，遇正文
  段落停）再后退扫（只退 1 段）**。顺序很关键：先退后前会让 Table 2 认领
  Table 1 的题注（实测 5 张表全错位）。

### Changed

- `SKILL.md` 版本号 1.5.0。
- 第 2 层、第 7 层的可靠性说明改写：这两层现在靠"从本文学阈值"，不再靠硬编码。

## 1.4.0 — 2026-10-28

这一版新增**第 9 层：文件管道**。前八层问"这段文字 / 这份版式像不像 AI 做的"，
第 9 层问一个正交的问题："这份 .docx 到底在 Word 里编辑过吗"。

来源是一次实测对比：同一门课的 `LAB BOOK.docx`（Word 手打）有 7 个 rsid 会话、
201 处 run 标记、TotalTime 6 分钟、创建→修改差 20 分钟；而一份排版精良的实验报告
导出件是 0 个 rsid、无 TotalTime、无 Application、创建与修改相差 **0.001 秒**。
两组信号分得干干净净（13/13 对 0/13），但前八层对这个差别一无所知——
那份报告的文字层甚至拿到了 10.3% 的"倾向人工撰写"。

### Added

- `scripts/docx_provenance.py`：新脚本，纯标准库，读 `docProps/core.xml`、
  `docProps/app.xml`、`word/settings.xml`、`word/document.xml`，输出
  TYPED / CONVERTED / UNKNOWN 三态判定 + 加权得分。
- `flavor_audit.py` 新增 `[9] provenance` 输出段（`.docx` 才跑，txt/md 标 n/a）。
- `SKILL.md §1` 第 9 层条目 + 三档读数说明（CONVERTED 不是指控 / TYPED 不是清白 /
  UNKNOWN 很常见）。
- `SKILL.md §10` 由"四个脚本"改为"五个脚本"。
- `SKILL.md §11` 新增 6 条陷阱：把 CONVERTED 当 AI 写的、把 TYPED 当人写的、
  rsid 只查 document.xml、亚秒时间戳差、孤儿 comments.xml。
- `SKILL.md §12` 交付前清单新增 2 条第 9 层检查。
- `tests/test_smoke.py` 新增 7 个用例（共 23 个）。

### Fixed

- **`rsidRoot` 查错了文件**：`w:rsids` 会话表和 `w:rsidRoot` 在
  **`settings.xml`**，不在 `document.xml`（后者只有 run 上的 `w:rsid`）。
  修之前真手打文档也被判"无 rsidRoot"，得分 11/13；修之后 13/13。
- 测试的临时目录不再用 `tempfile.mkdtemp()`：系统 temp 目录和 `tmpXXXX`
  命名都可能被沙箱 ACL 拒绝，改为仓库内固定目录 `tests/_fixtures/<测试名>`。

### Changed

- `SKILL.md` 版本号 1.4.0，`verified` 更新到 2026-10-28。

## 1.3.0 — 2026-10-23

这一版来自一份真实的中英双版密立根油滴实验报告：文字层几乎全 PASS，但脚本在中文题注、公式排版表、字体名、页脚页码上产生了 8 类误报。全部修掉，并补了回归测试和实验报告案例。

### Fixed

**`flavor_audit.py`**

- 中文 `表 N` / `图 N` 题注和引用现在能识别，支持 `A1` / `A2`。
- `content_tables()` 跳过 1 行无边框公式排版表；`[6]` 不再把公式表算成“无题注表”。
- 以 `Table` / `Figure` / `表` / `图` 开头的题注段落不再计入 bold lead-ins。
- 中文 `我` / `我们` 计入第一人称。
- 编号步骤（`^\d+[.、]`）和题注不参与镜像段检测；少于 3 句的段不参与。
- 倒装正则改为大小写敏感，小写 `only` 不再误报。

**`layout_audit.py`**

- `family_of()` 归一 `TimesNewRomanPS-BoldMT` → `TimesNewRoman`；`OpenSymbol` 归为数学字体。
- 表头加粗和 12 pt 以上标题不计入正文加粗。
- `is_page_number_line()` 识别“标题 + 页码”页脚；排除 `Table 2`。
- 末页留白 55% 放行（阈值 56%）。

**`consistency.py`**

- 表题注支持中英文、表上方或下方、`A1` / `A2`。
- 跳过公式排版表；`表 N` 引用计入交叉引用。

### Added

- `tests/test_smoke.py`：16 个回归用例。
- `SKILL.md §15`：实验报告专用清单 + 密立根油滴报告实测。
- README 的 v1.3 更新说明。

### Changed

- `SKILL.md` 版本号 1.3.0，`verified` 更新到 2026-10-23。

## Earlier versions

见 `git log --oneline`。
