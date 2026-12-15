# -*- coding: utf-8 -*-
"""Does the prose agree with the document's own tables and figures?

    python consistency.py 定稿.docx
    python consistency.py 定稿.docx --max-claims 15

Read-only worksheet, not a checker. Six lists:

  [1] prose claims (compare / constant / total language)  -- verify against [2]
      + mechanism sentences (a cause offered for the numbers)
  [2] near-constant numeric rows, with their relative spread
  [3] numbers in the prose that no table contains          -- derived? borrowed? unsupported?
  [4] naming sentences ("here it is written X") and one-off Greek symbols
  [5] table inventory + every "of Table N" cross-reference
  [6] artefacts: figures / captions the text needs but the file lacks,
      placeholder algebra (x%, 4x%), and tables cited but not captioned

Why this script exists: on the case that produced this skill, the style audit
passed but three sentences still contradicted the document's own tables
("nearly the same" against a 6.2% spread, "integrating gives the total" against
a 70%-coverage window, "K(lambda) of Table 1" where Table 1 has no K). A reader
with a calculator finds those faster than any style tell, and no delete-only
pass can fix them: the sentence itself is wrong. The next round added two more
of the same kind - a mechanism ("largest where the transfer function changes
quickly") that the tables contradict, and a document that described curves it
never showed.
"""
import argparse
import io
import os
import re
import sys

try:
    from docx import Document
    from docx.oxml.ns import qn
except ImportError:
    # Offline / locked-down Python: stdlib reader, same surface.
    from docxfallback import Document, qn

INVISIBLE = "\u2060\u200b\u200c\u200d\u200e\u200f\ufeff"
GREEK_RE = re.compile(r"[\u0391-\u03a9\u03b1-\u03c9]")
NUM = re.compile(r"[+\-\u2212]?\d+(?:[.,]\d+)?(?:\s*[\u00d7x]\s*10\s*\^?\s*[\u2212\-]?\d+)?")

STRONG = [r"\bnearly\b", r"\balmost\b", r"\bidentical\b", r"\bthe same\b",
          r"\bconstant\b", r"\bdoes not (?:change|vary)\b", r"\bno (?:larger|greater) than\b"]
WEAK = [r"\bwithin\b", r"\bagree", r"\bconsistent\b", r"\bmean\b", r"\baverage\b",
        r"\btotal\b", r"\bclose to\b"]
NAMING = [r"\bwritten as\b", r"\bhere it is written\b", r"\bdenoted\b", r"\blabell?ed\b",
          r"\blabels?\b", r"\breferred to as\b", r"\bcalled\b",
          "记为", "记作", "写作", "称为"]
CAPTION = re.compile(r"^\s*(?:Table\s+|表\s*)([0-9]+|[A-Z]\d+)[.．:：]?", re.I)


def paragraph_text(el):
    """Plain text of a `<w:p>` element, without doubling it.

    Do NOT use ``"".join(el.itertext())`` on a python-docx paragraph element.
    ``CT_P`` overrides the lxml ``.text`` property to mean "the whole paragraph"
    (it joins every run), and lxml's ``itertext()`` reads ``.text`` as the
    element's own text before recursing into children. On lxml 6.x that turns a
    13-word caption into 37 words - the paragraph text appears once as "the
    element's text" and again run by run. The inflated count then trips the
    "looks like body prose" guard inside ``find_caption`` and every short
    caption is rejected, which is how a two-table report came out with
    `MISSING-TABLE: prose cites Table 1, captions only none`.

    Reading the ``w:t`` nodes directly is immune to the override and matches
    ``Paragraph.text``.
    """
    return "".join(t.text or "" for t in el.iter(qn("w:t")))


def caption_number(text):
    m = CAPTION.match(text or "")
    return m.group(1) if m else None


