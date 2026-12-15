"""
Company details printed on POS receipts and job stickers.

Admin / support set them in "Company / Receipt Setup" (saved on the server, shared with the
website). Anything left empty uses the defaults below. The last copy is kept for offline use.
"""
import config

DEFAULTS = {
    "company_name": "Assempahfie Graphics",
    "address": "Kokomlemle, Accra",
    "phone": "0243210009",
    "phone2": "",
    "email": "afgghana@gmail.com",
    "website": "",
    "receipt_thank_you": "🙏 Thank you for your patronage!",
    "receipt_footer": "Visit us again at Assempahfie Graphics",
    "sticker_line": "Assempahfie Graphics • Kokomlemle, Accra",
}
PATH = "/user/company_settings"
_saved = {}


def set_saved(data):
    global _saved
    _saved = {k: str(v).strip() for k, v in (data or {}).items() if k in DEFAULTS and str(v or "").strip()}


def refresh(api):
    """Read the saved details from the server (or the offline copy)."""
    try:
        res = api.get(PATH)
        if isinstance(res, dict) and not res.get("error"):
            set_saved(res)
    except Exception:
        pass
    return info()


def info():
    out = dict(DEFAULTS)
    out.update(_saved)
    if _saved.get("company_name") and not _saved.get("receipt_footer"):
        out["receipt_footer"] = "Visit us again at %s" % out["company_name"]
    if (_saved.get("company_name") or _saved.get("address")) and not _saved.get("sticker_line"):
        out["sticker_line"] = "%s • %s" % (out["company_name"], out["address"])
    return out


def phones():
    i = info()
    return " / ".join(p for p in (i["phone"], i["phone2"]) if p)


def contact_line():
    i = info()
    return "  |  ".join(p for p in (i["address"], phones(), i["email"]) if p)


def name():
    return info()["company_name"] or config.COMPANY_NAME
