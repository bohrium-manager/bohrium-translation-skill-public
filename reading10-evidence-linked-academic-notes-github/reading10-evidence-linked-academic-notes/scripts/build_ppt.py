#!/usr/bin/env python3
"""Build an editable academic PPTX (pure standard library, no python-pptx).

Reads the structured JSON produced by parse_pdf.py and emits:
  * deck.pptx  -- an editable PowerPoint/WPS deck (OOXML), one slide per logical unit
  * evidence.json -- slide/page/block mapping (later merged by compile_notes.py)

Every slide carries speaker notes (备注) that quote the source page and block ids,
so each claim in the deck can be traced back to the original PDF. This implements
the "核得回" requirement of the challenge.

Usage:
    python3 build_ppt.py --parsed parsed.json --out-dir . --deck deck.pptx
"""

import argparse
import html
import json
import os
import zipfile

NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

SLIDE_W = 12192000  # 13.333 in * 914400 EMU/in -> 16:9
SLIDE_H = 6858000


def esc(s):
    return html.escape(str(s), quote=False)


# --------------------------------------------------------------------------- #
# XML part builders                                                          #
# --------------------------------------------------------------------------- #

def _ct_types(slide_ids):
    overrides = []
    overrides.append(
        '<Override PartName="/ppt/presentation.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'presentationml.presentation.main+xml"/>')
    overrides.append(
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'presentationml.slideMaster+xml"/>')
    overrides.append(
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'presentationml.slideLayout+xml"/>')
    overrides.append(
        '<Override PartName="/ppt/notesMasters/notesMaster1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'presentationml.notesMaster+xml"/>')
    overrides.append(
        '<Override PartName="/ppt/theme/theme1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>')
    for sid in slide_ids:
        overrides.append(
            '<Override PartName="/ppt/slides/slide%d.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.'
            'presentationml.slide+xml"/>' % sid)
        overrides.append(
            '<Override PartName="/ppt/notesSlides/notesSlide%d.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.'
            'presentationml.notesSlide+xml"/>' % sid)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + "".join(overrides) + "</Types>")


def _root_rels():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/officeDocument" Target="ppt/presentation.xml"/>'
            '</Relationships>' % NS_R)


def _presentation(slide_ids):
    sld_ids = "".join(
        '<p:sldId id="%d" r:id="rId%d"/>' % (255 + i, i + 2)
        for i in range(len(slide_ids)))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            '<p:sldIdLst>%s</p:sldIdLst>'
            '<p:sldSz cx="%d" cy="%d"/>'
            '<p:notesSz cx="6858000" cy="9144000"/>'
            '</p:presentation>' % (NS_A, NS_R, NS_P, sld_ids, SLIDE_W, SLIDE_H))


def _presentation_rels(slide_ids):
    rels = ['<Relationship Id="rId1" Type="%s/slideMaster" Target="slideMasters/slideMaster1.xml"/>' % NS_R]
    for i, sid in enumerate(slide_ids):
        rels.append('<Relationship Id="rId%d" Type="%s/slide" Target="slides/slide%d.xml"/>' % (i + 2, NS_R, sid))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(rels) + "</Relationships>")


def _slide_master():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
            '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr/></a:p></p:txBody></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Body Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
            '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr/></a:p></p:txBody></p:sp>'
            '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
            '</p:sldMaster>' % (NS_A, NS_R, NS_P))


def _slide_master_rels():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            '<Relationship Id="rId2" Type="%s/theme" Target="../theme/theme1.xml"/>'
            '</Relationships>' % (NS_R, NS_R))


def _slide_layout():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="blank" preserve="1">'
            '<p:cSld name="Blank"><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
            '</p:sldLayout>' % (NS_A, NS_R, NS_P))


def _slide_layout_rels():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
            '</Relationships>' % NS_R)


