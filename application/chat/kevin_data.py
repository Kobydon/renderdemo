"""
AFG Assistant's READ-ONLY look-ups (it never changes anything):

  • Order status ......... "status of order 245", "where is DP46278", "#245", or just the order number
                           "DP46278" / "dt 1245" (prefixes DP, DT, LF, LB, UV + the order ID)  (every signed-in person)
  • Sales ................ "my sales today", "how much did I sell this week"       (sales / online / cashier: their own)
                           "today's sales", "who sold the most this month"         (admin, superadmin, accountant,
                                                                                     auditor, receptionist: everyone,
                                                                                     with a split by attendant)
  • Unpaid balances ...... "unpaid orders today", "who is owing"                  (sales: their own; managers: all)
  • Customer look-up ..... "customer Kofi Mensah", "orders for 0241234567"         (staff, not production / givers)

Figures use the same rules as the sales report (held_cart_report): an order's total, what was collected
(total - balance) and the balance, by the date the order was created.
"""
import json
import re
from datetime import datetime, timedelta

from sqlalchemy import desc, or_

from application.database.user.user_db import Customer, HeldCart

MANAGERS = {"admin", "superadmin", "accountant", "auditor", "receptionist"}
SELLERS = {"sales", "online", "cashier", "waiter", "waitress"}
NO_CUSTOMER_LOOKUP = {"customer", "digital_printing", "large_format", "dtf", "uvdtf", "label", "bartender",
                      "givers", "giver"}

# Same words as the website's getStatusText(item)
ITEM_STATUS = [(True, "Printed"), (False, "Processing"), ("cutting", "Cutting"), ("delivered", "Delivered"),
               ("in_delivery", "In Delivery"), ("ready for pickup", "Ready for Pickup")]
DEPTS = [("contain_digital_printing", "Digital Printing"), ("contain_large_format", "Large Format"),
         ("contain_dtf", "DTF"), ("contain_uvdtf", "UV DTF"), ("contain_label", "Label"),
         ("contain_drink", "Bar"), ("contain_food", "Restaurant")]


def money(v):
    return "GHS {:,.2f}".format(v or 0)


