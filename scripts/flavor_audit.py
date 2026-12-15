# -*- coding: utf-8 -*-
"""Which layer makes this document read as machine-written?

    python flavor_audit.py 文档.docx
    python flavor_audit.py 文档.docx --tables    # include table cells too

Read-only. It prints the counts and, more usefully, the exact sentences that
carry each pattern, so a human can delete or compress them.

Why this script exists: on the case that produced this skill, a 43-phrase
cliche scan scored 0 hits and sentence-length variance looked human, yet the
document still read AI-written. The giveaway was at the argument layer
(pre-emptive defence, invented mechanism, placeholder algebra) and the
narrative layer (no process), and - in the next round - at the artefact layer
(prose describing curves while the file embedded no figure at all).

Layers
  1 vocabulary   stock model phrases            (weak - 0 hits means little)
  2 argument     defence / meta / mechanism    (reliable)
                 placeholder algebra            (reliable: x% / 4x% is a tell)
  3 rhythm       sentence-length variance       (weak - variance can be high)
  4 narrative    waits, repeats, times, drift   (reliable: 0 is the tell)
  5 files        invisible characters           (mechanical residue)
  6 artefacts    figures/tables the prose needs but the file does not have
                                                (reliable: describing an absent
                                                 graph is the hardest tell)
  7 rhetoric     em-dash pairs, semicolon density, inversion, metaphor,
                 antithesis, essay markers, parenthetical asides, closure
                 sentences, mirrored paragraphs
                                                (reliable on short answers;
                                                 use --genre answer)
  9 provenance   application/generator hints, recorded editing time,
                 body size, timestamps, and revision traces in original DOCX

Layers 1 and 3 stay weak on purpose. Layer 7 exists because the second case
that produced this skill was seven short physics answers (2-3 marks each) to
which layers 1, 3, 4 and 6 all said PASS: no cliches, healthy sentence-length
variance, no timestamps needed, no figures to embed. What was wrong was
rhetorical - paired em dashes, one inverted clause, a "bridge between X and
the unmeasurable Y" metaphor, two paragraphs built on the same skeleton, and
every paragraph ending with a sentence that closed the argument rather than
reported it. Layers 4 and 6 are n/a on that genre, so they must not be read
as evidence of anything; --genre answer says so out loud.

Not a detector. A "REVIEW" line is a pointer, not a verdict.
"""
import argparse
import difflib
import io
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    from docx import Document
    from docx.oxml.ns import qn
    HAVE_PYTHON_DOCX = True
except ImportError:
    # No python-docx (offline machine / locked-down Python): fall back to the
    # stdlib reader so .docx still works, including layers 5 and 6.
    from docxfallback import Document, qn
    HAVE_PYTHON_DOCX = False

from docxfallback import fonts_in_use

try:
    import docx_provenance
except ImportError:
    docx_provenance = None


# --------------------------------------------------------------------------
# pattern banks
# --------------------------------------------------------------------------
CLICHE_EN = [
    "delve", "crucial", "pivotal", "underscore", "underscores", "moreover",
    "furthermore", "in conclusion", "it is important", "it is worth",
    "notably", "robust", "comprehensive", "leverage", "seamless", "landscape",
    "testament", "showcase", "foster", "intricate", "nuanced", "meticulous",
    "holistic", "in summary", "this demonstrates", "this highlights",
    "plays a crucial role", "valuable insights", "wide range of",
    "a variety of", "not only", "as well as", "on the other hand",
    "in order to", "due to the fact", "serves as", "utilize",
]
CLICHE_ZH = [
    "综上所述", "总而言之", "值得注意的是", "需要指出的是", "不仅", "而且",
    "奠定了基础", "提供了新的思路", "具有重要意义", "不可或缺", "至关重要",
    "全面", "深入", "赋能", "抓手", "闭环",
]

# Phrase-level clichés that are too common as *parts of technical nouns* to be
# plain substrings. "overall" used to sit in CLICHE_EN and fired on "The overall
# magnification is ..." - an ordinary phrase in an optics report. The cliché is
# the sentence-opening "Overall, ...", so that is what is matched.
CLICHE_RE = [
    r"(?:^|[.!?\u3002\uff01\uff1f]\s+)Overall\s*,",
    r"(?:^|[.!?\u3002\uff01\uff1f]\s+)In conclusion\b",
]

# A sentence that protects a result instead of reporting it.
#
# Recall matters more than precision here: the printout names the sentence and
# a human decides. The first bank below caught 1 of 13 real defence sentences
# on the microscope lab book, because it only knew the "cannot explain / not
# larger than the reading" shapes from the book's own original case. Students
# defend results in a *different* vocabulary - mostly uncertainty bookkeeping
# and "the data do not establish" disclaimers - so that vocabulary is added too.
DEFENCE = [
    # --- original bank: explaining away a number ---------------------------
    r"so the [^.]{0,70}?(?:cannot|does not|is not)\b",
    r"cannot explain",
    r"no (?:larger|greater) than the (?:reading|uncertainty|scatter|noise)",
    r"cannot separate",
    r"is consistent with the (?:end|expected|reading|uncertainty|scatter)",
    r"rather than a (?:failure|defect|real)",
    r"is (?:therefore )?verified",
    r"does not affect the conclusion",
    r"does not (?:explain|account) for",
    # --- "the data do not establish" disclaimers ---------------------------
    # The single most common shape in a student report that was written to be
    # un-attackable: assert a result, then deny that it supports anything.
    r"\b(?:the|these|this) (?:data|readings|values|numbers|measurements|results?)"
    r" (?:alone )?(?:do|does|did) not (?:establish|show|support|distinguish|"
    r"separate|justify|permit)",
    r"\balone cannot\b",
    r"\bcannot (?:be|confirm|verify|establish|resolve)\b",
    r"\b(?:data|readings) do not\b",
    r"\bno way (?:to|of) (?:tell|distinguish)\b",
    # --- uncertainty bookkeeping offered instead of a result ---------------
    r"\b(?:does|do) not include all\b",
    r"\b(?:covers?|describes?|accounts for) (?:repeatability|precision) only\b",
    r"\b(?:repeatability|precision|resolution)[- ]only\b",
    # "it represents repeatability of the readings only" - the verb is free;
    # what stays fixed is <verb> ... <metric> only. On the microscope report
    # this shape was deleted by hand and the old bank missed it because it
    # only allowed covers/describes/accounts for.
    r"\b(?:represents?|reflects?|measures?|is|are|gives?)\b[^.]{0,50}"
    r"\b(?:repeatability|precision|resolution|reproducibility)\b[^.]{0,40}\bonly\b",
    # --- scope disclaimers on a comparison --------------------------------
    # "Nominal values served only to identify the lenses." The writer is
    # telling the marker what the comparison may not be used for - the same
    # defensive move as "the data do not establish", just stated up front.
    r"\b(?:serves?|served)\s+only\s+to\b",
    r"\balone\s+(?:does|do|did)\s+not\s+(?:identify|show|establish|determine|"
    r"separate|prove|justify)\b",
    # "nominal values alone do not identify a systematic error" / the same
    # sentence without "alone"
    r"\bnominal\b[^.]{0,70}\b(?:do|does|did)\s+not\b",
    r"\bnot (?:an? )?uncertainty[- ]normalis?ed\b",
    r"\bcombined (?:standard )?uncertainty\b[^.]{0,60}\bnot\b",
    r"\bwithin (?:a )?combined uncertainty\b",
    r"\bwithout claiming\b",
    r"\bwas not (?:established|recorded|measured|determined)\b",
    r"\b(?:is|are|was|were) not recorded\b",
    # --- pre-emptive reframe of the comparison ----------------------------
    r"\bcomparisons? with (?:nominal|nominal labels|the labels)\b",
    r"\bnot (?:a |an )?(?:test|measure) of (?:agreement|consistency)\b",
    r"\b(?:these|they) are (?:only |just )?(?:comparisons|indicative)\b",
    r"\bonly a (?:rough|approximate|indicative)\b",
    # --- "the artefact is not a measurement" (appendix guards) -------------
    r"\bnot a new measurement\b",
    r"\bno source (?:photograph|image|file) has been (?:modified|altered)\b",
]
DEFENCE_ZH = ["说明这并非", "并不影响结论", "可以解释", "与理论相符",
              "验证了", "证明了", "误差在允许范围内", "不构成失败",
              "不能说明", "无法区分", "数据不足", "仅反映重复性",
              "未做不确定度", "不作为证据"
           "可以解释",
           "即可解释",
           "不足以解释",
           "不足以说明",
           "误差在可接受范围内",
           "在允许范围内",
           "随机误差不足以",
           "在正常变化范围内",]

