"""
Excel (.xlsx), PDF and printable HTML writers using only the Python standard library
(works on Python 3.7 with nothing to install).
"""
import os
import sys
import zipfile
import tempfile
import base64
import datetime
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


# ======================================================================
# POS receipt - same layout as the website's checkout receipt
# ======================================================================
_C128 = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112"]


def code128_svg(value, bar=1.2, height=40):
    """A CODE128 (set B) barcode as SVG - the same kind the website prints (JsBarcode CODE128)."""
    text = "".join(ch for ch in str(value) if 32 <= ord(ch) <= 126) or "0"
    codes = [104] + [ord(ch) - 32 for ch in text]
    check = (104 + sum((i + 1) * c for i, c in enumerate(codes[1:]))) % 103
    codes += [check, 106]
    x, quiet, bars = 0.0, 5.0, []
    x = quiet
    for c in codes:
        for k, w in enumerate(_C128[c]):
            w = int(w) * bar
            if k % 2 == 0:
                bars.append('<rect x="%.2f" y="5" width="%.2f" height="%d"/>' % (x, w, height))
            x += w
    total_w = x + quiet
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%d" viewBox="0 0 %.2f %d">'
            '<rect width="100%%" height="100%%" fill="#fff"/><g fill="#000">%s</g>'
            '<text x="%.2f" y="%d" font-family="monospace" font-size="14" text-anchor="middle">%s</text></svg>'
            % (total_w, height + 26, total_w, height + 26, "".join(bars), total_w / 2, height + 21, escape(text)))


def _png_data_uri(name):
    here = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    try:
        with open(os.path.join(here, name), "rb") as fh:
            return "data:image/png;base64," + base64.b64encode(fh.read()).decode("ascii")
    except (IOError, OSError):
        return ""


