# -*- coding: utf-8 -*-
"""Smoke tests for the regex / heuristic fixes in v1.3.

Run from the repo root:
    python -m unittest discover -s tests -v
"""
import io
import os
import sys
import unittest
from contextlib import redirect_stdout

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

    def test_common_opener_is_not_a_skeleton(self):
        """v1.5: six paragraphs all opening sentences with 'The' used to make
        every pair look mirrored (62 false pairs on a real lab book)."""
        prose = [
            "The scale is placed near the objective. The objective forms an image. The eyepiece magnifies it.",
            "The lens was nominal 35 mm. The bench was levelled first. The screen was white.",
            "The red light was switched on. The splitter sat at 45 degrees. The ruler was lit.",
            "The parallax was checked twice. The scale was read off. The length was recorded.",
            "The image looked sharp. The position was noted. The lens was then moved.",
            "The screen was white again. The bench was long. The room was dark all along.",
        ]
        self.assertEqual(fa.mirror_pairs(prose), [])

    def test_real_skeleton_still_detected(self):
        """The Millikan shape must survive the v1.5 weighting."""
        prose = [
            "In the equilibrium method the droplet is held still. In the equilibrium "
            "method the field is set. In the equilibrium method two quantities are needed.",
            "In the dynamic method the droplet falls first. In the dynamic method the "
            "field is off. In the dynamic method three quantities are needed.",
            "The bench was levelled. The lamps were lit. The camera was set.",
            "A reading was taken. A second reading was taken. A third was taken.",
            "The mean was formed. The deviation was formed. The ratio was formed.",
            "The result was written. The table was filled. The figure was drawn.",
        ]
        self.assertTrue(fa.mirror_pairs(prose))

    def test_tiny_corpus_is_not_judged(self):
        prose = [
            "The first value is small here. The second value is large here. The third is odd.",
            "The first result is clear here. The second result is clear here. The third is fine.",
        ]
        self.assertEqual(fa.mirror_pairs(prose), [])


class ParagraphRegularityTests(unittest.TestCase):
    def test_uniform(self):
        # three real-length sentences each, ten paragraphs
        prose = ["The scale was read from the bench. The lens was moved along "
                 "it. The screen was kept white."] * 10
        n, total = fa.uniform_paragraphs(prose)
        self.assertEqual((n, total), (10, 10))

    def test_ragged(self):
        three = ("The scale was read from the bench. The lens was moved along "
                 "it. The screen was kept white.")
        one = "The scale was simply read from the bench that morning."
        five = ("The scale was read from the bench. The lens was moved along it "
                "twice. The screen was kept white throughout. The lamp was left "
                "on. The bench was then cleared.")
        prose = [three, one, five, one, five, one]
        n, total = fa.uniform_paragraphs(prose)
        self.assertEqual(total, 6)
        self.assertLess(n, 4)


class RepeatedNumberTests(unittest.TestCase):
    def test_headline_value_repeated(self):
        prose = [
            "The mean magnification came to 28.4 over five readings. Padding to "
            "reach the word minimum for the prose filter.",
            "We also need to discuss the mean value of 28.4 against theory. Padding "
            "words so this counts as prose here.",
            "Finally the summary states that 28.4 is the result. More padding words "
            "to reach the minimum length.",
        ]
        self.assertIn("28.4", fa.repeated_numbers(prose))

    def test_declared_constant_is_excluded(self):
        prose = [
            "The spacing on the fine scale is 0.10 mm and that fixes everything. "
            "Padding this sentence out to reach the word minimum.",
            "Again the fine scale is 0.10 mm as stated in the manual. Padding this "
            "sentence out as well now.",
            "Note the fine scale is 0.10 mm so the conversion follows. Padding this "
            "sentence out too for the filter.",
        ]
        self.assertEqual(fa.repeated_numbers(prose), {})

    def test_two_paragraphs_is_not_repetition(self):
        prose = ["The value 28.4 appears here. Padding to reach the minimum words.",
                 "The value 28.4 appears again. Padding to reach the minimum words."]
        self.assertEqual(fa.repeated_numbers(prose), {})