def _theme():
    # Minimal theme: enough to render defaults; no color scheme overrides.
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<a:theme xmlns:a="%s" name="Office Theme">'
            '<a:themeElements>'
            '<a:clrScheme name="Office"><a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
            '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
            '<a:dk2><a:srgbClr val="1F497D"/></a:dk2><a:lt2><a:srgbClr val="EEECE1"/></a:lt2>'
            '<a:accent1><a:srgbClr val="4F81BD"/></a:accent1><a:accent2><a:srgbClr val="C0504D"/></a:accent2>'
            '<a:accent3><a:srgbClr val="9BBB59"/></a:accent3><a:accent4><a:srgbClr val="8064A2"/></a:accent4>'
            '<a:accent5><a:srgbClr val="4BACC6"/></a:accent5><a:accent6><a:srgbClr val="F79646"/></a:accent6>'
            '<a:hlink><a:srgbClr val="0000FF"/></a:hlink><a:folHlink><a:srgbClr val="800080"/></a:folHlink></a:clrScheme>'
            '<a:fontScheme name="Office"><a:majorFont><a:latin typeface="Calibri"/></a:majorFont>'
            '<a:minorFont><a:latin typeface="Calibri"/></a:minorFont></a:fontScheme>'
            '<a:fmtScheme name="Office"><a:fillStyleLst/><a:lnStyleLst/><a:effectStyleLst/><a:bgFillStyleLst/></a:fmtScheme>'
            '</a:themeElements></a:theme>' % NS_A)


def _txbody(paragraphs, x, y, w, h):
    """Build a p:txBody with one shape per line (each paragraph = a:p)."""
    paras = []
    for line in paragraphs:
        if not line:
            continue
        runs = "".join('<a:r><a:rPr lang="en-US" sz="1400"/><a:t>%s</a:t></a:r>' % esc(line))
        paras.append('<a:p><a:r><a:rPr lang="en-US" sz="1400"/><a:t>%s</a:t></a:r></a:p>' % esc(line))
    return ('<p:txBody><a:bodyPr wrap="square" rtlCol="0">'
            '<a:normAutofit fontScale="100000" lnSpcReduction="10000"/>'
            '</a:bodyPr><a:lstStyle/>' + "".join(paras) + "</p:txBody>")


def _shape(shape_id, name, x, y, w, h, lines):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/>'
            '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>'
            '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            '%s</p:sp>' % (shape_id, esc(name), x, y, w, h, _txbody(lines, x, y, w, h)))


def _slide(sid, title, lines):
    shapes = []
    sid_ = 2
    if title:
        shapes.append(_shape(sid_, "Title", 400000, 200000, SLIDE_W - 800000, 700000, [title]))
        sid_ += 1
    # Body lines, chunked to avoid overflow: 12 lines per slide body.
    body = lines[:18]
    shapes.append(_shape(sid_, "Body", 400000, 1000000, SLIDE_W - 800000, SLIDE_H - 1200000, body))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '%s'
            '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
            '</p:sld>' % (NS_A, NS_R, NS_P, "".join(shapes)))


def _slide_rels(sid):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            '<Relationship Id="rId2" Type="%s/notesSlide" Target="../notesSlides/notesSlide%d.xml"/>'
            '</Relationships>' % (NS_R, NS_R, sid))


def _notes_slide(sid, note_lines):
    body = [_slide_note_shape(note_lines)]
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
            '</p:notes>' % (NS_A, NS_R, NS_P, body))


def _slide_note_shape(note_lines):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder 1"/>'
            '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
            '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>'
            + "".join('<a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>%s</a:t></a:r></a:p>' % esc(l) for l in note_lines)
            + "</p:txBody></p:sp>")


def _notes_slide_rels(sid):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
            '<Relationship Id="rId2" Type="%s/slide" Target="../slides/slide%d.xml"/>'
            '</Relationships>' % (NS_R, NS_R, sid))


def _notes_master():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:notesMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr>'
            '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr/></a:p></p:txBody></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Body Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
            '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr/></a:p></p:txBody></p:sp>'
            '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '</p:notesMaster>' % (NS_A, NS_R, NS_P))


def _notes_master_rels():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/theme" Target="../theme/theme1.xml"/>'
            '</Relationships>' % NS_R)


