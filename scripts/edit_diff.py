# -*- coding: utf-8 -*-
"""What did the human change between two revisions - and was it only deletion?

    python edit_diff.py 定稿.docx 上一版.docx
    python edit_diff.py 定稿.docx 上一版.docx --json

Read-only. Answers the one question that comes up whenever somebody says
"this is the AI version, this is the one I polished": *what did the polish
actually do?* Not "is it better" - what operations were performed.

Why this exists
---------------
The microscope formal report came in as a pair: `Microscope_Formal_Report_v2`
(AI draft) and `v2_修改后` (the same student's hand polish). Measured:

    words     1226 -> 1152   (-74, -6.0%)
    sentences   59 -> 55
    paragraphs  19 -> 19
    deleted     12 sites, 74 words
    inserted     0 sites, 0 words
    replaced     5 sites, word-level only
    numbers     108 -> 108, identical multiset

Not one sentence was added. Every one of the twelve edits is a deletion or a
one-word swap: parenthetical glosses, a caption's "Not to scale", a scope
disclaimer, uncertainty bookkeeping, a source attribution, a duplicated
closing verdict. The student's whole polish was **cutting**, which is exactly
what MODE B of this skill says to do ("只删不增，数字和事实一个不动") - and
this script is how you check that an edit obeyed it.

The number check is the important half. If the multiset of numbers changed,
the edit crossed out of style and into content, and it is no longer a polish.
It is also the cheapest way to prove a revision was not a rewrite.

What it prints
--------------
  [1] operation totals        added / deleted / replaced, words and sentences
  [2] deleted spans           each classified: stance / attribution / caption /
                             scope / parenthetical / hedge / wordiness / other
  [3] added spans             the tells that the edit was not a polish
  [4] numbers                 multiset equality, and what moved
  [5] structure               paragraphs, tables, figures, captions, fonts

Exit codes: 0 always (it is a worksheet, not a gate). Use --json to feed the
lists to another script.
"""
import argparse
import collections
import difflib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    from docx import Document
    HAVE_DOCX = True
except ImportError:                                    # pragma: no cover
    from docxfallback import Document
    HAVE_DOCX = False

import flavor_audit as FA


# --------------------------------------------------------------------------
# classification of a deleted span
# --------------------------------------------------------------------------
# Keep these in the order they should be tried: the first match wins, and the
# specific shapes are listed before the general ones.
RULES = [
    ("caption-boilerplate",
     r"\bnot (?:drawn )?to scale\b|\bnot to scale\b|\bschematic only\b|"
     r"\bfor illustration only\b|\billustrative only\b",
     "图注套话，删。图注只描述图里看得见的东西。"),
    ("attribution",
     r"\b(?:the )?(?:handout|manual|worksheet|lab manual|script|notes)\b"
     r"[^.]{0,40}\b(?:writes?|states?|says?|gives?|defines?|calls?|specifies?)\b|"
     r"\b(?:of|from|according to|as given (?:in|by)) the "
     r"(?:handout|manual|worksheet|lab manual|script)\b|"
     r"\b(?:per|in) the (?:handout|manual|worksheet)\b|"
     r"^(?:the )?(?:handout|manual|worksheet)\.?$",
     "把讲义搬来当权威。定义直接写，不用报出处。"),
    ("scope-disclaimer",
     r"\b(?:serves?|served)\s+only\s+to\b|"
     r"\balone\s+(?:does|do|did)\s+not\b|"
     r"\bonly\s+to\s+(?:identify|label|distinguish)\b",
     "预先划定'这个比较不能当什么用'。删，只报告观察。"),
    ("uncertainty-bookkeeping",
     r"\b(?:represents?|describes?|covers?|reflects?|measures?)\b[^.]{0,60}"
     r"\b(?:repeatability|precision|resolution|reproducibility)\b|"
     r"\bonly\b[^.]{0,20}\b(?:repeatability|precision|resolution)\b|"
     r"\bnot include all\b|\bcombined (?:standard )?uncertainty\b",
     "只报不确定度的来源类型。结论段留一句，正文删。"),
    ("hedge",
     r"\bwas not (?:established|recorded|measured|determined)\b|"
     r"\b(?:is|are|was|were) not recorded\b|"
     r"\balthough\b[^.]{0,60}\bnot\b",
     "缺记录声明。若确实没记，留在方法节一句；别在结果节再道歉一次。"),
    ("redundant-verdict",
     r"\b(?:systematic|statistical|verified|confirmed|consistent|agree)"
     r"\b[^.]{0,80}\brather than\b|"
     r"\bis (?:therefore )?(?:systematic|statistical)\b",
     "同一判断在摘要/结论各说一遍。留一处，另一处删。"),
    ("mirror-restatement",
     r"\b(?:not|never)\b[^.]{0,50}\b(?:independent|separate|distinct)\b|"
     r"\bbetween-[a-z]+ (?:spread|scatter|variation)\b",
     "上一段刚说过一遍的'这不是独立重复'。图注/正文只留一处。"),
    ("wordiness",
     r"$",                       # handled separately: <= 2 words
     "可删的虚词或多余名词。"),
]
RULES = [(name, re.compile(rx, re.I), action) for name, rx, action in RULES]

