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