class DefenceRecallTests(unittest.TestCase):
    """v1.5: the old bank caught 1 of 13 real defence sentences."""

    CASES = [
        "The five readings alone cannot separate these effects.",
        "These are comparisons with nominal labels, not uncertainty-normalised tests of agreement.",
        "Accordingly, the two values are reported as numerically different, without claiming agreement within a combined uncertainty.",
        "The standard uncertainty of the mean describes repeatability only and does not include alignment.",
        "but the data do not establish a single cause of the differences",
        "Each value of L is the judged length, not a new measurement from these images.",
        "A complete combined standard uncertainty was not established from the recorded data.",
    ]

    def test_each_case_is_caught(self):
        for s in self.CASES:
            hit = any(__import__("re").search(rx, s, __import__("re").I)
                      for rx in fa.DEFENCE)
            self.assertTrue(hit, "missed defence sentence: %s" % s)

    def test_plain_result_is_not_flagged(self):
        plain = [
            "The mean focal length was 32.60 mm with a sample standard deviation of 0.42 mm.",
            "The measured mean of 28.4 is 7.1 below the theoretical estimate of 35.5.",
            "I read the judged reference length off each of the five photographs.",
        ]
        for s in plain:
            hit = any(__import__("re").search(rx, s, __import__("re").I)
                      for rx in fa.DEFENCE)
            self.assertFalse(hit, "false positive on plain result: %s" % s)


class AdjacentOpenerTests(unittest.TestCase):
    def test_common_opener_ignored(self):
        prose = [
            "The objective forms an image here. The eyepiece magnifies it for the observer.",
            "The scale sits near the objective now. The screen was white and flat there.",
            "The bench was levelled before use. The lamps were switched on afterwards.",
        ]
        self.assertEqual(fa.adjacent_same_opener(prose), [])

    def test_local_symmetry_caught(self):
        prose = [
            "Judging one division against graduations is sensitive to line width. "
            "Judging a longer span would reduce the reading uncertainty here.",
            "The bench was levelled before use. The lamps were switched on afterwards.",
            "A reading was taken early. A reading was taken late in the session.",
        ]
        self.assertTrue(fa.adjacent_same_opener(prose))


