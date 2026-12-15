# -*- coding: utf-8 -*-
"""Inspect original DOCX package provenance and recorded editing time.

    python docx_provenance.py 文档.docx [--json]

Read-only, standard library only. Metadata identifies possible toolchains and
editing traces. It can be inherited, reset, or omitted, and cannot identify
who drafted the text. TYPED and CONVERTED are legacy pipeline labels.
"""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

WML = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)
CORE_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC = "http://purl.org/dc/elements/1.1/"
DCTERMS = "http://purl.org/dc/terms/"
RSID = re.compile(r"[0-9A-Fa-f]{8}")
HAN = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\U00020000-\U000323AF]")
WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
INVISIBLE = ("\u2060", "\u200b", "\ufeff", "\u00ad")
OFFICE_APPS = (
    ("WPS Office", r"wps(?:[ _-]*(?:office|writer|文字))?(?=$|[\W_])|kingsoft (?:office|writer)\b"),
    ("Microsoft Word", r"microsoft (?:(?:office|macintosh) )?word(?=$|[\W_])"),
    ("LibreOffice", r"libreoffice\b"),
    ("OpenOffice", r"(?:apache )?openoffice(?:\.org)?\b"),
    ("ONLYOFFICE", r"onlyoffice\b"),
)
GENERATORS = (
    ("python-docx", r"python-docx\b"),
    ("Pandoc", r"pandoc\b"),
    ("Google Docs", r"google docs\b"),
    ("Aspose.Words", r"aspose[. ]words\b"),
    ("docx4j", r"docx4j\b"),
    ("Open XML SDK", r"(?:open\s*xml sdk|documentformat\.openxml)\b"),
    ("Apache POI", r"apache poi\b"),
)
WPS_PROPERTIES = {"KSOTemplateDocerSaveRecord", "KSOProductBuildVer"}
# The bundled python-docx 1.2.0 thumbnail, checked together with the
# application and version copied from its Macintosh Word template.
PYTHON_DOCX_THUMBNAIL = "96367138dc44ce09bf2c8f0f8e49348a1478d2c5c0af69bbc2bbc38b63cdcead"
WORD_MIN = 500
HAN_MIN = 800
NEAR_ZERO_MIN = 1
RESAVE_EVIDENCE = "Office editor traces are present and may be inherited."


def _read_xml(z, name, flags):
    try:
        return ET.fromstring(z.read(name))
    except KeyError:
        return None
    except ET.ParseError:
        flags.append("%s is malformed." % name)
        return None


def _local(qualified_name):
    return qualified_name.rsplit("}", 1)[-1]


def _tag(xml, name):
    if xml is None:
        return ""
    return next(((node.text or "").strip() for node in xml
                 if _local(node.tag) == name), "")


def _core_tag(xml, namespace, name):
    if xml is None:
        return ""
    return (xml.findtext("{%s}%s" % (namespace, name)) or "").strip()


def _nonnegative_int(s):
    if re.fullmatch(r"\+?[0-9]{1,10}", s):
        return int(s)
    return None


def _delta_seconds(created, modified):
    try:
        if "T" not in created or "T" not in modified:
            return None
        start, end = (datetime.fromisoformat(value[:-1] + "+00:00"
                                            if value.endswith("Z") else value)
                      for value in (created, modified))
        return (end - start).total_seconds()
    except (ValueError, TypeError):
        return None


def _valid_rsid(value):
    return value is not None and RSID.fullmatch(value) is not None