def pos_receipt_html(d):
    """d: order_number, date, attendant, customer (dict or None), items, subtotal, discount (%),
    discount_amount, total, amount_paid, balance, method, note, change."""
    import company
    co = company.info()
    m = lambda v: "&#8373;%.2f" % float(v or 0)        # ₵
    balance = float(d.get("balance") or 0)
    paid_full = balance <= 0
    num = escape(str(d.get("order_number") or "N/A"))
    cust = d.get("customer")
    if cust:
        cust_html = '<div class="customer-name">&#128100; %s</div><div><span class="label">Customer ID:</span> %s</div>' % (
            escape(("%s %s" % (cust.get("firstname") or "", cust.get("lastname") or "")).strip()), escape(str(cust.get("id") or "N/A")))
        if cust.get("phone"):
            cust_html += '<div><span class="label">&#128241; Phone:</span> %s</div>' % escape(str(cust["phone"]))
        if cust.get("email"):
            cust_html += '<div><span class="label">&#9993;&#65039; Email:</span> %s</div>' % escape(str(cust["email"]))
    else:
        cust_html = '<div>&#128100; <span class="label">Customer:</span> Walk-in Customer</div>'
    rows = []
    for it in d.get("items") or []:
        name = escape(str(it.get("name") or it.get("item_name") or "N/A"))
        if it.get("description"):
            name += '<br><small style="color:#666;font-size:10px;">%s</small>' % escape(str(it["description"]))
        if it.get("width") and it.get("height"):
            name += '<br><small style="color:#888;font-size:9px;">&#128208; %s x %s %s</small>' % (
                escape(str(it["width"])), escape(str(it["height"])), escape(str(it.get("unit") or "inches")))
        try:
            qty = float(it.get("qty") or 1)
            amount = float(it.get("price") or 0) * qty
        except (TypeError, ValueError):
            qty, amount = 1, 0
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (name, "%g" % qty, m(amount)))
    disc = float(d.get("discount") or 0)
    qr = _png_data_uri("qrcode_app.png")
    note = d.get("note") or ""
    change = float(d.get("change") or 0)
    css_bal = ("#fff3cd", "#856404") if balance > 0 else ("#d4edda", "#155724")
    return """<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>%(title)s</title>
<style>
@media print { @page { size: 80mm auto; margin: 0; } body { margin: 0; } }
body { font-family: monospace, 'Courier New', sans-serif; font-size: 12px; padding: 5px; width: 80mm; box-sizing: border-box; }
.header { text-align: center; margin-bottom: 2px; }
.logo-container { text-align: center; margin-bottom: 5px; }
.logo { max-width: 70px; height: auto; display: inline-block; }
.shop-name { font-size: 16px; font-weight: bold; }
.info, .footer { text-align: center; margin: 2px 0; }
.customer-info { background: #f5f5f5; padding: 5px; margin: 5px 0; border-radius: 3px; font-size: 11px; }
.customer-info .label { font-weight: bold; }
.customer-info .customer-name { font-size: 13px; font-weight: bold; }
.barcode-container { text-align: center; margin: 5px 0; padding: 3px 0; background: #ffffff; }
.barcode-container svg { max-width: 100%%; height: auto; }
table { width: 100%%; font-size: 12px; border-collapse: collapse; }
th, td { padding: 2px 0; word-break: break-word; }
th { text-align: left; border-bottom: 1px solid #ccc; }
th:last-child, td:last-child { text-align: right; }
.total-row { font-weight: bold; font-size: 13px; border-top: 1px solid #000; }
.balance-info { padding: 5px; margin: 5px 0; border-radius: 3px; text-align: center; font-weight: bold; background: %(bal_bg)s; color: %(bal_fg)s; }
.divider { border: none; border-top: 1px dashed #000; margin: 5px 0; }
.thankyou { text-align: center; font-size: 13px; font-weight: bold; margin-top: 8px; }
.order-id { text-align: center; font-size: 28px; font-weight: 900; color: #1a1a1a; padding: 5px 0; letter-spacing: 3px; background: #f8f9fa; margin: 5px 0; border-radius: 5px; }
.order-id-label { text-align: center; font-size: 10px; color: #666; text-transform: uppercase; letter-spacing: 2px; font-weight: bold; }
.note-section { text-align: center; font-size: 11px; margin: 5px 0; padding: 5px; background: #f9f9f9; border-radius: 3px; }
.payment-method { text-align: left; font-size: 11px; margin: 3px 0; }
.status-badge { text-align: center; font-size: 13px; font-weight: bold; padding: 4px; margin: 5px 0; border-radius: 4px; background: %(st_bg)s; color: %(st_fg)s; }
.order-number-box { border: 2px solid %(box)s; padding: 5px 0; margin: 5px 0; border-radius: 8px; background: #ffffff; }
.payment-details { font-size: 11px; margin: 3px 0; padding: 3px 5px; }
.payment-details .label { display: inline-block; width: 60px; }
.payment-details .value { font-weight: bold; }
.barcode-label { font-size: 8px; color: #666; text-align: center; margin-top: 2px; }
.discount-line { text-align: right; font-size: 11px; color: #666; }
@media print and (max-width: 80mm) { body { font-size: 11px; } .barcode-container svg { max-width: 65mm; } .customer-info { font-size: 10px; } .order-id { font-size: 24px; } }
</style></head>
<body onload="window.print();">
<div class="header">
  <div class="logo-container">%(logo)s</div>
  <div class="shop-name">%(co_name)s</div>
  <div class="info">&#128205; %(co_address)s</div>
  <div class="info">&#128222; %(co_phone)s</div>
  %(co_email)s
  <div class="info">&#128100; Attendant: %(attendant)s</div>
</div>
<div class="order-number-box">
  <div class="order-id-label">ORDER NUMBER</div>
  <div class="order-id">#%(num)s</div>
  %(qr)s
</div>
<div class="status-badge">%(status)s</div>
<div class="customer-info">%(cust)s</div>
<div class="info"><strong>RECEIPT</strong></div>
<div class="info">&#128197; Date: %(date)s</div>
<div class="barcode-container">%(barcode)s<div class="barcode-label">Order #%(num)s</div></div>
%(note)s
<hr class="divider" />
<table><thead><tr><th>Item</th><th>Qty</th><th>Amount</th></tr></thead><tbody>%(rows)s</tbody></table>
<hr class="divider" />
<div class="payment-details">
  <div><span class="label">Subtotal:</span> <span class="value">%(subtotal)s</span></div>
  %(disc)s
  <div class="total-row">&#128176; Total: %(total)s</div>
</div>
<div class="payment-method">&#128179; Payment Method: %(method)s</div>
<div class="balance-info">%(balbox)s</div>
%(change)s
<hr class="divider" />
<div class="thankyou">%(co_thanks)s</div>
<div class="footer" style="font-size: 10px; color: #666; margin-top: 5px;">%(foot)s</div>
%(owing)s
<div class="footer" style="font-size: 10px; color: #666; margin-top: 3px;">%(co_footer)s</div>
<div class="footer" style="font-size: 8px; color: #999;">%(kind)s | %(today)s<br>Order #%(num)s</div>
</body></html>""" % {
        "title": "Payment Receipt" if paid_full else "Hold &amp; Pay Receipt",
        "bal_bg": css_bal[0], "bal_fg": css_bal[1], "st_bg": css_bal[0], "st_fg": css_bal[1],
        "box": "#28a745" if paid_full else "#ffc107",
        "logo": logo_img(alt="Asempa Graphics"),
        "attendant": escape(d.get("attendant") or ""), "num": num,
        "qr": ('<div style="text-align: center;"><h6 style="margin:4px 0;">SCAN TO TRACK ORDER</h6>'
               '<img src="%s" alt="Asempahfie Graphics qr code" class="logo" /></div>' % qr) if qr else "",
        "status": "&#9989; PAID IN FULL" if paid_full else "&#9203; PARTIAL PAYMENT - HELD",
        "cust": cust_html, "date": escape(d.get("date") or ""), "barcode": code128_svg(d.get("order_number") or "N/A"),
        "note": ('<div class="note-section"><strong>&#128221; Note:</strong> %s</div>' % escape(note)) if note else "",
        "rows": "".join(rows), "subtotal": m(d.get("subtotal")),
        "disc": ('<div class="discount-line">&#127991;&#65039; Discount (%g%%): -%s</div>' % (disc, m(d.get("discount_amount"))))
                if disc > 0 else "",
        "total": m(d.get("total")), "method": escape(d.get("method") or "Cash"),
        "balbox": ("&#128179; Amount Paid: %s<br>&#9203; Balance Due: %s<br><span style=\"font-size:11px;\">Partial Payment - Held</span>"
                   % (m(d.get("amount_paid")), m(balance))) if balance > 0 else
                  ("&#9989; Fully Paid: %s<br><span style=\"font-size:11px;\">Paid in Full</span>" % m(d.get("total"))),
        "change": ('<div class="payment-method">&#128181; Change: %s</div>' % m(change)) if change > 0 else "",
        "foot": "This is your hold &amp; pay receipt. Please settle balance on next visit." if balance > 0
                else "This is your official payment receipt.",
        "owing": ('<div class="footer" style="font-size: 10px; color: #e74c3c; font-weight: bold;">&#9888;&#65039; '
                  'Outstanding balance of %s</div>' % m(balance)) if balance > 0 else "",
        "kind": "Hold &amp; Pay Receipt" if balance > 0 else "Payment Receipt",
        "today": datetime.date.today().strftime("%d/%m/%Y"),
        "co_name": escape(co["company_name"]), "co_address": escape(co["address"]),
        "co_phone": escape(" / ".join(p for p in (co["phone"], co["phone2"]) if p)),
        "co_email": ('<div class="info">&#128231; %s</div>' % escape(co["email"])) if co["email"] else "",
        "co_thanks": escape(co["receipt_thank_you"]), "co_footer": escape(co["receipt_footer"])}
