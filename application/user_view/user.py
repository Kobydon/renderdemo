from flask import Blueprint,render_template
from flask.helpers import make_response
from sqlalchemy.sql.functions import current_time
from  application.extensions.extensions import *
from  application.settings.settings import *
from  application.settings.setup import app
# from application.forms import LoginForm
from application.database.user.user_db import User,db
from sqlalchemy import or_,desc,and_
from datetime import datetime
from datetime import date
from flask import session



user = Blueprint("user", __name__)
guard.init_app(app, User)


class User_schema(ma.Schema):
    class Meta:
        fields = (
            "id", "firstname", "lastname", "about", "email", "username",
            "hashed_password", "roles", "city", "country", "address", "phone",
            "created_date", "account_status", "last_login", "last_logout",
            "photo", "company_name"
        )

        







# class MessageSchema(ma.Schema):
#     class Meta:
#         fields=("id","message","client"
# )


# message_schema = MessageSchema(many=True)




user_schema=User_schema(many=True)

@user.route("/register_quick", methods=["POST"])
@flask_praetorian.auth_required
def register_quick():
    try:
        us = User.query.filter_by(
            id=flask_praetorian.current_user().id
        ).first()

        data = request.get_json()

        firstname = data["firstname"]
        username = data["username"]
        password = data["password"]
        lastname = data["lastname"]
        about = data.get("about")
        city = data["city"]
        email = data["email"]
        address = data["address"]
        role = data["role"]
        phone = data["phone"]

        hashed_password = guard.hash_password(password)

        owner = User(
            firstname=firstname,
            lastname=lastname,
            city=city,
            phone=phone,
            username=username,
            hashed_password=hashed_password,
            roles=role,
            address=address,
            email=email,
            created_date=datetime.now()
        )

        db.session.add(owner)
        db.session.commit()

        return jsonify("success"), 200

    except Exception as e:
        # Undo any failed database transaction
        db.session.rollback()

        # Log the actual error
        print("Error in register_quick:", str(e))

        return jsonify({
            "success": False,
            "message": "An error occurred while registering the user."
        }), 500




@user.route("/register_quick_two", methods=["POST"])

def register_quick_two():
    try:
       

        data = request.get_json()

        firstname = data["firstname"]
        username = data["username"]
        password = data["password"]
        lastname = data["lastname"]
        about = data.get("about")
        city = data["city"]
        email = data["email"]
        address = data["address"]
        role = "customer"
        phone = data["phone"]

        hashed_password = guard.hash_password(password)

        owner = User(
            firstname=firstname,
            lastname=lastname,
            city=city,
            phone=phone,
            username=username,
            hashed_password=hashed_password,
            roles=role,
            address=address,
            email=email,
            created_date=datetime.now()
        )

        db.session.add(owner)
        db.session.commit()

        return jsonify("success"), 200

    except Exception as e:
        # Undo any failed database transaction
        db.session.rollback()

        # Log the actual error
        print("Error in register_quick:", str(e))

        return jsonify({
            "success": False,
            "message": "An error occurred while registering the user."
        }), 500


@user.route("/find_cashier", methods=["POST"])
def find_cashier():
    # password = request.json["password"]
    user = User.query.filter_by(username=request.json["username"],roles="online").first()  # Use username or email

    if user:
        return jsonify({"message": "success"}), 200  # ✅ Password is correct
    
    return jsonify({"message": "unauthorized"}), 401  # ❌ Wrong password

@user.route("/find_manager", methods=["POST"])
def find_manager():
    # password = request.json["password"]
    user = User.query.filter_by(username=request.json["username"],roles="admin").first()  # Use username or email

    if user:
        return jsonify({"message": "success"}), 200  # ✅ Password is correct
    
    return jsonify({"message": "unauthorized"}), 401  # ❌ Wrong password