def _word_traces(doc, settings, tag):
    body = doc.find(tag + "body")
    if body is None:
        raise ValueError("word/document.xml has no document body")

    text_tag = tag + "t"
    text_nodes = {tag + local for local in ("t", "p", "tab", "br", "cr")}
    text = "".join((node.text or "") if node.tag == text_tag else "\n"
                   for node in body.iter() if node.tag in text_nodes)
    rsids = settings.find(tag + "rsids") if settings is not None else None
    session_ids = set()
    has_root = False
    if rsids is not None:
        session_ids = {
            node.get(tag + "val").upper()
            for node in rsids.findall(tag + "rsid")
            if _valid_rsid(node.get(tag + "val"))
        }
        root = rsids.find(tag + "rsidRoot")
        has_root = _valid_rsid(root.get(tag + "val") if root is not None
                               else rsids.get(tag + "rsidRoot"))

    return {
        "body_words": len(WORD.findall(HAN.sub(" ", text))),
        "body_han_chars": len(HAN.findall(text)),
        "rsid_count": sum(
            key.startswith(tag + "rsid") and _valid_rsid(value)
            for node in body.iter() for key, value in node.attrib.items()
        ),
        "rsid_sessions": len(session_ids),
        "has_rsid_root": has_root,
        "has_proof_state": settings is not None
        and settings.find(tag + "proofState") is not None,
        "ins": sum(1 for _ in body.iter(tag + "ins")),
        "del": sum(1 for _ in body.iter(tag + "del")),
        "comment_refs": sum(1 for _ in body.iter(tag + "commentReference")),
        "invisible_chars": sum(text.count(c) for c in INVISIBLE),
    }


def _identify_tool(value, patterns):
    return next((name for name, pattern in patterns
                 if re.match(pattern, value, re.I)), None)


def _source_hints(raw, z, names):
    app = raw["application"]
    editor = _identify_tool(app, OFFICE_APPS)
    hints = []
    if editor:
        hints.append({"tool": editor, "evidence": "Application"})
    if raw["wps_properties"]:
        hints.append({"tool": "WPS Office",
                      "evidence": "custom properties: " + ", ".join(raw["wps_properties"])})
        if editor is None and not app:
            editor = "WPS Office"

    fields = [
        ("Application", app),
        ("creator", raw["creator"]),
        ("lastModifiedBy", raw["last_modified_by"]),
    ]
    description = re.match(
        r"^(?:generated|created|converted|produced|exported) (?:by|with|using) (.+)",
        raw["description"], re.I,
    )
    if description:
        fields.append(("description", description.group(1)))

    generators = set()
    for field, value in fields:
        tool = _identify_tool(value, GENERATORS)
        if tool:
            hints.append({"tool": tool, "evidence": field})
            generators.add(tool)

    if (app.casefold() == "microsoft macintosh word" and raw["app_version"] == "14.0000"
            and "docProps/thumbnail.jpeg" in names
            and sha256(z.read("docProps/thumbnail.jpeg")).hexdigest() == PYTHON_DOCX_THUMBNAIL):
        hints.append({"tool": "python-docx",
                      "evidence": "matching bundled thumbnail and template Application/AppVersion"})
        generators.add("python-docx")
    return editor, sorted(generators), hints


def _editor_score(out, known_editor):
    r = out["raw"]
    minutes = r["edit_time_minutes"]
    gap = r["created_to_modified_s"]

    def add(key, present, weight, detail):
        out["checks"].append({"key": key, "word_signal": bool(present),
                              "weight": weight, "detail": detail})

    add("rsid", not r["wps"] and r["rsid_count"] >= 20, 0 if r["wps"] else 3,
        "%d body rsid mark(s)%s" % (
            r["rsid_count"], " (omission common in WPS)" if r["wps"] else ""))
    add("rsid_root", r["has_rsid_root"] or r["rsid_sessions"] > 0, 2,
        "%d distinct settings rsid(s), root %s"
        % (r["rsid_sessions"], "present" if r["has_rsid_root"] else "absent"))
    add("application", known_editor, 2,
        "Application = %r" % (r["application"] or "(absent)"))
    add("total_time", minutes is not None and minutes > 0, 1 if r["wps"] else 2,
        "TotalTime = " + _format_edit_time(r))
    add("revision", (_nonnegative_int(r["revision"]) or 0) > 1, 1,
        "revision = %s" % (r["revision"] or "(absent)"))
    add("proof_state", r["has_proof_state"], 1,
        "w:proofState %s" % ("present" if r["has_proof_state"] else "absent"))
    add("timestamp_gap", gap is not None and gap >= 60, 2 if gap is not None else 0,
        "created -> modified: " + _fmt_gap(gap))
    out["word_score"] = sum(c["weight"] for c in out["checks"] if c["word_signal"])
    out["word_score_max"] = sum(c["weight"] for c in out["checks"])