class ChineseProseTests(unittest.TestCase):
    def test_unspaced_chinese_paragraph_is_prose(self):
        self.assertTrue(fa.is_prose_paragraph("我" * 30))
        self.assertEqual(fa.words("我" * 30), 30)

    def test_short_chinese_heading_is_not_prose(self):
        self.assertFalse(fa.is_prose_paragraph("实验原理与操作"))

    def test_english_prose_threshold_is_unchanged(self):
        self.assertFalse(fa.is_prose_paragraph("one two three four five six seven eight nine ten eleven twelve thirteen fourteen"))
        self.assertTrue(fa.is_prose_paragraph("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen"))

    def test_navigation_meta_is_visible_in_talk_audit(self):
        text = (
            "这些测量结果在多个区间中都出现同方向的偏高，而且重复测量后仍然保持相同趋势。"
            "这一持续现象自然引出下一页的问题。"
            "这里的完整记录为下一节作准备。"
            "整理后的读数为下一部分作准备。"
            "保留下来的原始数据为后续分析作准备。"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "talk.txt")
            with io.open(path, "w", encoding="utf-8") as f:
                f.write(text)
            output = io.StringIO()
            with redirect_stdout(output):
                fa.audit(path, False, genre="talk")
        report = output.getvalue()
        self.assertIn("prose paragraphs: 1", report)
        self.assertIn("defence 0, meta 4", report)
        self.assertIn("自然引出下一页", report)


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
               comments=False, comment_refs=False, invisible=0,
               body_text="", creator="", description=""):
    """Build the smallest .docx that exercises the layer-9 checks."""
    path = os.path.join(tmpdir, "case.docx")
    run_rsid = ' w:rsidR="00AB12CD"' if rsid_runs else ""
    n_runs = max(rsid_runs, 1)
    body = "".join('<w:p%s><w:r><w:t>text</w:t></w:r></w:p>' % run_rsid
                   for _ in range(n_runs))
    if body_text:
        body += "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % body_text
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
            '<dc:creator>%s</dc:creator><dc:description>%s</dc:description>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
            '</cp:coreProperties>' % (rev, creator, description, created, modified))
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
        p = _make_docx(self.tmp, body_text="word " * 520,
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
        self.assertTrue(any("single save/export" in f for f in res["flags"]))
        self.assertEqual(res["verdict"], "UNKNOWN")

    def test_orphan_comments_flagged(self):
        p = _make_docx(self.tmp, comments=True, comment_refs=False,
                       created="2026-10-26T08:20:37.358Z",
                       modified="2026-10-26T08:20:37.359Z")
        res = dp.analyse(p)
        self.assertTrue(any("no references in the main body" in f for f in res["flags"]))

    def test_missing_file(self):
        res = dp.analyse(os.path.join(self.tmp, "nope.docx"))
        self.assertIn("error", res)

    def test_default_python_docx_reports_template_and_generator(self):
        p = os.path.join(self.tmp, "python.docx")
        d = docx.Document()
        d.add_paragraph("Ordinary report text. " * 200)
        d.save(p)
        res = dp.analyse(p)
        self.assertEqual(res["application_family"], "Microsoft Word")
        self.assertEqual(res["generator_hints"], ["python-docx"])
        self.assertEqual(res["verdict"], "CONVERTED")
        self.assertEqual(res["raw"]["edit_time_minutes"], 0)
        self.assertTrue(res["short_recorded_time_review"])

    def test_template_fingerprint_with_custom_author(self):
        p = os.path.join(self.tmp, "template.docx")
        d = docx.Document()
        d.core_properties.author = "Example Author"
        d.core_properties.comments = ""
        d.save(p)
        res = dp.analyse(p)
        self.assertIn({"tool": "python-docx",
                       "evidence": "matching bundled thumbnail and template Application/AppVersion"},
                      res["source_hints"])

    def test_wps_long_chinese_document_and_zero_timer(self):
        p = _make_docx(self.tmp, rsid_sessions=5, rev="4",
                       application="WPS Office_12.1.0", total_time="0",
                       body_text="大量正文" * 250, created="2026-10-26T08:20:00Z",
                       modified="2026-10-26T09:22:00Z")
        res = dp.analyse(p)
        self.assertEqual(res["application_family"], "WPS Office")
        self.assertEqual(res["raw"]["edit_time_minutes"], 0)
        self.assertEqual(res["raw"]["body_han_chars"], 1000)
        self.assertEqual(res["raw"]["body_words"], 1)
        self.assertTrue(res["short_recorded_time_review"])
        self.assertFalse(next(c for c in res["checks"] if c["key"] == "total_time")["word_signal"])
        self.assertEqual(res["verdict"], "TYPED")

    def test_mixed_body_exceeds_threshold_only_with_near_zero_time(self):
        for value, review in (("1", True), ("2", False)):
            with self.subTest(value=value):
                p = _make_docx(self.tmp, total_time=value,
                               body_text="report " * 300 + "混合" * 200,
                               created="2026-10-26T08:20:00Z",
                               modified="2026-10-26T09:22:00Z")
                self.assertEqual(dp.analyse(p)["short_recorded_time_review"], review)

    def test_long_body_and_missing_or_invalid_total_time(self):
        for value in ("", "invalid"):
            with self.subTest(value=value):
                p = _make_docx(self.tmp, total_time=value, body_text="report " * 600,
                               created="2026-10-26T08:20:00Z",
                               modified="2026-10-26T09:22:00Z")
                res = dp.analyse(p)
                self.assertEqual(res["raw"]["total_time"], value)
                self.assertIsNone(res["raw"]["edit_time_minutes"])
                self.assertFalse(res["short_recorded_time_review"])
                self.assertEqual(res["verdict"], "UNKNOWN")

    def test_offsets_are_accounted_for_and_bad_dates_are_unknown(self):
        for changed, expected in (
            ("2026-10-26T08:20:02Z", 2.0),
            ("2026-02-30T08:20:02Z", None),
            ("2026-10-26T08:20:02", None),
        ):
            with self.subTest(changed=changed):
                p = _make_docx(self.tmp, created="2026-10-26T16:20:00+08:00",
                               modified=changed)
                self.assertEqual(dp.analyse(p)["raw"]["created_to_modified_s"], expected)

    def test_explicit_export_hint_and_editor_traces_can_coexist(self):
        p = _make_docx(self.tmp, rsid_runs=35, rsid_sessions=5, rev="4",
                       application="Microsoft Office Word", description="generated by Pandoc",
                       total_time="14", created="2026-10-26T08:20:00Z",
                       modified="2026-10-26T09:22:00Z")
        res = dp.analyse(p)
        self.assertEqual(res["application_family"], "Microsoft Word")
        self.assertEqual(res["generator_hints"], ["Pandoc"])
        self.assertEqual(res["verdict"], "UNKNOWN")

    def test_metadata_free_package_leaves_origin_unknown(self):
        p = os.path.join(self.tmp, "no_properties.docx")
        ns = dp.WML[0]
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:body/>'
                       '</w:document>')
            z.writestr("docProps/thumbnail.jpeg", b"generic image part")
        res = dp.analyse(p)
        self.assertEqual(res["generator_hints"], [])
        self.assertEqual(res["verdict"], "UNKNOWN")