# A sentence about the argument instead of the subject.
META = [
    r"which is the form in which",
    r"in the sense that",
    r"that is to say",
    r"in other words",
    r"the point is that",
    r"it is (?:worth|important) (?:noting|to note)",
    r"as (?:mentioned|noted) (?:above|earlier)",
    r"which is (?:why|how) the",
    # lab-report variants: pointing at artefacts the marker cannot open
    r"of the template",
    r"units of the template",
    r"of (?:the )?(?:calculation )?workbook",
    r"sheet[s]? \d",
    r"that accompanies this",
    r"as required by the (?:template|workbook|manual)",
]
META_ZH = ["也就是说", "换言之", "从某种意义上说", "这正是", "这就是为什么",
           "按模板", "见底稿", "工作簿中",
           "从整体数据来看",
           "总体而言",
           "一般来讲",
           "由此可见",
           "综上所述",
           "自然引出", "为下一节", "为下一部分", "为后续分析作准备"]

# Sentences that are neither measurement nor argument: they are administration.
# A student polish deletes them whole (it is the cheapest kind of cut, and the
# marker never misses them), so they are listed separately from DEFENCE.
#
# Calibration on the microscope pair: the author deleted 5 such sentences from
# the AI draft ("Not to scale.", "the handout writes it in terms of ruler and
# fine-scale divisions", "Nominal values served only to identify the lenses",
# "the 160 mm interval of the handout", "but nominal values alone do not
# identify a systematic error") and *kept* the one they judged necessary.
# Left untouched, the lab book has 2 - so a report with 5+ is a report whose
# prose is carrying the course's paperwork instead of its measurement.
ADMIN = [
    # source attribution: telling the marker where the definition came from
    r"\b(?:the )?(?:handout|manual|worksheet|lab manual)\b[^.]{0,40}"
    r"\b(?:writes?|states?|says?|gives?|defines?|specifies?|calls?)\b",
    r"\b(?:of|from|according to|as given (?:in|by)) the "
    r"(?:handout|manual|worksheet|lab manual)\b",
    r"\b(?:per|in) the (?:handout|manual|worksheet)\b",
    # caption boilerplate: says nothing a reader of the figure does not see
    r"\bnot (?:drawn )?to scale\b",
    r"\bschematic only\b|\bfor illustration only\b|\billustrative only\b",
    # scope disclaimers on a comparison (already a defence shape, listed here
    # because the fix is "delete the sentence", not "rewrite the clause")
    r"\b(?:serves?|served)\s+only\s+to\b",
    r"\balone\s+(?:does|do|did)\s+not\b",
]
ADMIN_ZH = ["见讲义", "按讲义", "讲义中给出", "示意图，未按比例", "未按比例绘制"]

# A plausible cause offered in place of a measured one. Each hit is a pointer:
# check it against the tables before keeping it.
MECHANISM = [
    r"\bis the signature of\b",
    r"\b(?:this|the offset|the spread|the scatter) points? to\b",
    r"\bis dominated by\b",
    r"\bcan be (?:attributed|explained|accounted for) by\b",
    r"\bis (?:therefore )?due to\b",
    r"\bbecause\b[^.]{0,90}\d",
    r"\b(?:the|this) (?:likely|probable) (?:cause|reason|explanation)\b",
    r"\barises from\b",
]
MECHANISM_ZH = ["这是因为", "其原因在于", "归因于", "说明这是由"
           "更可能是",
           "可能是",
           "有可能是",
           "造成的",
           "导致",]

# Placeholder algebra: a formula about symbols the document never instantiates.
PLACEHOLDER = [
    r"\bx\s*%", r"\b\d+x\s*%", r"\bfor (?:every|each) x\b", r"\bsome x\b",
    r"\bx\s*times\b", r"\bproportional to x\b", r"\barbitrary (?:x|n)\b",
]

# --- layer 7: rhetoric -----------------------------------------------------
# An inverted clause. "Only under this assumption are V and Stokes' law valid"
# is correct English and almost never written by hand under exam pressure.
INVERSION = [
    # anchored to sentence start or a clause break, and no comma may intervene:
    # "only of order rho*g*r, so the net force is downward" is not an
    # inversion, "Only under this assumption are V ... valid" is
    r"(?:^|[,;:]\s)(?-i:Only)\b[^.,;:]{0,60}?\b(?:is|are|was|were|does|do|did|can|"
    r"will|has|have)\b(?!\s+to\b)",
    r"(?:^|[,;:]\s)(?-i:Not until)\b[^.,;:]{0,60}?\b(?:is|are|was|were|does|do|did|"
    r"can)\b(?!\s+to\b)",
    r"\b(?-i:Rarely|Seldom|Little did|Never before)\b",
]

# A metaphor where a plain predicate would do. "X is the bridge between A and B"
# buys nothing except the sound of it.
METAPHOR = [
    r"\bis the bridge between\b",
    r"\bserves? as (?:a |the )?bridge\b",
    r"\bis the language of\b",
    r"\bis the currency of\b",
    r"\bis the backbone\b",
    r"\bis the engine (?:of|that)\b",
    r"\blies at the heart of\b",
    r"\bopens? the door to\b",
    r"\bis the lens\b",
    r"\bis the only way\b",
    r"\bis the price (?:of|you pay)\b",
]

# Two halves built to face each other. Rhetoric, not content.
ANTITHESIS = [
    r"\b(measurable|visible|known|explicit|macro\w*)\b[^.]{0,60}"
    r"\b(unmeasurable|invisible|unknown|implicit|micro\w*)\b",
    r"\b(\w{4,})\b[^.]{0,40}\bun\1\b",
    r"\bnot only\b[^.]{0,90}\bbut\b",
    r"\b(?:less|more) about\b[^.]{0,60}\bthan about\b",
]

# Essay scaffolding: the writer has decided the shape of the argument before
# answering the question.
ESSAY_MARK = [
    r"\bThe fundamental (?:reason|point|issue)\b",
    r"\bThere are (?:two|three|four|five) (?:main |key |basic )?"
    r"(?:reasons|points|things|forces|cases)\b",
    r"\bIn addition\b",
    r"\bFinally\b",
    r"\bFirst(?:ly)?\b[^.]{0,200}\bSecond(?:ly)?\b",
    r"\bTwo things follow\b",
    r"\bThe key (?:difference|point|idea|thing) (?:is|here is)\b",
    r"\bWhat matters (?:here )?is\b",
    r"\bIt (?:is|seems) (?:therefore )?(?:reasonable|natural|useful) to\b",
]
ESSAY_MARK_ZH = ["首先", "其次", "最后，", "综上", "关键在于", "从根本上说",
                 "究其原因", "由此可见"]