@user.route("/register", methods=["POST"])
def register():
    try:
        firstname = request.json["firstname"]
        username = request.json["username"]
        password = request.json["password"]
        lastname = request.json["lastname"]
        company_name = request.json["company_name"]
        try:
         email = request.json["email"]
        except:
            email=""
        role = request.json["role"]

        hashed_password = guard.hash_password(password)

        owner = User(
            firstname=firstname,
            lastname=lastname,
            username=username,
            hashed_password=hashed_password,
            roles=role,
            email=email,
            created_date=datetime.now()
        )

        db.session.add(owner)
        db.session.commit()
        return jsonify({"message": "User registered successfully"}), 200

    except Exception as e:
        db.session.rollback()  # Rollback in case of an error
        return jsonify({"error": str(e)}), 500

    finally:
        db.session.close()  # Ensure the session is closed

@user.route('/get_signin_client',methods=['GET','POST'] )
#@login_required


def get_signin_client(): 
    req = request.get_json(force=True)
    username = req.get("username", None)
    password = req.get("password", None)
    
    user = guard.authenticate(username, password)
    
    # Update last_login timesta
    user.last_login = datetime.utcnow()
    db.session.commit()
    
    ret = {"id_token": guard.encode_jwt_token(user)}
    
    return (ret, 200)




@user.route("/update_logout", methods=['PUT'])
@flask_praetorian.auth_required
def update_logout():
    user = flask_praetorian.current_user()
    
    # Update the last logout time
    user.last_logout = datetime.utcnow()  # Use UTC for consistency
    
    # Commit the changes
    db.session.commit()
    
    # Optional: no need to call db.session.close manually here
    return jsonify({"message": "Logout timse updated successfully"}), 200





@user.route("/get_info",methods=['GET'])
@flask_praetorian.auth_required
def get_info():
    info = db.session.query(User).filter_by(id=flask_praetorian.current_user().id).all()
    results =user_schema.dump(info)
    return jsonify(results)




@user.route("/get_users",methods=['GET'])
@flask_praetorian.auth_required
def get_users():
    us = User.query.filter_by(id = flask_praetorian.current_user().id).first()
    info = db.session.query(User).all()
    results =user_schema.dump(info)
    return jsonify(results)


@user.route("/get_users_waiter",methods=['GET'])
@flask_praetorian.auth_required
def get_users_waiter():
    us = User.query.filter_by(id = flask_praetorian.current_user().id).first()
    info = db.session.query(User).filter_by(roles="online")
    results =user_schema.dump(info)
    return jsonify(results)


@user.route("/get_users_cashier",methods=['GET'])
@flask_praetorian.auth_required
def get_users_cashier():
    us = User.query.filter_by(id = flask_praetorian.current_user().id).first()
    info = db.session.query(User).filter_by(roles="cashier")
    results =user_schema.dump(info)
    return jsonify(results)

@user.route("/delete_user/<id>",methods=['DELETE'])
@flask_praetorian.auth_required
def delete_user(id):
    # id = request.json["id"]
    info = db.session.query(User).filter_by(id=id).first()
    db.session.delete(info)
    db.session.commit()
    res = jsonify("sucess")
    res.status_code=200
    return res




@user.route("/get_user_details/<id>",methods=['GET'])
@flask_praetorian.auth_required
def get_user_details(id):
    # id = request.json["id"]
    info = db.session.query(User).filter_by(id=id).all()
    results =user_schema.dump(info)
    return jsonify(results)

@user.route("/update_user_profile", methods=["PUT"])
@flask_praetorian.auth_required
def update_user_profile():
    try:
        data = request.get_json()

        user_id = data["id"]
        user = User.query.filter_by(id=user_id).first()

        if not user:
            return jsonify({
                "success": False,
                "message": "User not found"
            }), 404

        user.firstname = data.get("firstname")
        user.about = data.get("about")
        user.lastname = data.get("lastname")
        user.phone = data.get("phone")
        user.username = data.get("username")
        user.country = data.get("country")
        user.city = data.get("city")
        user.address = data.get("address")
        user.email = data.get("email")
        user.roles = data.get("role")

        # Only change password if a password was actually provided
        password = data.get("password")

        if password is not None and password != "":
            user.hashed_password = guard.hash_password(password)

        db.session.commit()

        return jsonify({
            "success": True,
            "message": "User updated successfully"
        }), 200

    except Exception as e:
        # Important: reset the database session if anything fails
        db.session.rollback()

        print("Error in update_user_profile:", str(e))

        return jsonify({
            "success": False,
            "message": "An error occurred while updating the user."
        }), 500