class ProvenanceIntegrationTests(unittest.TestCase):
    def test_flavor_audit_imports_provenance(self):
        self.assertIsNotNone(fa.docx_provenance)


# ---------------------------------------------------------------------------
# v1.6 - the microscope AI-draft / hand-polish pair
# ---------------------------------------------------------------------------
import docx                                       # noqa: E402
from docx.shared import Cm                        # noqa: E402


class CitationSplitTests(unittest.TestCase):
    """A citation glued to the full stop used to fuse two sentences into one."""

    def test_two_sentences_recovered(self):
        t = "The ratio is fixed for that condition.[2] In the scale method X."
        self.assertEqual(len(fa.raw_sentences(t)), 2)

    def test_marker_removed_not_kept(self):
        for s in fa.raw_sentences("Values agree.[12] Next sentence here."):
            self.assertNotIn("[12]", s)

    def test_sentence_filter_survives(self):
        # the short clause after the marker must not be swallowed by the
        # >=4-word filter once it has its own sentence status
        t = "It agrees with the 160 mm of the handout.[1] The overall value is 3."
        self.assertEqual(len(fa.sentences(t)), 2)


class DuplicateParagraphTests(unittest.TestCase):
    """The AI draft copied its abstract into the conclusion, word for word."""

    ABSTRACT = ("A compound microscope was built from nominal 35 mm and 42 mm "
                "lenses. Focal lengths came from five real-image measurements and "
                "the angular magnification from comparing a 0.10 mm fine-scale "
                "interval with a millimetre ruler under parallax-free conditions.")

    def test_identical_paragraphs_flagged(self):
        prose = ["Unrelated opening paragraph that says something else here.",
                 self.ABSTRACT,
                 "Another paragraph about the bench positions, long enough.",
                 self.ABSTRACT]
        found = fa.duplicated_paragraphs(prose, min_words=20)
        self.assertTrue(found)
        self.assertEqual((found[0][0], found[0][1]), (1, 3))

    def test_shared_opening_sentence_is_not_a_duplicate(self):
        prose = [self.ABSTRACT,
                 "The bench positions were 44.89 cm and 48.73 cm, and the "
                 "lens separation came to 232.7 mm with an object distance "
                 "of 38.4 mm, which is what the diagram implies.",
                 self.ABSTRACT.replace("A compound microscope was built from "
                                       "nominal 35 mm and 42 mm lenses.",
                                       "The bench was cleared.")]
        self.assertEqual(fa.duplicated_paragraphs(prose), [])

    def test_short_paragraphs_are_ignored(self):
        prose = ["The mean was 28.4 and it is reported here for completeness.",
                 "The mean was 28.4 and it is reported here for completeness."]
        self.assertEqual(fa.duplicated_paragraphs(prose), [])


class RepeatedNumberEndsTests(unittest.TestCase):
    """Abstract and conclusion are *supposed* to repeat the headline number."""

    def test_abstract_and_conclusion_are_excluded(self):
        headline = ("Thin-lens estimates are 35.5 and 30.6, so the mean falls "
                    "below them by a margin that the uncertainty covers.")
        prose = [headline,                                    # abstract
                 "The five reference lengths gave a mean of 28.4 here.",
                 "The interval came out at 35.5 on the bench today.",
                 "The uncertainty on the mean is small next to that.",
                 headline]                                    # conclusion
        self.assertEqual(fa.repeated_numbers(prose, skip_ends=True), {})

    def test_body_repetition_still_caught(self):
        v = "The mean of 35.5 is what the near-point model predicts for this rig."
        prose = ["An abstract paragraph that mentions nothing numeric at all.",
                 v, "Then the interval came out at 35.5 on the bench today.",
                 "A third paragraph repeats 35.5 once more for good measure.",
                 "A conclusion that carries no numbers whatsoever in it."]
        self.assertIn("35.5", fa.repeated_numbers(prose, skip_ends=True))