# A short gloss slipped into brackets: "(and hence the charge)", "(which is
# why ...)". The writer is annotating their own sentence.
ASIDE = re.compile(r"\((?=[^)]{0,70}\))[^)]*(?:hence|which|i\.e\.|e\.g\.|即|也就是)[^)]*\)")

# A closing sentence that finishes the argument instead of reporting the
# result: recommendation, necessity claim, or a jump to practical relevance.
CLOSURE = [
    r"\bis (?:therefore |thus )?(?:the )?(?:recommended|preferred|standard)\b",
    r"\bis usually the (?:one|method|version|approach)\b",
    r"\b(?:cannot|should not) be (?:ignored|neglected|omitted)\b",
    r"\bmust be (?:applied|used|included|corrected)\b",
    r"\bit must be\b",
    r"\b(?:which|this) is why\b",
    r"\bin (?:practice|the measurement|the lab)\b",
    r"\bthe (?:manual|handbook|worksheet) therefore\b",
    r"\bfar too (?:small|large|fast|slow) to\b",
    r"\bis what makes\b[^.]{0,60}\b(?:possible|meaningful|measurable)\b",
    r"\bmakes\b[^.]{0,60}\b(?:possible|meaningful|measurable|usable)\b",
    r"\bis (?:essential|indispensable)\b",
    r"\b(?:usually|normally) (?:have|has|need|needs) to be iterated\b",
]
CLOSURE_ZH = ["因此必须", "所以实际", "这是为什么", "必须采用", "不可或缺",
              "才能保证", "实际测量中", "手册要求"]

# Sentence-final give-aways (informational: a conclusion is allowed a verdict).
VERDICT_END = re.compile(
    r"(verif|confirm|agree|valid|consistent|holds|in line with)", re.I)

PROCESS_EN = re.compile(
    r"\b(?:wait(?:ed|ing)?|settl(?:ed|ing)|stabiliz(?:ed|ing)|"
    r"adjust(?:ed|ing)|repeat(?:ed|ing)|re-?scan(?:ned|ning)?|"
    r"re-?measur(?:ed|ing)|drift(?:ed|ing)?|saturat(?:ed|ing)|"
    r"warm(?:ed|ing)?\s+up|saved|recorded|took|re-?took)\b", re.I)
PROCESS_ZH = ["等待", "稳定", "重测", "重扫", "调节", "漂移", "饱和", "记录", "重做"]
TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
DURATION_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:min(?:ute)?s?|s|sec(?:ond)?s?|h|hours?)\b", re.I)

FIG_REF = re.compile(r"(?:\bFig(?:ure)?\.?\s*|图\s*)(\d+)", re.I)
FIG_CAP = re.compile(r"^\s*(?:Fig(?:ure)?\.?\s*|图\s*)(\d+)[.．:：]?", re.I)
TAB_REF = re.compile(r"(?:\bTables?\s+|表\s*)([0-9]+|[A-Z]\d+)", re.I)
TAB_CAP = re.compile(r"^\s*(?:Table\s+|表\s*)([0-9]+|[A-Z]\d+)[.．:：]?", re.I)
CAPTION_LINE = re.compile(r"^\s*(?:Table|Figure|Fig\.?|表|图)\s*[0-9A-Z]", re.I)
CURVE_WORDS = re.compile(
    r"\b(?:curve|curves|plot|plotted|graph|spectrum|spectra)\b", re.I)

INVISIBLE = "\u2060\u200b\u200c\u200d\u200e\u200f\ufeff"

# Which layers say nothing about which genre. Printing "n/a" instead of
# "REVIEW" is the whole point: a term paper has no session clock and is not
# suspicious for it, and a talk script that cites slides does not need to embed
# them. Layer 5 is never skipped - invisible characters are a file problem in
# any genre. All six are student documents; the difference is which layers can
# be read as evidence.
GENRE_NA = {
    "notebook": [],          # lab book        - everything applies
    "report": [],            # lab / intern report
    "answer": [4, 6],        # short exam answer
    "paper": [4],            # term paper, reading report, literature review
    "thesis": [4],           # proposal, dissertation
    "talk": [4, 6],          # presentation / defence script
}
GENRE_HELP = {
    "notebook": "lab book: 0 timestamps is a tell",
    "report": "lab or internship report: may or may not carry a clock",
    "answer": "short exam/coursework answer; layers 4 and 6 do not apply",
    "paper": "term paper / reading report / review: no session clock needed",
    "thesis": "proposal or dissertation: no session clock, but figures apply",
    "talk": "presentation or defence script: no clock, no embedded figures",
}
GENRE_READING = {
    "answer": "on a short answer layers 2 and 7 decide it. Over-answering "
              "(more sentences than the marks justify) is the single strongest "
              "tell; then paired em dashes, then mirrored paragraphs.",
    "paper": "on a term paper layers 2 and 7 decide it; layer 4 does not apply, "
             "but overlap.py does - check the prose against the references, not "
             "just against a classmate's draft.",
    "thesis": "on a proposal or dissertation layer 2, 6 and 7 decide it: "
              "signposting, claims that do not match your own tables, and "
              "rhetoric standing in for an argument.",
    "talk": "on a talk script, check each slide's function first, then layers 2 "
            "and 7: principle, procedure, results, discussion and summary need "
            "different content. Navigation filler, triads, punchlines and one "
            "uplifting line per section stand out; there is no clock to check.",
}


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
def para_text(p):
    """Paragraph text with the equations folded back in.

    ``Paragraph.text`` returns only the ``w:t`` runs. An OMML equation
    contributes nothing, and an *inline* equation leaves a hole in the middle
    of the sentence: a Millikan report reads "as a multiple of ." because the
    symbol it was a multiple of lives in ``m:t``. Four paragraphs of the
    microscope report are *entirely* equation and come out as "" - so every
    word count, every sentence split and every "number in the text" check
    silently missed them.

    The equations are appended as text rather than spliced into position: the
    order of ``m:t`` nodes inside a formula does not reconstruct readable
    English anyway (``Γth=Δfo(1+250 mmfe)``), and pretending it does would
    put a corrupted sentence into the corpus.
    """
    try:
        base = p.text or ""
        eq = [t.text or "" for t in p._p.iter(qn("m:t"))]
    except Exception:
        return p.text or ""
    if not eq:
        return base
    joined = " ".join(x for x in eq if x.strip())
    return (base + " " + joined).strip() if base.strip() else joined


BACK_MATTER = re.compile(
    r"^\s*(?:\[\d+\]\s|Appendix\s+[A-Z]\b|Appendix\b|参考文献|附录\s*[A-Z\u4e00-\u9fff])",
    re.I)


def is_back_matter(text):
    """Reference entries, appendices and their captions.

    These are not prose: they carry no argument, they are formatted as a list,
    and counting them as paragraphs corrupts every paragraph-level statistic.
    On the microscope report the last prose paragraph was `Appendix A. ...`, so
    any rule that meant "the conclusion is the last paragraph" was pointing at
    the appendix instead.
    """
    return bool(BACK_MATTER.match(text or ""))


def load(path, with_tables):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        if Document is None:
            sys.exit("python-docx is required for .docx")
        doc = Document(path)
        paras = [" ".join(para_text(p).split()) for p in doc.paragraphs
                 if para_text(p).strip()]
        tables = []
        if with_tables:
            for t in doc.tables:
                for r in t.rows:
                    for c in r.cells:
                        if c.text.strip():
                            tables.append(" ".join(c.text.split()))
        return paras, tables, doc
    if ext in (".txt", ".md"):
        with io.open(path, encoding="utf-8", errors="replace") as f:
            raw = f.read()
        return [" ".join(l.split()) for l in raw.splitlines() if l.strip()], [], None
    sys.exit("unsupported file type: %s" % ext)


