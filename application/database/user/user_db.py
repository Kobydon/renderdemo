# application/database/user/user_db.py
"""
Complete database models with offline-first sync support.

Every syncable model inherits SyncMixin, which adds:
  - sync_id    : UUID, used for matching rows across local/remote (never match on `id`)
  - updated_at : last modification time (used for pull delta queries)
  - is_synced  : False = needs push to remote
  - is_deleted : soft delete flag (so deletes propagate)
  - version    : incremented on every update (conflict detection aid)
"""

from datetime import datetime, timezone
import uuid

from flask_migrate import Migrate
from sqlalchemy import JSON

from application.extensions.extensions import *
from application.settings.setup import app
from application.settings.settings import *


# ============================================================
# SYNC MIXIN
# ============================================================

class SyncMixin:
    """Add to every model that should sync with the remote DB."""

    sync_id = db.Column(
        db.String(36), unique=True, default=lambda: str(uuid.uuid4()), index=True
    )
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        index=True,
    )
    is_synced = db.Column(db.Boolean, default=False, index=True)
    is_deleted = db.Column(db.Boolean, default=False, index=True)
    version = db.Column(db.Integer, default=1)


# ============================================================
# ENGINE + MIGRATE
# ============================================================
# db = SQLAlchemy(app)
# migrate = Migrate(app, db)


# ============================================================
# SYNC META (internal)
# ============================================================
class SyncMeta(db.Model):
    """Small key/value table used by the sync worker to track per-table pull state."""
    __tablename__ = "sync_meta"
    key = db.Column(db.String(200), primary_key=True)
    value = db.Column(db.String(500))


# ============================================================
# CORE USER
# ============================================================
class User(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(255), unique=True)
    firstname = db.Column(db.String(255))
    company_name = db.Column(db.String(1000000))
    lastname = db.Column(db.String(255))
    city = db.Column(db.String(300))
    country = db.Column(db.String(255))
    last_login = db.Column(db.String(255))
    last_logout = db.Column(db.String(255))
    about = db.Column(db.Text)
    phone = db.Column(db.String(20))
    email = db.Column(db.String(255))
    address = db.Column(db.Text)
    hashed_password = db.Column(db.Text)
    roles = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_date = db.Column(db.DateTime)
    gender = db.Column(db.String(50))

    # Relationships
    payment_by = db.relationship('SalaryPayment', foreign_keys='SalaryPayment.created_by_id', lazy=True)
    messaging_by = db.relationship('Messager', foreign_keys='Messager.reciever_id',
                                   backref='messaging_find', lazy=True)
    room_by = db.relationship('RoomType', foreign_keys='RoomType.created_by_id',
                              backref='sender', lazy=True)
    lonie_by = db.relationship('Loan', foreign_keys='Loan.created_by_id',
                               backref='loan', lazy=True)
    rooms_by = db.relationship('Rooms', foreign_keys='Rooms.created_by_id',
                               backref='roomie', lazy=True)
    insurie = db.relationship('Insurance', foreign_keys='Insurance.created_by_id',
                              backref='insurancee', lazy=True)
    ssbugeter = db.relationship('Budget', foreign_keys='Budget.created_by_id',
                                backref='budhetIBud', lazy=True)
    income = db.relationship('Income', foreign_keys='Income.created_by_id',
                             backref='incm', lazy=True)
    expnses = db.relationship('Expenses', foreign_keys='Expenses.created_by_id',
                              backref='expnsss', lazy=True)
    transaction_for = db.relationship('Transaction', foreign_keys='Transaction.created_by_id',
                                      backref='transiee', lazy=True)
    guest_for = db.relationship('Guests', foreign_keys='Guests.created_by_id',
                                backref='guuu', lazy=True)
    booking_by = db.relationship('Booking', foreign_keys='Booking.created_by_id',
                                 backref='bookie', lazy=True)
    card_for = db.relationship('Card', foreign_keys='Card.created_by_id',
                               backref='carding', lazy=True)
    payment_for = db.relationship('Payment', foreign_keys='Payment.created_by_id',
                                  backref='payiee', lazy=True)
    employee_for = db.relationship('Employee', foreign_keys='Employee.created_by_id',
                                   backref='payiee', lazy=True)
    attendance_for = db.relationship('Attendance', foreign_keys='Attendance.created_by_id',
                                     backref='attendie', lazy=True)
    reservation_for = db.relationship('Reservation', foreign_keys='Reservation.created_by_id',
                                      backref='reservie', lazy=True)
    item_for = db.relationship('Item', foreign_keys='Item.created_by_id',
                               backref='itemiie', lazy=True)
    orders = db.relationship('Order', backref='user', lazy=True)
    held_orders = db.relationship('HeldCart', backref='user', lazy=True)

    @property
    def identity(self):
        return self.id

    @property
    def rolenames(self):
        try:
            return self.roles.split(",")
        except Exception:
            return []

    @property
    def password(self):
        return self.hashed_password

    @classmethod
    def lookup(cls, username):
        return cls.query.filter_by(username=username).one_or_none()

    @classmethod
    def identify(cls, id):
        return cls.query.get(id)

    def is_valid(self):
        return self.is_active