# --------------------------------------------------------------------------- #
# Deck content                                                               #
# --------------------------------------------------------------------------- #

def _collect_section_text(pages, sec, section_blocks):
    """Gather up to N lines of a section body, stopping at the next heading."""
    start_page = sec["page"]
    lines = []
    started = False
    for p in pages:
        for b in p["blocks"]:
            if not started:
                if p["page"] == start_page and b["id"] == sec["block"]:
                    started = True
                continue
            # Stop at the next section heading (any heading other than ours).
            if b["id"] in section_blocks and b["id"] != sec["block"]:
                return lines
            t = b["text"].strip()
            if t == "":
                continue
            lines.append((t, p["page"], b["id"]))
            if len(lines) >= 8:
                return lines
    return lines


def build_deck(parsed, notes=None):
    """Return (slides, evidence) where slides is a list of dicts.

    ``notes`` is an optional structured-notes dict (see references/notes-schema.md)
    produced by the agent from parsed.json. When present it drives a paper-card
    slide, knowledge-point slides and per-section summaries instead of raw text.
    """
    pages = parsed["pages"]
    st = parsed["structure"]
    notes = notes or {}
    slides = []
    evidence = []
    block_pages = {b.get("id"): p.get("page") for p in pages for b in p.get("blocks", [])}

    def ev_page(ev):
        return block_pages.get(ev.get("block") or ev.get("block_id")) or ev.get("page") or "-"

    # 1. Title slide
    title_text = (st.get("title") or {}).get("text", "Untitled paper")
    src = (parsed.get("source") or {}).get("pdf") or "unknown"
    title_lines = ["Source: %s" % os.path.basename(src),
                   "Parsed: %s pages · %d sections · %d figures · %d tables" % (
                       (parsed.get("source") or {}).get("page_count", "?"), len(st.get("sections") or []),
                       len(st.get("figures") or []), len(st.get("tables") or []))]
    if st.get("authors"):
        for nm in st["authors"].get("names", []):
            title_lines.append("Author: %s" % nm.get("text", ""))
        for af in st["authors"].get("affiliations", []):
            title_lines.append("Affiliation: %s" % af.get("text", ""))
    slides.append({
        "title": title_text,
        "lines": title_lines,
        "notes": ["Title evidence: %s" % ((st.get("title") or {}).get("block", "missing")),
                  "This slide is an editable summary; every following slide quotes its source page."],
    })

    # 1b. Paper card (structured-notes fields) — the reusable note layer
    card = notes.get("paper_card") or {}
    card_rows = []
    card_notes = []

    def _items(value):
        return value if isinstance(value, list) else [value]

    def _anchors(value):
        ev = value.get("evidence") if isinstance(value, dict) else None
        if isinstance(ev, dict):
            ev = [ev]
        if ev:
            return ev
        if isinstance(value, dict) and (value.get("block") or value.get("quote")):
            return [{"block": value.get("block"), "page": value.get("page"), "quote": value.get("quote")}]
        return []

    for key, label in (
        ("research_question", "研究问题 / Research question"),
        ("data_materials", "数据与材料 / Data & materials"),
        ("methods", "方法 / Methods"),
        ("main_findings", "主要发现 / Main findings"),
        ("conclusions", "结论 / Conclusions"),
        ("limitations", "局限 / Limitations"),
        ("preconditions", "前提 / Preconditions"),
        ("novelty", "创新 / Novelty"),
    ):
        v = card.get(key)
        items = [x for x in _items(v) if isinstance(x, dict)]
        texts = []
        for item in items:
            txt = item.get("text") or item.get("value") or item.get("summary") or ""
            if item.get("status") == "not_reported":
                txt = "未报告：" + str(item.get("reason") or "原文未报告")
            if txt and item.get("conditions"):
                txt += "；条件：" + str(item["conditions"])
            if txt:
                texts.append(txt)
            for ev in _anchors(item):
                card_notes.append("%s — p%s %s\n引文：%s" % (
                    label, ev_page(ev), ev.get("block") or "-", ev.get("quote") or ""))
        card_rows.append("%s: %s" % (label, "；".join(texts) if texts else "(not extracted — marked missing)"))
        if not any(_anchors(item) for item in items):
            card_notes.append("%s — missing evidence" % label)
    if card:
        slides.append({"title": "论文卡片 Paper card",
                       "lines": card_rows,
                       "notes": card_notes + ["Each field anchors to its source page/block for re-checking."]})
        evidence.append({"slide": "Paper card", "page": None, "block": None,
                         "status": "ok" if card.get("research_question") else "partial"})

    # 1c. Knowledge points (retrievable entries)
    kps = notes.get("knowledge_points") or []
    if kps:
        kp_lines, kp_notes = [], []
        for kp in kps[:24]:
            term = kp.get("term") or kp.get("id") or "?"
            cat = kp.get("type") or kp.get("category") or ""
            txt = (kp.get("text") or kp.get("definition") or "")[:110]
            kp_lines.append("[%s] %s%s%s" % (kp.get("id", "?"), term, (": " + cat) if cat else "", (" — " + txt) if txt else ""))
            evs = kp.get("evidence") or []
            if isinstance(evs, dict):
                evs = [evs]
            if evs:
                for ev in evs:
                    kp_notes.append("%s — p%s %s\n引文：%s" % (
                        term, ev_page(ev), ev.get("block") or "-", ev.get("quote") or ""))
            else:
                kp_notes.append("%s — p%s %s" % (term, kp.get("page") or "-", kp.get("block") or "-"))
        slides.append({"title": "知识点 Knowledge points",
                       "lines": kp_lines,
                       "notes": kp_notes + ["Retrievable entries: term/category/definition each anchored to source."]})
        evidence.append({"slide": "Knowledge points", "page": None, "block": None,
                         "status": "ok"})

    # 2. Abstract / overview
    if st.get("abstract"):
        # lines may be dicts ({"text","block","page"}) or tuples (text, block, page)
        abs_lines = []
        for ln in st.get("abstract").get("lines", [])[:14]:
            if isinstance(ln, dict):
                abs_lines.append(ln.get("text", ""))
            else:
                abs_lines.append(ln[0])
        note = "Abstract evidence: page %s, block %s" % (
            st.get("abstract").get("page"), st.get("abstract").get("block"))
    else:
        abs_lines = ["(abstract not detected — marked missing)"]
        note = "Abstract: missing (not detected by parser)"
    slides.append({"title": "Abstract", "lines": abs_lines, "notes": [note]})
    evidence.append({"slide": "Abstract", "page": st.get("abstract").get("page") if st.get("abstract") else None,
                     "block": st.get("abstract").get("block") if st.get("abstract") else None,
                     "status": "ok" if st.get("abstract") else "missing"})

    # 3. Section slides (structured section summaries when notes are present)
    section_blocks = {s["block"] for s in st.get("sections") or []}
    sec_notes = {}
    for item in notes.get("section_notes") or []:
        for key in (item.get("section"), item.get("section_id"), item.get("title")):
            if key:
                sec_notes[key] = item
    display_sections = list(st.get("sections") or [])
    if not display_sections:
        for item in notes.get("section_notes") or []:
            evs = item.get("evidence") or []
            display_sections.append({"number": item.get("number") or "", "title": item.get("title") or "Page unit",
                                     "page": (ev_page(evs[0]) if evs and isinstance(evs[0], dict) else None),
                                     "block": item.get("section_id")})
    for sec in display_sections:
        sn = sec_notes.get(sec.get("block")) or sec_notes.get(sec["number"]) or sec_notes.get(sec.get("title"))
        if sn:
            body = []
            if sn.get("purpose"):
                body.append("目的/作用: %s" % sn["purpose"])
            if sn.get("method") or sn.get("methods"):
                body.append("方法: %s" % (sn.get("method") or sn.get("methods")))
            if sn.get("results"):
                body.append("结果: %s" % sn["results"])
            if sn.get("conclusion"):
                body.append("结论: %s" % sn["conclusion"])
            if sn.get("link"):
                body.append("承接: %s" % sn["link"])
            for kp in (sn.get("key_points") or [])[:6]:
                body.append("· %s" % (kp.get("text") if isinstance(kp, dict) else kp))
            if not body:
                body = ["· %s" % t for t, _p, _b in _collect_section_text(pages, sec, section_blocks)]
            note_lines = ["Section %s %s — page %s, block %s" % (
                sec["number"], sec["title"], sec["page"], sec["block"])]
            for ev in sn.get("evidence") or []:
                if isinstance(ev, dict):
                    note_lines.append("证据 p%s %s：%s" % (ev_page(ev), ev.get("block"), ev.get("quote")))
            for kp in (sn.get("key_points") or []):
                note_lines.append("  key point: %s" % str(kp.get("text") if isinstance(kp, dict) else kp)[:90])
                if isinstance(kp, dict):
                    for ev in _anchors(kp):
                        note_lines.append("  要点证据 p%s %s：%s" % (ev_page(ev), ev.get("block"), ev.get("quote") or ""))
        else:
            sec_lines = _collect_section_text(pages, sec, section_blocks)
            body = ["· %s" % t for t, _p, _b in sec_lines]
            note_lines = ["Section %s %s — page %s, block %s" % (
                sec["number"], sec["title"], sec["page"], sec["block"])]
            for t, p, b in sec_lines:
                note_lines.append("  %s (p%d %s)" % (t[:80], p, b))
        slides.append({"title": "Section %s %s" % (sec["number"], sec["title"]),
                       "lines": body, "notes": note_lines})
        evidence.append({"slide": "Section %s" % sec["number"], "page": sec["page"],
                         "block": sec["block"], "status": "ok"})

    # 4. Figure/table slides
    for fig in st.get("figures") or []:
        slides.append({"title": "Figure %s" % fig["id"],
                       "lines": [fig["caption"]],
                       "notes": ["Figure %s — page %s, block %s" % (fig["id"], fig["page"], fig["block"]),
                                 "Caption quoted verbatim; image extraction is out of scope for text parser."]})
        evidence.append({"slide": "Figure %s" % fig["id"], "page": fig["page"],
                         "block": fig["block"], "status": "ok"})
    for i, tab in enumerate(st.get("tables") or []):
        tab_title = tab.get("id") or ("Table at p%d (%.0f,%.0f)" % (
            tab.get("page"), tab.get("x", 0), tab.get("y", 0)))
        if tab.get("cells"):
            # cell-level reconstruction (ruled-lines / word-grid): render real grid
            cells = tab["cells"]
            lines = []
            for row in cells[:14]:
                lines.append("  |  ".join(str(c) if c else "·" for c in row))
            note = "Table %s — %dx%d cells, detected_by=%s, page %s" % (
                tab_title, tab.get("rows"), tab.get("columns"),
                tab.get("detected_by"), tab.get("page"))
        else:
            lines = [tab.get("caption", "")]
            note = "Table %s — page %s, block %s (caption only)" % (
                tab_title, tab.get("page"), tab.get("block"))
        slides.append({"title": "Table %s" % tab_title, "lines": lines, "notes": [note]})
        evidence.append({"slide": "Table %s" % tab_title, "page": tab.get("page"),
                         "block": tab.get("block"), "status": "ok"})

    # 5. References slide
    references = st.get("references")
    if references:
        ref_lines = ["· %s" % r["text"][:100] for r in references.get("items", [])[:18]]
        slides.append({"title": "References", "lines": ref_lines,
                       "notes": ["References — starting page %s, %d items" % (
                           references.get("page"), len(references.get("items", [])))]})
        evidence.append({"slide": "References", "page": references.get("page"),
                         "block": None, "status": "ok"})
    else:
        slides.append({"title": "References", "lines": ["(references not detected — marked missing)"],
                       "notes": ["References: missing"]})
        evidence.append({"slide": "References", "page": None, "block": None, "status": "missing"})

    # 6. Traceability summary slide
    summary = ["%s · %s · %s" % (e["slide"], e.get("page") or "-", e.get("block") or "-")
               for e in evidence]
    slides.append({"title": "Evidence map (traceability)",
                   "lines": ["Slide | page | block"] + summary,
                   "notes": ["Full evidence map is also written to evidence.json for result.json."]})

    return slides, evidence


