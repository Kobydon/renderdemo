# chat_routes.py
from flask import Blueprint, request, jsonify
from flask_praetorian import auth_required, current_user
from flask import Blueprint,render_template
from flask.helpers import make_response
from sqlalchemy.sql.functions import current_time
from  application.extensions.extensions import *
from  application.settings.settings import *
from  application.settings.setup import app

import json
# from application.forms import LoginForm
# from application.database.user.user_db import db,Guests,User,Booking,Rooms,Payment,Reservation,Refund,Budget,Income,Expenses,Attendance,Iteman,Family,Category,Unit,Stock,Store,StockTransfer,Department,Vendor,PurchaseOrder,PurchaseRequest,ReceivedItem,returnRequest,GOP,RoomType,Session,Wifi,Order,StockUsage,PosPayment,OrderItem,HeldCart,FoodChef,EventPayment,StockTransferOut,Cart,CanceldOrder,Customer,Credit,AccountGroup
from application.database.user.user_db import *
from sqlalchemy import or_,desc,and_
from datetime import datetime
from datetime import date
from flask import session
from flask import jsonify, request
import json
from flask_praetorian import auth_required, current_user

from datetime import datetime
import json


chat_bp = Blueprint('chat', __name__)

# The same online list that Socket.IO keeps up to date (socket_handler.py).
# (This used to be a separate empty dict, so nobody ever showed as online.)
from application.socket_handler import online_users
from flask import current_app

# Everyone who works in the app can chat; customers appear only after they have
# written to you (and customers see the staff).
CHAT_STAFF_EXCLUDE = ('customer',)

# ---------------------------------------------------------------------------------------
# Chat works with quick HTTP checks (website every 3 s, desktop every few seconds), so it
# keeps working however many server copies Render runs. "Online" and call set-up messages
# are kept in the database for the same reason. These two NEW tables are created by the
# existing db.create_all() in app.py - no existing table or column is changed.
# ---------------------------------------------------------------------------------------
from datetime import timedelta
from sqlalchemy.orm import defer
import json as _json

ONLINE_SECONDS = 45          # seen within this time = online


class ChatPresence(db.Model):
    __tablename__ = 'chat_presence'
    user_id = db.Column(db.Integer, primary_key=True)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow, index=True)


class CallSignal(db.Model):
    __tablename__ = 'chat_call_signals'
    id = db.Column(db.Integer, primary_key=True)
    from_id = db.Column(db.Integer, nullable=False)
    to_id = db.Column(db.Integer, nullable=False, index=True)
    kind = db.Column(db.String(30), nullable=False)     # offer / answer / ice / decline / end
    data = db.Column(db.Text)
    created = db.Column(db.DateTime, default=datetime.utcnow)


def _touch(user_id):
    """Mark this user as online now (written at most every 15 s per user)."""
    now = datetime.utcnow()
    p = ChatPresence.query.get(user_id)
    if p is None:
        db.session.add(ChatPresence(user_id=user_id, last_seen=now))
    elif not p.last_seen or (now - p.last_seen).total_seconds() > 15:
        p.last_seen = now
    else:
        return
    db.session.commit()


def _online_ids():
    since = datetime.utcnow() - timedelta(seconds=ONLINE_SECONDS)
    ids = set(str(r[0]) for r in db.session.query(ChatPresence.user_id).filter(ChatPresence.last_seen >= since).all())
    return ids | set(str(k) for k in online_users.keys())


def _light_query():
    """Messages without their file data (files can be big; they're fetched only when opened)."""
    return ChatMessage.query.options(defer(ChatMessage.attachment_data))


def _push(event, data, *rooms):
    """Send a live Socket.IO event to the given rooms (works from normal HTTP routes)."""
    sio = current_app.extensions.get('socketio')
    if not sio:
        return
    sent = set()
    for room in rooms:
        if room and room not in sent:
            sent.add(room)
            try:
                sio.emit(event, data, room=room)
            except Exception as push_error:
                print(f"⚠️ Chat push failed: {push_error}")


def _message_light(msg):
    """A message without its file data (the file is downloaded only when opened)."""
    return {
        'id': msg.id, 'sender_id': msg.sender_id, 'receiver_id': msg.receiver_id,
        'message': msg.message or '', 'room': msg.room,
        'timestamp': msg.timestamp.isoformat() if msg.timestamp else None,
        'read': msg.read, 'attachment_name': msg.attachment_name,
        'attachment_type': msg.attachment_type, 'attachment_size': msg.attachment_size,
        'is_attachment': msg.is_attachment,
        'has_attachment': bool(msg.is_attachment or msg.attachment_name),
    }