class AdminSentenceTests(unittest.TestCase):
    """The author's cheapest deletions: sentences that carry no measurement."""

    CASES = [
        "Nominal values served only to identify the lenses.",
        "Not to scale.",
        "The value agrees with the 160 mm interval of the handout.",
        "Both focal lengths lie below nominal, but nominal values alone do "
        "not identify a systematic error.",
    ]

    def test_each_case_is_caught(self):
        import re
        for s in self.CASES:
            hit = any(re.search(rx, s, re.I) for rx in fa.ADMIN)
            self.assertTrue(hit, "missed admin sentence: %s" % s)

    def test_measurement_is_not_admin(self):
        import re
        plain = [
            "The mean focal length was 32.60 mm with a sample standard "
            "deviation of 0.42 mm.",
            "The five reference lengths gave a mean of 28.4 here.",
        ]
        for s in plain:
            hit = any(re.search(rx, s, re.I) for rx in fa.ADMIN)
            self.assertFalse(hit, "false positive on measurement: %s" % s)


class EquationTextTests(unittest.TestCase):
    """Paragraph.text drops OMML; an all-equation paragraph reads as ""."""

    def _doc_with_equation(self):
        d = docx.Document()
        p = d.add_paragraph()
        p.add_run("The value agrees with ")
        # minimal inline OMML: <m:oMath><m:r><m:t>160 mm</m:t></m:r></m:oMath>
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        om = OxmlElement("m:oMath")
        mr = OxmlElement("m:r")
        mt = OxmlElement("m:t")
        mt.text = "160 mm"
        mr.append(mt)
        om.append(mr)
        p._p.append(om)
        p.add_run(" of the handout.")
        return d, p

    def test_inline_equation_is_recovered(self):
        _, p = self._doc_with_equation()
        self.assertNotIn("160 mm", p.text or "")
        self.assertIn("160 mm", fa.para_text(p))

    def test_plain_paragraph_unchanged(self):
        d = docx.Document()
        p = d.add_paragraph("Plain words only.")
        self.assertEqual(fa.para_text(p), "Plain words only.")


class ChineseReportReviewTests(unittest.TestCase):
    def test_numeric_joins_and_threshold_claims(self):
        samples = [
            "绝对差只有为 0.012。",
            "归一化残差为 3.804×10−15反映离散方程的求解精度。",
            "下限大概在 1.20 至 1.25 μm 之间。",
            "可得式（4），which避开正切函数的极点。",
        ]
        hits = list(fa.zh_review(samples))
        self.assertEqual([i for i, _, _ in hits], [1, 2, 3, 4])

    def test_qualified_results_and_separate_paragraphs(self):
        samples = [
            "两者相差只有 0.012，绝对差为 0.012。",
            "残差为 3.804×10−15，说明特征对满足离散方程。",
            "连续模型的下限约为 1.221034 μm。",
            "受测量分辨率限制，只能确定阈值在两个采样点之间。",
            "误差为 0.02", "反映误差的图表见附录。",
            "The fit, which uses three coefficients, is stable.",
        ]
        self.assertEqual(list(fa.zh_review(samples)), [])

    def test_inline_math_context_is_preserved_without_editing(self):
        from docx.oxml import OxmlElement
        from docxfallback import Document as Fallback
        d = docx.Document()
        p = d.add_paragraph("残差")
        p.add_run("为")
        eq = OxmlElement("m:oMath")
        for text in ("3.804", "×", "10", "−15"):
            r = OxmlElement("m:r")
            t = OxmlElement("m:t")
            t.text = text
            r.append(t)
            eq.append(r)
        p._p.append(eq)
        p.add_run("反映求解精度。")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "report.docx")
            d.save(path)
            with open(path, "rb") as f:
                original = f.read()
            for reader in (docx.Document, Fallback):
                text = fa.review_text(reader(path).paragraphs[0])
                self.assertEqual(text, "残差为〈公式〉反映求解精度。")
                self.assertEqual(len(list(fa.zh_review([text]))), 1)
                self.assertEqual(list(fa.zh_review([text.replace("反映", "，反映")])), [])
            for genre in ("report", "talk"):
                with redirect_stdout(io.StringIO()) as output:
                    fa.audit(path, False, genre=genre)
                self.assertEqual("[zh-review]" in output.getvalue(), genre == "report")
            with open(path, "rb") as f:
                self.assertEqual(f.read(), original)