def find_caption(tbl_el, max_steps=4):
    """Number of the caption that belongs to this table, or None.

    Caption-below is the lab-notebook style and caption-above the Chinese-report
    style, so both sides are probed -- but *forward first*, because scanning
    backwards is the direction that goes wrong: a table whose caption sits
    below it will reach the *previous* table's caption within a few paragraphs
    and adopt the wrong number. (Seen in a 4-table lab book: Table 2 and Table 3
    both reported as Table 1/2.) A backward scan may therefore only look at the
    immediately preceding paragraph, and only if the forward scan found nothing.

    Both scans stop at a paragraph that reads as body prose (>= 15 words), so a
    stray "Table 5" inside an ordinary sentence cannot be adopted either.
    """
    def is_prose(p):
        return len(paragraph_text(p).split()) >= 15

    # A caption is recognised by its "Table N." prefix, never by length. The
    # length test is only there to stop a stray "Table 5" inside a body
    # sentence from being adopted; checking the caption shape FIRST matters
    # because a caption carrying equations ("Table 1. ...: <x> is the output")
    # is long enough to look like prose once the m:t text is folded in.
    sib, steps = tbl_el.getnext(), 0
    while sib is not None and steps < max_steps:
        if sib.tag != qn("w:p"):
            break
        cap = caption_number(paragraph_text(sib).strip())
        if cap:
            return cap
        if is_prose(sib):
            break
        steps += 1
        sib = sib.getnext()

    sib = tbl_el.getprevious()
    if sib is not None and sib.tag == qn("w:p"):
        cap = caption_number(paragraph_text(sib).strip())
        if cap:
            return cap
    return None

# A cause asserted without a measured basis. Check each against the tables.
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
# Symbols the text never instantiates (x%, 4x%, "for some x").
PLACEHOLDER = [
    r"\bx\s*%", r"\b\d+x\s*%", r"\bfor (?:every|each) x\b", r"\bsome x\b",
    r"\bx\s*times\b", r"\bproportional to x\b", r"\barbitrary (?:x|n)\b",
]
FIG_REF = re.compile(r"(?:\bFig(?:ure)?\.?\s*|图\s*)(\d+)", re.I)
CAP_FIG = re.compile(r"^\s*(?:Fig(?:ure)?\.?\s*|图\s*)(\d+)[.．:：]?", re.I)
TAB_REF = re.compile(r"(?:\bTables?\s+|表\s*)([0-9]+|[A-Z]\d+)", re.I)

STICKY = [
    # a measurement followed straight by "of the": the head noun was cut
    # ("the 160 mm [interval] of the theory")
    (r"\bthe\s+\d+(?:\.\d+)?\s*(?:mm|cm|nm|µm|m|s|A|V|K)\s+of\s+the\b",
     "'the <number><unit> of the' - the noun the measurement belonged to was "
     "cut (the 160 mm [interval] of the theory)"),
    # "the of", "of the of": a noun went missing between two function words
    (r"\b(?:of|in|with|for|from)\s+the\s+of\b",
     "'the of' - a noun went missing"),
]

# Only scars that survive the OMML fold. A preposition before a full stop is
# NOT one of them: equations vanish from Paragraph.text, so "a multiple of
# <e>." looks exactly like a cut sentence. Measured on 85 documents: 5 hits,
# 5 of them equations. Also rejected: "article + full stop" (39 hits, all
# "Appendix A."), "same function word twice" (176 hits, all normal English
# like "of the ... of the").
SCARS = [(re.compile(rx, re.I), note) for rx, note in STICKY]

RENAME = re.compile(
    r"(?:here it is written|written as|denoted|labelled|labeled|referred to as)"
    r"\s*([\u0391-\u03a9\u03b1-\u03c9])", re.I)


def clean(t):
    for c in INVISIBLE:
        t = t.replace(c, "")
    return t


def num_of(tok):
    tok = tok.replace("\u2212", "-").replace("+", "").strip()
    tok = re.split(r"[\u00d7x]", tok)[0].strip().replace(",", "")
    try:
        return float(tok)
    except ValueError:
        return None


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？])", text)
    return [s.strip() for s in parts if s.strip()]