# This pass needs adjacency, not the bag of formula tokens used for counts.
# One marker per equation keeps fractions and exponents from becoming fake
# decimals. These markers are for review only; never write them into a DOCX.
_MATH_TAG = "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"


def review_text(p):
    """Read top-level paragraph content in order with either DOCX reader."""
    el = p._p if hasattr(p, "_p") else p._el
    parts = []
    for node in el.iter():
        if node.tag == _MATH_TAG:
            parts.append("〈公式〉")
        elif node.tag == qn("w:t"):
            parts.append(node.text or "")
        elif node.tag in (qn("w:br"), qn("w:tab")):
            parts.append(" ")
    return "".join(parts)


_ZH_REVIEW = [
    (r"(?:相差|绝对差|差值|误差|结果|数值|宽度|距离)\s*只有为\s*(?=[+−-]?\d|〈公式〉)",
     "句式混用，核对“只有”和“为”"),
    (r"(?:残差|误差|偏差|差值|系数|比值|结果)\s*为\s*"
     r"(?:〈公式〉|[+−-]?\d+(?:\.\d+)?(?:[eE][+−-]?\d+|\s*×\s*10\^?[−+-]?\d+)?%?)"
     r"\s*(?:反映|表明|说明|意味着|显示)",
     "数值后紧接谓语，检查断句和主语"),
    (r"(?:下限|上限|阈值|临界值|临界点)\s*(?:大概|大致|可能)\s*(?:落在|位于|在)"
     r"[^。，；！？\n]{0,32}(?:之间|范围内|区间内)",
     "核对区间依据，区分采样、连续性与估计精度"),
    (r"[\u4e00-\u9fff）)][，,]\s*which\s*(?=[\u4e00-\u9fff])",
     "检查中英文衔接是否有残留词"),
]


def zh_review(paragraphs):
    """Yield local context even for short or split-run sentences."""
    for index, text in enumerate(paragraphs, 1):
        if is_back_matter(text):
            continue
        for pattern, note in _ZH_REVIEW:
            for match in re.finditer(pattern, text):
                yield index, note, text[max(0, match.start() - 20):match.end() + 28]


def bold_leadins(doc):
    """Paragraphs that open with a short bold label followed by plain text --
    the `**1. Adjustment.** ...` shape left behind by markdown conversion.
    A heading (one bold run, nothing after it) does not count."""
    n = 0
    for p in doc.paragraphs:
        if CAPTION_LINE.match(p.text or ""):
            continue
        try:
            runs = [r for r in p.runs if r.text.strip()]
        except Exception:
            continue
        if len(runs) < 2:
            continue
        head, rest = runs[0], runs[1:]
        if not head.bold or len(head.text.strip()) > 60:
            continue
        if any(r.bold for r in rest):
            continue
        if "".join(r.text for r in rest).strip():
            n += 1
    return n


def content_tables(doc):
    """Data tables, not the 1-row borderless tables used to lay out equations."""
    out = []
    for t in doc.tables:
        if len(t.rows) != 1:
            out.append(t)
            continue
        nonempty = sum(1 for c in t.rows[0].cells if c.text.strip())
        if nonempty > 1:
            out.append(t)
    return out


def _destick_citations(text):
    """Drop bracketed citation markers before splitting into sentences.

    Reports write `... for that condition.[2] In the scale-comparison method ...`
    - the marker sits between the full stop and the next space, so the
    splitter's lookbehind `(?<=[.!?])\\s+` never matches there and the two
    sentences become one 57-word sentence. That inflates every sentence-length
    statistic and merges a defence clause into a clean sentence: on the
    microscope report it hid four of the five defence sentences and turned a
    59-sentence document into a 56-sentence one. The markers carry no meaning
    for any layer, so they are removed rather than spaced.
    """
    return re.sub(r"\s*\[\d+\](?=[\s.,;:]|$)", "", text)


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？])", _destick_citations(text))
    return [s.strip() for s in parts if len(s.strip().split()) >= 4
            or len(re.findall(r"[\u4e00-\u9fff]", s)) >= 8]


def words(text):
    """Comparable length units: whitespace-delimited English words plus CJK
    characters. Pure English keeps the original count; Chinese no longer
    collapses to one 'word' merely because it has no spaces."""
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    non_cjk = re.sub(r"[\u4e00-\u9fff]", " ", text)
    return len(non_cjk.split()) + len(cjk)


def is_prose_paragraph(text):
    """English prose needs 15 space-delimited words; Chinese prose needs 30
    CJK characters because ordinary Chinese paragraphs contain no spaces.
    Short headings and labels stay out of the prose-only checks."""
    return len(text.split()) >= 15 or \
        len(re.findall(r"[\u4e00-\u9fff]", text)) >= 30


def first_person_count(text):
    """English + Chinese first person; a single-person lab group uses 我/I."""
    return len(re.findall(r"\b(?:we|our|my)\b", text, re.I)) + \
           len(re.findall(r"\bI\b", text)) + \
           len(re.findall(r"我(?:们)?", text))


def pct(n, total):
    return 100.0 * n / total if total else 0.0


def art(w):
    return "an" if w[:1].lower() in "aeiou" else "a"


def hits_of(bank, text):
    return [s for s in sentences(text)
            if any(re.search(rx, s, re.I) for rx in bank)]


# --- lesson (Michelson zh): "相差 N 个量级" claims are verifiable arithmetic --
# A claim of the form "A and B differ by about N orders of magnitude" is a
# division the reader can do in their head. When N is wrong the sentence is
# worse than a style leak: it is a wrong number sitting in a physics report.
# This finds every "differ by ~N orders" claim and checks the ratio.
MAG_CLAIM = re.compile(
    r"(\d+(?:\.\d+)?)\s*(nm|um|μm|mm|cm|m|s|ms|us|μs|kg|g|mg|Hz|kHz|MHz|GHz|"
    r"K|°C|%)", re.I)
ORDERS_CLAIM = re.compile(
    r"(?:相差|差|differ(?:s|ed)? by|about|约|roughly)\s*"
    r"(\d+|一|二|两|三|四|五|六|七|八|九|十)\s*个?量级", re.I)
