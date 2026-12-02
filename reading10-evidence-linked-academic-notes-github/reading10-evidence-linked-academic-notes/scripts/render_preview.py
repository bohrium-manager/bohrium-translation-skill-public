#!/usr/bin/env python3
"""Render a PPTX (or PPT/ODP) to real PDF/PNG previews.

The challenge requires editable slide outputs to carry REAL rendered previews.
This script tries, in order:
  1. LibreOffice ``soffice`` (headless) to convert the deck to PDF;
  2. poppler ``pdftoppm`` (or PyMuPDF) to rasterize the PDF into PNG pages.
If no renderer is available it prints an explicit failure so the caller can fall
back to the platform ``office-renderer`` tool — it never fabricates previews.

Usage:
    python3 render_preview.py --deck deck.pptx --out-dir previews/
"""

import argparse
import os
import shutil
import subprocess
import sys


def _soffice_to_pdf(deck, out_dir):
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if executable is None:
        raise RuntimeError("soffice/libreoffice not found")
    subprocess.run(
        [executable, "--headless", "--convert-to", "pdf", "--outdir", out_dir, deck],
        check=True, capture_output=True, text=True,
    )
    base = os.path.splitext(os.path.basename(deck))[0]
    pdf = os.path.join(out_dir, base + ".pdf")
    if not os.path.isfile(pdf):
        raise RuntimeError("soffice did not produce %s" % pdf)
    return pdf


def _pdf_to_png(pdf, out_dir):
    # Prefer pdftoppm (poppler).
    if shutil.which("pdftoppm"):
        prefix = os.path.join(out_dir, "slide")
        subprocess.run(
            ["pdftoppm", "-png", "-r", "110", pdf, prefix],
            check=True, capture_output=True, text=True,
        )
        import re
        pngs = sorted(f for f in os.listdir(out_dir) if re.fullmatch(r"slide-\d+\.png", f))
        if not pngs: raise RuntimeError("pdftoppm produced no slide PNGs")
        return [os.path.join(out_dir, f) for f in pngs]
    # Fallback: PyMuPDF (fitz).
    try:
        import fitz  # noqa: F401
        doc = fitz.open(pdf)
        pngs = []
        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=110)
            p = os.path.join(out_dir, "slide-%02d.png" % (i + 1))
            pix.save(p)
            pngs.append(p)
        return pngs
    except ImportError:
        raise RuntimeError("neither pdftoppm nor PyMuPDF available for PNG rasterization")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--deck", required=True, help="path to the .pptx (or .ppt/.odp)")
    ap.add_argument("--out-dir", required=True, help="directory for rendered previews")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.deck):
        print("ERROR: deck not found: %s" % args.deck, file=sys.stderr)
        return 2

    os.makedirs(args.out_dir, exist_ok=True)
    import re
    for name in os.listdir(args.out_dir):
        if name == "preview_manifest.json" or name == os.path.splitext(os.path.basename(args.deck))[0] + ".pdf" or re.fullmatch(r"slide-?\d+\.png", name):
            path = os.path.join(args.out_dir, name)
            if os.path.isfile(path): os.remove(path)
    try:
        pdf = _soffice_to_pdf(args.deck, args.out_dir)
        pngs = _pdf_to_png(pdf, args.out_dir)
        print("rendered PDF: %s" % pdf)
        print("rendered %d PNG pages" % len(pngs))
        for p in pngs:
            print("  %s" % p)
        # Write a small manifest for result.json.
        with open(os.path.join(args.out_dir, "preview_manifest.json"), "w", encoding="utf-8") as f:
            import json
            json.dump({"pdf": pdf, "pngs": pngs, "count": len(pngs)}, f, indent=2, allow_nan=False)
        return 0
    except Exception as exc:  # noqa: BLE001
        print("RENDER_FAILED: %s" % exc, file=sys.stderr)
        print("FALLBACK: use the platform office-renderer tool to convert %s to PDF/PNG, "
              "or install libreoffice." % args.deck, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