@chat_bp.route('/users/online', methods=['GET'])
@auth_required
def get_online_users():
    """
    People you can chat with: everyone who works in the app (customers only once
    they have written to you; customers see the staff), with who is online, how many
    unread messages each has sent you, and when you last talked.
    """
    try:
        user = current_user()
        _touch(user.id)
        online_ids = _online_ids()
        recent_ids = online_ids

        unread = dict(db.session.query(ChatMessage.sender_id, db.func.count(ChatMessage.id))
                      .filter(ChatMessage.receiver_id == user.id, ChatMessage.read == False)  # noqa: E712
                      .group_by(ChatMessage.sender_id).all())
        last_at = {}
        for other, ts in (db.session.query(ChatMessage.sender_id, db.func.max(ChatMessage.timestamp))
                          .filter(ChatMessage.receiver_id == user.id).group_by(ChatMessage.sender_id).all()):
            last_at[other] = ts
        for other, ts in (db.session.query(ChatMessage.receiver_id, db.func.max(ChatMessage.timestamp))
                          .filter(ChatMessage.sender_id == user.id).group_by(ChatMessage.receiver_id).all()):
            if ts and (other not in last_at or not last_at[other] or ts > last_at[other]):
                last_at[other] = ts

        is_customer = (user.roles or '') == 'customer'
        result = []
        for u in User.query.filter(User.id != user.id).all():
            role = u.roles or ''
            if role in CHAT_STAFF_EXCLUDE and (is_customer or u.id not in last_at):
                continue
            ts = last_at.get(u.id)
            result.append({
                'id': u.id,
                'firstname': u.firstname,
                'lastname': u.lastname,
                'email': u.email,
                'role': role,
                'is_customer': role == 'customer',        # apps show Staff and Customers separately
                'online': str(u.id) in online_ids or str(u.id) in recent_ids,
                'recent': str(u.id) in recent_ids,      # online through the desktop app
                'unread': int(unread.get(u.id, 0)),
                'last_message_at': ts.isoformat() if ts else None,
            })

        # unread first, then most recent conversation, then online people, then by name
        result.sort(key=lambda r: ((r['firstname'] or '') + ' ' + (r['lastname'] or '')).lower())
        result.sort(key=lambda r: not r['online'])
        result.sort(key=lambda r: r['last_message_at'] or '', reverse=True)
        result.sort(key=lambda r: -r['unread'])
        return jsonify(result), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error getting chat users: {str(e)}")
        return jsonify({'error': str(e)}), 500

@chat_bp.route('/messages/<int:receiver_id>', methods=['GET'])
@auth_required
def get_chat_messages(receiver_id):
    """Get chat history between current user and receiver"""
    try:
        user = current_user()
        
        # Get messages between current user and receiver
        q = _light_query().filter(
            ((ChatMessage.sender_id == user.id) & (ChatMessage.receiver_id == receiver_id)) |
            ((ChatMessage.sender_id == receiver_id) & (ChatMessage.receiver_id == user.id))
        )
        after = request.args.get('after', type=int)
        if after:
            q = q.filter(ChatMessage.id > after)      # only messages newer than what you have
        messages = q.order_by(ChatMessage.timestamp.asc()).all()
        
        result = _decorate('dm', [_message_light(msg) for msg in messages])
        result = _add_flags('dm', _for_me(result, user.id, 'dm', receiver_id))
        
        return jsonify(result), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error getting messages: {str(e)}")
        return jsonify({'error': str(e)}), 500
    
@chat_bp.route('/messages', methods=['POST'])
@auth_required
def send_chat_message():
    """Send a message with optional attachment"""
    try:
        user = current_user()
        data = request.get_json()
        
        receiver_id = data.get('receiver_id')
        reply_to = data.get('reply_to')          # replying to a message (optional)
        message = data.get('message', '')
        attachment_data = data.get('attachment_data')  # Base64 data
        attachment_name = data.get('attachment_name')
        attachment_type = data.get('attachment_type')
        attachment_size = data.get('attachment_size')
        
        if not receiver_id:
            return jsonify({'error': 'receiver_id is required'}), 400
        try:
            receiver_id = int(receiver_id)
        except (TypeError, ValueError):
            return jsonify({'error': 'receiver_id must be a number'}), 400
        
        if not message and not attachment_data:
            return jsonify({'error': 'Either message or attachment is required'}), 400
        
        # Create room ID
        room = f"chat_{min(user.id, receiver_id)}_{max(user.id, receiver_id)}"
        
        # Save message to database
        chat_message = ChatMessage(
            sender_id=user.id,
            receiver_id=receiver_id,
            message=message,
            room=room,
            timestamp=datetime.utcnow(),
            read=False,
            attachment_name=attachment_name,
            attachment_type=attachment_type,
            attachment_data=attachment_data,  # Store Base64 data
            attachment_size=attachment_size,
            is_attachment=bool(attachment_data)
        )
        db.session.add(chat_message)
        db.session.flush()
        if reply_to:
            target = ChatMessage.query.get(int(reply_to)) if str(reply_to).isdigit() else None
            if target is not None and {target.sender_id, target.receiver_id} == {user.id, receiver_id}:
                _save_reply('dm', chat_message.id, target.id)
        db.session.commit()

        data = _add_flags('dm', _decorate('dm', [_message_light(chat_message)]))[0]
        data['sender_name'] = f"{user.firstname or ''} {user.lastname or ''}".strip()
        _push('new_message', data, room, f"user_{receiver_id}", f"user_{user.id}")

        return jsonify(data), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error sending message: {str(e)}")
        return jsonify({'error': str(e)}), 500