def write_pptx(slides, out_path):
    slide_ids = list(range(1, len(slides) + 1))
    zf = zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED)
    zf.writestr("[Content_Types].xml", _ct_types(slide_ids))
    zf.writestr("_rels/.rels", _root_rels())
    zf.writestr("ppt/presentation.xml", _presentation(slide_ids))
    zf.writestr("ppt/_rels/presentation.xml.rels", _presentation_rels(slide_ids))
    zf.writestr("ppt/slideMasters/slideMaster1.xml", _slide_master())
    zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", _slide_master_rels())
    zf.writestr("ppt/slideLayouts/slideLayout1.xml", _slide_layout())
    zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", _slide_layout_rels())
    zf.writestr("ppt/theme/theme1.xml", _theme())
    zf.writestr("ppt/notesMasters/notesMaster1.xml", _notes_master())
    zf.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels", _notes_master_rels())
    for i, s in enumerate(slides, start=1):
        zf.writestr("ppt/slides/slide%d.xml" % i, _slide(i, s["title"], s["lines"]))
        zf.writestr("ppt/slides/_rels/slide%d.xml.rels" % i, _slide_rels(i))
        zf.writestr("ppt/notesSlides/notesSlide%d.xml" % i, _notes_slide(i, s["notes"]))
        zf.writestr("ppt/notesSlides/_rels/notesSlide%d.xml.rels" % i, _notes_slide_rels(i))
    zf.close()