# ============================================================
# FINANCE / HR / HOTEL
# ============================================================
class Loan(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255))
    car = db.Column(db.String(255))
    model = db.Column(db.String(255))
    amount = db.Column(db.String(255))
    account_number = db.Column(db.String(255))
    status = db.Column(db.String(100))
    created_date = db.Column(db.DateTime)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Insurance(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255))
    policy_number = db.Column(db.String(255))
    email = db.Column(db.String(255))
    phone = db.Column(db.String(20))
    address = db.Column(db.Text)
    comments = db.Column(db.Text)
    status = db.Column(db.String(100))
    created_date = db.Column(db.DateTime)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Task(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    name = db.Column(db.String(255))


class RoomReport(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    room_number = db.Column(db.String(100))
    room_type = db.Column(db.String(100))
    employee = db.Column(db.String(255))
    status = db.Column(db.String(100))
    type = db.Column(db.String(100))
    description = db.Column(db.Text)
    created_date = db.Column(db.DateTime)


class Card(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255))
    card_type = db.Column(db.String(100))
    card_number = db.Column(db.String(20))
    pin = db.Column(db.String(4))
    expiry_date = db.Column(db.String(7))
    status = db.Column(db.String(50))
    created_date = db.Column(db.DateTime)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Messager(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    info = db.Column(db.Text)
    reciever_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


# ============================================================
# HOTEL
# ============================================================
class RoomType(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_type = db.Column(db.String(255))
    base_occupancy = db.Column(db.String(100))
    extral_bed_price = db.Column(db.String(100))
    kids_occupancy = db.Column(db.String(100))
    base_price = db.Column(db.String(100))
    amenities = db.Column(db.String(1000000))
    description = db.Column(db.Text)
    image_one = db.Column(db.String(1000000))
    image_two = db.Column(db.String(1000000))
    image_three = db.Column(db.String(1000000))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    company_name = db.Column(db.String(1000000))


class Rooms(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_number = db.Column(db.String(100))
    room_type = db.Column(db.String(100))
    floor = db.Column(db.String(50))
    duration = db.Column(db.String(50))
    reserved = db.Column(db.String(50))
    description = db.Column(db.Text)
    image_one = db.Column(db.String(1000000))
    session = db.Column(db.String(50))
    status = db.Column(db.String(50))
    occupied_by = db.Column(db.String(100))
    occupied_state = db.Column(db.String(50))
    assignee = db.Column(db.String(100))
    task = db.Column(db.String(100))
    date_booked = db.Column(db.DateTime)
    company_name = db.Column(db.String(1000000))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Transaction(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255))
    bank_name = db.Column(db.String(255))
    branch_name = db.Column(db.String(255))
    transaction_pin = db.Column(db.String(6))
    debit_account = db.Column(db.String(255))
    amount = db.Column(db.String(100))
    account_number = db.Column(db.String(255))
    status = db.Column(db.String(50))
    type = db.Column(db.String(50))
    created_date = db.Column(db.DateTime)
    company_name = db.Column(db.String(1000000))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Guests(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_number = db.Column(db.String(100))
    company_name = db.Column(db.String(1000000))
    username = db.Column(db.String(255))
    email = db.Column(db.String(255))
    password = db.Column(db.String(255))
    dob = db.Column(db.String(100))
    country = db.Column(db.String(100))
    arrival_date = db.Column(db.String(1000000))
    photo = db.Column(db.String(1000000))
    id_type = db.Column(db.String(50))
    id_upload = db.Column(db.String(1000000))
    id_number = db.Column(db.String(100))
    checkout_date = db.Column(db.String(1000000))
    remark = db.Column(db.String(255))
    work = db.Column(db.String(255))
    city = db.Column(db.String(100))
    gender = db.Column(db.String(10))
    phone = db.Column(db.String(20))
    address = db.Column(db.String(255))
    first_name = db.Column(db.String(255))
    last_name = db.Column(db.String(255))
    region = db.Column(db.String(100))
    has_checkout = db.Column(db.String(10))

    bookingsa = db.relationship('Booking', backref='guest', lazy=True)
    payssan = db.relationship('Payment', backref='payta', lazy=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Booking(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    name = db.Column(db.String(255))
    room_type = db.Column(db.String(100))
    country = db.Column(db.String(100))
    purpose = db.Column(db.String(255))
    departure_date = db.Column(db.String(1000000))
    arrival_date = db.Column(db.String(1000000))
    adult = db.Column(db.String(10))
    children = db.Column(db.String(10))
    guest_id = db.Column(db.Integer, db.ForeignKey('guests.id'))
    has_checkout = db.Column(db.Boolean, default=False)
    room_number = db.Column(db.String(100))
    status = db.Column(db.String(50))
    session = db.Column(db.String(50))
    create_date = db.Column(db.DateTime)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Refund(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    refund_amount = db.Column(db.String(100))
    name = db.Column(db.String(255))
    status = db.Column(db.String(50))
    refund_time = db.Column(db.DateTime)
    payment_id = db.Column(db.String(100))
    reason = db.Column(db.String(255))
    session = db.Column(db.String(50))
    authorized_by = db.Column(db.String(255))


class Wifi(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    code = db.Column(db.String(100))
    state = db.Column(db.String(255))
    duration = db.Column(db.String(255))


class Session(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    open_date = db.Column(db.DateTime)
    close_date = db.Column(db.DateTime)
    status = db.Column(db.String(50))
    open_by = db.Column(db.String(255))
    close_by = db.Column(db.String(255))


# ============================================================
# POS / ORDERS
# ============================================================
class Order(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    items = db.Column(db.String(1000000))
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    total = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    company_name = db.Column(db.String(1000000))
    order_status = db.Column(db.String(1000000), default="Pending")
    waiter = db.Column(db.String(1000000))
    status = db.Column(db.String(20), default="paid")
    session = db.Column(db.String(200))

    order_items = db.relationship(
        'OrderItem', backref='order', lazy=True, cascade="all, delete-orphan"
    )


class Credit(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    items = db.Column(db.String(1000000))
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    total = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    company_name = db.Column(db.String(1000000))
    order_status = db.Column(db.String(1000000), default="Pending")
    waiter = db.Column(db.String(1000000))
    status = db.Column(db.String(20), default="paid")
    session = db.Column(db.String(200))
    customer = db.Column(db.String(200))
    phone = db.Column(db.String(200))


class OrderItem(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey('iteman.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    category = db.Column(db.String(1000000))
    waiter = db.Column(db.String(400))
    status = db.Column(db.String(1000000), default="Pending")
    item_name = db.Column(db.String(1000000))
    company_name = db.Column(db.String(400))
    created_date = db.Column(db.String(400))
    family = db.Column(db.String(1000000))
    table = db.Column(db.String(100))
    session = db.Column(db.String(200))

    item = db.relationship('Iteman', backref=db.backref('order_items', lazy=True))


class HeldCart(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(20000), unique=True, index=True, nullable=True)
    customer_id = db.Column(db.Integer)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    items = db.Column(db.String(2000000))
    total = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    company_name = db.Column(db.String(1000000))
    status = db.Column(db.String(1000000))
    waiter = db.Column(db.String(1000000))
    table = db.Column(db.String(100))
    paid_status = db.Column(db.String(1000000))
    onetime = db.Column(db.String(200))
    contain_food = db.Column(db.String(200))
    contain_drink = db.Column(db.String(200))
    contain_digital_printing = db.Column(db.String(200))
    contain_large_format = db.Column(db.String(200))
    contain_label = db.Column(db.String(200))
    contain_uvdtf = db.Column(db.String(200))
    contain_dtf = db.Column(db.String(200))
    dtf_confirm = db.Column(db.String(200))
    uvdtf_confirm = db.Column(db.String(200))
    digital_printing_confirm = db.Column(db.String(200))
    large_format_confirm = db.Column(db.String(200))
    label_confirm = db.Column(db.String(200))
    working_on_label = db.Column(db.String(200), default='not_started')
    working_on_id_label = db.Column(db.String(200))
    working_on_large_format = db.Column(db.String(200), default='not_started')
    working_on_id_large_format = db.Column(db.String(200))
    working_on_dtf = db.Column(db.String(200), default='not_started')
    working_on_id_dtf = db.Column(db.String(200))
    working_on_digital_printing = db.Column(db.String(200), default='not_started')
    working_on_id_digital_printing = db.Column(db.String(200))
    working_on_uv_dtf = db.Column(db.String(200), default='not_started')
    working_on_id_uvdtf = db.Column(db.String(200))
    food_confirm = db.Column(db.String(200))
    drink_confirm = db.Column(db.String(200))
    food_confirm_at = db.Column(db.String(200))
    drink_confirm_at = db.Column(db.String(200))
    note = db.Column(db.String(1000000))
    customer = db.Column(db.String(200))
    delivery_status = db.Column(db.String(50), default='pending')
    delivered_by = db.Column(db.String(200))
    delivery_contact = db.Column(db.String(100))
    delivery_address = db.Column(db.String(500))
    delivery_note = db.Column(db.String(500))
    delivery_date = db.Column(db.DateTime)
    working_on = db.Column(db.String(200), default='not_started')
    working_on_id = db.Column(db.String(200))
    confirmed_by = db.Column(db.String(200))
    balance = db.Column(db.String(100))
    session = db.Column(db.String(200))
    payment_method = db.Column(db.String(200))


# ============================================================
# CHAT  (no SyncMixin — ephemeral, handled by Socket.IO)
# ============================================================
class ChatMessage(db.Model):
    __tablename__ = 'chat_messages'

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.Text, nullable=True)
    room = db.Column(db.String(100))
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    read = db.Column(db.Boolean, default=False)

    attachment_name = db.Column(db.String(500), nullable=True)
    attachment_type = db.Column(db.String(100), nullable=True)
    attachment_data = db.Column(db.Text, nullable=True)   # base64
    attachment_size = db.Column(db.Integer, nullable=True)
    is_attachment = db.Column(db.Boolean, default=False)

    sender = db.relationship('User', foreign_keys=[sender_id], backref='sent_messages')
    receiver = db.relationship('User', foreign_keys=[receiver_id], backref='received_messages')

    def to_dict(self):
        return {
            'id': self.id,
            'sender_id': self.sender_id,
            'receiver_id': self.receiver_id,
            'message': self.message or '',
            'room': self.room,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'read': self.read,
            'attachment_name': self.attachment_name,
            'attachment_type': self.attachment_type,
            'attachment_data': self.attachment_data,
            'attachment_size': self.attachment_size,
            'is_attachment': self.is_attachment,
        }


# ============================================================
# PAYMENTS
# ============================================================
class Payment(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    refund_amount = db.Column(db.String(100))
    name = db.Column(db.String(255))
    amount = db.Column(db.String(100))
    method = db.Column(db.String(50))
    room_type = db.Column(db.String(100))
    discount = db.Column(db.String(50))
    payment_date = db.Column(db.String(1000000))
    balance = db.Column(db.String(100))
    booking_id = db.Column(db.String(100))
    checkin_date = db.Column(db.String(1000000))
    children = db.Column(db.String(10))
    adult = db.Column(db.String(10))
    checkout_date = db.Column(db.String(1000000))
    status = db.Column(db.String(50))
    session = db.Column(db.String(50))
    wifi_code = db.Column(db.String(1000000))
    guest_id = db.Column(db.Integer, db.ForeignKey('guests.id'))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class PosPayment(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    name = db.Column(db.String(255))
    amount = db.Column(db.String(100))
    payment_date = db.Column(db.String(1000000))
    attendant = db.Column(db.String(100))
    quantity = db.Column(db.String(100))
    method = db.Column(db.String(100))
    cashier = db.Column(db.String(100))
    customer = db.Column(db.String(400))
    phone = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    session = db.Column(db.String(200))
    category = db.Column(db.String(200))
    cat = db.Column(db.String(200))


class EventPayment(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    amount = db.Column(db.Text)
    date = db.Column(db.Text)
    note = db.Column(db.String(400))
    balance = db.Column(db.String(400))
    customer_name = db.Column(db.Text)
    customer_phone = db.Column(db.String(400))
    start_time = db.Column(db.Text)
    end_time = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    received_by = db.Column(db.String(300))
    status = db.Column(db.String(300))
    created_date = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    session = db.Column(db.String(200))
    method = db.Column(db.String(200))


# ============================================================
# EMPLOYEES / ATTENDANCE / RESERVATIONS / TODOS
# ============================================================
class Item(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    item_name = db.Column(db.String(255))
    item_type = db.Column(db.String(100))
    auth_level = db.Column(db.String(50))
    evaluation_price = db.Column(db.String(100))
    item_number = db.Column(db.String(100))
    description = db.Column(db.Text)
    base_unit = db.Column(db.String(50))
    store_unit = db.Column(db.String(50))
    expire_date = db.Column(db.DateTime)
    sales_price = db.Column(db.String(100))
    recipe = db.Column(db.String(255))
    open_price = db.Column(db.String(100))
    voided = db.Column(db.String(50))
    receiving_store = db.Column(db.String(100))
    open_item = db.Column(db.String(50))
    last_date = db.Column(db.DateTime)
    last_price = db.Column(db.String(100))
    last_quantity = db.Column(db.String(100))
    created_date = db.Column(db.DateTime)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class Employee(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    first_name = db.Column(db.String(400))
    last_name = db.Column(db.String(400))
    email = db.Column(db.String(400))
    session = db.Column(db.String(400))
    position = db.Column(db.String(400))
    dob = db.Column(db.String(400))
    employment_date = db.Column(db.String(400))
    phone = db.Column(db.String(400))
    gender = db.Column(db.String(400))
    id_type = db.Column(db.String(400))
    id_upload = db.Column(db.String(400))
    photo = db.Column(db.Text)
    id_number = db.Column(db.String(400))
    address = db.Column(db.String(400))
    remark = db.Column(db.String(400))
    city = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    payment_by = db.relationship('SalaryPayment', foreign_keys='SalaryPayment.employee_id', lazy=True)

    def __repr__(self):
        return f"<Employee(id={self.id}, name={self.first_name} {self.last_name}, email={self.email})>"


class Attendance(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    name = db.Column(db.String(400))
    attendance = db.Column(db.String(400))
    position = db.Column(db.String(400))
    time_in = db.Column(db.String(400))
    time_out = db.Column(db.String(400))
    created_date = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    def __repr__(self):
        return f"<Attendance(id={self.id}, name={self.name}, attendance={self.attendance})>"


class Reservation(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(400))
    adult = db.Column(db.String(400))
    arrival = db.Column(db.String(400))
    departure = db.Column(db.String(400))
    children = db.Column(db.String(400))
    phone = db.Column(db.String(400))
    email = db.Column(db.String(400))
    purpose = db.Column(db.String(400))
    room_number = db.Column(db.String(400))
    country = db.Column(db.String(400))
    room_type = db.Column(db.String(400))
    price = db.Column(db.String(400))
    created_date = db.Column(db.String(400))
    payment_status = db.Column(db.Text)
    status = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    def __repr__(self):
        return f"<Reservation(id={self.id}, name={self.name}, room_number={self.room_number}, status={self.status})>"


class Todo(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(400))
    description = db.Column(db.String(400))
    position = db.Column(db.String(400))
    created_for = db.Column(db.String(400))
    created_date = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    created_by = db.Column(db.String(400))

    def __repr__(self):
        return f"<Todo(id={self.id}, name={self.name}, created_for={self.created_for})>"


# ============================================================
# FINANCE
# ============================================================
class Expenses(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    amount = db.Column(db.Text)
    date = db.Column(db.Text)
    note = db.Column(db.String(400))
    user = db.Column(db.String(400))
    created_date = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    session = db.Column(db.String(200))
    subcategory = db.Column(db.String(200))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    def __repr__(self):
        return f"<Expenses(id={self.id}, name={self.name}, amount={self.amount}, date={self.date})>"


class SalaryPayment(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employee.id'))
    employee_name = db.Column(db.String(200))
    position = db.Column(db.String(120))
    template_id = db.Column(db.Integer, db.ForeignKey('salary_template.id'))
    gross_salary = db.Column(db.Float)
    total_deductions = db.Column(db.Float)
    net_salary = db.Column(db.Float)
    session = db.Column(db.String(120))
    payment_method = db.Column(db.String(50))
    payment_date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    company_name = db.Column(db.String(1000000))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))


class GOP(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    amount = db.Column(db.Text)
    date = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    note = db.Column(db.String(400))
    user = db.Column(db.String(400))
    created_date = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    def __repr__(self):
        return f"<GOP(id={self.id}, name={self.name}, amount={self.amount}, date={self.date})>"


class Income(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    amount = db.Column(db.Text)
    date = db.Column(db.Text)
    note = db.Column(db.String(400))
    attendant = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    cashier = db.Column(db.String(300))
    created_date = db.Column(db.String(400))
    customer = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    session = db.Column(db.String(200))
    cat = db.Column(db.String(200))
    method = db.Column(db.String(200))
    category = db.Column(db.String(200))
    discount = db.Column(db.String(200))
    phone = db.Column(db.String(200))
    balance = db.Column(db.String(200))

    def __repr__(self):
        return f"<Income(id={self.id}, name={self.name}, amount={self.amount}, date={self.date})>"


class CanceldOrder(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    amount = db.Column(db.Text)
    date = db.Column(db.Text)
    attendant = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))
    session = db.Column(db.String(200))

    def __repr__(self):
        return f"<CanceldOrder(id={self.id}, name={self.name}, amount={self.amount}, date={self.date})>"


class FoodChef(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    food = db.Column(db.Text)
    date = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))
    created_by_id = db.Column(db.String(400))
    session = db.Column(db.String(200))


class Budget(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    amount = db.Column(db.Text)
    type = db.Column(db.Text)
    note = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    def __repr__(self):
        return f"<Budget(id={self.id}, name={self.name}, amount={self.amount}, type={self.type})>"


# ============================================================
# CATALOG (Family, Iteman, Unit, Category, Store, Department, Vendor)
# ============================================================
class Family(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    description = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<Family(id={self.id}, name={self.name}, description={self.description})>"


class Iteman(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    description = db.Column(db.Text)
    created_date = db.Column(db.String(400))
    category = db.Column(db.Text)
    family = db.Column(db.Text)
    price = db.Column(db.String(400))
    whole_price = db.Column(db.String(400))
    unit = db.Column(db.String(400))
    voided = db.Column(db.String(400))
    is_vip = db.Column(db.String(400))
    quantity = db.Column(db.String(1000000))
    cocktail_setup = db.Column(JSON)
    company_name = db.Column(db.String(1000000))

    def __repr__(self):
        return f"<Iteman(id={self.id}, name={self.name}, price={self.price}, voided={self.voided})>"


class Unit(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    description = db.Column(db.Text)
    created_date = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))

    def __repr__(self):
        return f"<Unit(id={self.id}, name={self.name})>"


class Category(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    description = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    def __repr__(self):
        return f"<Category(id={self.id}, name={self.name}, description={self.description})>"


# ============================================================
# STOCK / INVENTORY
# ============================================================
class ReceivedItem(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    quantity = db.Column(db.Text)
    created_date = db.Column(db.String(400))
    batch_number = db.Column(db.String(400))
    expired_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<ReceivedItem(id={self.id}, name={self.name}, quantity={self.quantity})>"


class Customer(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.String(20), unique=True, nullable=False)
    firstname = db.Column(db.Text)
    email = db.Column(db.String(400))
    dob = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    lastname = db.Column(db.Text)
    created_date = db.Column(db.String(400))
    phone = db.Column(db.String(400))
    coupon_value = db.Column(db.String(400))
    coupon_applied = db.Column(db.String(400))
    created_by = db.Column(db.String(400))

    def __init__(self, **kwargs):
        super(Customer, self).__init__(**kwargs)
        if not self.customer_id:
            self.customer_id = self.generate_customer_id()

    @staticmethod
    def generate_customer_id(prefix="AFG"):
        count = Customer.query.count()
        if count > 0:
            customers = Customer.query.with_entities(Customer.customer_id).all()
            numbers = []
            import re
            for c in customers:
                if c.customer_id:
                    match = re.search(r'(\d+)', c.customer_id)
                    if match:
                        numbers.append(int(match.group(1)))
            next_number = max(numbers) + 1 if numbers else count + 1
        else:
            next_number = 1
        return f"{prefix}{next_number:03d}"


class Stock(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    store = db.Column(db.Text)
    quantity = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))
    session = db.Column(db.String(100))

    def __repr__(self):
        return f"<Stock(id={self.id}, name={self.name}, store={self.store}, quantity={self.quantity})>"


class StockUsage(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    store = db.Column(db.Text)
    operation = db.Column(db.String(1000000))
    quantity = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))
    session = db.Column(db.String(100))


class returnRequest(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item = db.Column(db.Text)
    item_id = db.Column(db.Text)
    requested_by = db.Column(db.Text)
    quantity = db.Column(db.Text)
    reason = db.Column(db.Text)
    status = db.Column(db.String(400))
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<ReturnRequest(id={self.id}, item={self.item}, quantity={self.quantity}, status={self.status})>"


class Store(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    category = db.Column(db.Text)
    description = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<Store(id={self.id}, name={self.name}, category={self.category})>"


class StockTransfer(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    department = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    quantity = db.Column(db.Text)
    created_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<StockTransfer(id={self.id}, name={self.name}, quantity={self.quantity})>"


class StockTransferOut(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    department = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    quantity = db.Column(db.Text)
    created_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<StockTransferOut(id={self.id}, name={self.name}, quantity={self.quantity})>"


class Department(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    description = db.Column(db.Text)
    hod = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<Department(id={self.id}, name={self.name}, hod={self.hod})>"


class Vendor(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    phone = db.Column(db.Text)
    address = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    created_date = db.Column(db.String(400))

    def __repr__(self):
        return f"<Vendor(id={self.id}, name={self.name}, phone={self.phone})>"


# ============================================================
# HR / PAYROLL
# ============================================================
class SalaryTemplate(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    position = db.Column(db.String(120))
    company_name = db.Column(db.String(120))
    earnings = db.Column(db.JSON)
    deductions = db.Column(db.JSON)
    payment_link = db.relationship('SalaryPayment', backref='salary_template', lazy=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


# ============================================================
# ACCOUNTING
# ============================================================
class AccountGroup(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    subcategory = db.Column(db.String(400))
    created_date = db.Column(db.String(400))


class Account(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text)
    amount = db.Column(db.Text)
    subcategory = db.Column(db.String(400))
    created_date = db.Column(db.String(400))


# ============================================================
# PROCUREMENT
# ============================================================
class PurchaseRequest(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item = db.Column(db.Text)
    requested_by = db.Column(db.Text)
    created_date = db.Column(db.String(400))
    department = db.Column(db.Text)
    quantity = db.Column(db.Text)
    unit_price = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    total_cost = db.Column(db.Text)
    status = db.Column(db.String(400))
    store = db.Column(db.String(400))
    approved_by = db.Column(db.Text)
    approved_date = db.Column(db.Text)
    cart_id = db.Column(db.Integer, db.ForeignKey('cart.id'))

    def __repr__(self):
        return f"<PurchaseRequest(id={self.id}, item={self.item}, requested_by={self.requested_by}, status={self.status})>"


class PurchaseOrder(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item = db.Column(db.Text)
    company_name = db.Column(db.String(1000000))
    store = db.Column(db.Text)
    created_date = db.Column(db.String(400))
    voided = db.Column(db.String(400))
    quantity = db.Column(db.Text)

    def __repr__(self):
        return f"<PurchaseOrder(id={self.id}, item={self.item}, quantity={self.quantity})>"


class Cart(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    requested_by = db.Column(db.String(255))
    company_name = db.Column(db.String(255))
    created_date = db.Column(db.String(100))
    status = db.Column(db.String(100), default='Pending')

    requests = db.relationship('PurchaseRequest', backref='cart', lazy=True)


# ============================================================
# MESSAGING / SMS
# ============================================================
class BulkMessage(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    subject = db.Column(db.String(500))
    message = db.Column(db.Text)
    message_type = db.Column(db.String(50))
    recipient_type = db.Column(db.String(50))
    recipient_count = db.Column(db.Integer, default=0)
    sent_count = db.Column(db.Integer, default=0)
    failed_count = db.Column(db.Integer, default=0)
    status = db.Column(db.String(50), default='pending')
    scheduled_for = db.Column(db.DateTime, nullable=True)
    sent_at = db.Column(db.DateTime, nullable=True)
    created_by = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    recipients = db.Column(db.Text)

    def __repr__(self):
        return f"<BulkMessage(id={self.id}, subject={self.subject}, type={self.message_type}, status={self.status})>"


class MessageRecipient(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bulk_message_id = db.Column(db.Integer, db.ForeignKey('bulk_message.id'))
    recipient_name = db.Column(db.String(255))
    recipient_phone = db.Column(db.String(50))
    recipient_email = db.Column(db.String(255))
    recipient_role = db.Column(db.String(50))
    message_type = db.Column(db.String(50))
    sent = db.Column(db.Boolean, default=False)
    sent_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(50), default='pending')
    error_message = db.Column(db.Text, nullable=True)

    bulk_message = db.relationship('BulkMessage', backref='recipients_list')

    def __repr__(self):
        return f"<MessageRecipient(id={self.id}, name={self.recipient_name}, sent={self.sent})>"


class Sms(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    message = db.Column(db.String(2000000))
    receiver = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    status = db.Column(db.String(1000000))


class SmsBundle(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    main_size = db.Column(db.String(2000000))
    size = db.Column(db.String(2000000))


class SmsBundleTopUp(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    package_name = db.Column(db.String(200))
    units = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(100))
    reference = db.Column(db.String(200), unique=True)
    status = db.Column(db.String(50), default='pending')
    previous_balance = db.Column(db.Integer, default=0)
    new_balance = db.Column(db.Integer, default=0)
    created_by = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    completed_at = db.Column(db.DateTime, nullable=True)
    note = db.Column(db.Text)

    def to_dict(self):
        return {
            'id': self.id,
            'package_name': self.package_name,
            'units': self.units,
            'amount': self.amount,
            'payment_method': self.payment_method,
            'reference': self.reference,
            'status': self.status,
            'previous_balance': self.previous_balance,
            'new_balance': self.new_balance,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'note': self.note,
        }


class SmsBundleRedeem(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    redeem_code = db.Column(db.String(100), nullable=False)
    units_redeemed = db.Column(db.Integer, nullable=False)
    previous_balance = db.Column(db.Integer, default=0)
    new_balance = db.Column(db.Integer, default=0)
    status = db.Column(db.String(50), default='completed')
    redeemed_by = db.Column(db.String(255))
    redeemed_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    error_message = db.Column(db.Text)

    def to_dict(self):
        return {
            'id': self.id,
            'redeem_code': self.redeem_code,
            'units_redeemed': self.units_redeemed,
            'previous_balance': self.previous_balance,
            'new_balance': self.new_balance,
            'status': self.status,
            'redeemed_by': self.redeemed_by,
            'redeemed_at': self.redeemed_at.isoformat() if self.redeemed_at else None,
            'error_message': self.error_message,
        }


class SmsRedeemVoucher(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    code = db.Column(db.String(100), unique=True, nullable=False)
    units = db.Column(db.Integer, nullable=False)
    is_used = db.Column(db.Boolean, default=False)
    used_by = db.Column(db.String(255))
    used_at = db.Column(db.DateTime, nullable=True)
    created_by = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at = db.Column(db.DateTime, nullable=True)


# ============================================================
# TAX
# ============================================================
class TaxRate(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000))
    name = db.Column(db.String(200), nullable=False)
    short_code = db.Column(db.String(50))
    rate = db.Column(db.Float, nullable=False)
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    is_default = db.Column(db.Boolean, default=False)
    applies_to = db.Column(db.String(50), default='all')
    display_order = db.Column(db.Integer, default=0)
    yeah = db.Column(db.String(255))    
    created_by = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'short_code': self.short_code,
            'rate': self.rate,
            'description': self.description,
            'is_active': self.is_active,
            'is_default': self.is_default,
            'applies_to': self.applies_to,
            'display_order': self.display_order,
            'yeah': self.yeah,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class TaxConfiguration(SyncMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(1000000), unique=True)
    tax_inclusive = db.Column(db.Boolean, default=False)
    rounding_mode = db.Column(db.String(20), default='half_up')
    rounding_places = db.Column(db.Integer, default=2)
    tax_number = db.Column(db.String(100))
    show_tax_on_receipt = db.Column(db.Boolean, default=True)
    updated_by = db.Column(db.String(255))

    def to_dict(self):
        return {
            'id': self.id,
            'tax_inclusive': self.tax_inclusive,
            'rounding_mode': self.rounding_mode,
            'rounding_places': self.rounding_places,
            'tax_number': self.tax_number,
            'show_tax_on_receipt': self.show_tax_on_receipt,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


# ============================================================
# PRINT LOG  (append-only — no SyncMixin needed)
# ============================================================
class PrintJobLog(db.Model):
    __tablename__ = 'print_job_log'

    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(255), index=True)
    computer_name = db.Column(db.String(255), index=True)
    dedup_key = db.Column(db.String(400), unique=True, nullable=False)

    event_record_id = db.Column(db.BigInteger)
    event_time = db.Column(db.DateTime, index=True)
    job_id = db.Column(db.Integer)
    document_name = db.Column(db.Text)
    user_name = db.Column(db.String(255))
    client_machine = db.Column(db.String(255))
    printer_name = db.Column(db.String(255), index=True)
    port = db.Column(db.String(100))
    size_bytes = db.Column(db.BigInteger)
    pages_printed = db.Column(db.Integer)
    received_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'computer_name': self.computer_name,
            'event_time': self.event_time.isoformat() if self.event_time else None,
            'job_id': self.job_id,
            'document_name': self.document_name,
            'user_name': self.user_name,
            'printer_name': self.printer_name,
            'size_bytes': self.size_bytes,
            'pages_printed': self.pages_printed,
        }


# ============================================================
# MODEL REGISTRY — used by the sync worker
# ============================================================
# IMPORTANT: order matters! Parents must appear BEFORE children
# so that FK dependencies are satisfied during push/pull.
SYNC_MODELS = [
    # Users & people
    "User", "Customer", "Employee",

    # Hotel
    "RoomType", "Rooms", "Guests", "Booking", "Reservation",
    "Payment", "Refund", "Wifi", "Session",

    # Catalog
    "Family", "Category", "Unit", "Iteman", "Item",
    "Store", "Department", "Vendor",

    # POS / orders
    "Order", "OrderItem", "HeldCart", "Credit",
    "PosPayment", "EventPayment", "CanceldOrder",

    # HR / payroll
    "Attendance", "SalaryTemplate", "SalaryPayment",

    # Finance
    "Income", "Expenses", "Budget", "GOP", "Account", "AccountGroup",
    "Transaction", "Loan", "Insurance", "Card",

    # Inventory
    "Stock", "StockUsage", "StockTransfer", "StockTransferOut",
    "ReceivedItem", "returnRequest", "PurchaseRequest", "PurchaseOrder", "Cart",

    # Misc
    "Task", "RoomReport", "Messager", "Todo", "FoodChef",

    # SMS / messaging
    "Sms", "SmsBundle", "SmsBundleTopUp", "SmsBundleRedeem", "SmsRedeemVoucher",
    "BulkMessage", "MessageRecipient",

    # Tax
    "TaxRate", "TaxConfiguration",
]

__all__ = [
    "db", "migrate", "SyncMixin", "SyncMeta", "SYNC_MODELS",
    # User
    "User",
    # Hotel
    "RoomType", "Rooms", "Guests", "Booking", "Refund", "Wifi", "Session",
    "Reservation",
    # POS
    "Order", "OrderItem", "HeldCart", "Credit",
    # Payments
    "Payment", "PosPayment", "EventPayment",
    # Chat
    "ChatMessage",
    # HR
    "Employee", "Attendance", "SalaryTemplate", "SalaryPayment",
    # Catalog
    "Family", "Iteman", "Unit", "Category", "Store", "Department", "Vendor",
    "Item",
    # Inventory
    "ReceivedItem", "Customer", "Stock", "StockUsage", "returnRequest",
    "StockTransfer", "StockTransferOut",
    # Finance
    "Expenses", "GOP", "Income", "CanceldOrder", "FoodChef", "Budget",
    "AccountGroup", "Account", "Transaction", "Loan", "Insurance", "Card",
    # Procurement
    "PurchaseRequest", "PurchaseOrder", "Cart",
    # Misc
    "Task", "RoomReport", "Messager", "Todo",
    # Messaging
    "BulkMessage", "MessageRecipient",
    "Sms", "SmsBundle", "SmsBundleTopUp", "SmsBundleRedeem", "SmsRedeemVoucher",
    # Tax
    "TaxRate", "TaxConfiguration",
    # Print
    "PrintJobLog",
]