NUMB = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w.])")
CITE = re.compile(r"\[\d+\]")


def clean(t):
    return re.sub(r"\s+", " ", t).strip()


def classify(span, context="", kept=""):
    """Name the kind of edit this deleted span is.

    ``kept`` is the text that was re-inserted in the same replace op. Word
    level diffs chop a replacement like "0.7 (relaxed eye)," -> "0.7," into a
    delete plus an insert; what was actually removed is the parenthetical, so
    the classification looks at the span minus whatever came back.
    """
    s = clean(span)
    if not s:
        return "empty"
    if re.fullmatch(r"[\s,;:.()\-\u2013\u2014]*", s):
        return "punctuation"
    # the same words came back: only punctuation/wording around them changed
    if kept and clean(kept):
        if clean(kept) == s:
            return "punctuation"
        rest = s
        for w in sorted(clean(kept).split(), key=len, reverse=True):
            # strip the punctuation BEFORE building the regex: "0.7," has a
            # trailing comma, and \b after a comma never matches, so the token
            # would survive and the span would be classified as "other".
            token = re.sub(r"[^\w.]+", "", w)
            if token:
                rest = re.sub(r"(?<!\w)%s(?!\w)" % re.escape(token), " ", rest)
        rest = clean(rest)
        if not rest or re.fullmatch(r"[\s,;:.()\[\]\-\u2013\u2014]*", rest):
            return "punctuation"
        if rest != s:
            s = rest
    # a citation marker left behind by a deletion carries no meaning of its own
    s = clean(CITE.sub(" ", s))
    if not s:
        return "punctuation"
    # a span that is one bracketed gloss, with or without trailing punctuation
    stripped = s.strip(" ,;:.")
    if stripped.startswith("(") and stripped.endswith(")"):
        return "parenthetical"
    if re.match(r"^\([^)]{2,45}\)$", stripped):
        return "parenthetical"
    for name, rx, _ in RULES:
        if name == "wordiness":
            continue
        if rx.search(s):
            return name
    # "handout." alone, after "of the ... interval" was already matched - a
    # residue of the attribution, not a word choice
    if re.search(r"^(?:the )?(?:handout|manual|worksheet)\.?$", s, re.I):
        return "attribution"
    if len(s.split()) <= 2:
        return "wordiness"
    return "other"


def action_for(cat):
    for name, _, action in RULES:
        if name == cat:
            return action
    if cat == "parenthetical":
        return "括号里的补注。摘要里最该删（那里每个词都占预算）；正文可留。"
    if cat == "punctuation":
        return "只是删句后留下的标点。"
    return "人工判断：这里删掉的是事实、判断，还是修饰？只该删后两者。"


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
def load(path):
    """Paragraphs and table grids, in document order where possible."""
    paras, tables, doc = FA.load(path, False)
    grids = []
    if doc is not None and HAVE_DOCX:
        for t in FA.content_tables(doc):
            grids.append([[clean(c.text) for c in r.cells] for r in t.rows])
    return paras, grids, doc


def sentences_of(paras):
    return [s for p in paras for s in FA.raw_sentences(p)]