_CN_NUM = {"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10}

def _cn_or_int(tok):
    if tok in _CN_NUM:
        return _CN_NUM[tok]
    if tok.isdigit():
        return int(tok)
    return None

def magnitude_claims(prose_paras):
    """Return [(paragraph_index, claim_text, ratio, stated_orders)]."""
    out = []
    for i, p in enumerate(prose_paras):
        for m in ORDERS_CLAIM.finditer(p):
            stated = _cn_or_int(m.group(1))
            if stated is None:
                continue
            # collect the numeric+unit tokens in this paragraph (the two
            # quantities being compared often sit in neighbouring sentences)
            nums = [(float(x.group(1)), x.group(2).lower())
                    for x in MAG_CLAIM.finditer(p)]
            nums = [n for n in nums if n[0] > 0]
            if len(nums) < 2:
                continue
            # prefer the pair attached to a comparison verb ("比…高X",
            # "differ by X", "小X") - those are the two being contrasted;
            # falling back to first/last would grab an unrelated headline
            # number (e.g. the 644.3 nm result, not the 11.5 nm offset).
            cmp_span = re.search(
                r"(?:比|高于|低[于]?|小|大|differ|offset|exceeds?)[^。]{0,40}?"
                r"(\d+(?:\.\d+)?)\s*(nm|um|μm|mm|cm|m|s|ms|us|μs|kg|g|mg|"
                r"Hz|kHz|MHz|GHz|K|°C|%)", p, re.I)
            picked = None
            if cmp_span:
                cv, cu = float(cmp_span.group(1)), cmp_span.group(2).lower()
                same_cu = [v for v, un in nums if un == cu and v != cv]
                if same_cu:
                    picked = (same_cu[-1], cv, cu)
            if not picked:
                a, ua = nums[0]
                b, ub = nums[-1]
                if ua == ub:
                    picked = (a, b, ua)
            if not picked:
                same = {}
                for val, un in nums:
                    same.setdefault(un, []).append(val)
                for un in (nums[-1][1], nums[0][1]):
                    if len(same.get(un, [])) >= 2:
                        picked = (same[un][0], same[un][-1], un)
                        break
            if not picked:
                continue
            a, b, ua = picked
            # context sentence for display
            sent_start = p.rfind("。", 0, m.start()) + 1
            sent_end = p.find("。", m.end())
            sent = p[sent_start: sent_end if sent_end != -1 else len(p)]
            ratio = max(a, b) / min(a, b)
            actual = ratio and __import__("math").log10(ratio)
            if actual is None or actual <= 0:
                continue
            out.append((i, sent.strip(), ratio, stated, actual))
    return out


# --------------------------------------------------------------------------
# paragraph-level tells (layer 3b, 3c) - the ones sentence-level stats miss
# --------------------------------------------------------------------------
def paragraph_lengths(prose):
    return [len(sentences(p)) for p in prose]


def uniform_paragraphs(prose, lo=2, hi=3):
    """How many paragraphs run 2-3 sentences.

    Sentence-length variance is computed per sentence and was healthy (0.50) on
    a lab book whose *paragraphs* were all 2-3 sentences long: 19 of 21. Model
    prose is regular at both scales, and the paragraph scale is the one nobody
    checks. Real records are ragged - a one-line note about a failed reading
    next to a six-line paragraph about what went wrong.
    """
    lens = [n for n in paragraph_lengths(prose) if n > 0]
    if len(lens) < 6:
        return None
    n = sum(1 for x in lens if lo <= x <= hi)
    return n, len(lens)


def repeated_numbers(prose, min_chars=4, skip_ends=False):
    """Numbers that turn up in three or more separate paragraphs, excluding ones
    the document declares as constants.

    Restating a headline value once per section is the 'every section is a
    closed loop' habit: the data section reports the mean, the discussion opens
    by reporting it again, the raw-data section reports it a third time. On the
    microscope book 28.4 appeared in 4 paragraphs and 0.75 in 3, and the whole
    discussion lede was a near-verbatim repeat of the data section.

    ``skip_ends`` drops the first and last prose paragraph from the count. An
    abstract exists to summarise and a conclusion exists to restate - both are
    *supposed* to carry the headline number, so counting them manufactures a
    hit on almost every report that has both. On the microscope report
    35.5/40.13/30.6 all "repeated in 3+ paragraphs" only because paragraph 1
    was the abstract and paragraph 16 the conclusion; inside the body each
    appears once or twice. The genuine closed-loop leak is repetition *between
    body sections*, which is what this measures with skip_ends on.

    A number that the document *defines* (delta = 0.10 mm/division, the 250 mm
    near point) legitimately recurs every time the quantity is used, so it says
    nothing. Those are recognised by being bound to a symbol with '=' or to a
    "per ..." spec in at least half their occurrences.
    """
    if skip_ends and len(prose) > 4:
        offset = 1
        prose = prose[1:-1]
    else:
        offset = 0
    NUMB = re.compile(r"(?<![\w.])\d+\.\d+(?:[eE][-+]?\d+)?(?![\w.])")
    # "d = 0.10 mm" / "delta = 0.10 mm/division" - the number is bound to a
    # symbol, so it is a declared constant however the sentence continues.
    BOUND = re.compile(r"[A-Za-z\u0370-\u03ff][A-Za-z0-9\u0370-\u03ff]*\s*=\s*$")
    where, declared = {}, {}
    for i, p in enumerate(prose):
        for m in NUMB.finditer(p):
            n = m.group(0)
            if len(n) < min_chars:
                continue
            where.setdefault(n, []).append(i)
            before = p[max(0, m.start() - 14):m.start()]
            after = p[m.end():m.end() + 14]
            # declared either as "symbol = value" or as a physical spec with a
            # unit ("0.10 mm", "0.10 mm per division"): both are constants the
            # writer is entitled to repeat every time the quantity is used.
            if BOUND.search(before) or re.match(
                    r"\s*(?:mm|cm|m|s|nm|µm|\u00b5m|K|A|V)\b", after):
                declared[n] = declared.get(n, 0) + 1
    out = {}
    for n, idx in where.items():
        if len(idx) < 3:
            continue
        # defined as a constant in most of its appearances -> it is a spec
        if declared.get(n, 0) * 2 >= len(idx):
            continue
        out[n] = [i + offset for i in idx]
    return out


def adjacent_same_opener(prose, min_words=5):
    """Two consecutive sentences in one paragraph opening the same way, where
    that opening is not the document's ordinary voice.

    Distinct from mirror_pairs (which compares *paragraphs*). This catches the
    local shape: 'Judging one 0.10 mm division ... Judging a longer span ...'.
    The writer has reached for the same construction twice in a row, which reads
    as symmetry rather than as content.

    Plain "same first word" is far too loose in subject-first writing: a lab
    book opening 42% of sentences with "The" produces 17 hits, all of them
    "The objective ... The eyepiece ..." i.e. normal. So an opener that the
    document uses at the head of more than SKELETON_MAX_SHARE of its sentences
    is treated as voice, exactly as in mirror_pairs.
    """
    all_ss = [s for p in prose for s in sentences(p)]
    if not all_ss:
        return []
    openers = {}
    for s in all_ss:
        w = re.sub(r"[^a-z]", "", s.split()[0].lower())
        if w:
            openers[w] = openers.get(w, 0) + 1
    n_sent = max(1, len(all_ss))
    generic = {w for w, n in openers.items()
               if n / n_sent > SKELETON_MAX_SHARE and n >= SKELETON_MIN_PARAS}

    out = []
    for i, p in enumerate(prose):
        ss = sentences(p)
        for k in range(len(ss) - 1):
            a, b = ss[k].split(), ss[k + 1].split()
            if len(a) < min_words or len(b) < min_words:
                continue
            wa = re.sub(r"[^a-z]", "", a[0].lower())
            wb = re.sub(r"[^a-z]", "", b[0].lower())
            if wa and wa == wb and wa not in generic:
                out.append((i, ss[k], ss[k + 1]))
    return out


def raw_sentences(text):
    """Split without the length filter - short clauses still carry rhetoric."""
    parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？])", _destick_citations(text))
    return [s.strip() for s in parts if s.strip()]


# Matching paragraph skeletons on the first *word* is useless on subject-first
# prose: a lab book opened 42% of its sentences with "The", so every pair of
# paragraphs "shared" a skeleton and the audit reported 62 mirror pairs, all
# noise. Filtering a fixed stopword list is the wrong fix - "In the equilibrium
# method ..." / "In the dynamic method ..." is a genuine mirror and "In" is just
# as much a function word as "The".
#
# What actually separates them is how often the document itself uses that word
# as a sentence opener. "The" opens 20 of 33 paragraphs; "In" opens 2. A word
# that opens a third of the document is the writer's ordinary voice and can
# never be evidence of a shared template. So the weight of a match is learned
# from the document, not from a list.
SKELETON_MAX_SHARE = 0.25   # a word opening more than 25% of paragraphs is voice
SKELETON_MIN_PARAS = 3      # ...but only when it opens at least this many, and
SKELETON_MIN_CORPUS = 6     # the whole check needs enough paragraphs to learn from