def _f(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------- what is being asked
ORDER_RE = re.compile(r"(?:order|#|id|receipt|job)\s*(?:no\.?|number|num|id|#|:)?\s*#?\s*([A-Za-z]{0,4}-?\d{2,})"
                      r"|\b([A-Za-z]{1,4}\d{3,})\b|#\s*(\d{2,})", re.I)
PHONE_RE = re.compile(r"(?<!\d)(\+?233\d{9}|0\d{9})(?!\d)")
# order numbers made by the POS: department prefix + order id (see ORDER_PREFIXES in guest.py)
ORDER_PREFIXES = ("DP", "DT", "LF", "LB", "UV", "AFG")
ORDER_NO_RE = re.compile(r"\b(DP|DT|LF|LB|UV|AFG)\s*-?\s*(\d{1,9})\b", re.I)


def _period(q):
    today = datetime.utcnow().date()
    if "yesterday" in q:
        d = today - timedelta(days=1)
        return d, d, "yesterday"
    if "this week" in q or "week" in q:
        return today - timedelta(days=today.weekday()), today, "this week"
    if "this month" in q or "month" in q:
        return today.replace(day=1), today, "this month"
    return today, today, "today"


def _intent(q):
    ql = q.lower()
    if re.search(r"\b(unpaid|owing|owe|debt|debtors|outstanding|balances?)\b", ql) and \
            re.search(r"\b(orders?|customers?|who|today|yesterday|week|month|all|my|list)\b", ql):
        return "balances"
    if re.search(r"\b(sales|sold|sell|selling|revenue|made today|how much did|collected|takings)\b", ql):
        return "sales"
    if PHONE_RE.search(q) or re.search(r"\bcustomer\s+[a-z]", ql):
        return "customer"
    if ORDER_NO_RE.search(q):                          # "DP46278", "dt 1245", "where is lf-88"
        return "order"
    if re.fullmatch(r"\s*#?\s*\d{1,9}\s*\??\s*", q):    # just a number: "245" or "#245"
        return "order"
    if ORDER_RE.search(q) and re.search(r"\b(order|status|where|track|ready|done|#|receipt|job|printed|balance)\b|#",
                                        ql):
        return "order"
    return None


# ---------------------------------------------------------------------- look-ups
def _order_ref(q):
    m = ORDER_NO_RE.search(q)
    if m:
        prefix, num = m.group(1).upper(), m.group(2)
        return num if prefix == "AFG" else prefix + num
    bare = re.fullmatch(r"\s*#?\s*(\d{1,9})\s*\??\s*", q)
    if bare:
        return bare.group(1)
    for m in ORDER_RE.finditer(q):
        ref = next((g for g in m.groups() if g), "")
        ref = ref.replace("-", "").strip()
        if ref and not PHONE_RE.fullmatch(ref):
            if ref.upper().startswith("AFG") and ref[3:].isdigit():
                ref = ref[3:]                       # "#AFG-245" as shown on Track Order
            return ref
    return None


def _find_order(ref):
    ref = ref.strip().upper()
    o = HeldCart.query.filter(HeldCart.order_number == ref).first()
    if o is None and ref.isdigit():
        o = HeldCart.query.get(int(ref))
    if o is None:                                   # "DP245": prefix + order id, also for older orders
        m = re.fullmatch(r"([A-Z]{2,3})(\d+)", ref)
        if m and m.group(1) in ORDER_PREFIXES:
            cand = HeldCart.query.get(int(m.group(2)))
            if cand is not None and (not cand.order_number or cand.order_number.upper() == ref):
                o = cand
    return o


def _item_status(it, order=None):
    """Exactly like getStatusText(item) on the website."""
    c = it.get("confirmed")
    for value, text in ITEM_STATUS:
        if c is value or (isinstance(value, str) and c == value):
            return text
    return "N/A"


def order_status(q, user, role):
    ref = _order_ref(q)
    if not ref:
        return None
    o = _find_order(ref)
    if o is None:
        return {"kind": "order", "text": "I couldn't find order %s. Please check the number on the receipt." % ref,
                "facts": "Order %s: not found." % ref}
    if (role or "") == "customer" and o.user_id != user.id:
        # customers see only their own orders here (Track Order still works with the number on the receipt)
        return {"kind": "order", "text": "I can only show your own orders here. Use Track Order with the number on "
                                         "your receipt.", "facts": "Order %s belongs to another customer." % ref}
    try:
        items = json.loads(o.items) if o.items else []
    except (ValueError, TypeError):
        items = []
    lines = []
    for it in items[:15]:
        if not isinstance(it, dict):
            continue
        name = it.get("name") or it.get("item_name") or it.get("product_name") or "Item"
        qty = it.get("qty") or it.get("quantity") or 1
        lines.append("• %s x%s - %s" % (name, qty, _item_status(it, o)))
    total, bal = _f(o.total), _f(o.balance)
    num = o.order_number or o.id
    when = o.created_at.strftime("%d %b %Y %H:%M") if o.created_at else "?"
    delivery = (o.delivery_status or "pending").replace("_", " ")
    text = ("Order %s (%s) for %s, taken by %s on %s.\n%s\nTotal %s · Paid %s · Balance %s · Payment: %s · "
            "Delivery: %s" % (num, "#%s" % o.id, o.customer or "walk-in customer", o.waiter or "?", when,
                              "\n".join(lines) or "• (no items)", money(total), money(total - bal), money(bal),
                              o.paid_status or "?", delivery))
    return {"kind": "order", "text": text, "facts": text}


def _orders_between(d0, d1):
    start = datetime.combine(d0, datetime.min.time())
    end = datetime.combine(d1, datetime.min.time()) + timedelta(days=1)
    return HeldCart.query.filter(HeldCart.created_at >= start, HeldCart.created_at < end)


def sales(q, user, role):
    if role not in MANAGERS and role not in SELLERS:
        return {"kind": "sales", "text": "Sales figures are only for sales staff and managers.",
                "facts": "This person's role cannot see sales figures."}
    d0, d1, label = _period(q.lower())
    query = _orders_between(d0, d1)
    mine = role not in MANAGERS
    if mine:
        query = query.filter(HeldCart.user_id == user.id)
    orders = query.all()
    total = sum(_f(o.total) for o in orders)
    bal = sum(_f(o.balance) for o in orders)
    head = "%s sales %s (%s)" % ("Your" if mine else "All", label,
                                  d0.strftime("%d %b") if d0 == d1 else "%s - %s" % (d0.strftime("%d %b"),
                                                                                    d1.strftime("%d %b")))
    text = "%s:\n• Orders: %d\n• Total: %s\n• Collected: %s\n• Balance still owed: %s" % (
        head, len(orders), money(total), money(total - bal), money(bal))
    if not mine and orders:
        by = {}
        for o in orders:
            k = (o.waiter or "Unknown").strip() or "Unknown"
            a = by.setdefault(k, [0, 0.0])
            a[0] += 1
            a[1] += _f(o.total) - _f(o.balance)
        top = sorted(by.items(), key=lambda kv: -kv[1][1])[:8]
        text += "\n\nBy attendant (collected):\n" + "\n".join(
            "• %s: %s (%d order%s)" % (k, money(v[1]), v[0], "" if v[0] == 1 else "s") for k, v in top)
        depts = {}
        for o in orders:
            for col, name in DEPTS:
                if (getattr(o, col, None) or "") == "yes":
                    depts[name] = depts.get(name, 0) + _f(o.total) - _f(o.balance)
        if depts:
            text += "\n\nBy department (collected):\n" + "\n".join(
                "• %s: %s" % (k, money(v)) for k, v in sorted(depts.items(), key=lambda kv: -kv[1]))
    return {"kind": "sales", "text": text, "facts": text}


def balances(q, user, role):
    if role not in MANAGERS and role not in SELLERS and role != "support":
        return {"kind": "balances", "text": "Unpaid balances are only for sales staff, support and managers.",
                "facts": "This person's role cannot see balances."}
    ql = q.lower()
    if re.search(r"\b(today|yesterday|week|month)\b", ql):
        d0, d1, label = _period(ql)
        query = _orders_between(d0, d1)
    else:
        label = "(all dates)"
        query = HeldCart.query
    if role in SELLERS:
        query = query.filter(HeldCart.user_id == user.id)
    owing = [o for o in query.order_by(desc(HeldCart.created_at)).limit(400).all() if _f(o.balance) > 0.009]
    if not owing:
        return {"kind": "balances", "text": "No unpaid balances %s. 🎉" % label,
                "facts": "No orders with a balance %s." % label}
    lines = ["• %s - %s owes %s (%s)" % (o.order_number or "#%s" % o.id, o.customer or "walk-in", money(_f(o.balance)),
                                         o.created_at.strftime("%d %b") if o.created_at else "?") for o in owing[:12]]
    text = "%d order%s with a balance %s, %s in total%s:\n%s%s" % (
        len(owing), "" if len(owing) == 1 else "s", label, money(sum(_f(o.balance) for o in owing)),
        " (yours)" if role in SELLERS else "", "\n".join(lines),
        "\n…and %d more (see Pending Orders)." % (len(owing) - 12) if len(owing) > 12 else "")
    return {"kind": "balances", "text": text, "facts": text}


def customer(q, user, role):
    if role in NO_CUSTOMER_LOOKUP:
        return None
    phone = PHONE_RE.search(q)
    if phone:
        p = phone.group(1)
        local = "0" + p[-9:]
        cands = Customer.query.filter(or_(Customer.phone == p, Customer.phone == local,
                                          Customer.phone.like("%" + p[-9:]))).limit(5).all()
    else:
        m = re.search(r"\bcustomer\s+(?:called\s+|named\s+)?([a-z][a-z .'-]{1,40})", q, re.I)
        name = (m.group(1) if m else "").strip(" .?!").split(" orders")[0]
        if not name:
            return None
        parts = name.split()
        cond = [or_(Customer.firstname.ilike("%" + w + "%"), Customer.lastname.ilike("%" + w + "%")) for w in parts[:2]]
        cands = Customer.query.filter(*cond).limit(5).all()
    if not cands:
        return {"kind": "customer", "text": "I couldn't find that customer. Try their phone number or check Customers.",
                "facts": "No matching customer."}
    out = []
    for c in cands[:3]:
        orders = HeldCart.query.filter(HeldCart.customer_id == c.id).order_by(desc(HeldCart.created_at)).limit(5).all()
        owe = sum(_f(o.balance) for o in HeldCart.query.filter(HeldCart.customer_id == c.id).all())
        lines = ["   - %s · %s · total %s · balance %s" % (o.order_number or "#%s" % o.id,
                                                            o.created_at.strftime("%d %b %Y") if o.created_at else "?",
                                                            money(_f(o.total)), money(_f(o.balance))) for o in orders]
        out.append("• %s %s (%s) - owes %s in total\n%s" % (
            c.firstname or "", c.lastname or "", c.phone or "no phone", money(owe),
            "\n".join(lines) if lines else "   - no orders yet"))
    text = "Customer%s found:\n%s" % ("" if len(cands) == 1 else "s", "\n".join(out))
    return {"kind": "customer", "text": text, "facts": text}


def lookup(question, user, role):
    """Answer a data question if this is one (returns {kind, text, facts}) or None."""
    role = (role or "").strip().lower()
    q = (question or "").strip()
    if not q:
        return None
    kind = _intent(q)
    try:
        if kind == "order":
            return order_status(q, user, role)
        if kind == "sales":
            return sales(q, user, role)
        if kind == "balances":
            return balances(q, user, role)
        if kind == "customer":
            return customer(q, user, role)
    except Exception as e:                       # never let a look-up break the chat
        print("AFG Assistant look-up failed: %s" % e)
        return {"kind": kind, "text": "Sorry, I couldn't read that information just now. Please try again.",
                "facts": "The look-up failed."}
    return None