# --------------------------------------------------------------------------
# diff
# --------------------------------------------------------------------------
def align_paragraphs(old, new):
    """Pair up paragraphs between the two revisions.

    Returns (pairs, removed, added): pairs are (i_old, i_new) of paragraphs
    similar enough to be the same paragraph edited; removed/added are indices
    that exist on one side only.
    """
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    pairs, removed, added = [], [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                pairs.append((i1 + k, j1 + k))
        elif tag == "replace":
            n = min(i2 - i1, j2 - j1)
            for k in range(n):
                pairs.append((i1 + k, j1 + k))
            removed.extend(range(i1 + n, i2))
            added.extend(range(j1 + n, j2))
        elif tag == "delete":
            removed.extend(range(i1, i2))
        elif tag == "insert":
            added.extend(range(j1, j2))
    return pairs, removed, added


def word_ops(old, new):
    """Word-level opcodes between two paragraph texts.

    Returns (deleted, added) where each item is (span, preceding_context,
    replacement). A replace op contributes to both lists and carries the other
    side, so a classifier can tell "deleted the gloss, kept the number" from
    "deleted the sentence".
    """
    a, b = old.split(), new.split()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    del_spans, add_spans = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "delete":
            del_spans.append((" ".join(a[i1:i2]), " ".join(a[max(0, i1 - 8):i1]), ""))
        elif tag == "insert":
            add_spans.append((" ".join(b[j1:j2]), " ".join(b[max(0, j1 - 8):j1]), ""))
        elif tag == "replace":
            gone, back = " ".join(a[i1:i2]), " ".join(b[j1:j2])
            del_spans.append((gone, " ".join(a[max(0, i1 - 8):i1]), back))
            add_spans.append((back, " ".join(b[max(0, j1 - 8):j1]), gone))
    return del_spans, add_spans


def diff_numbers(old_text, new_text):
    ca = collections.Counter(NUMB.findall(old_text))
    cb = collections.Counter(NUMB.findall(new_text))
    return ca, cb, ca - cb, cb - ca


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(new_path, old_path, as_json=False):
    old_paras, old_tables, old_doc = load(old_path)
    new_paras, new_tables, new_doc = load(new_path)

    old_txt, new_txt = " ".join(old_paras), " ".join(new_paras)
    pairs, removed, added = align_paragraphs(old_paras, new_paras)

    # ---- per-paragraph word ops
    edits = []
    for i, j in pairs:
        if clean(old_paras[i]) == clean(new_paras[j]):
            continue
        d, a = word_ops(old_paras[i], new_paras[j])
        if not d and not a:
            continue
        edits.append({"old_index": i, "new_index": j,
                      "old": old_paras[i], "new": new_paras[j],
                      "deleted": d, "added": a})

    total_del = sum(len(s.split()) for e in edits for s, _, _ in e["deleted"])
    total_add = sum(len(s.split()) for e in edits for s, _, _ in e["added"])
    # Words that came back in a replace op are not "new writing": they are the
    # other half of a swap (word "interval" for "theory"). Only insertions that
    # add text with no counterpart count as genuinely added.
    total_new = sum(len(s.split()) for e in edits for s, _, back in e["added"]
                    if not back)
    old_words, new_words = len(old_txt.split()), len(new_txt.split())
    old_s, new_s = len(sentences_of(old_paras)), len(sentences_of(new_paras))

    cats = collections.Counter()
    for e in edits:
        e["categories"] = []
        for span, ctx, back in e["deleted"]:
            c = classify(span, ctx, back)
            e["categories"].append(c)
            cats[c] += len(span.split()) or 1

    ca, cb, only_old, only_new = diff_numbers(old_txt, new_txt)
    n_same = (only_old == {} and only_new == {})

    if as_json:
        print(json.dumps({
            "old": os.path.basename(old_path), "new": os.path.basename(new_path),
            "old_words": old_words, "new_words": new_words,
            "old_sentences": old_s, "new_sentences": new_s,
            "deleted_words": total_del, "added_words": total_add,
            "paragraphs_changed": len(edits),
            "paragraphs_removed": len(removed), "paragraphs_added": len(added),
            "categories": dict(cats),
            "numbers_equal": n_same,
            "numbers_only_old": dict(only_old),
            "numbers_only_new": dict(only_new),
            "edits": [{"old_index": e["old_index"],
                       "new_index": e["new_index"],
                       "deleted": [s for s, _, _ in e["deleted"]],
                       "added": [s for s, _, _ in e["added"]],
                       "categories": e["categories"]} for e in edits],
        }, ensure_ascii=False, indent=2))
        return 0

    print("old : %s" % os.path.basename(old_path))
    print("new : %s" % os.path.basename(new_path))

    # ---- 1 operation totals
    print("\n[1] operations")
    print("    words      %d -> %d  (%+d, %+.1f%%)"
          % (old_words, new_words, new_words - old_words,
             100.0 * (new_words - old_words) / max(1, old_words)))
    print("    sentences  %d -> %d" % (old_s, new_s))
    print("    paragraphs changed %d, removed %d, added %d"
          % (len(edits), len(removed), len(added)))
    print("    deleted %d word(s) in %d span(s); swapped back %d word(s) in "
          "the same %d span(s)"
          % (total_del, sum(len(e["deleted"]) for e in edits),
             total_add, sum(len(e["deleted"]) for e in edits)))
    if total_new:
        print("    independent insertions: %d word(s) with no counterpart"
              % total_new)
        shape = "deletion PLUS %d inserted word(s)" % total_new
    else:
        shape = "pure deletion (every change removed text, or swapped a word)"
    print("    shape: %s" % shape)
    if total_new == 0 and len(edits):
        print("    That is MODE B done right: cut, do not rewrite. A polish "
              "that adds sentences has crossed into rewriting.")

    # ---- 2 the cut list
    print("\n[2] what was cut, by kind")
    if not cats:
        print("    (no deletions)")
    for name, n in cats.most_common():
        print("    %-24s %3d word(s)" % (name, n))
    for e in edits:
        print("\n    [old p%d -> new p%d]" % (e["old_index"] + 1,
                                              e["new_index"] + 1))
        for (span, ctx, back), c in zip(e["deleted"], e["categories"]):
            shown = clean(span)[:110]
            if back:
                shown += "   ->   %r" % clean(back)[:60]
            print("      - %-24s %r" % (c, shown))
            print("        %s" % action_for(c))
        for span, ctx, back in e["added"]:
            if back:
                continue          # half of a swap, already shown above
            print("      + %r" % clean(span)[:110])

    # ---- 3 pure paragraph removal
    if removed:
        print("\n[3] paragraphs that exist only in the old file")
        for i in removed:
            print("    - p%d: %r" % (i + 1, clean(old_paras[i])[:120]))
    if added:
        print("\n[3] paragraphs that exist only in the new file")
        for j in added:
            print("    + p%d: %r" % (j + 1, clean(new_paras[j])[:120]))

    # ---- 4 numbers
    print("\n[4] numbers")
    print("    old %d values, new %d values, multiset %s"
          % (sum(ca.values()), sum(cb.values()),
             "identical" if n_same else "CHANGED"))
    if only_old:
        print("    only in old: %s" % dict(only_old))
    if only_new:
        print("    only in new: %s" % dict(only_new))
    if n_same:
        print("    Every number survived the edit. That is the acceptance test "
              "for MODE B: a style pass cannot change the numbers.")
    else:
        print("    A number moved. Either the edit fixed a factual error (say "
              "so, and re-run consistency.py) or it crossed from style into "
              "content - which is no longer a 'polish'.")

    # ---- 5 structure
    print("\n[5] structure")
    print("    tables     %d -> %d" % (len(old_tables), len(new_tables)))
    if old_doc is not None and new_doc is not None:
        oa = len(old_doc.inline_shapes)
        na = len(new_doc.inline_shapes)
        print("    figures    %d -> %d" % (oa, na))
        oc = sum(1 for p in old_paras if FA.CAPTION_LINE.match(p))
        nc = sum(1 for p in new_paras if FA.CAPTION_LINE.match(p))
        print("    captions   %d -> %d" % (oc, nc))
    changed_cells = []
    for k in range(min(len(old_tables), len(new_tables))):
        for r in range(min(len(old_tables[k]), len(new_tables[k]))):
            for c in range(min(len(old_tables[k][r]), len(new_tables[k][r]))):
                if old_tables[k][r][c] != new_tables[k][r][c]:
                    changed_cells.append((k, r, c,
                                          old_tables[k][r][c],
                                          new_tables[k][r][c]))
    if changed_cells:
        print("    table cells changed: %d" % len(changed_cells))
        for k, r, c, a, b in changed_cells[:10]:
            print("      table %d r%d c%d: %r -> %r" % (k + 1, r, c, a, b))
    else:
        print("    table cells changed: 0")

    print("\nreading: a polish is deletions plus at most a one-word swap per "
          "sentence. Additions are the thing to look at first - they are where "
          "a 'small edit' turns into writing new content.")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")
    ap = argparse.ArgumentParser(
        description="What did the human change between two revisions?")
    ap.add_argument("new", help="the later revision (定稿)")
    ap.add_argument("old", help="the earlier revision (上一版 / AI 稿)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    for p in (a.new, a.old):
        if not os.path.exists(p):
            sys.exit("no such file: %s" % p)
    sys.exit(main(a.new, a.old, a.json))
