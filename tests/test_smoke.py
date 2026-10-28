# -*- coding: utf-8 -*-
"""Smoke tests for the regex / heuristic fixes in v1.3.

Run from the repo root:
    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import consistency as cs          # noqa: E402
import flavor_audit as fa         # noqa: E402
import layout_audit as la         # noqa: E402


class CaptionTests(unittest.TestCase):
    def test_table_caption_en(self):
        self.assertEqual(fa.TAB_CAP.match("Table 2. Charge measured").group(1), "2")

    def test_table_caption_zh(self):
        self.assertEqual(fa.TAB_CAP.match("表 1　常数与参数").group(1), "1")
        self.assertEqual(fa.TAB_CAP.match("表 A1　按记录顺序的读数").group(1), "A1")

    def test_figure_caption_zh(self):
        self.assertEqual(fa.FIG_CAP.match("图 1　各液滴电荷量").group(1), "1")

    def test_caption_line(self):
        self.assertTrue(fa.CAPTION_LINE.match("Table 1. Constants"))
        self.assertTrue(fa.CAPTION_LINE.match("图 1　各液滴"))
        self.assertFalse(fa.CAPTION_LINE.match("The table shows"))


class FirstPersonTests(unittest.TestCase):
    def test_zh(self):
        self.assertEqual(fa.first_person_count("我先调平，然后我们记录。"), 2)

    def test_en(self):
        self.assertEqual(fa.first_person_count("I leveled the unit. We recorded it."), 2)


class MirrorTests(unittest.TestCase):
    def test_numbered_steps_are_skipped(self):
        prose = [
            "1. Adjustment. I leveled the unit. I set the field.",
            "2. Preparation. I filled the atomizer. I sprayed the mist.",
        ]
        self.assertEqual(fa.mirror_pairs(prose), [])

    def test_short_paragraphs_are_skipped(self):
        prose = [
            "The first value is small. The second value is large.",
            "The first result is clear. The second result is clear.",
        ]
        self.assertEqual(fa.mirror_pairs(prose), [])


class FontTests(unittest.TestCase):
    def test_times_variants_collapse(self):
        for name in ("TimesNewRomanPSMT", "TimesNewRomanPS-BoldMT",
                     "TimesNewRomanPS-ItalicMT"):
            self.assertEqual(la.family_of(name), "TimesNewRoman")

    def test_simsun(self):
        self.assertEqual(la.family_of("SimSun"), "SimSun")


class PageNumberTests(unittest.TestCase):
    def test_plain(self):
        self.assertTrue(la.is_page_number_line("1"))

    def test_footer_with_title(self):
        self.assertTrue(la.is_page_number_line("Millikan oil drop experiment 1"))
        self.assertTrue(la.is_page_number_line("密立根油滴实验 4"))

    def test_not_a_page_number(self):
        self.assertFalse(la.is_page_number_line("Table 2"))


class ConsistencyCaptionTests(unittest.TestCase):
    def test_zh(self):
        self.assertEqual(cs.caption_number("表 1　常数与参数"), "1")

    def test_en(self):
        self.assertEqual(cs.caption_number("Table A1. Readings"), "A1")

    def test_none(self):
        self.assertIsNone(cs.caption_number("The table shows"))


# ---------------------------------------------------------------------------
# layer 9 - docx provenance
# ---------------------------------------------------------------------------
import zipfile                                        # noqa: E402
import tempfile                                       # noqa: E402
import shutil                                         # noqa: E402

import docx_provenance as dp                          # noqa: E402


def _make_docx(tmpdir, *, rsid_runs=0, rsid_sessions=0, application="",
               total_time="", rev="1", created, modified,
               comments=False, comment_refs=False, invisible=0):
    """Build the smallest .docx that exercises the layer-9 checks."""
    path = os.path.join(tmpdir, "case.docx")
    run_rsid = ' w:rsidR="00AB12CD"' if rsid_runs else ""
    n_runs = max(rsid_runs, 1)
    body = "".join('<w:p%s><w:r><w:t>text</w:t></w:r></w:p>' % run_rsid
                   for _ in range(n_runs))
    if invisible:
        body += "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ("\u2060" * invisible)

    rsids = ""
    if rsid_sessions:
        inner = "".join('<w:rsid w:val="00AB%04X"/>' % i
                        for i in range(rsid_sessions))
        rsids = '<w:rsids w:rsidRoot="00AB0000">%s</w:rsids>' % inner

    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/'
           'wordprocessingml/2006/main"><w:body>%s</w:body></w:document>'
           % body)
    settings = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:settings xmlns:w="http://schemas.openxmlformats.org/'
                'wordprocessingml/2006/main">%s</w:settings>' % rsids)
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
            'package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<cp:revision>%s</cp:revision>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
            '</cp:coreProperties>' % (rev, created, modified))
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<Properties xmlns="http://schemas.openxmlformats.org/'
           'officeDocument/2006/extended-properties">'
           '<Application>%s</Application><TotalTime>%s</TotalTime>'
           '</Properties>' % (application, total_time))

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", doc)
        z.writestr("word/settings.xml", settings)
        z.writestr("docProps/core.xml", core)
        z.writestr("docProps/app.xml", app)
        if comments:
            z.writestr("word/comments.xml",
                       '<w:comments xmlns:w="x"/>')
    return path


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        # Both tempfile's default (the OS temp dir) and its `tmpXXXX` naming
        # can be refused by a locked-down sandbox. Use a plain fixed directory
        # under the repo instead - the name has to avoid the `tmp` prefix.
        self.tmp = os.path.join(ROOT, "tests", "_fixtures", self._testMethodName)
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.makedirs(self.tmp, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_typed_document(self):
        p = _make_docx(self.tmp, rsid_runs=30, rsid_sessions=5,
                       application="Microsoft Office Word", total_time="6",
                       rev="7",
                       created="2026-10-13T04:52:00Z",
                       modified="2026-10-13T05:12:00Z")
        res = dp.analyse(p)
        self.assertEqual(res["verdict"], "TYPED")
        self.assertGreaterEqual(res["word_score"], 7)

    def test_converted_document(self):
        p = _make_docx(self.tmp,
                       created="2026-10-26T08:20:37.358Z",
                       modified="2026-10-26T08:20:37.359Z")
        res = dp.analyse(p)
        self.assertEqual(res["verdict"], "CONVERTED")
        self.assertEqual(res["word_score"], 0)

    def test_rsid_sessions_read_from_settings(self):
        """rsids live in settings.xml, not document.xml - the v1.4 fix."""
        p = _make_docx(self.tmp, rsid_sessions=5,
                       application="Microsoft Office Word",
                       created="2026-10-13T04:52:00Z",
                       modified="2026-10-13T05:12:00Z")
        res = dp.analyse(p)
        self.assertEqual(res["raw"]["rsid_sessions"], 5)
        self.assertTrue(res["raw"]["has_rsid_root"])

    def test_sub_second_gap_flagged(self):
        p = _make_docx(self.tmp,
                       created="2026-10-26T08:20:37.358Z",
                       modified="2026-10-26T08:20:37.359Z")
        res = dp.analyse(p)
        self.assertLess(res["raw"]["created_to_modified_s"], 1)
        self.assertTrue(any("same script call" in f for f in res["flags"]))

    def test_orphan_comments_flagged(self):
        p = _make_docx(self.tmp, comments=True, comment_refs=False,
                       created="2026-10-26T08:20:37.358Z",
                       modified="2026-10-26T08:20:37.359Z")
        res = dp.analyse(p)
        self.assertTrue(any("inherited skeleton" in f for f in res["flags"]))

    def test_missing_file(self):
        res = dp.analyse(os.path.join(self.tmp, "nope.docx"))
        self.assertIn("error", res)


class ProvenanceIntegrationTests(unittest.TestCase):
    def test_flavor_audit_imports_provenance(self):
        self.assertIsNotNone(fa.docx_provenance)


if __name__ == "__main__":
    unittest.main()