def load(path):
    if os.path.splitext(path)[1].lower() != ".docx":
        sys.exit("this script needs a .docx: the tables are the evidence")
    if Document is None:
        sys.exit("python-docx is required")
    d = Document(path)
    paras = []
    for p in d.paragraphs:
        # Fold the OMML equations back in: Paragraph.text drops them, so a
        # paragraph that is a display equation reads as "" and an inline
        # equation leaves a hole ("as a multiple of ."). Same rule as
        # flavor_audit.para_text; kept local so this script stays standalone.
        base = p.text or ""
        try:
            eq = [t.text or "" for t in p._p.iter(qn("m:t"))]
        except Exception:
            eq = []
        if eq:
            joined = " ".join(x for x in eq if x.strip())
            base = (base + " " + joined).strip() if base.strip() else joined
        if base.strip():
            paras.append(clean(" ".join(base.split())))

    body = d.element.body
    tbl_elems = [el for el in body.iterchildren() if el.tag == qn("w:tbl")]
    tables = []
    for i, el in enumerate(tbl_elems):
        t = d.tables[i]
        # 1-row borderless tables are equation-layout tables, not data tables.
        if len(t.rows) == 1 and sum(1 for c in t.rows[0].cells if c.text.strip()) <= 1:
            continue
        cap = find_caption(el)
        grid = [[clean(c.text).strip() for c in r.cells] for r in t.rows]
        tables.append((cap, grid))
    return d, paras, tables


def numeric_rows(tables):
    rows = []
    for cap, grid in tables:
        drop_mean = bool(grid) and grid[0] and \
            grid[0][-1].strip().lower() in ("mean", "average", "平均")
        for cells in grid:
            nums = [v for v in (num_of(c) for c in cells[1:]) if v is not None]
            if drop_mean and len(nums) == len(cells) - 1 and len(nums) > 1:
                nums = nums[:-1]
            if len(nums) >= 3:
                rows.append((cap, cells[0], nums))
    return rows