def analyse(path):
    """Return package fields, evidence, and the legacy pipeline classification."""
    out = {"file": os.path.basename(path), "checks": [], "raw": {}, "flags": []}
    r = out["raw"]
    flags = out["flags"]
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            doc = _read_xml(z, "word/document.xml", flags)
            if doc is None or doc.tag not in {"{%s}document" % ns for ns in WML}:
                raise ValueError("word/document.xml is absent or invalid")
            tag = doc.tag[:doc.tag.index("}") + 1]
            core = _read_xml(z, "docProps/core.xml", flags)
            app = _read_xml(z, "docProps/app.xml", flags)
            custom = _read_xml(z, "docProps/custom.xml", flags)
            settings = _read_xml(z, "word/settings.xml", flags)
            styles = _read_xml(z, "word/styles.xml", flags)

            r.update(
                creator=_core_tag(core, DC, "creator"),
                description=_core_tag(core, DC, "description"),
                last_modified_by=_core_tag(core, CORE_NS, "lastModifiedBy"),
                revision=_core_tag(core, CORE_NS, "revision"),
                created=_core_tag(core, DCTERMS, "created"),
                modified=_core_tag(core, DCTERMS, "modified"),
                application=_tag(app, "Application"),
                app_version=_tag(app, "AppVersion"),
                total_time=_tag(app, "TotalTime"),
                has_thumbnail=any(n.startswith("docProps/thumbnail") for n in names),
                has_comments="word/comments.xml" in names,
                doc_grid=settings is not None and any(
                    node.get(tag + "linePitch") for node in settings.iter(tag + "docGrid")),
                courier_styles=sum(
                    "courier" in value.casefold()
                    for node in (() if styles is None else styles.iter())
                    for value in node.attrib.values()),
                wps_properties=sorted({
                    node.get("name") for node in (() if custom is None else custom)
                    if node.get("name") in WPS_PROPERTIES
                }),
            )
            r.update(_word_traces(doc, settings, tag))
            editor, generators, hints = _source_hints(r, z, names)
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile) as exc:
        out["error"] = "not a readable DOCX package (%s)" % exc
        return out

    r["wps"] = editor == "WPS Office"
    minutes = r["edit_time_minutes"] = _nonnegative_int(r["total_time"])
    gap = r["created_to_modified_s"] = _delta_seconds(r["created"], r["modified"])
    out.update(application_family=editor, generator_hints=generators, source_hints=hints)
    malformed_metadata = bool(flags)
    _editor_score(out, known_editor=editor is not None)
    substantial_body = r["body_words"] / WORD_MIN + r["body_han_chars"] / HAN_MIN >= 1
    out["short_recorded_time_review"] = (
        substantial_body and minutes is not None and minutes <= NEAR_ZERO_MIN
    )
    if out["short_recorded_time_review"]:
        flags.append("Substantial body text with %d recorded editing minute(s). "
                     "Check for copied/imported text, export, or a reset timer." % minutes)
    elif substantial_body and minutes is None:
        flags.append("Substantial body text; accumulated editing time is unknown.")

    if gap is not None and 0 <= gap < 1:
        flags.append("Creation and modification timestamps differ by %.3f s; "
                     "this can reflect a single save/export or copied metadata." % gap)
    elif gap is not None and gap < 0:
        flags.append("Modification predates creation; timestamps may be inherited or reset.")
    if r["has_comments"] and r["comment_refs"] == 0:
        flags.append("comments.xml exists with no references in the main body.")
    if r["invisible_chars"]:
        flags.append("%d invisible character(s) in body text." % r["invisible_chars"])

    has_editor_structure = (
        (r["rsid_count"] >= 20 and (r["rsid_sessions"] > 0 or r["has_rsid_root"]))
        or (editor is not None and r["rsid_sessions"] >= 2)
    )
    office_trace = has_editor_structure and out["word_score"] >= 0.55 * out["word_score_max"]
    # The python-docx template alone carries rsid settings and a Word application
    # name. Its inherited settings do not corroborate Word editing.
    if generators:
        evidence_of_later_edits = office_trace and (
            r["rsid_count"] >= 20 or (r["wps"] and minutes is not None and minutes > 0)
        )
        verdict = "UNKNOWN" if evidence_of_later_edits else "CONVERTED"
        reading = (
            "Generator and Office traces coexist; the order of steps is undetermined."
            if evidence_of_later_edits else
            "Metadata or template evidence points to a generator or export tool."
        )
    elif office_trace:
        verdict, reading = "TYPED", RESAVE_EVIDENCE
    elif (not malformed_metadata and substantial_body and gap is not None and 0 <= gap < 1
          and (minutes is None or minutes <= NEAR_ZERO_MIN)
          and not r["rsid_count"] and not r["rsid_sessions"]
          and not r["has_rsid_root"] and editor is None and not r["application"]):
        verdict = "CONVERTED"
        reading = "A rapid save or conversion is plausible; the exact tool is unknown."
    else:
        verdict = "UNKNOWN"
        reading = "The available fields leave the original creation workflow undetermined."
    out.update(verdict=verdict, reading=reading)
    return out


