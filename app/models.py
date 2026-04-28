from datetime import datetime
from app import db, login_manager
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
import random
import string

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256))
    phone = db.Column(db.String(20))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    items = db.relationship('Item', backref='owner', lazy='dynamic')
    notifications = db.relationship('Notification', backref='recipient', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Item(db.Model):
    ITEM_TYPES = [
        '电子产品', '书籍', '证件', '钥匙', '钱包',
        '衣物', '配饰', '运动器材', '学习用品', '其他'
    ]
    
    STATUS_TYPES = ['active', 'claimed', 'archived']
    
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
    status = db.Column(db.String(20), default='active')
    claim_code = db.Column(db.String(10), unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    matches = db.relationship('Match', foreign_keys='Match.item_id', backref='item', lazy='dynamic')
    claims = db.relationship('Claim', backref='item', lazy='dynamic')
    
    def generate_claim_code(self):
        if self.item_category == 'found' and not self.claim_code:
            self.claim_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
        return self.claim_code

class Match(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    matched_item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    similarity_score = db.Column(db.Float, nullable=False)
    notified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    matched_item = db.relationship('Item', foreign_keys=[matched_item_id])

class Claim(db.Model):
    STATUS_TYPES = ['pending', 'approved', 'rejected']
    
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    claimant_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    proof_description = db.Column(db.Text)
    proof_image_path = db.Column(db.String(256))
    detail_features = db.Column(db.Text)
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    claimant = db.relationship('User', foreign_keys=[claimant_id])

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'))
    read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    item = db.relationship('Item', foreign_keys=[item_id])

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))