# =========================================================================================
# "Log in as this user" (impersonation) - admins only.
# Gives an admin a sign-in token for another (non-admin) user so they can see the app exactly
# as that user does. Every use is recorded in a NEW table (impersonation_log), created by the
# existing db.create_all(); no existing table or column is changed.
# =========================================================================================
IMPERSONATE_ADMIN_ROLES = ("admin", "superadmin")
IMPERSONATE_ALLOWED_ROLES = ("admin", "superadmin", "support")      # who may use "log in as"


class ImpersonationLog(db.Model):
    __tablename__ = 'impersonation_log'
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, nullable=False, index=True)
    target_id = db.Column(db.Integer, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@user.route("/impersonate/<int:target_id>", methods=["POST"])
@flask_praetorian.auth_required
def impersonate_user(target_id):
    me = flask_praetorian.current_user()
    if (me.roles or "") not in IMPERSONATE_ALLOWED_ROLES:
        return jsonify({"error": "Only admins and support can log in as another user"}), 403
    target = User.query.get(target_id)
    if not target:
        return jsonify({"error": "User not found"}), 404
    if target.id == me.id:
        return jsonify({"error": "That is your own account"}), 400
    if (target.roles or "") in IMPERSONATE_ADMIN_ROLES:
        return jsonify({"error": "You cannot log in as another admin"}), 403
    try:
        db.session.add(ImpersonationLog(admin_id=me.id, target_id=target.id))
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": "Could not record the impersonation: %s" % e}), 500
    print(f"🔑 Impersonation: {me.roles} {me.id} ({me.username}) logged in as user {target.id} ({target.username})")
    token = guard.encode_jwt_token(target, impersonated_by=me.id)
    return jsonify({"id_token": token, "user": user_schema.dump([target])[0] if user_schema.dump([target]) else {},
                    "impersonated_by": me.id}), 200


@user.route("/impersonation_log", methods=["GET"])
@flask_praetorian.auth_required
def impersonation_log():
    me = flask_praetorian.current_user()
    if (me.roles or "") not in IMPERSONATE_ADMIN_ROLES:
        return jsonify({"error": "Admins only"}), 403
    rows = ImpersonationLog.query.order_by(ImpersonationLog.id.desc()).limit(200).all()
    ids = {r.admin_id for r in rows} | {r.target_id for r in rows}
    names = {u.id: f"{u.firstname or ''} {u.lastname or ''}".strip() or u.username
             for u in (User.query.filter(User.id.in_(ids)).all() if ids else [])}
    return jsonify([{"id": r.id, "admin": names.get(r.admin_id, r.admin_id), "user": names.get(r.target_id, r.target_id),
                     "at": r.created_at.isoformat() if r.created_at else None} for r in rows]), 200


# =========================================================================================
# COMPANY / RECEIPT SETUP - the details printed on POS receipts and job stickers.
# Admin or support fill them in once; the website and desktop read them from here and use
# their built-in defaults for anything left empty. One NEW table (company_settings), created
# by the existing db.create_all(); no existing table or column is changed.
# =========================================================================================
COMPANY_KEYS = ("company_name", "address", "phone", "phone2", "email", "website",
                "receipt_thank_you", "receipt_footer", "sticker_line")
COMPANY_EDIT_ROLES = ("admin", "superadmin", "support")


class CompanySetting(db.Model):
    __tablename__ = 'company_settings'
    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Text)
    updated_by = db.Column(db.Integer)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)


