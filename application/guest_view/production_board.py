"""
PRODUCTION BOARD - one board per printing department: New -> In progress -> Printed -> Ready,
with due dates, Rush flags and late warnings. Used by the website and the desktop app.

The columns come from the order's real state (nothing new to keep in step):
    New ......... items of the department not confirmed yet, nobody has accepted the job
    In progress . accepted (working_on_<department> holds who is on it), not all items confirmed
    Printed ..... all the department's items confirmed (or being cut)
    Ready ....... ready for pickup / in delivery (delivered jobs leave the board)
Moving a card does what the department pages already do:
    New -> In progress  = Accept job        In progress -> Printed = Confirm job
    Printed -> Ready    = Ready for delivery (the existing /cutting_order, so the customer's SMS / email go out)
Cards only move forward, one column at a time.

ONE new table (created by the existing db.create_all(); no existing columns change):
    production_job_meta   due date and Rush flag per order and department

Routes (all under /guest):
    GET  /production_board?dept=digital_printing&days=45      dept may be "all" for managers and givers;
                                                              days may be "today" (or 0) for today's jobs only
Givers can VIEW every department's board (to see what is coming to Dispatch) but cannot move cards
or change due dates.
    POST /production_board/move   {order_id, dept, to: "in_progress" | "printed" | "ready"}
    PUT  /production_board/meta   {order_id, dept, due_at: "2026-12-20T15:00" | "", rush: true/false}
"""
import json
from datetime import datetime, timedelta

import flask_praetorian
from flask import jsonify, request
from sqlalchemy import or_, text
from sqlalchemy.orm import defer

from application.database.user.user_db import HeldCart, User, db
from application.guest_view.guest import guest

DEPTS = {   # role / item family -> (label, contain_ column, working_on_ column)
    "digital_printing": ("Digital Printing", "contain_digital_printing", "working_on_digital_printing"),
    "large_format": ("Large Format", "contain_large_format", "working_on_large_format"),
    "dtf": ("DTF", "contain_dtf", "working_on_dtf"),
    "uvdtf": ("UV DTF", "contain_uvdtf", "working_on_uv_dtf"),
    "label": ("Label", "contain_label", "working_on_label"),
}
MANAGERS = {"admin", "superadmin", "receptionist", "support", "auditor", "accountant"}
CAN_MOVE_ALL = {"admin", "superadmin", "support"}
GIVERS = {"givers", "giver"}                      # view only
STAGES = ["new", "in_progress", "printed", "ready"]
READY = {"ready for pickup", "ready", "in_delivery"}
FILE_KEYS = ("file", "files", "file_data", "attachment", "attachments", "image", "images", "artwork", "data")


class ProductionJobMeta(db.Model):
    __tablename__ = 'production_job_meta'
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, nullable=False, index=True)
    dept = db.Column(db.String(30), nullable=False)
    due_at = db.Column(db.DateTime)
    rush = db.Column(db.Boolean, default=False)
    updated_by = db.Column(db.String(200))
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)


def _me():
    u = User.query.filter_by(id=flask_praetorian.current_user().id).first()
    return u, (u.roles or "").strip().lower() if u else ""


def _name(u):
    return ("%s %s" % (u.firstname or "", u.lastname or "")).strip() or u.username


def _items(order):
    try:
        items = json.loads(order.items) if order.items else []
        return items if isinstance(items, list) else []
    except (ValueError, TypeError):
        return []


# Only the item fields the board shows. Orders keep their attached files (up to 200 MB) inside
# items, so the board must never pull the whole column: on PostgreSQL the database picks these
# fields out of the JSON and sends only them.
_LIGHT_SQL = """
SELECT h.id, (
  SELECT json_agg(json_build_object(
           'family', e->>'family', 'confirmed', e->'confirmed',
           'name', COALESCE(e->>'name', e->>'item_name'), 'qty', COALESCE(e->'qty', e->'quantity'),
           'description', left(e->>'description', 160), 'size', e->'size', 'measurement', e->'measurement',
           'measurementWidth', e->'measurementWidth', 'measurementHeight', e->'measurementHeight',
           'measurementUnit', e->>'measurementUnit'))
  FROM json_array_elements(CASE WHEN {guard} json_typeof(h.items::json) = 'array'
                                THEN h.items::json ELSE '[]'::json END) e
  WHERE json_typeof(e) = 'object') AS light
FROM {table} h WHERE h.id = ANY(:ids)
"""