@chat_bp.route('/messages/<int:message_id>/read', methods=['PUT'])
@auth_required
def mark_message_read(message_id):
    """Mark a message as read"""
    try:
        user = current_user()
        
        message = ChatMessage.query.get(message_id)
        if not message:
            return jsonify({'error': 'Message not found'}), 404
        
        # Only allow marking as read if user is the receiver
        if message.receiver_id != user.id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        message.read = True
        db.session.commit()
        
        return jsonify({'success': True, 'message_id': message_id}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error marking message as read: {str(e)}")
        return jsonify({'error': str(e)}), 500

@chat_bp.route('/messages/read-all/<int:other_id>', methods=['PUT'])
@auth_required
def mark_conversation_read(other_id):
    """Mark every message from other_id to me as read (when I open the conversation)."""
    try:
        user = current_user()
        msgs = ChatMessage.query.filter_by(sender_id=other_id, receiver_id=user.id, read=False).all()
        ids = [m.id for m in msgs]
        for m in msgs:
            m.read = True
        db.session.commit()
        if ids:
            _push('message_read', {'message_ids': ids, 'reader_id': user.id}, f"user_{other_id}")
        return jsonify({'success': True, 'count': len(ids)}), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error marking conversation read: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/messages/<int:message_id>/attachment', methods=['GET'])
@auth_required
def get_message_attachment(message_id):
    """The file of a message (only for the sender or the receiver)."""
    try:
        user = current_user()
        msg = ChatMessage.query.get(message_id)
        if not msg or not msg.attachment_data:
            return jsonify({'error': 'File not found'}), 404
        if user.id not in (msg.sender_id, msg.receiver_id):
            return jsonify({'error': 'Unauthorized'}), 403
        return jsonify({'id': msg.id, 'name': msg.attachment_name, 'type': msg.attachment_type,
                        'size': msg.attachment_size, 'data': msg.attachment_data}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/messages/unread', methods=['GET'])
@auth_required
def get_unread_count():
    """Get count of unread messages for current user"""
    try:
        user = current_user()
        
        unread_count = ChatMessage.query.filter_by(
            receiver_id=user.id,
            read=False
        ).count()
        
        return jsonify({'unread_count': unread_count}), 200
        
    except Exception as e:
        db.session.rollback()                   
        print(f"❌ Error getting unread count: {str(e)}")
        return jsonify({'error': str(e)}), 500

# =========================================================================================
# One quick check that brings everything new: messages to me, read ticks, who is online,
# and call set-up messages. The website calls it every few seconds.
#   GET /api/chat/updates?since=<last message id I have>&with=<open conversation user id>
# =========================================================================================
@chat_bp.route('/updates', methods=['GET'])
@auth_required
def chat_updates():
    try:
        user = current_user()
        _touch(user.id)
        since = request.args.get('since', type=int)
        other = request.args.get('with', type=int)
        changes_since = request.args.get('changes_since', type=int)   # edits / deletes after this number

        last_id = db.session.query(db.func.max(ChatMessage.id)).scalar() or 0
        messages = []
        if since is not None and since < last_id:
            rows = (_light_query()
                    .filter(ChatMessage.id > since,
                            or_(ChatMessage.receiver_id == user.id, ChatMessage.sender_id == user.id))
                    .order_by(ChatMessage.id.asc()).limit(200).all())
            names = {}
            for m in rows:
                d = _message_light(m)
                if m.sender_id != user.id:
                    if m.sender_id not in names:
                        s_user = User.query.get(m.sender_id)
                        names[m.sender_id] = (f"{s_user.firstname or ''} {s_user.lastname or ''}".strip()
                                              if s_user else '')
                    d['sender_name'] = names[m.sender_id]
                messages.append(d)
            _add_flags('dm', _decorate('dm', messages))
        last_change, changes = _changes_for(user, changes_since)

        read_ids = []
        if other:
            read_ids = [r[0] for r in db.session.query(ChatMessage.id).filter(
                ChatMessage.sender_id == user.id, ChatMessage.receiver_id == other,
                ChatMessage.read == True).order_by(ChatMessage.id.desc()).limit(50).all()]  # noqa: E712

        unread = dict(db.session.query(ChatMessage.sender_id, db.func.count(ChatMessage.id))
                      .filter(ChatMessage.receiver_id == user.id, ChatMessage.read == False)  # noqa: E712
                      .group_by(ChatMessage.sender_id).all())

        # call set-up messages waiting for me (each is delivered once)
        old = datetime.utcnow() - timedelta(minutes=2)
        sigs = CallSignal.query.filter(CallSignal.to_id == user.id).order_by(CallSignal.id.asc()).all()
        signals = []
        for s in sigs:
            if s.created and s.created >= old:
                try:
                    payload = _json.loads(s.data) if s.data else {}
                except ValueError:
                    payload = {}
                signals.append({'kind': s.kind, 'from': s.from_id, 'data': payload})
            db.session.delete(s)
        if sigs:
            db.session.commit()

        return jsonify({
            'last_id': last_id,
            'messages': messages,
            'read_ids': read_ids,
            'unread': {str(k): v for k, v in unread.items()},
            'online_ids': sorted(_online_ids()),
            'signals': signals,
            'groups': _group_summary(user.id),      # {group id: {unread, last_id}}
            'last_change': last_change,              # send back as changes_since next time
            'changes': changes,                      # messages edited or deleted since then
        }), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error getting chat updates: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/signal', methods=['POST'])
@auth_required
def send_call_signal():
    """Pass a call set-up message (offer / answer / ice / decline / end) to another user."""
    try:
        user = current_user()
        data = request.get_json() or {}
        to_id = int(data.get('to') or 0)
        kind = str(data.get('kind') or '')[:30]
        if not to_id or kind not in ('offer', 'answer', 'ice', 'decline', 'end', 'invite', 'join', 'leave'):
            return jsonify({'error': 'to and a valid kind are required'}), 400
        online = str(to_id) in _online_ids()
        in_group_call = bool((data.get('data') or {}).get('call_id'))
        if kind == 'offer' and not online and not in_group_call:
            return jsonify({'success': False, 'online': False}), 200
        db.session.add(CallSignal(from_id=user.id, to_id=to_id, kind=kind,
                                  data=_json.dumps(data.get('data') or {})))
        # tidy old ones
        CallSignal.query.filter(CallSignal.created < datetime.utcnow() - timedelta(minutes=5)).delete()
        db.session.commit()
        return jsonify({'success': True, 'online': online}), 201
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error sending call signal: {str(e)}")
        return jsonify({'error': str(e)}), 500


# =========================================================================================
# GROUP CHATS (staff only) - three NEW tables, created by the existing db.create_all();
# no existing table or column is changed.
# =========================================================================================
GROUP_CALL_MAX = 10


class ChatGroup(db.Model):
    __tablename__ = 'chat_groups'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    created_by = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ChatGroupMember(db.Model):
    __tablename__ = 'chat_group_members'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, nullable=False, index=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    last_read_id = db.Column(db.Integer, default=0)
    added_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('group_id', 'user_id', name='uq_chat_group_member'),)


class ChatGroupMessage(db.Model):
    __tablename__ = 'chat_group_messages'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, nullable=False, index=True)
    sender_id = db.Column(db.Integer, nullable=False)
    message = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    system = db.Column(db.Boolean, default=False)          # "Ama added Kojo" notes
    attachment_name = db.Column(db.String(500))
    attachment_type = db.Column(db.String(100))
    attachment_data = db.Column(db.Text)
    attachment_size = db.Column(db.Integer)
    is_attachment = db.Column(db.Boolean, default=False)