def para_skeleton(p):
    """Opening word of each sentence in a paragraph."""
    out = []
    for s in sentences(p):
        w = s.split()
        if w:
            clean = re.sub(r"[^a-z]", "", w[0].lower())
            if clean:
                out.append(clean)
    return out


def mirror_pairs(prose):
    """Paragraph pairs whose sentence-initial words line up position by
    position, counted only over opener words this document does not use
    everywhere.

    The giveaway on the Millikan case: 'In the equilibrium method the droplet is
    first ...' / 'In the dynamic method the falling time ...', same five-beat
    skeleton, same closing 'N quantities are needed'.
    """
    sk = []
    for p in prose:
        if re.match(r"^\s*\d+[、.]", p) or CAPTION_LINE.match(p):
            sk.append([])
        else:
            sk.append(para_skeleton(p))

    # how many paragraphs use each opener at all -> this document's voice.
    # Both tests must fire: a high share AND a high count. Share alone is
    # meaningless on a two-paragraph sample, where any coincident opener is 50%.
    used_in = {}
    for skel in sk:
        for w in set(skel):
            used_in[w] = used_in.get(w, 0) + 1
    n_para = max(1, len([s for s in sk if s]))
    generic = {w for w, n in used_in.items()
               if n / n_para > SKELETON_MAX_SHARE and n >= SKELETON_MIN_PARAS}
    # With fewer than SKELETON_MIN_CORPUS paragraphs there is nothing to learn
    # "the writer's voice" from, and every two-paragraph pair looks mirrored.
    if n_para < SKELETON_MIN_CORPUS:
        return []

    out = []
    for i in range(len(sk)):
        for j in range(i + 1, len(sk)):
            a, b = sk[i], sk[j]
            if len(a) < 3 or len(b) < 3 or abs(len(a) - len(b)) > 1:
                continue
            n = min(len(a), len(b))
            informative = [k for k in range(n) if a[k] not in generic]
            same = sum(1 for k in informative if a[k] and a[k] == b[k])
            # require the shared beats to be a real share of all beats, not of
            # the surviving-after-filter beats, or a 3-beat paragraph with one
            # generic opener would pass on one coincidence
            if n >= 3 and same >= max(2, int(0.6 * n)):
                out.append((i, j, same, n))
    return out


def duplicated_paragraphs(prose, thresh=0.80, min_words=40):
    """Paragraph pairs that are the same paragraph written twice.

    Distinct from mirror_pairs (same *skeleton*, different content) and from
    repeated_numbers (same number, different sentence). This one is the blunt
    case: an abstract pasted into the conclusion.

    The microscope report is the calibration. Its abstract and conclusion were
    character-for-character identical (ratio 1.000, 103 words); the author cut
    the last sentence of the conclusion and lost four words in the abstract,
    which dropped the ratio to 0.883 - still far above every genuine pair in a
    40-document corpus (next highest here was 0.52, a Millikan report whose
    abstract and conclusion legitimately share their opening setup sentence).
    A student may restate a result at the end; they do not retype the abstract.

    Reported, not scored: a lab report whose conclusion restates the abstract
    is a style problem, not a factual one, and the fix is to cut, not rewrite.
    """
    out = []
    for i in range(len(prose)):
        for j in range(i + 1, len(prose)):
            if min(words(prose[i]), words(prose[j])) < min_words:
                continue
            r = difflib.SequenceMatcher(None, prose[i], prose[j],
                                        autojunk=False).ratio()
            if r >= thresh:
                out.append((i, j, r))
    return out


