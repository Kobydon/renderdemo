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
        
        result = [_message_light(msg) for msg in messages]
        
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
        db.session.commit()

        data = _message_light(chat_message)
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
        if not to_id or kind not in ('offer', 'answer', 'ice', 'decline', 'end'):
            return jsonify({'error': 'to and a valid kind are required'}), 400
        online = str(to_id) in _online_ids()
        if kind == 'offer' and not online:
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