def _slow_items(oid):
    """One order, read in Python (only this order's files are in memory)."""
    row = db.session.query(HeldCart.items).filter(HeldCart.id == oid).first()
    return [_light(it) for it in _items(row) if isinstance(it, dict)] if row else []


def _fast_items(ids, guard=False):
    # guard: also skip orders whose items is not valid JSON (PostgreSQL 16+). It reads every order
    # twice, so it is only used after the plain query has failed.
    guard = "pg_input_is_valid(h.items, 'json') AND" if guard else ""
    sql = text(_LIGHT_SQL.format(table=HeldCart.__table__.name, guard=guard))
    with db.engine.connect() as conn:   # own connection: an error here never touches the main session
        rows = conn.execute(sql, {"ids": list(ids)}).fetchall()
    out = {}
    for oid, light in rows:
        if isinstance(light, str):
            light = json.loads(light)
        out[oid] = light if isinstance(light, list) else []
    return out


def _pg_items(ids):
    try:
        return _fast_items(ids)
    except Exception as e:              # an order with broken items: skip it (PostgreSQL 16+), or
        if (db.engine.dialect.server_version_info or (0,))[0] >= 16:     # split the list to find it,
            try:
                return _fast_items(ids, guard=True)
            except Exception:
                pass
        if len(ids) == 1:               # the others still go the fast way
            print("production_board: order %s has unreadable items (%s)" % (ids[0], str(e).splitlines()[0]))
            return {ids[0]: _slow_items(ids[0])}
        mid = len(ids) // 2
        out = _pg_items(ids[:mid])
        out.update(_pg_items(ids[mid:]))
        return out


def _light_items(ids):
    """{order id: [small item dicts]} for many orders, without loading their files."""
    ids = list(ids)
    if not ids:
        return {}
    if db.engine.dialect.name == "postgresql":
        return _pg_items(ids)
    return {oid: _slow_items(oid) for oid in ids}


def _num(v):
    try:
        f = float(v)
        return ("%d" % f) if f == int(f) else ("%g" % f)
    except (TypeError, ValueError):
        return str(v)


def _size_text(it):
    """Readable size, e.g. "24 × 36 inches". The measurement is saved as {width, height, unit, area},
    which the pages would otherwise show as [object Object]."""
    for m in (it.get("measurement"), it.get("size")):
        if isinstance(m, dict):
            w, h = m.get("width"), m.get("height")
            if w and h:
                return "%s × %s %s" % (_num(w), _num(h), m.get("unit") or it.get("measurementUnit") or "inches")
    w, h = it.get("measurementWidth"), it.get("measurementHeight")
    if w and h:
        return "%s × %s %s" % (_num(w), _num(h), it.get("measurementUnit") or "inches")
    s = it.get("size")
    if isinstance(s, (str, int, float)) and not isinstance(s, bool) and str(s).strip():
        return str(s).strip()[:60]
    return ""


def _state(v):
    if v is True:
        return "printed"
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "printed", "cutting"):
            return "printed"
        if s in READY:
            return "ready"
        if s == "delivered":
            return "delivered"
    return "new"


def _accepted(order, dept):
    v = getattr(order, DEPTS[dept][2], None)
    return v not in (None, "", "not_started")


def _stage(order, dept, mine):
    """Where this department's part of the order is, or None if it is done (delivered)."""
    if (order.delivery_status or "").lower() == "delivered":
        return None
    states = [_state(it.get("confirmed")) for it in mine]
    if not states or all(s == "delivered" for s in states):
        return None
    states = [s for s in states if s != "delivered"]
    if all(s == "ready" for s in states):
        return "ready"
    if all(s in ("printed", "ready") for s in states):
        return "printed"
    if _accepted(order, dept) or any(s != "new" for s in states):
        return "in_progress"
    return "new"


def _light(it):
    out = {}
    for k, v in it.items():
        if k in FILE_KEYS or (isinstance(v, str) and (v.startswith("data:") or len(v) > 500)):
            continue
        if isinstance(v, (list, dict)) and k not in ("size", "measurement", "dimensions"):
            continue
        out[k] = v
    return out