class CutScarTests(unittest.TestCase):
    """Deleting a noun leaves a sentence that still parses but no longer says
    what it meant. The hand polish did exactly that once."""

    def test_cut_noun_detected(self):
        bad = "the value agrees with the 160 mm of the theory."
        hit = any(rx.search(bad) for rx, _ in cs.SCARS)
        self.assertTrue(hit)

    def test_legitimate_phrasing_not_flagged(self):
        good = [
            "the value agrees with the 160 mm interval of the handout.",
            "the speed was a multiple of the elementary charge.",
            "Appendix A. Recorded optical-bench positions, in cm.",
        ]
        for s in good:
            hit = any(rx.search(s) for rx, _ in cs.SCARS)
            self.assertFalse(hit, "false positive cut scar: %s" % s)


class EditDiffTests(unittest.TestCase):
    def test_pure_deletion_shape(self):
        import edit_diff as ed
        old = ["The mean focal length was 32.60 mm and the value is reported "
               "as repeatable only."]
        new = ["The mean focal length was 32.60 mm."]
        d, a = ed.word_ops(old[0], new[0])
        self.assertTrue(d)
        self.assertEqual([s for s, _, back in a if not back], [])

    def test_classify_parenthetical(self):
        import edit_diff as ed
        self.assertEqual(ed.classify("(near point)", "", ""), "parenthetical")
        self.assertEqual(ed.classify("0.7 (relaxed eye),", "", "0.7,"),
                         "parenthetical")

    def test_classify_caption_boilerplate(self):
        import edit_diff as ed
        self.assertEqual(ed.classify("Not to scale.", "", ""),
                         "caption-boilerplate")

    def test_classify_attribution(self):
        import edit_diff as ed
        self.assertEqual(ed.classify("handout.[1]", "", "theory.[1]"),
                         "attribution")


class FontStyleStackTests(unittest.TestCase):
    def test_double_style_suffix_collapses(self):
        for name in ("TimesNewRomanPS-BoldItal",
                     "TimesNewRomanPS-BoldItalicMT",
                     "TimesNewRomanPSMT"):
            self.assertEqual(la.family_of(name), "TimesNewRoman")

    def test_roman_is_not_stripped_from_the_family(self):
        self.assertEqual(la.family_of("TimesNewRoman"), "TimesNewRoman")


class ParagraphTextTests(unittest.TestCase):
    """CT_P.text is a property that joins the whole paragraph; lxml's
    itertext() reads it as the element's own text, so it returns the
    paragraph once as text and again run by run."""

    def test_itertext_doubles_and_wt_does_not(self):
        from docx.oxml.ns import qn
        d = docx.Document()
        p = d.add_paragraph("Hello")
        p.add_run(" world")
        doubled = "".join(p._p.itertext())
        single = "".join(t.text or "" for t in p._p.iter(qn("w:t")))
        self.assertEqual(single, "Hello world")
        self.assertGreater(len(doubled), len(single))


class WpsProvenanceTests(unittest.TestCase):
    def test_wps_does_not_lose_points_for_absent_rsids(self):
        import docx_provenance as dp
        import zipfile
        tmp = os.path.join(ROOT, "tests", "_fixtures", "wps_case")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp, exist_ok=True)
        try:
            p = _make_docx(tmp, rsid_runs=0, rsid_sessions=2,
                           application="WPS Office_12.1.0",
                           total_time="7", rev="3",
                           created="2026-11-24T01:48:00Z",
                           modified="2026-11-26T12:41:21Z")
            res = dp.analyse(p)
            rsid_check = [c for c in res["checks"] if c["key"] == "rsid"][0]
            self.assertEqual(rsid_check["weight"], 0)
            self.assertNotEqual(res["verdict"], "CONVERTED")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class BackMatterTests(unittest.TestCase):
    """Reference entries and appendices are not prose paragraphs."""

    def test_detected(self):
        for s in ("[1] School of Physics and Ocean University. (n.d.). Title.",
                  "Appendix A. Recorded optical-bench positions, in cm.",
                  "参考文献", "附录 A 数据表"):
            self.assertTrue(fa.is_back_matter(s), s)

    def test_body_not_detected(self):
        for s in ("A compound microscope was built from nominal lenses.",
                  "Both estimates exceed the measured mean by 7.1 units."):
            self.assertFalse(fa.is_back_matter(s), s)


if __name__ == "__main__":
    unittest.main()