def _is_staff(u):
    return bool(u) and (u.roles or '') != 'customer'


def _uname(u):
    return (f"{u.firstname or ''} {u.lastname or ''}".strip() or u.email or 'User') if u else 'User'


def _member(gid, uid):
    return ChatGroupMember.query.filter_by(group_id=gid, user_id=uid).first()


def _group_note(gid, uid, text):
    db.session.add(ChatGroupMessage(group_id=gid, sender_id=uid, message=text, system=True))


def _group_msg_light(m, names):
    return {
        'id': m.id, 'group_id': m.group_id, 'sender_id': m.sender_id,
        'sender_name': names.get(m.sender_id, ''), 'message': m.message or '', 'system': bool(m.system),
        'timestamp': m.timestamp.isoformat() if m.timestamp else None,
        'attachment_name': m.attachment_name, 'attachment_type': m.attachment_type,
        'attachment_size': m.attachment_size, 'is_attachment': m.is_attachment,
        'has_attachment': bool(m.is_attachment or m.attachment_name),
    }


def _group_summary(uid):
    """For /updates: {group id: {'unread': n, 'last_id': newest message id}} for my groups."""
    mine = ChatGroupMember.query.filter_by(user_id=uid).all()
    if not mine:
        return {}
    gids = [m.group_id for m in mine]
    last = dict(db.session.query(ChatGroupMessage.group_id, db.func.max(ChatGroupMessage.id))
                .filter(ChatGroupMessage.group_id.in_(gids)).group_by(ChatGroupMessage.group_id).all())
    unread = dict(db.session.query(ChatGroupMessage.group_id, db.func.count(ChatGroupMessage.id))
                  .join(ChatGroupMember, and_(ChatGroupMember.group_id == ChatGroupMessage.group_id,
                                              ChatGroupMember.user_id == uid))
                  .filter(ChatGroupMessage.id > db.func.coalesce(ChatGroupMember.last_read_id, 0),
                          ChatGroupMessage.sender_id != uid)
                  .group_by(ChatGroupMessage.group_id).all())
    return {str(g): {'unread': int(unread.get(g, 0)), 'last_id': int(last.get(g) or 0)} for g in gids}


def _group_dict(g, uid, online_ids):
    members = (db.session.query(User).join(ChatGroupMember, ChatGroupMember.user_id == User.id)
               .filter(ChatGroupMember.group_id == g.id).all())
    summ = _group_summary(uid).get(str(g.id), {})
    lastm = (ChatGroupMessage.query.options(defer(ChatGroupMessage.attachment_data))
             .filter_by(group_id=g.id).order_by(ChatGroupMessage.id.desc()).first())
    return {
        'id': g.id, 'name': g.name, 'created_by': g.created_by,
        'members': [{'id': u.id, 'firstname': u.firstname, 'lastname': u.lastname, 'role': u.roles or '',
                     'online': str(u.id) in online_ids} for u in members],
        'unread': summ.get('unread', 0), 'last_id': summ.get('last_id', 0),
        'last_message_at': lastm.timestamp.isoformat() if lastm and lastm.timestamp else None,
        'last_message': (lastm.message or (('📎 ' + lastm.attachment_name) if lastm.attachment_name else ''))[:80]
        if lastm else '',
        'call_max': GROUP_CALL_MAX,
    }


@chat_bp.route('/groups', methods=['GET'])
@auth_required
def list_groups():
    try:
        user = current_user()
        online_ids = _online_ids()
        gids = [m.group_id for m in ChatGroupMember.query.filter_by(user_id=user.id).all()]
        groups = ChatGroup.query.filter(ChatGroup.id.in_(gids)).all() if gids else []
        out = [_group_dict(g, user.id, online_ids) for g in groups]
        out.sort(key=lambda r: r['last_message_at'] or '', reverse=True)
        out.sort(key=lambda r: -r['unread'])
        return jsonify(out), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error listing chat groups: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/groups', methods=['POST'])