def _format_edit_time(raw):
    minutes = raw["edit_time_minutes"]
    if minutes is not None:
        return "%d min" % minutes
    return "unknown (%s)" % ("invalid TotalTime" if raw["total_time"] else "TotalTime absent")


def _fmt_gap(sec):
    if sec is None:
        return "unknown"
    if abs(sec) < 60:
        return "%.3f s" % sec
    if abs(sec) < 3600:
        return "%.1f min" % (sec / 60.0)
    if abs(sec) < 86400:
        return "%.1f h" % (sec / 3600.0)
    return "%.1f days" % (sec / 86400.0)


def report(res, *, compact=False):
    if "error" in res:
        print("[9] provenance   %s" % res["error"])
        return 2

    r = res["raw"]
    print("[9] provenance   Office editing indicators %d/%d   %s"
          % (res["word_score"], res["word_score_max"], res["verdict"]))
    print("      Application: %s%s"
          % (r["application"] or "(absent)", " | AppVersion: " + r["app_version"]
             if r["app_version"] else ""))
    for hint in res["source_hints"]:
        print("      tool evidence: %s — %s" % (hint["tool"], hint["evidence"]))
    print("      TotalTime: %s | body: %d word tokens, %d Han characters"
          % (_format_edit_time(r), r["body_words"], r["body_han_chars"]))
    print("      created: %s | modified: %s | elapsed: %s"
          % (r["created"] or "(absent)", r["modified"] or "(absent)",
             _fmt_gap(r["created_to_modified_s"])))
    print("      rsid: %d body marks, %d distinct settings IDs | revision: %s"
          % (r["rsid_count"], r["rsid_sessions"], r["revision"] or "(absent)"))
    if not compact:
        print("      tracked changes (+/-): %d / %d" % (r["ins"], r["del"]))
        for check in res["checks"]:
            mark = "n/a" if not check["weight"] else ("yes" if check["word_signal"] else "no")
            print("      %-3s  %-14s %s" % (mark, check["key"], check["detail"]))
    print("      %s Authorship remains undetermined from file metadata." % res["reading"])
    for flag in res["flags"]:
        print("      review: %s" % flag)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("path", help="original DOCX or DOCM file")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()
    if os.path.splitext(args.path)[1].lower() not in (".docx", ".docm"):
        ap.error("provide the original DOCX or DOCM package")
    res = analyse(args.path)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 2 if "error" in res else 0
    print("file: %s" % res["file"])
    return report(res)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