@user.route("/company_settings", methods=["GET"])
def get_company_settings():
    """Saved company details (only the ones that were filled in). No sign-in needed:
    receipts, stickers and the customer pages all show them."""
    try:
        rows = CompanySetting.query.all()
        return jsonify({r.key: r.value for r in rows if r.key in COMPANY_KEYS and (r.value or "").strip()}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@user.route("/company_settings", methods=["PUT"])
@flask_praetorian.auth_required
def save_company_settings():
    me = flask_praetorian.current_user()
    if (me.roles or "") not in COMPANY_EDIT_ROLES:
        return jsonify({"error": "Only admin or support can change the company details"}), 403
    data = request.get_json() or {}
    try:
        for k in COMPANY_KEYS:
            if k not in data:
                continue
            v = (str(data.get(k) or "")).strip()[:500]
            row = CompanySetting.query.get(k)
            if row is None:
                row = CompanySetting(key=k)
                db.session.add(row)
            row.value = v
            row.updated_by = me.id
            row.updated_at = datetime.utcnow()
        db.session.commit()
        rows = CompanySetting.query.all()
        return jsonify({"success": True,
                        "settings": {r.key: r.value for r in rows if r.key in COMPANY_KEYS and (r.value or "").strip()}}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


# =========================================================================================
# AUDIT LOG - records everything users DO through the website, the Android app and the
# desktop app: every change (POST / PUT / PATCH / DELETE) and every sign-in attempt, with who,
# when, from where and a short summary. Live chat and calls are left out on purpose.
# Passwords, tokens and file contents are never stored.
# One NEW table (audit_log), created by the existing db.create_all(); nothing else changes.
# =========================================================================================
import json as _json
import re as _re
import threading as _threading

AUDIT_VIEW_ROLES = ("admin", "superadmin", "auditor", "support")
AUDIT_SKIP_PREFIXES = ("/api/chat", "/socket.io", "/static", "/user/audit_logs")
AUDIT_SECRET = _re.compile(r"pass|token|secret|otp|pin$|^pin|cvv|card_number", _re.I)
AUDIT_FILEISH = _re.compile(r"file|image|photo|logo|attachment|base64|signature|blob", _re.I)


class AuditLog(db.Model):
    __tablename__ = 'audit_log'
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    user_id = db.Column(db.Integer, index=True)
    username = db.Column(db.String(255))
    full_name = db.Column(db.String(255))
    roles = db.Column(db.String(255))
    impersonated_by = db.Column(db.Integer)
    method = db.Column(db.String(10))
    path = db.Column(db.String(500))
    action = db.Column(db.String(255))
    record_id = db.Column(db.String(100))
    details = db.Column(db.Text)
    status = db.Column(db.Integer)
    ok = db.Column(db.Boolean)
    source = db.Column(db.String(40))
    ip = db.Column(db.String(60))
    queued_at = db.Column(db.String(40))


_audit_names = {}          # user id -> (username, full name, roles); saves a lookup per request
_audit_lock = _threading.Lock()


def _audit_user(uid):
    with _audit_lock:
        if uid in _audit_names:
            return _audit_names[uid]
    u = None
    try:
        with db.engine.connect() as c:
            u = c.execute(User.__table__.select().where(User.__table__.c.id == uid)).first()
    except Exception:
        pass
    info = ((u.username or "", ("%s %s" % (u.firstname or "", u.lastname or "")).strip(), u.roles or "")
            if u is not None else ("", "", ""))
    with _audit_lock:
        if len(_audit_names) > 2000:
            _audit_names.clear()
        _audit_names[uid] = info
    return info


def _audit_value(k, v, depth):
    if AUDIT_SECRET.search(str(k)):
        return "***"
    if isinstance(v, str):
        if v.startswith("data:") or (AUDIT_FILEISH.search(str(k)) and len(v) > 80):
            return "(file)"
        return v if len(v) <= 120 else v[:117] + "..."
    if isinstance(v, (dict, list)):
        return _audit_summary(v, depth + 1)
    return v


def _audit_summary(obj, depth=0):
    """A short, safe description of what was sent."""
    if depth > 2:
        return "..."
    if isinstance(obj, dict):
        parts = []
        for k, v in obj.items():
            if v in (None, "", [], {}):
                continue
            parts.append("%s=%s" % (k, _audit_value(k, v, depth)))
        return "{" + ", ".join(parts) + "}"
    if isinstance(obj, list):
        names = []
        for it in obj[:8]:
            if isinstance(it, dict):
                n = it.get("name") or it.get("item_name") or it.get("product_name") or it.get("title") or it.get("id")
                q = it.get("quantity") or it.get("qty")
                names.append("%s%s" % (n, (" x%s" % q) if q not in (None, "") else ""))
            else:
                names.append(str(_audit_value("", it, depth)))
        more = " +%d more" % (len(obj) - 8) if len(obj) > 8 else ""
        return "[%d: %s%s]" % (len(obj), "; ".join(names), more)
    return str(obj)


def _audit_source():
    if request.headers.get("X-Client"):
        return request.headers.get("X-Client")[:40]
    ua = request.headers.get("User-Agent", "")
    origin = request.headers.get("Origin", "") or request.headers.get("Referer", "")
    if "Python-urllib" in ua:
        return "desktop"
    if origin.startswith("capacitor") or origin.startswith("http://localhost") and "Android" in ua:
        return "android app"
    if "localhost" in origin or "127.0.0.1" in origin:
        return "web (local)"
    return "web"


def _audit_action(method, path):
    rule = request.url_rule.rule if request.url_rule is not None else path
    segs = [x for x in rule.strip("/").split("/") if x and not x.startswith("<")]
    ep = segs[-1] if len(segs) > 1 else (request.endpoint or "").split(".")[-1]
    if path.endswith("/get_signin_client"):
        return "Sign in"
    if path.endswith("/update_logout"):
        return "Sign out"
    words = (ep or path.strip("/").split("/")[-1]).replace("-", "_").split("_")
    label = " ".join(w for w in words if w).strip().capitalize() or path
    return label


@app.after_request
def _write_audit_log(response):
    try:
        method = request.method.upper()
        path = request.path or ""
        is_login = path.endswith("/get_signin_client") and method in ("POST", "GET")
        if method in ("GET", "HEAD", "OPTIONS") and not is_login:
            return response
        if any(path.startswith(p) for p in AUDIT_SKIP_PREFIXES):
            return response

        uid, imp = None, None
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            try:
                claims = guard.extract_jwt_token(auth.split(" ", 1)[1].strip())
                uid = claims.get("id")
                imp = claims.get("impersonated_by")
            except Exception:
                uid = None

        # what was sent (never passwords or file contents)
        details = ""
        body = request.get_json(silent=True) if request.is_json else None
        if is_login:
            body = body or {}
            details = "username=%s" % (body.get("username") or "")
        elif body is not None:
            details = _audit_summary(body)
        elif request.form or request.files:
            f = {k: v for k, v in request.form.items()}
            details = _audit_summary(f)
            if request.files:
                details += " files: " + ", ".join(
                    (x.filename or k) for k in request.files for x in request.files.getlist(k))[:300]
        if request.view_args:
            details = ("%s %s" % (", ".join("%s=%s" % kv for kv in request.view_args.items()), details)).strip()

        # the record that was created / changed, when the reply says so
        record_id = None
        if request.view_args:
            record_id = str(list(request.view_args.values())[0])
        try:
            if response.is_json and (response.content_length or 0) < 50000 and not response.is_streamed:
                rj = response.get_json(silent=True)
                if isinstance(rj, dict):
                    for k in ("id", "order_id", "hold_id", "cart_id", "record_id"):
                        if rj.get(k) not in (None, "") and not isinstance(rj.get(k), (dict, list)):
                            record_id = str(rj.get(k))
                            break
                    if is_login and rj.get("id_token") and not uid:
                        try:
                            uid = guard.extract_jwt_token(rj["id_token"]).get("id")
                        except Exception:
                            pass
                    if response.status_code >= 400 and rj.get("error"):
                        details = ("%s | error: %s" % (details, str(rj.get("error"))[:200])).strip(" |")
        except Exception:
            pass

        uname, full, roles = _audit_user(uid) if uid else ("", "", "")
        if is_login and not uname:
            uname = ((request.get_json(silent=True) or {}).get("username") or "")[:255]
        row = dict(
            created_at=datetime.utcnow(), user_id=uid, username=uname[:255], full_name=full[:255],
            roles=roles[:255], impersonated_by=imp, method=method, path=path[:500],
            action=_audit_action(method, path)[:255], record_id=(record_id or "")[:100] or None,
            details=(details or "")[:2000], status=response.status_code, ok=response.status_code < 400,
            source=_audit_source(), ip=(request.headers.get("X-Forwarded-For") or request.remote_addr or "")
            .split(",")[0].strip()[:60], queued_at=(request.headers.get("X-Queued-At") or "")[:40] or None)
        # its own connection, so it can never upset the request's own database work
        with db.engine.begin() as c:
            c.execute(AuditLog.__table__.insert().values(**row))
    except Exception as e:
        print("audit log skipped:", e)
    return response


@user.route("/audit_logs", methods=["GET"])
@flask_praetorian.auth_required
def audit_logs():
    me = flask_praetorian.current_user()
    if (me.roles or "") not in AUDIT_VIEW_ROLES:
        return jsonify({"error": "Only admin, auditor or support can view the audit log"}), 403
    a = request.args
    q = AuditLog.query
    try:
        if a.get("date_from"):
            q = q.filter(AuditLog.created_at >= datetime.strptime(a["date_from"][:10], "%Y-%m-%d"))
        if a.get("date_to"):
            from datetime import timedelta as _td
            q = q.filter(AuditLog.created_at < datetime.strptime(a["date_to"][:10], "%Y-%m-%d") + _td(days=1))
    except ValueError:
        return jsonify({"error": "Dates must be YYYY-MM-DD"}), 400
    if a.get("user_id"):
        try:
            q = q.filter(AuditLog.user_id == int(a["user_id"]))
        except ValueError:
            pass
    if a.get("role"):
        q = q.filter(AuditLog.roles == a["role"])
    if a.get("source"):
        q = q.filter(AuditLog.source.ilike(a["source"] + "%"))
    if a.get("method"):
        q = q.filter(AuditLog.method == a["method"].upper())
    if a.get("result") == "failed":
        q = q.filter(AuditLog.ok.is_(False))
    elif a.get("result") == "ok":
        q = q.filter(AuditLog.ok.is_(True))
    if a.get("q"):
        like = "%" + a["q"].strip() + "%"
        q = q.filter(or_(AuditLog.action.ilike(like), AuditLog.path.ilike(like), AuditLog.details.ilike(like),
                         AuditLog.username.ilike(like), AuditLog.full_name.ilike(like),
                         AuditLog.record_id.ilike(like)))
    try:
        page = max(1, int(a.get("page", 1)))
        per = min(500, max(10, int(a.get("per_page", 100))))
    except ValueError:
        page, per = 1, 100
    total = q.count()
    rows = q.order_by(AuditLog.id.desc()).offset((page - 1) * per).limit(per).all()
    names = {}
    imp_ids = {r.impersonated_by for r in rows if r.impersonated_by}
    if imp_ids:
        names = {u.id: ("%s %s" % (u.firstname or "", u.lastname or "")).strip() or u.username
                 for u in User.query.filter(User.id.in_(imp_ids)).all()}
    out = [{
        "id": r.id, "at": r.created_at.isoformat() if r.created_at else None, "user_id": r.user_id,
        "username": r.username, "name": r.full_name or r.username or "(not signed in)", "role": r.roles,
        "impersonated_by": names.get(r.impersonated_by, r.impersonated_by) if r.impersonated_by else None,
        "method": r.method, "path": r.path, "action": r.action, "record_id": r.record_id, "details": r.details,
        "status": r.status, "ok": r.ok, "source": r.source, "ip": r.ip, "queued_at": r.queued_at}
        for r in rows]
    return jsonify({"rows": out, "total": total, "page": page, "per_page": per}), 200