@auth_required
def create_group():
    try:
        user = current_user()
        if not _is_staff(user):
            return jsonify({'error': 'Only staff can create groups'}), 403
        data = request.get_json() or {}
        name = (data.get('name') or '').strip()[:120]
        if not name:
            return jsonify({'error': 'A group name is required'}), 400
        ids = {int(i) for i in (data.get('member_ids') or []) if str(i).isdigit()}
        ids.discard(user.id)
        people = [u for u in (User.query.filter(User.id.in_(ids)).all() if ids else []) if _is_staff(u)]
        g = ChatGroup(name=name, created_by=user.id)
        db.session.add(g)
        db.session.flush()
        for uid in [user.id] + [u.id for u in people]:
            db.session.add(ChatGroupMember(group_id=g.id, user_id=uid))
        _group_note(g.id, user.id, f"{_uname(user)} created the group" +
                    (f" and added {', '.join(_uname(u) for u in people)}" if people else ''))
        db.session.commit()
        return jsonify(_group_dict(g, user.id, _online_ids())), 201
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error creating chat group: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/groups/<int:gid>', methods=['PUT'])
@auth_required
def edit_group(gid):
    """{name?, add: [user ids], remove: [user ids]} - any staff member of the group."""
    try:
        user = current_user()
        g = ChatGroup.query.get(gid)
        if not g or not _member(gid, user.id) or not _is_staff(user):
            return jsonify({'error': 'Group not found'}), 404
        data = request.get_json() or {}
        notes = []
        name = (data.get('name') or '').strip()[:120]
        if name and name != g.name:
            g.name = name
            notes.append(f'renamed the group to "{name}"')
        add_ids = {int(i) for i in (data.get('add') or []) if str(i).isdigit()}
        added = []
        for u in (User.query.filter(User.id.in_(add_ids)).all() if add_ids else []):
            if _is_staff(u) and not _member(gid, u.id):
                db.session.add(ChatGroupMember(group_id=gid, user_id=u.id,
                                               last_read_id=db.session.query(db.func.max(ChatGroupMessage.id))
                                               .filter(ChatGroupMessage.group_id == gid).scalar() or 0))
                added.append(_uname(u))
        if added:
            notes.append('added ' + ', '.join(added))
        rem_ids = {int(i) for i in (data.get('remove') or []) if str(i).isdigit()}
        removed = []
        for m in (ChatGroupMember.query.filter(ChatGroupMember.group_id == gid,
                                               ChatGroupMember.user_id.in_(rem_ids)).all() if rem_ids else []):
            removed.append(_uname(User.query.get(m.user_id)))
            db.session.delete(m)
        if removed:
            notes.append('removed ' + ', '.join(removed))
        if notes:
            _group_note(gid, user.id, f"{_uname(user)} " + ' and '.join(notes))
        db.session.commit()
        return jsonify(_group_dict(g, user.id, _online_ids())), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error editing chat group: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/groups/<int:gid>/leave', methods=['POST'])
@auth_required
def leave_group(gid):
    try:
        user = current_user()
        m = _member(gid, user.id)
        if not m:
            return jsonify({'error': 'Group not found'}), 404
        db.session.delete(m)
        if ChatGroupMember.query.filter(ChatGroupMember.group_id == gid, ChatGroupMember.user_id != user.id).count():
            _group_note(gid, user.id, f"{_uname(user)} left the group")
        db.session.commit()
        return jsonify({'success': True}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/groups/<int:gid>/messages', methods=['GET'])
@auth_required
def group_messages(gid):
    try:
        user = current_user()
        if not _member(gid, user.id):
            return jsonify({'error': 'Group not found'}), 404
        q = (ChatGroupMessage.query.options(defer(ChatGroupMessage.attachment_data))
             .filter(ChatGroupMessage.group_id == gid))
        after = request.args.get('after', type=int)
        if after:
            q = q.filter(ChatGroupMessage.id > after)
        rows = q.order_by(ChatGroupMessage.id.asc()).limit(500).all()
        sids = {m.sender_id for m in rows}
        names = {u.id: _uname(u) for u in (User.query.filter(User.id.in_(sids)).all() if sids else [])}
        out = _decorate('group', [_group_msg_light(m, names) for m in rows])
        return jsonify(_add_flags('group', _for_me(out, user.id, 'group', gid))), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/groups/<int:gid>/messages', methods=['POST'])
@auth_required
def send_group_message(gid):
    try:
        user = current_user()
        if not _member(gid, user.id):
            return jsonify({'error': 'Group not found'}), 404
        data = request.get_json() or {}
        text = (data.get('message') or '').strip()
        has_file = bool(data.get('attachment_data'))
        if not text and not has_file:
            return jsonify({'error': 'Empty message'}), 400
        m = ChatGroupMessage(group_id=gid, sender_id=user.id, message=text,
                             attachment_name=data.get('attachment_name') if has_file else None,
                             attachment_type=data.get('attachment_type') if has_file else None,
                             attachment_data=data.get('attachment_data') if has_file else None,
                             attachment_size=data.get('attachment_size') if has_file else None,
                             is_attachment=has_file)
        db.session.add(m)
        db.session.flush()
        reply_to = data.get('reply_to')          # replying to a message (optional)
        if reply_to and str(reply_to).isdigit():
            target = ChatGroupMessage.query.get(int(reply_to))
            if target is not None and target.group_id == gid and not target.system:
                _save_reply('group', m.id, target.id)
        me = _member(gid, user.id)
        me.last_read_id = m.id
        db.session.commit()
        return jsonify(_add_flags('group', _decorate('group', [_group_msg_light(m, {user.id: _uname(user)})]))[0]), 201
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error sending group message: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/groups/<int:gid>/read', methods=['PUT'])
@auth_required
def read_group(gid):
    try:
        user = current_user()
        m = _member(gid, user.id)
        if not m:
            return jsonify({'error': 'Group not found'}), 404
        m.last_read_id = db.session.query(db.func.max(ChatGroupMessage.id)).filter(ChatGroupMessage.group_id == gid).scalar() or 0
        db.session.commit()
        return jsonify({'success': True}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/group_messages/<int:mid>/attachment', methods=['GET'])
@auth_required
def group_attachment(mid):
    user = current_user()
    m = ChatGroupMessage.query.get(mid)
    if not m or not _member(m.group_id, user.id) or not m.attachment_data:
        return jsonify({'error': 'Not found'}), 404
    return jsonify({'id': m.id, 'name': m.attachment_name, 'type': m.attachment_type,
                    'size': m.attachment_size, 'data': m.attachment_data}), 200


# =========================================================================================
# REPLIES, EDITS AND DELETES (like WhatsApp) - for direct and group messages.
# Kept in two NEW tables (created by the existing db.create_all(); no existing column changes):
#   chat_message_extra    which message a message replies to, edited time, deleted mark
#   chat_message_changes  a running list of edits/deletes, so the apps update messages they show
# Only the person who sent a message can edit or delete it. Deleting removes its text and file
# for everyone and shows "This message was deleted".
# =========================================================================================
class ChatMessageExtra(db.Model):
    __tablename__ = 'chat_message_extra'
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(5), nullable=False)           # 'dm' or 'group'
    message_id = db.Column(db.Integer, nullable=False, index=True)
    reply_to = db.Column(db.Integer)
    edited_at = db.Column(db.DateTime)
    deleted = db.Column(db.Boolean, default=False)


class ChatMessageChange(db.Model):
    __tablename__ = 'chat_message_changes'
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(5), nullable=False)
    message_id = db.Column(db.Integer, nullable=False)
    group_id = db.Column(db.Integer, index=True)
    user_a = db.Column(db.Integer, index=True)               # the two people of a direct chat
    user_b = db.Column(db.Integer, index=True)
    created = db.Column(db.DateTime, default=datetime.utcnow)