def main(path, max_claims):
    d, paras, tables = load(path)
    if not tables:
        print("no tables in %s - this script needs tabular ground truth; "
              "use flavor_audit.py instead" % os.path.basename(path))
        return 0
    body = " ".join(paras)
    sents = sentences(body)
    rows = numeric_rows(tables)
    tab_all = []
    for _, grid in tables:
        for cells in grid:
            for c in cells:
                v = num_of(c)
                if v is not None:
                    tab_all.append(v)
    for p in paras:                       # constants often live in captions
        if CAPTION.match(p):
            for tok in NUM.findall(p):
                v = num_of(tok)
                if v is not None:
                    tab_all.append(v)

    print("file   : %s" % os.path.basename(path))
    print("tables : %d   numeric rows: %d   prose sentences: %d"
          % (len(tables), len(rows), len(sents)))

    # ---- 1 claims ---------------------------------------------------------
    claims = []
    for s in sents:
        if len(s) < 20:
            continue
        strong = any(re.search(k, s, re.I) for k in STRONG)
        weak = any(re.search(k, s, re.I) for k in WEAK) and \
            re.search(r"\d+\.\d+|\d+\s*%|\d+\s*[\u00d7x]\s*10", s)
        if strong or weak:
            claims.append(s)
    print("\n[1] prose claims (compare / generalise) -- verify each against [2]")
    for s in claims[:max_claims]:
        print("    - %s" % s[:170])
    if len(claims) > max_claims:
        print("    ... %d more" % (len(claims) - max_claims))
    print("    %s" % ("PASS (none)" if not claims else
                     "REVIEW: %d sentences make a quantitative claim" % len(claims)))

    mech = [s for s in sents if any(re.search(rx, s, re.I) for rx in MECHANISM)]
    if mech:
        print("\n    mechanism sentences -- the tables must support the cause:")
        for s in mech[:max_claims]:
            print("    * %s" % s[:170])

    # ---- 2 near-constant rows --------------------------------------------
    flat, other = [], 0
    for cap, label, nums in rows:
        mean = sum(nums) / len(nums)
        spread = (max(nums) - min(nums)) / abs(mean) * 100 if mean else float("inf")
        if spread <= 10:
            flat.append((cap, label, nums, mean, spread))
        else:
            other += 1
    print("\n[2] near-constant numeric rows (spread = (max-min)/|mean|)")
    for cap, label, nums, mean, spread in flat:
        tag = ("Table %d" % cap) if cap else "cover"
        vals = " ".join("%g" % v for v in nums[:6])
        print("    %-8s %-24s n=%-2d mean=%-9.4g spread=%5.1f%%  %s"
              % (tag, label[:24], len(nums), mean, spread, vals))
    print("    %d other numeric rows vary by more than 10%% (spectra, grids) - not listed"
          % other)
    print("    a claim of 'constant / the same / within x%' must survive the spread above")

    # ---- 3 numbers not in tables -----------------------------------------
    missing, seen = [], []
    for tok in NUM.findall(body):
        v = num_of(tok)
        if v is None or re.fullmatch(r"[+\-\u2212]?\d{1,2}", tok.strip()):
            continue
        if any(abs(v - t) <= max(abs(t) * 0.002, 1e-12) for t in tab_all):
            continue
        if any(abs(v - x) <= max(abs(x) * 0.002, 1e-12) for x in seen):
            continue
        seen.append(v)
        missing.append(tok.strip())
    print("\n[3] numbers in the prose that no table contains")
    print("    %s" % (", ".join(missing[:30]) if missing else "(none)"))
    if missing:
        print("    derived from the tables? borrowed from the manual? unsupported? "
              "an unexplained one is a claim, not a measurement")

    # ---- 4 symbols --------------------------------------------------------
    names = [s for s in sents if any(re.search(k, s, re.I) for k in NAMING)]
    print("\n[4] naming sentences and one-off Greek symbols")
    for s in names:
        print("    name: %s" % s[:150])
        m = RENAME.search(s)
        if m:
            new = m.group(1)
            before = s[:m.start()]
            olds = GREEK_RE.findall(before)
            if olds and olds[-1] != new:
                old = olds[-1]
                print("      RENAME %s -> %s; text still uses %s x%d and %s x%d"
                      % (old, new, old, body.count(old), new, body.count(new)))
                if body.count(old) > body.count(new):
                    print("      the sentence is a leftover: %s still dominates"
                          % old)
    counts = {}
    for ch in GREEK_RE.findall(body):
        counts[ch] = counts.get(ch, 0) + 1
    rare = ["%s x%d" % (c, n) for c, n in sorted(counts.items(), key=lambda kv: kv[1])
            if n <= 2]
    print("    Greek in prose: %s" % ("  ".join(
        "%s x%d" % (c, n) for c, n in sorted(counts.items(), key=lambda kv: -kv[1]))
        or "(none)"))
    print("    one-or-two uses: %s" % (", ".join(rare) if rare else "(none)"))

    # ---- 5 inventory + cross-references ----------------------------------
    print("\n[5] table inventory -- check every 'of Table N' against this")
    by_num = {}
    for cap, grid in tables:
        head = " | ".join(c for c in (grid[0] if grid else []) if c)
        by_num[cap] = " ".join(" ".join(r) for r in grid)
        print("    %-8s %s" % (("Table %s" % cap) if cap else "cover", head[:110]))
    flags = []
    for s in sents:
        for m in re.finditer(r"(?:of\s+Table|表)\s*([0-9]+|[A-Z]\d+)", s):
            n = m.group(1)
            frag = s[max(0, m.start() - 45):m.start()]
            greek = set(GREEK_RE.findall(frag))
            miss = [g for g in greek if g not in by_num.get(n, "")]
            if miss:
                flags.append("Table %s is cited for %s, but %s does not appear in it: %s"
                             % (n, "".join(miss), "".join(miss), s[:120]))
    for f in flags:
        print("    CROSS-REF: %s" % f)
    if not flags:
        print("    no symbol-level cross-reference mismatch found")

    # ---- 6 artefacts and placeholders ------------------------------------
    print("\n[6] artefacts and placeholders")
    images = len(d.inline_shapes)
    try:
        drawings = len(d.element.body.findall(".//" + qn("w:drawing")))
    except Exception:
        drawings = images
    n_images = max(images, drawings)
    fig_refs = sorted({int(m.group(1)) for m in FIG_REF.finditer(body)})
    fig_caps = sorted({int(m.group(1)) for p in paras for m in CAP_FIG.finditer(p)})
    tab_refs = sorted({m.group(1) for m in TAB_REF.finditer(body)})
    caps = sorted({c for c, _ in tables if c})
    print("    images %d | figure refs %s | figure captions %s"
          % (n_images, fig_refs or "-", fig_caps or "-"))
    print("    tables %d (%d captioned) | table refs %s | captions %s"
          % (len(tables), len(caps), tab_refs or "-", caps or "-"))
    if fig_refs and n_images == 0:
        print("    MISSING-FIGURE: the prose cites Figure %s, the file has no image"
              % ", ".join(map(str, fig_refs)))
    if fig_caps and n_images == 0:
        print("    MISSING-FIGURE: a figure caption exists, the file has no image")
    curve_hits = len(re.findall(r"\b(?:curve|curves|plot|plotted|graph|spectrum|spectra)\b",
                                body, re.I))
    if n_images == 0 and not fig_caps and curve_hits >= 3:
        print("    MISSING-FIGURE: no image in the file, yet the prose describes "
              "curves/plots %d times" % curve_hits)
    ghost_tab = [c for c in tab_refs if c not in caps]
    if ghost_tab and len(tables) > 0:
        print("    MISSING-TABLE: prose cites Table %s, captions only %s"
              % (", ".join(map(str, ghost_tab)), caps or "none"))
    ph = [s for s in sents if any(re.search(rx, s, re.I) for rx in PLACEHOLDER)]
    for s in ph:
        print("    PLACEHOLDER: %s" % s[:150])

    # ---- 7 cut scars ------------------------------------------------------
    # Grammar residue left by deleting words. This is the failure mode of a
    # *manual polish*, not of AI drafting: the author cut "interval" out of
    # "agrees with the 160 mm interval of the handout", and the sentence became
    # "agrees with the 160 mm of the theory" - still readable, now wrong.
    # No style layer sees it, and the numbers still all match.
    #
    # Calibrated over the corpus and deliberately narrow: the broad version of
    # this rule ("preposition before a full stop") fired 5 times, and all five
    # were equations - Paragraph.text drops OMML, so "a multiple of ⟨e⟩." reads
    # as "a multiple of .". The equations are now folded into the text before
    # this check, which removes that whole class of false positive.
    print("\n[7] cut scars")
    scars = []
    for rx, note in SCARS:
        for m in rx.finditer(body):
            scars.append((note, body[max(0, m.start() - 50):m.end() + 25]))
    if scars:
        for note, ctx in scars[:10]:
            print("    SCAR: %s" % note)
            print("          ...%s..." % ctx)
    else:
        print("    PASS: no grammar residue from a deleted word")

    if not (fig_refs and n_images == 0) and not ghost_tab and not ph:
        print("    PASS: no missing figure/table, no placeholder algebra")

    print("\nreading: [1] vs [2] is where contradictions show up; [3]/[4] are "
          "residues; [5]/[6] are the reference checks. A contradiction is not a "
          "style problem: deleting adjectives will not fix it, the sentence must "
          "be rewritten or cut. A missing figure is cheapest to fix by drawing "
          "it from the same data pipeline as the tables.")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("mine", help="document with tables (.docx)")
    ap.add_argument("--max-claims", type=int, default=25)
    a = ap.parse_args()
    sys.exit(main(a.mine, a.max_claims))