def _visual_chunks(text, width=92):
    text = str(text or "")
    chunks, current, weight = [], "", 0
    for char in text:
        w = 2 if ord(char) >= 0x2E80 else 1
        if current and weight + w > width:
            chunks.append(current); current, weight = "", 0
        current += char; weight += w
    if current or not chunks: chunks.append(current)
    return chunks


def paginate_slides(slides, max_lines=14):
    """Wrap long prose and create continuation slides; never silently drop lines."""
    out = []
    for slide in slides:
        wrapped = []
        for line in slide.get("lines") or []: wrapped.extend(_visual_chunks(line))
        if not wrapped: wrapped = [""]
        pages = [wrapped[i:i + max_lines] for i in range(0, len(wrapped), max_lines)]
        for i, lines in enumerate(pages):
            item = dict(slide); item["lines"] = lines
            if len(pages) > 1: item["title"] = "%s (%d/%d)" % (slide.get("title") or "Notes", i + 1, len(pages))
            out.append(item)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parsed", required=True, help="parsed.json from parse_pdf.py")
    ap.add_argument("--out-dir", required=True, help="directory for deck.pptx and evidence.json")
    ap.add_argument("--deck", default="deck.pptx", help="deck filename")
    ap.add_argument("--notes", default=None, help="optional notes.json (structured notes)")
    args = ap.parse_args(argv)

    with open(args.parsed, encoding="utf-8") as f:
        parsed = json.load(f)
    notes = None
    if args.notes and os.path.isfile(args.notes):
        with open(args.notes, encoding="utf-8") as f:
            notes = json.load(f)

    slides, evidence = build_deck(parsed, notes=notes)
    slides = paginate_slides(slides)
    os.makedirs(args.out_dir, exist_ok=True)
    deck_path = os.path.join(args.out_dir, args.deck)
    write_pptx(slides, deck_path)

    ev_path = os.path.join(args.out_dir, "evidence.json")
    with open(ev_path, "w", encoding="utf-8") as f:
        json.dump({"slides": evidence, "deck": os.path.basename(deck_path)}, f,
                  ensure_ascii=False, indent=2)

    print("wrote %s (%d slides)" % (deck_path, len(slides)))
    print("wrote %s" % ev_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