def _extra(kind, mid, create=False):
    x = ChatMessageExtra.query.filter_by(kind=kind, message_id=mid).first()
    if x is None and create:
        x = ChatMessageExtra(kind=kind, message_id=mid, deleted=False)
        db.session.add(x)
    return x


def _snippet(text, has_file, file_name, deleted):
    if deleted:
        return 'This message was deleted'
    text = (text or '').strip().replace('\n', ' ')
    if text:
        return text if len(text) <= 90 else text[:87] + '...'
    return '📎 ' + (file_name or 'File') if has_file else ''


def _decorate(kind, items):
    """Add reply / edited / deleted information to message dicts (one query each, not one per message)."""
    if not items:
        return items
    ids = [d['id'] for d in items if d.get('id')]
    try:
        extras = {x.message_id: x for x in ChatMessageExtra.query.filter(
            ChatMessageExtra.kind == kind, ChatMessageExtra.message_id.in_(ids)).all()} if ids else {}
        targets_ids = {x.reply_to for x in extras.values() if x.reply_to}
        targets, t_extras, names = {}, {}, {}
        if targets_ids:
            Model = ChatMessage if kind == 'dm' else ChatGroupMessage
            for t in Model.query.options(defer(Model.attachment_data)).filter(Model.id.in_(targets_ids)).all():
                targets[t.id] = t
            t_extras = {x.message_id: x for x in ChatMessageExtra.query.filter(
                ChatMessageExtra.kind == kind, ChatMessageExtra.message_id.in_(list(targets_ids))).all()}
            sids = {t.sender_id for t in targets.values()}
            names = {u.id: _uname(u) for u in User.query.filter(User.id.in_(sids)).all()} if sids else {}
    except Exception as e:
        print(f"⚠️ Could not read message extras: {e}")
        return items
    for d in items:
        x = extras.get(d.get('id'))
        d['edited'] = bool(x and x.edited_at and not x.deleted)
        d['deleted'] = bool(x and x.deleted)
        d['reply_to'] = x.reply_to if x else None
        d['reply'] = None
        if d['deleted']:
            d.update(message='', attachment_name=None, attachment_type=None, attachment_size=None,
                     is_attachment=False, has_attachment=False)
        if x and x.reply_to:
            t = targets.get(x.reply_to)
            if t is not None:
                tx = t_extras.get(t.id)
                d['reply'] = {'id': t.id, 'sender_id': t.sender_id, 'sender_name': names.get(t.sender_id, ''),
                              'text': _snippet(t.message, bool(t.is_attachment or t.attachment_name),
                                               t.attachment_name, bool(tx and tx.deleted))}
            else:
                d['reply'] = {'id': x.reply_to, 'sender_id': None, 'sender_name': '',
                              'text': 'Message not available'}
    return items


def _save_reply(kind, mid, reply_to):
    """Remember which message this one replies to (only if that message is in the same chat)."""
    try:
        reply_to = int(reply_to)
    except (TypeError, ValueError):
        return
    db.session.add(ChatMessageExtra(kind=kind, message_id=mid, reply_to=reply_to, deleted=False))


def _changed(kind, m):
    if kind == 'dm':
        db.session.add(ChatMessageChange(kind=kind, message_id=m.id, user_a=m.sender_id, user_b=m.receiver_id))
    else:
        db.session.add(ChatMessageChange(kind=kind, message_id=m.id, group_id=m.group_id))


def _own_message(kind, mid, user):
    if kind == 'dm':
        m = ChatMessage.query.get(mid)
    else:
        m = ChatGroupMessage.query.get(mid)
        if m is not None and (m.system or not _member(m.group_id, user.id)):
            m = None
    if m is None:
        return None, (jsonify({'error': 'Message not found'}), 404)
    if m.sender_id != user.id:
        return None, (jsonify({'error': 'You can only change your own messages'}), 403)
    x = _extra(kind, m.id)
    if x is not None and x.deleted:
        return None, (jsonify({'error': 'This message was deleted'}), 400)
    return m, None


def _edit(kind, mid):
    try:
        user = current_user()
        m, bad = _own_message(kind, mid, user)
        if bad:
            return bad
        text = ((request.get_json() or {}).get('message') or '').strip()
        if not text and not (m.is_attachment or m.attachment_name):
            return jsonify({'error': 'The message cannot be empty'}), 400
        m.message = text
        x = _extra(kind, m.id, create=True)
        x.edited_at = datetime.utcnow()
        _changed(kind, m)
        db.session.commit()
        return jsonify(_one(kind, m)), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error editing message: {str(e)}")
        return jsonify({'error': str(e)}), 500


def _delete(kind, mid):
    try:
        user = current_user()
        m, bad = _own_message(kind, mid, user)
        if bad:
            return bad
        m.message = ''
        m.attachment_data = None
        m.attachment_name = None
        m.attachment_type = None
        m.attachment_size = None
        m.is_attachment = False
        x = _extra(kind, m.id, create=True)
        x.deleted = True
        _changed(kind, m)
        db.session.commit()
        return jsonify(_one(kind, m)), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error deleting message: {str(e)}")
        return jsonify({'error': str(e)}), 500