# --------------------------------------------------------------------------
# audit
# --------------------------------------------------------------------------
def audit(path, with_tables, genre="notebook", marks=None):
    paras, tables, doc = load(path, with_tables)
    na = GENRE_NA.get(genre, [])
    body = "\n".join(paras)
    blob = body + ("\n" + "\n".join(tables) if tables else "")

    prose = [p for p in paras if is_prose_paragraph(p) and not is_back_matter(p)]
    prose_text = " ".join(prose)
    sents = sentences(prose_text)
    lens = [words(s) for s in sents]
    total_words = words(prose_text) or 1
    n_digits = len(re.findall(r"\d", prose_text))

    print("file : %s   genre: %s" % (os.path.basename(path), genre))
    print("words: %d (prose %d)  sentences: %d  prose paragraphs: %d  "
          "digits/100w: %.0f"
          % (words(blob), total_words, len(sents), len(prose),
             pct(n_digits, total_words)))

    if genre in ("report", "paper", "thesis"):
        source = (review_text(p) for p in doc.paragraphs) if doc is not None else paras
        for index, note, context in zh_review(source):
            print("    [zh-review] 段%d %s | %s" % (index, note, context))

    # ---- 1 vocabulary -----------------------------------------------------
    low = blob.lower()
    hits = {}
    for w in CLICHE_EN:
        n = low.count(w)
        if n:
            hits[w] = n
    for w in CLICHE_ZH:
        n = blob.count(w)
        if n:
            hits[w] = n
    for rx in CLICHE_RE:
        n = len(re.findall(rx, blob, re.M))
        if n:
            hits[rx] = n
    n_cliche = sum(hits.values())
    print("\n[1] vocabulary   %d hits  (%.1f per 1000 words)   %s"
          % (n_cliche, pct(n_cliche, total_words),
             "weak signal - 0 means little" if not n_cliche else "REVIEW"))
    for w, n in sorted(hits.items(), key=lambda kv: -kv[1])[:12]:
        print("      %-18s x%d" % (w, n))

    # ---- 2 argument -------------------------------------------------------
    defence, meta, admin, verdicts = [], [], [], []
    for p in prose:
        ps = sentences(p)
        # ADMIN is matched against raw sentences: "Not to scale." is three
        # words and would be dropped by the 4-word prose filter, yet it is
        # exactly the kind of sentence the author deletes whole.
        for s in raw_sentences(p):
            if any(re.search(rx, s, re.I) for rx in ADMIN) or \
               any(z in s for z in ADMIN_ZH):
                admin.append((p, s))
        for s in ps:
            if any(re.search(rx, s, re.I) for rx in DEFENCE) or \
               any(z in s for z in DEFENCE_ZH):
                defence.append((p, s))
            if any(re.search(rx, s, re.I) for rx in META) or \
               any(z in s for z in META_ZH):
                meta.append((p, s))
        last = ps[-1] if ps else ""
        if VERDICT_END.search(last):
            verdicts.append((p, last))

    mech = hits_of(MECHANISM, prose_text) + \
        [s for s in sentences(prose_text) if any(z in s for z in MECHANISM_ZH)]
    ph = hits_of(PLACEHOLDER, prose_text)

    n_arg = len(defence) + len(meta)
    print("\n[2] argument     defence %d, meta %d, admin %d, mechanism %d, "
          "placeholder %d, verdict-ending %d   %s"
          % (len(defence), len(meta), len(admin), len(mech), len(ph),
             len(verdicts),
             "REVIEW" if (n_arg or ph or len(admin) >= 4) else "PASS"))
    for p, s in defence:
        print("      defence: %s" % s[:150])
    for p, s in meta:
        print("      meta   : %s" % s[:150])
    for p, s in admin:
        print("      admin  : %s" % s[:150])
    if len(admin) >= 4:
        print("      %d administrative sentences: attribution, 'not to scale', "
              "scope disclaimers. The cheapest fix is to delete them whole - "
              "they carry no measurement and no argument." % len(admin))
    for s in mech:
        print("      mechanism (check against the tables): %s" % s[:150])
    mags = magnitude_claims(prose)
    if mags:
        print("      magnitude-order claims (verify the ratio before keeping):")
        for i, sent, ratio, stated, actual in mags[:5]:
            flag = "ok" if abs(actual - stated) <= 0.6 else                    ("~ok" if abs(actual - stated) <= 1.1 else "WRONG")
            print("        [p%d] stated %d orders, actual %.1f orders (%gx)  %s: %r"
                  % (i + 1, stated, actual, ratio, flag, sent[:90]))
    for s in ph:
        print("      placeholder (a real number belongs here): %s" % s[:150])
    if verdicts:
        print("      (verdict endings are allowed in a conclusion; check that "
              "the body does not end every paragraph this way)")

    # ---- 3 rhythm ---------------------------------------------------------
    if 3 in na:
        print("\n[3] rhythm       n/a (sentence-length variance says nothing "
              "about %s %s)" % (art(genre), genre))
    elif len(lens) >= 8:
        mean = statistics.mean(lens)
        sd = statistics.pstdev(lens)
        burst = sd / mean if mean else 0
        status = "REVIEW" if burst < 0.35 else "PASS"
        print("\n[3] rhythm       mean %.1f words, sd %.1f, sd/mean %.2f   %s"
              % (mean, sd, burst, status))
        print("      paragraph sentence counts: %s"
              % ", ".join(str(len(sentences(p))) for p in prose[:20]))
        print("      (uniform counts + sd/mean < 0.35 = machine rhythm; "
              "variance alone proves nothing)")
    else:
        print("\n[3] rhythm       not enough sentences")

    # ---- 3b paragraph regularity -----------------------------------------
    # Sentence-level variance can be perfectly human while every paragraph runs
    # the same 2-3 sentences. This is the scale that was missed.
    pl = uniform_paragraphs(prose)
    if 3 in na or pl is None:
        print("\n[3b] paragraphs n/a (too few paragraphs, or %s %s)"
              % (art(genre), genre))
    else:
        n_uniform, n_all = pl
        share = pct(n_uniform, n_all)
        pstatus = "REVIEW" if share >= 80 else ("INFO" if share >= 65 else "PASS")
        print("\n[3b] paragraphs %d of %d run 2-3 sentences (%.0f%%)   %s"
              % (n_uniform, n_all, share, pstatus))
        if pstatus != "PASS":
            print("      a real record is ragged at the paragraph scale: "
                  "one-line notes sit next to five-line explanations. "
                  "Break the pattern where the content already breaks it.")
        # opener repetition: one paragraph, then the next, same first word
        rep = adjacent_same_opener(prose)
        if rep:
            print("      %d pair(s) of consecutive sentences share a first word:"
                  % len(rep))
            for i, s1, s2 in rep[:4]:
                print("        p%d: %r ... || ... %r"
                      % (i + 1, s1[:56], s2[:56]))

    # ---- 3c repeated numbers ---------------------------------------------
    rep_nums = repeated_numbers(prose, skip_ends=True)
    dup_paras = duplicated_paragraphs(prose) if 3 not in na else []
    if 3 in na:
        print("\n[3c] restated   n/a")
    elif not rep_nums and not dup_paras:
        print("\n[3c] restated   PASS (no value appears in 3+ paragraphs, "
              "no duplicated paragraph)")
    else:
        print("\n[3c] restated   %d value(s) in 3+ paragraphs, %d duplicated "
              "paragraph pair(s)   REVIEW" % (len(rep_nums), len(dup_paras)))
        for n, idx in sorted(rep_nums.items(),
                             key=lambda kv: -len(kv[1]))[:6]:
            print("      %-9s x%d in paragraphs %s"
                  % (n, len(idx), ", ".join(str(i + 1) for i in idx)))
        for i, j, r in dup_paras[:4]:
            print("      paragraphs %d and %d are the same paragraph "
                  "(similarity %.2f): %r"
                  % (i + 1, j + 1, r, prose[i][:70]))
        print("      Body paragraphs that re-report the headline number are the "
              "'closed loop' habit; if one is just restating, cut it. Abstract "
              "and conclusion are excluded from this count - they are supposed "
              "to repeat it. Report it once, refer to it after that.")
        if dup_paras:
            print("      A duplicated paragraph is not restatement, it is the "
                  "same text twice - delete one copy, do not reword it.")

    # ---- 4 narrative ------------------------------------------------------
    fp = first_person_count(body)
    times = len(TIME_RE.findall(body))
    durs = len(DURATION_RE.findall(body))
    procs = len(PROCESS_EN.findall(body)) + sum(body.count(z) for z in PROCESS_ZH)
    n_narr = times + durs
    if 4 in na:
        status = "n/a (%s %s needs no session clock)" % (art(genre), genre)
    elif genre in ("notebook", "report"):
        status = "REVIEW" if (n_narr == 0 and total_words >= 400) else "PASS"
    else:
        status = "INFO (no session clock expected)"
    print("\n[4] narrative    first-person %d, clock %d, durations %d, "
          "process verbs %d   %s"
          % (fp, times, durs, procs, status))
    if status == "REVIEW":
        print("      no process narrative: this reads as a finished report, "
              "not a record. Add real waits / repeats / settings from the "
              "instrument files or lab notes - never invent them.")

    # ---- 5 files ----------------------------------------------------------
    n_inv = sum(body.count(c) for c in INVISIBLE)
    n_inv_tab = sum("".join(t).count(c) for t in tables for c in INVISIBLE) \
        if tables else 0
    print("\n[5] files        invisible chars: body %d%s   %s"
          % (n_inv, (", tables %d" % n_inv_tab) if with_tables else "",
             "CLEAN" if n_inv + n_inv_tab == 0 else "STRIP"))
    if n_inv + n_inv_tab:
        kinds = sorted({"U+%04X" % ord(c) for c in body + "".join(tables)
                        if c in INVISIBLE})
        print("      kinds: %s  (U+2060 also renders as a gap before dashes "
              "in some PDF exports)" % ", ".join(kinds))

    if doc is not None:
        families = list(fonts_in_use(doc).most_common())
        latin = [(k, v) for k, v in families if k != "Cambria Math"]
        cjk = [k for k, _ in families if re.search(
            r"SimSun|SimHei|KaiTi|FangSong|NSimSun|Microsoft YaHei|"
            r"宋体|黑体|楷体|仿宋|等线", k)]
        if latin:
            shown = ", ".join("%s %d" % (k, v) for k, v in families[:5])
            if len(latin) == 1:
                verdict = "OK (one Latin family)"
            elif len(latin) == 2 and cjk:
                verdict = ("2 Latin families, but one is CJK (%s) - CJK body "
                           "+ Latin is normal, not a splice" % ", ".join(cjk))
            elif len(latin) == 2:
                verdict = ("2 Latin families - heading + body is normal, but "
                           "check the two are not two spliced sources")
            else:
                verdict = ("%d Latin families - a document typed in one sitting "
                           "has one or two; three means a splice" % len(latin))
            print("      fonts: %s   %s" % (shown, verdict))
        n_lead = bold_leadins(doc)
        if n_lead:
            print("      bold lead-ins: %d paragraph(s) open with a bold label "
                  "and continue in plain text (markdown ** survived; drop the "
                  "bold, keep every word)" % n_lead)
        else:
            print("      bold lead-ins: 0")

    # ---- 6 artefacts ------------------------------------------------------
    if doc is None:
        print("\n[6] artefacts    n/a (not a .docx)")
    elif 6 in na:
        print("\n[6] artefacts    n/a (%s %s does not carry figures)"
              % (art(genre), genre))
    else:
        images = len(doc.inline_shapes)
        try:
            drawings = len(doc.element.body.findall(".//" + qn("w:drawing")))
        except Exception:
            drawings = images
        n_images = max(images, drawings)

        fig_refs = sorted({int(m.group(1)) for m in FIG_REF.finditer(body)})
        fig_caps = sorted({int(m.group(1)) for p in paras
                           for m in FIG_CAP.finditer(p)})
        tab_refs = sorted({m.group(1) for m in TAB_REF.finditer(body)})
        tab_caps = sorted({m.group(1) for p in paras
                           for m in TAB_CAP.finditer(p)})
        n_tables = len(content_tables(doc))
        curve_hits = len(CURVE_WORDS.findall(body))

        problems = []
        if fig_refs and n_images == 0:
            problems.append("Figure %s is cited, but the file embeds 0 images"
                            % ", ".join(str(i) for i in fig_refs))
        if fig_caps and n_images == 0:
            problems.append("figure caption present, but the file embeds 0 images")
        if n_images == 0 and not fig_caps and curve_hits >= 3:
            problems.append("no image in the file, yet the prose talks about "
                            "curves/plots %d times" % curve_hits)
        missing_caps = n_tables - len(tab_caps)
        if missing_caps > 1:      # one uncaptioned table is usually the cover
            problems.append("%d tables have no 'Table N.' caption" % missing_caps)
        bad_ref = [k for k in tab_refs if k.isdigit() and int(k) > n_tables]
        if bad_ref:
            problems.append("text cites Table %s, only %d tables exist"
                            % (", ".join(str(k) for k in bad_ref), n_tables))

        print("\n[6] artefacts    images %d, figure refs %d, figure captions %d "
              "| tables %d, table captions %d, table refs %d   %s"
              % (n_images, len(fig_refs), len(fig_caps), n_tables,
                 len(tab_caps), len(tab_refs),
                 "STRIP" if problems else "PASS"))
        for p in problems:
            print("      %s" % p)

    # ---- 7 rhetoric -------------------------------------------------------
    dash_text = body.replace("\u2014\u2014", "\u2014")
    em_pairs = [s for s in raw_sentences(dash_text) if s.count("\u2014") >= 2]
    semis = body.count(";") + body.count("\uff1b")
    inv = hits_of(INVERSION, body)
    meta4 = hits_of(METAPHOR, body)
    anti = hits_of(ANTITHESIS, body)
    essay = hits_of(ESSAY_MARK, body) + \
        [s for s in raw_sentences(body) if any(z in s for z in ESSAY_MARK_ZH)]
    asides = [m.group(0) for m in ASIDE.finditer(body)]

    def _closes(s):
        return any(re.search(rx, s, re.I) for rx in CLOSURE) or \
            any(z in s for z in CLOSURE_ZH)

    # Scanned everywhere, not only at paragraph ends: the "so it matters in
    # practice" tail often sits mid-paragraph.
    closes, para_close = [], []
    for p in prose:
        ps = sentences(p)
        for s in ps:
            if _closes(s):
                closes.append(s)
        if ps and _closes(ps[-1]):
            para_close.append(p)
    # claim -> formula -> number -> "so it matters": all four beats in one
    # paragraph, repeated across paragraphs, is the shape no student writes.
    four_beat = [p for p in para_close
                 if re.search(r"[=\u221d\u2248]", p) and re.search(r"\d", p)]
    mirrors = mirror_pairs(prose)
    # An abstract pasted into the conclusion is not a rhetorical "mirror
    # paragraph", it is the same paragraph twice; [3c] already reports it with
    # the similarity score, so [7] drops it to keep the count honest.
    dup_index = {(i, j) for i, j, _ in dup_paras}
    mirrors = [m for m in mirrors if (m[0], m[1]) not in dup_index]

    n_rh = (len(em_pairs) + len(inv) + len(meta4) + len(anti) + len(essay)
            + len(asides) + len(closes))
    # 0-1 signals is normal English; 2 is worth a look; 3+ or a mirrored pair
    # is the shape no student produces by hand.
    rh_status = ("REVIEW" if n_rh >= 3 or mirrors else
                 ("INFO" if n_rh == 2 else "PASS"))
    print("\n[7] rhetoric    em-dash pairs %d, semicolons %d, inversion %d, "
          "metaphor %d, antithesis %d, essay markers %d, asides %d, "
          "closure %d, mirrored paragraphs %d   %s"
          % (len(em_pairs), semis, len(inv), len(meta4), len(anti),
             len(essay), len(asides), len(closes), len(mirrors), rh_status))
    for s in em_pairs:
        print("      em-dash pair: %s" % s[:140])
    for s in inv:
        print("      inversion  : %s" % s[:140])
    for s in meta4:
        print("      metaphor   : %s" % s[:140])
    for s in anti:
        print("      antithesis : %s" % s[:140])
    for s in essay:
        print("      essay mark : %s" % s[:140])
    for s in asides:
        print("      aside      : %s" % s[:140])
    for s in closes:
        print("      closure    : %s" % s[:140])
    for i, j, same, n in mirrors:
        print("      mirror     : paragraphs %d and %d share %d/%d sentence "
              "openings" % (i + 1, j + 1, same, n))
    if four_beat:
        print("      %d paragraph(s) run claim -> formula -> number -> "
              "'so it matters'; delete the last beat" % len(four_beat))
    if semis and total_words:
        per100 = pct(semis, total_words)
        if per100 >= 1.5:
            print("      semicolons at %.1f per 100 words: rewrite the ones "
                  "that are joining two full sentences" % per100)

    if genre == "answer":
        print("\n      answer length: %d paragraphs, %d sentences, %d words"
              % (len(prose), len(sents), total_words))
        if marks:
            print("      budget: %d marks -> about %d-%d sentences. You have "
                  "%d.%s" % (marks, marks, int(marks * 1.5), len(sents),
                             "" if len(sents) <= marks * 2
                             else "  Cut first, then rewrite."))

    # ---- 9 provenance -----------------------------------------------------
    print()
    if docx_provenance is not None and path.lower().endswith(".docx"):
        docx_provenance.report(docx_provenance.analyse(path), compact=True)
    else:
        print("[9] provenance   n/a (use the original office file for editing traces)")

    if na:
        one = len(na) == 1
        print("\n      %s %s %s not apply to %s %s; ignore the status."
              % ("layer" if one else "layers",
                 ", ".join(str(k) for k in na),
                 "does" if one else "do", art(genre), genre))

    default = ("reading: layers 2, 4, 6 and 7 are the reliable ones; 1 and 3 "
               "only support them. A fitted figure is often the cheapest way to "
               "fix a document whose prose describes data the reader cannot see.")
    print("\n" + GENRE_READING.get(genre, default))
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("mine", help="document to audit (.docx/.txt/.md)")
    ap.add_argument("--tables", action="store_true",
                    help="include table cells in the corpus")
    ap.add_argument("--genre", choices=sorted(GENRE_NA), default="notebook",
                    help="which student document this is; picks the layers that "
                         "count as evidence. "
                         + " | ".join("%s: %s" % (k, GENRE_HELP[k])
                                      for k in sorted(GENRE_NA)))
    ap.add_argument("--marks", type=int, default=None,
                    help="mark value of the question, to flag over-answering "
                         "(only used with --genre answer)")
    a = ap.parse_args()
    sys.exit(audit(a.mine, a.tables, a.genre, a.marks))
