"""
Excel (.xlsx), PDF and printable HTML writers using only the Python standard library
(works on Python 3.7 with nothing to install).
"""
import os
import sys
import zipfile
import tempfile
import base64
import struct
import webbrowser
from xml.sax.saxutils import escape

# Company logo (copied from asempa-front/src/assets/img/asempa.jpg)
LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "asempa.jpg")


def logo_bytes():
    try:
        with open(LOGO_PATH, "rb") as fh:
            return fh.read()
    except (IOError, OSError):
        return b""


def logo_data_uri():
    """The logo inside the HTML itself, so printed pages show it wherever the file is saved."""
    data = logo_bytes()
    return ("data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")) if data else ""


def logo_img(css_class="logo", alt="AssempaFie Graphics"):
    uri = logo_data_uri()
    return '<img src="%s" class="%s" alt="%s" />' % (uri, css_class, alt) if uri else ""


def _jpeg_info(data):
    """(width, height, components) of a JPEG, read from its SOF marker."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h, data[i + 9]
        i += 2 + seg
    return None


# ---------------------------------------------------------------- Excel
def _col(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _sheet_xml(rows):
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
    for r, row in enumerate(rows):
        out.append('<row r="%d">' % (r + 1))
        for c, v in enumerate(row):
            ref = "%s%d" % (_col(c), r + 1)
            if isinstance(v, bool) or v is None:
                v = "" if v is None else str(v)
            if isinstance(v, (int, float)):
                out.append('<c r="%s"><v>%s</v></c>' % (ref, repr(float(v)) if isinstance(v, float) else v))
            else:
                out.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>'
                           % (ref, escape(str(v))))
        out.append('</row>')
    out.append('</sheetData></worksheet>')
    return "".join(out)


def write_xlsx(path, sheets):
    """sheets: list of (sheet_name, rows) where rows is a list of lists."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1)
                             for i in range(len(sheets))) + '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(n[:31]), i + 1, i + 1)
                             for i, (n, _r) in enumerate(sheets)) + '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1)
                             for i in range(len(sheets))) + '</Relationships>')
        for i, (_n, rows) in enumerate(sheets):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet_xml(rows))


# ---------------------------------------------------------------- PDF
def _pdf_text(s):
    s = s.replace("GH₵", "GHS").replace("₵", "GHS").replace("—", "-").replace("→", "->")
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path, lines, title="Report", landscape=True, font_size=8):
    """Simple text PDF (Courier) with automatic pages."""
    w, h = (842, 595) if landscape else (595, 842)
    lead = font_size + 3
    per_page = int((h - 72) / lead)
    pages = [lines[i:i + per_page] for i in range(0, max(len(lines), 1), per_page)] or [[]]
    objs = []

    def add(o):
        objs.append(o)
        return len(objs)

    font = add("<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    logo, info = logo_bytes(), None
    if logo:
        info = _jpeg_info(logo)
    img = None
    if info and info[2] in (1, 3):
        img = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent 8 "
                  b"/Filter /DCTDecode /Length %d >>\nstream\n" % (
                      info[0], info[1], b"DeviceRGB" if info[2] == 3 else b"DeviceGray", len(logo))
                  + logo + b"\nendstream")
    pages_id = len(objs) + 1 + 2 * len(pages) + 1  # placeholder computed below
    page_ids = []
    content_ids = []
    for n, pl in enumerate(pages):
        body = ["BT /F1 %d Tf %d TL 36 %d Td" % (font_size, lead, h - 40)]
        for ln in pl:
            body.append("(%s) Tj T*" % _pdf_text(ln))
        body.append("ET")
        if img and n == 0:      # logo at the top right of the first page
            side = 52
            body.append("q %d 0 0 %d %d %d cm /Im1 Do Q" % (side, int(side * info[1] / float(info[0])),
                                                            w - 36 - side, h - 30 - side))
        body.append("BT /F1 7 Tf 36 20 Td (%s - page %d of %d) Tj ET" % (_pdf_text(title), n + 1, len(pages)))
        stream = "\n".join(body).encode("latin-1")
        content_ids.append(add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"))
        page_ids.append(add(None))
    pages_id = add(None)
    catalog = add("<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    xobj = (" /XObject << /Im1 %d 0 R >>" % img) if img else ""
    for pid, cid in zip(page_ids, content_ids):
        objs[pid - 1] = ("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                         "/Resources << /Font << /F1 %d 0 R >>%s >> >>" % (pages_id, w, h, cid, font, xobj))
    objs[pages_id - 1] = "<< /Type /Pages /Kids [%s] /Count %d >>" % (
        " ".join("%d 0 R" % p for p in page_ids), len(page_ids))
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs):
        offsets.append(len(out))
        data = o if isinstance(o, bytes) else o.encode("latin-1")
        out += b"%d 0 obj\n" % (i + 1) + data + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, catalog, xref)
    with open(path, "wb") as fh:
        fh.write(bytes(out))


# ---------------------------------------------------------------- print (HTML in the browser)
def print_html(html, name="report.html"):
    path = os.path.join(tempfile.gettempdir(), name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)
    webbrowser.open("file:///" + path.replace("\\", "/").lstrip("/"))
    return path


def open_file(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            os.system('open "%s"' % path)
        else:
            os.system('xdg-open "%s"' % path)
    except Exception:
        pass


def receipt_html(text, title="Receipt", wide=False, company="", tagline="", contact=""):
    """A receipt / bill / job ticket as an 80mm printable page with the logo on top
    (same shape as the website's receipts). wide=True uses a normal A4 page."""
    lines = text.split("\n")
    while lines and company and lines[0].strip() in (company, ""):
        lines.pop(0)              # the header below already shows the company name
    width = "190mm" if wide else "80mm"
    page = "A4" if wide else "80mm auto"
    return """<html><head><meta charset="UTF-8"><title>%(title)s</title><style>
@page { size: %(page)s; margin: %(margin)s; }
html, body { margin: 0; padding: 0; }
body { width: %(width)s; padding: 3mm; box-sizing: border-box; font-family: monospace, 'Courier New', sans-serif;
  font-size: 11px; color: #000; background: #fff; }
.header { text-align: center; margin-bottom: 6px; }
.logo { max-width: 60px; height: auto; display: inline-block; }
.shop-name { font-size: 16px; font-weight: bold; margin-top: 2px; }
.info { font-size: 10px; margin: 2px 0; }
.title { font-size: 13px; font-weight: bold; margin-top: 4px; letter-spacing: 1px; }
pre { font-family: inherit; font-size: inherit; white-space: pre-wrap; word-break: break-word; margin: 0;
  border-top: 1px dashed #000; padding-top: 6px; }
</style></head><body onload="window.print();">
<div class="header">%(logo)s
<div class="shop-name">%(company)s</div>
<div class="info">%(tagline)s</div>
<div class="info">%(contact)s</div>
<div class="title">%(title)s</div>
</div>
<pre>%(body)s</pre>
</body></html>""" % {"title": escape(title.upper()), "page": page, "margin": "10mm" if wide else "0",
                     "width": width, "logo": logo_img(), "company": escape(company),
                     "tagline": escape(tagline), "contact": escape(contact),
                     "body": escape("\n".join(lines))}