def _one(kind, m):
    if kind == 'dm':
        d = _message_light(m)
    else:
        u = User.query.get(m.sender_id)
        d = _group_msg_light(m, {m.sender_id: _uname(u)} if u else {})
    d['kind'] = kind
    return _add_flags(kind, _decorate(kind, [d]))[0]


@chat_bp.route('/messages/<int:mid>', methods=['PUT'])
@auth_required
def edit_chat_message(mid):
    return _edit('dm', mid)


@chat_bp.route('/messages/<int:mid>', methods=['DELETE'])
@auth_required
def delete_chat_message(mid):
    return _delete('dm', mid)


@chat_bp.route('/groups/messages/<int:mid>', methods=['PUT'])
@auth_required
def edit_group_message(mid):
    return _edit('group', mid)


@chat_bp.route('/groups/messages/<int:mid>', methods=['DELETE'])
@auth_required
def delete_group_message(mid):
    return _delete('group', mid)


def _changes_for(user, since):
    """Edits and deletes after change number `since` in chats this person is part of."""
    last = db.session.query(db.func.max(ChatMessageChange.id)).scalar() or 0
    if since is None or since >= last:
        return last, []
    my_groups = [g for (g,) in db.session.query(ChatGroupMember.group_id).filter(
        ChatGroupMember.user_id == user.id).all()]
    cond = [ChatMessageChange.user_a == user.id, ChatMessageChange.user_b == user.id]
    if my_groups:
        cond.append(ChatMessageChange.group_id.in_(my_groups))
    rows = (ChatMessageChange.query.filter(ChatMessageChange.id > since, or_(*cond))
            .order_by(ChatMessageChange.id.asc()).limit(300).all())
    out, seen = [], set()
    for c in rows:
        if (c.kind, c.message_id) in seen:
            continue
        seen.add((c.kind, c.message_id))
        Model = ChatMessage if c.kind == 'dm' else ChatGroupMessage
        m = Model.query.options(defer(Model.attachment_data)).get(c.message_id)
        if m is not None:
            out.append(_one(c.kind, m))
    return last, out


# =========================================================================================
# DELETE FOR ME, CLEAR CHAT and FORWARD.
# Three more NEW tables (created by the existing db.create_all(); no existing column changes):
#   chat_hidden         messages a person removed "for me" only
#   chat_cleared        a person cleared a whole chat: hide everything up to that message
#   chat_message_flags  marks such as "forwarded"
# =========================================================================================
class ChatHidden(db.Model):
    __tablename__ = 'chat_hidden'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    kind = db.Column(db.String(5), nullable=False)
    message_id = db.Column(db.Integer, nullable=False)


class ChatCleared(db.Model):
    __tablename__ = 'chat_cleared'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    kind = db.Column(db.String(5), nullable=False)
    chat_id = db.Column(db.Integer, nullable=False)          # the other person, or the group
    up_to = db.Column(db.Integer, nullable=False, default=0)
    cleared_at = db.Column(db.DateTime, default=datetime.utcnow)


class ChatMessageFlag(db.Model):
    __tablename__ = 'chat_message_flags'
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(5), nullable=False)
    message_id = db.Column(db.Integer, nullable=False, index=True)
    flag = db.Column(db.String(20), nullable=False)          # 'forwarded'


FORWARD_MAX_MESSAGES = 30
FORWARD_MAX_CHATS = 30


def _hidden_set(user_id, kind):
    try:
        return {h for (h,) in db.session.query(ChatHidden.message_id).filter(
            ChatHidden.user_id == user_id, ChatHidden.kind == kind).all()}
    except Exception as e:
        print(f"⚠️ Could not read hidden messages: {e}")
        return set()


def _cleared_up_to(user_id, kind, chat_id):
    try:
        c = ChatCleared.query.filter_by(user_id=user_id, kind=kind, chat_id=chat_id).first()
        return c.up_to if c else 0
    except Exception as e:
        print(f"⚠️ Could not read cleared chats: {e}")
        return 0


def _for_me(items, user_id, kind, chat_id):
    """Leave out messages this person deleted for themselves or cleared away."""
    if not items:
        return items
    up_to = _cleared_up_to(user_id, kind, chat_id)
    hidden = _hidden_set(user_id, kind)
    return [d for d in items if d.get('id', 0) > up_to and d.get('id') not in hidden]


def _add_flags(kind, items):
    ids = [d['id'] for d in items if d.get('id')]
    if not ids:
        return items
    try:
        fwd = {f for (f,) in db.session.query(ChatMessageFlag.message_id).filter(
            ChatMessageFlag.kind == kind, ChatMessageFlag.message_id.in_(ids),
            ChatMessageFlag.flag == 'forwarded').all()}
    except Exception as e:
        print(f"⚠️ Could not read message flags: {e}")
        fwd = set()
    for d in items:
        d['forwarded'] = d.get('id') in fwd
    return items


def _can_see(kind, m, user):
    if m is None:
        return False
    if kind == 'dm':
        return user.id in (m.sender_id, m.receiver_id)
    return (not m.system) and _member(m.group_id, user.id) is not None


@chat_bp.route('/hide', methods=['POST'])
@auth_required
def hide_messages():
    """Delete for me: { kind: 'dm' | 'group', ids: [message ids] }"""
    try:
        user = current_user()
        data = request.get_json() or {}
        kind = data.get('kind') if data.get('kind') in ('dm', 'group') else 'dm'
        Model = ChatMessage if kind == 'dm' else ChatGroupMessage
        ids = [int(i) for i in (data.get('ids') or []) if str(i).isdigit()][:200]
        already = _hidden_set(user.id, kind)
        done = 0
        for mid in ids:
            m = Model.query.options(defer(Model.attachment_data)).get(mid)
            if not _can_see(kind, m, user):
                continue
            if mid not in already:
                db.session.add(ChatHidden(user_id=user.id, kind=kind, message_id=mid))
                already.add(mid)
            if kind == 'dm' and m.receiver_id == user.id and not m.read:
                m.read = True
            done += 1
        db.session.commit()
        return jsonify({'success': True, 'hidden': done}), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error hiding messages: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/clear', methods=['POST'])