def _card(order, dept, mine, stage, meta):
    now = datetime.utcnow()
    due = meta.due_at if meta else None
    return {
        "order_id": order.id, "order_number": order.order_number or str(order.id), "dept": dept,
        "dept_label": DEPTS[dept][0], "stage": stage, "customer": order.customer or "Walk-in customer",
        "waiter": order.waiter, "created_at": order.created_at.isoformat() if order.created_at else None,
        "accepted_by": getattr(order, DEPTS[dept][2], None) if _accepted(order, dept) else None,
        "items": [{"name": it.get("name") or it.get("item_name") or "Item",
                   "qty": it.get("qty") or it.get("quantity") or 1,
                   "description": (it.get("description") or "")[:160],
                   "size": _size_text(it),
                   "state": _state(it.get("confirmed"))} for it in (_light(i) for i in mine)],
        "note": (order.note or "")[:200],
        "balance": order.balance,
        "due_at": due.isoformat() if due else None,
        "rush": bool(meta.rush) if meta else False,
        "late": bool(due and due < now and stage != "ready"),
        "due_soon": bool(due and now <= due < now + timedelta(hours=4) and stage != "ready"),
    }


def _allowed_depts(role):
    if role in DEPTS:
        return [role]
    if role in MANAGERS or role in GIVERS:
        return list(DEPTS)
    return []


@guest.route('/production_board', methods=['GET'])
@flask_praetorian.auth_required
def production_board():
    try:
        user, role = _me()
        allowed = _allowed_depts(role)
        if not allowed:
            return jsonify({"error": "The production board is for the printing departments, givers and managers"}), 403
        want = (request.args.get("dept") or "").strip().lower()
        if (want == "all" and len(allowed) > 1) or (not want and role in GIVERS):
            depts = allowed                     # givers start on "All departments"
        elif want in allowed:
            depts = [want]
        else:
            depts = allowed[:1]
        raw_days = (request.args.get("days") or "45").strip().lower()
        if raw_days in ("today", "0"):          # only orders created today
            since = datetime.combine(datetime.utcnow().date(), datetime.min.time())
        else:
            try:
                days = max(1, min(180, int(raw_days)))
            except ValueError:
                days = 45
            since = datetime.utcnow() - timedelta(days=days)
        cond = [getattr(HeldCart, DEPTS[d][1]) == "yes" for d in depts]
        orders = (HeldCart.query.options(defer(HeldCart.items))      # never pull the attached files
                  .filter(HeldCart.created_at >= since)
                  .filter(or_(*cond)).order_by(HeldCart.created_at.asc()).all())
        light = _light_items([o.id for o in orders])
        metas = {(m.order_id, m.dept): m for m in ProductionJobMeta.query.filter(
            ProductionJobMeta.order_id.in_([o.id for o in orders] or [0])).all()}
        columns = {s: [] for s in STAGES}
        for o in orders:
            items = light.get(o.id) or []
            for d in depts:
                if getattr(o, DEPTS[d][1], None) != "yes":
                    continue
                mine = [it for it in items if isinstance(it, dict) and it.get("family") == d]
                stage = _stage(o, d, mine)
                if stage:
                    columns[stage].append(_card(o, d, mine, stage, metas.get((o.id, d))))
        far = datetime(9999, 1, 1).isoformat()
        for s in STAGES:   # rush first, then late / earliest due date, then oldest order
            columns[s].sort(key=lambda c: (not c["rush"], c["due_at"] or far, c["created_at"] or ""))
        return jsonify({
            "dept": "all" if len(depts) > 1 else depts[0],
            "depts": [{"key": d, "label": DEPTS[d][0]} for d in allowed],
            "can_all": len(allowed) > 1,
            "can_move": role in DEPTS or role in CAN_MOVE_ALL,
            "columns": columns,
            "counts": {s: len(columns[s]) for s in STAGES},
            "late": sum(1 for s in STAGES for c in columns[s] if c["late"]),
            "now": datetime.utcnow().isoformat(),
        }), 200
    except Exception as e:
        db.session.rollback()
        print(f"Error in production_board: {str(e)}")
        return jsonify({"error": str(e)}), 500


