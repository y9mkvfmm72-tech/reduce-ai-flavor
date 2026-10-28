# Changelog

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