@auth_required
def clear_chat():
    """Clear a whole chat for me: { kind: 'dm' | 'group', chat_id: other person's id or group id }"""
    try:
        user = current_user()
        data = request.get_json() or {}
        kind = data.get('kind') if data.get('kind') in ('dm', 'group') else 'dm'
        try:
            chat_id = int(data.get('chat_id'))
        except (TypeError, ValueError):
            return jsonify({'error': 'chat_id is required'}), 400
        if kind == 'dm':
            up_to = db.session.query(db.func.max(ChatMessage.id)).filter(
                ((ChatMessage.sender_id == user.id) & (ChatMessage.receiver_id == chat_id)) |
                ((ChatMessage.sender_id == chat_id) & (ChatMessage.receiver_id == user.id))).scalar() or 0
            ChatMessage.query.filter(ChatMessage.sender_id == chat_id, ChatMessage.receiver_id == user.id,
                                     ChatMessage.read == False).update({'read': True})  # noqa: E712
        else:
            me = _member(chat_id, user.id)
            if not me:
                return jsonify({'error': 'Group not found'}), 404
            up_to = db.session.query(db.func.max(ChatGroupMessage.id)).filter(
                ChatGroupMessage.group_id == chat_id).scalar() or 0
            me.last_read_id = max(me.last_read_id or 0, up_to)
        c = ChatCleared.query.filter_by(user_id=user.id, kind=kind, chat_id=chat_id).first()
        if c is None:
            db.session.add(ChatCleared(user_id=user.id, kind=kind, chat_id=chat_id, up_to=up_to))
        else:
            c.up_to = max(c.up_to or 0, up_to)
            c.cleared_at = datetime.utcnow()
        db.session.commit()
        return jsonify({'success': True, 'up_to': up_to}), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error clearing chat: {str(e)}")
        return jsonify({'error': str(e)}), 500


@chat_bp.route('/forward', methods=['POST'])
@auth_required
def forward_messages():
    """
    Forward messages (text and files) to people and/or groups:
    { messages: [{kind, id}, ...], to_users: [user ids], to_groups: [group ids] }
    Files are copied on the server, so nothing big travels through the apps again.
    """
    try:
        user = current_user()
        data = request.get_json() or {}
        picked = (data.get('messages') or [])[:FORWARD_MAX_MESSAGES]
        to_users = [int(i) for i in (data.get('to_users') or []) if str(i).isdigit() and int(i) != user.id]
        to_groups = [int(i) for i in (data.get('to_groups') or []) if str(i).isdigit()]
        if not picked:
            return jsonify({'error': 'Pick at least one message'}), 400
        if not to_users and not to_groups:
            return jsonify({'error': 'Pick at least one person or group'}), 400
        if len(to_users) + len(to_groups) > FORWARD_MAX_CHATS:
            return jsonify({'error': f'You can forward to at most {FORWARD_MAX_CHATS} chats at once'}), 400

        sources = []
        for p_ in picked:
            kind = p_.get('kind') if isinstance(p_, dict) and p_.get('kind') in ('dm', 'group') else 'dm'
            try:
                mid = int(p_.get('id') if isinstance(p_, dict) else p_)
            except (TypeError, ValueError):
                continue
            Model = ChatMessage if kind == 'dm' else ChatGroupMessage
            m = Model.query.get(mid)
            x = _extra(kind, mid) if m is not None else None
            if _can_see(kind, m, user) and not (x and x.deleted) and (m.message or m.attachment_data):
                sources.append((m.id, kind, m))
        sources.sort(key=lambda s_: (s_[2].timestamp or datetime.utcnow(), s_[0]))
        if not sources:
            return jsonify({'error': 'Those messages cannot be forwarded'}), 400

        users = {u.id: u for u in User.query.filter(User.id.in_(to_users)).all()} if to_users else {}
        groups = [g for g in to_groups if _member(g, user.id)]
        sent = 0
        now = datetime.utcnow()
        for _, kind, m in sources:
            copy = dict(message=m.message or '', attachment_name=m.attachment_name,
                        attachment_type=m.attachment_type, attachment_data=m.attachment_data,
                        attachment_size=m.attachment_size, is_attachment=bool(m.attachment_data))
            for uid in users:
                nm = ChatMessage(sender_id=user.id, receiver_id=uid, timestamp=now, read=False,
                                 room=f"chat_{min(user.id, uid)}_{max(user.id, uid)}", **copy)
                db.session.add(nm)
                db.session.flush()
                db.session.add(ChatMessageFlag(kind='dm', message_id=nm.id, flag='forwarded'))
                sent += 1
            for gid in groups:
                nm = ChatGroupMessage(group_id=gid, sender_id=user.id, timestamp=now, **copy)
                db.session.add(nm)
                db.session.flush()
                db.session.add(ChatMessageFlag(kind='group', message_id=nm.id, flag='forwarded'))
                me = _member(gid, user.id)
                if me:
                    me.last_read_id = nm.id
                sent += 1
        db.session.commit()
        return jsonify({'success': True, 'sent': sent, 'chats': len(users) + len(groups)}), 200
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error forwarding messages: {str(e)}")
        return jsonify({'error': str(e)}), 500


# Kevin, the help assistant in Live Chat (POST /api/chat/assistant) - see kevin.py
from application.chat import kevin  # noqa: E402,F401
