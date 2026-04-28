from datetime import datetime
from app import db, login_manager
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
import random
import string
import json

class User(UserMixin, db.Model):
    ROLES = ['user', 'admin']
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256))
    phone = db.Column(db.String(20))
    real_name = db.Column(db.String(64))
    student_id = db.Column(db.String(50))
    avatar_path = db.Column(db.String(256))
    bio = db.Column(db.Text)
    role = db.Column(db.String(20), default='user')
    is_active = db.Column(db.Boolean, default=True)
    last_login = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    items = db.relationship('Item', backref='owner', lazy='dynamic')
    notifications = db.relationship('Notification', backref='recipient', lazy='dynamic')
    claims = db.relationship('Claim', backref='claimant_user', lazy='dynamic')
    audit_logs = db.relationship('AuditLog', backref='operator', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def is_admin(self):
        return self.role == 'admin'

class Item(db.Model):
    ITEM_TYPES = [
        '电子产品', '书籍', '证件', '钥匙', '钱包',
        '衣物', '配饰', '运动器材', '学习用品', '其他'
    ]
    
    STATUS_TYPES = ['active', 'claimed', 'archived', 'deleted']
    
    id = db.Column(db.Integer, primary_key=True)
    item_type = db.Column(db.String(50), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    color = db.Column(db.String(50))
    brand = db.Column(db.String(100))
    item_category = db.Column(db.String(20), nullable=False)
    location = db.Column(db.String(200), nullable=False)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    event_time = db.Column(db.DateTime, nullable=False)
    image_path = db.Column(db.String(256))
    _additional_images = db.Column('additional_images', db.Text)
    status = db.Column(db.String(20), default='active')
    claim_code = db.Column(db.String(10), unique=True)
    claim_code_used = db.Column(db.Boolean, default=False)
    view_count = db.Column(db.Integer, default=0)
    search_vector = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    archived_at = db.Column(db.DateTime)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    
    matches = db.relationship('Match', foreign_keys='Match.item_id', backref='item', lazy='dynamic')
    claims = db.relationship('Claim', backref='item', lazy='dynamic')
    
    @property
    def additional_images(self):
        if self._additional_images:
            return json.loads(self._additional_images)
        return []
    
    @additional_images.setter
    def additional_images(self, value):
        self._additional_images = json.dumps(value) if value else None
    
    def generate_claim_code(self):
        if self.item_category == 'found' and not self.claim_code:
            self.claim_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
        return self.claim_code
    
    def update_search_vector(self):
        search_fields = [
            self.title,
            self.description,
            self.item_type,
            self.color or '',
            self.brand or '',
            self.location
        ]
        self.search_vector = ' '.join(filter(None, search_fields))
    
    def get_all_images(self):
        images = []
        if self.image_path:
            images.append(self.image_path)
        images.extend(self.additional_images)
        return images

class Match(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    matched_item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    similarity_score = db.Column(db.Float, nullable=False)
    notified = db.Column(db.Boolean, default=False)
    email_sent = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    matched_item = db.relationship('Item', foreign_keys=[matched_item_id])

class Claim(db.Model):
    STATUS_TYPES = ['pending', 'approved', 'rejected', 'completed']
    
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    claimant_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    proof_description = db.Column(db.Text)
    proof_image_path = db.Column(db.String(256))
    detail_features = db.Column(db.Text)
    status = db.Column(db.String(20), default='pending')
    reject_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = db.Column(db.DateTime)
    
    claimant = db.relationship('User', foreign_keys=[claimant_id])

class Notification(db.Model):
    TYPE_CHOICES = ['match', 'claim', 'system', 'admin']
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(20), default='system')
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'))
    read = db.Column(db.Boolean, default=False)
    email_sent = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    item = db.relationship('Item', foreign_keys=[item_id])

class AuditLog(db.Model):
    ACTION_CHOICES = [
        'create_item', 'update_item', 'delete_item', 'claim_item',
        'approve_claim', 'reject_claim', 'archive_item', 'verify_code',
        'ban_user', 'unban_user', 'update_config'
    ]
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    action = db.Column(db.String(50), nullable=False)
    target_type = db.Column(db.String(50))
    target_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(50))
    user_agent = db.Column(db.String(256))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ClaimCodeVerification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    claim_id = db.Column(db.Integer, db.ForeignKey('claim.id'))
    claimant_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    claim_code = db.Column(db.String(10), nullable=False)
    verified = db.Column(db.Boolean, default=False)
    verified_at = db.Column(db.DateTime)
    verifier_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    item = db.relationship('Item', foreign_keys=[item_id])
    claim = db.relationship('Claim', foreign_keys=[claim_id])
    claimant = db.relationship('User', foreign_keys=[claimant_id])
    verifier = db.relationship('User', foreign_keys=[verifier_id])

class SystemConfig(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text)
    description = db.Column(db.String(256))
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))