def _check(order_id, dept):
    user, role = _me()
    if dept not in DEPTS:
        return None, None, None, (jsonify({"error": "Unknown department"}), 400)
    if not (role == dept or role in CAN_MOVE_ALL):
        return None, None, None, (jsonify({"error": "You can only update your own department's jobs"}), 403)
    order = HeldCart.query.get(order_id) if str(order_id).isdigit() else None
    if order is None:
        return None, None, None, (jsonify({"error": "Order not found"}), 404)
    return user, role, order, None


@guest.route('/production_board/move', methods=['POST'])
@flask_praetorian.auth_required
def production_board_move():
    try:
        data = request.get_json(silent=True) or {}
        dept, to = (data.get("dept") or "").lower(), (data.get("to") or "").lower()
        user, role, order, bad = _check(data.get("order_id"), dept)
        if bad:
            return bad
        items = _items(order)
        mine = [it for it in items if isinstance(it, dict) and it.get("family") == dept]
        now_stage = _stage(order, dept, mine)
        if now_stage is None:
            return jsonify({"error": "This job is already delivered"}), 400
        if to not in STAGES or STAGES.index(to) != STAGES.index(now_stage) + 1:
            return jsonify({"error": "Jobs move forward one step at a time (it is now '%s')"
                                     % now_stage.replace("_", " ")}), 400
        if to == "in_progress":                                     # = Accept job
            setattr(order, DEPTS[dept][2], _name(user))
            id_col = "working_on_id_uvdtf" if dept == "uvdtf" else "working_on_id_" + dept
            if hasattr(order, id_col):
                setattr(order, id_col, str(user.id))
            db.session.commit()
        elif to == "printed":                                       # = Confirm job
            for it in mine:
                if _state(it.get("confirmed")) == "new":
                    it["confirmed"] = True
            order.items = json.dumps(items)
            order.status = "Confirmed"
            order.confirmed_by = _name(user)
            db.session.commit()
        else:                                                       # = Ready for delivery (SMS / email as usual)
            from application.guest_view.guest import cutting_order
            res = cutting_order(str(order.id))
            status = res[1] if isinstance(res, tuple) else 200
            if status >= 400:
                return res
            db.session.expire_all()
            order = HeldCart.query.get(order.id)
        mine = [it for it in _items(order) if isinstance(it, dict) and it.get("family") == dept]
        stage = _stage(order, dept, mine) or "ready"
        meta = ProductionJobMeta.query.filter_by(order_id=order.id, dept=dept).first()
        return jsonify({"success": True, "card": _card(order, dept, mine, stage, meta)}), 200
    except Exception as e:
        db.session.rollback()
        print(f"Error in production_board_move: {str(e)}")
        return jsonify({"error": str(e)}), 500


@guest.route('/production_board/meta', methods=['PUT'])
@flask_praetorian.auth_required
def production_board_meta():
    try:
        data = request.get_json(silent=True) or {}
        dept = (data.get("dept") or "").lower()
        user, role, order, bad = _check(data.get("order_id"), dept)
        if bad:
            return bad
        meta = ProductionJobMeta.query.filter_by(order_id=order.id, dept=dept).first()
        if meta is None:
            meta = ProductionJobMeta(order_id=order.id, dept=dept, rush=False)
            db.session.add(meta)
        if "due_at" in data:
            raw = (data.get("due_at") or "").strip()
            if raw:
                try:
                    meta.due_at = datetime.fromisoformat(raw.replace("Z", "")[:19])
                except ValueError:
                    return jsonify({"error": "Due date must look like 2026-12-20T15:00"}), 400
            else:
                meta.due_at = None
        if "rush" in data:
            meta.rush = bool(data.get("rush"))
        meta.updated_by = _name(user)
        meta.updated_at = datetime.utcnow()
        db.session.commit()
        mine = [it for it in _items(order) if isinstance(it, dict) and it.get("family") == dept]
        stage = _stage(order, dept, mine) or "ready"
        return jsonify({"success": True, "card": _card(order, dept, mine, stage, meta)}), 200
    except Exception as e:
        db.session.rollback()
        print(f"Error in production_board_meta: {str(e)}")
        return jsonify({"error": str(e)}), 500
