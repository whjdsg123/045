import jieba
import re
from datetime import datetime, timedelta
from flask import current_app, url_for
from flask_mail import Message
from werkzeug.utils import secure_filename
from app import db, mail
from app.models import Item, Match, Notification, User, AuditLog, SystemConfig
import os

class SimilarityMatcher:
    def __init__(self):
        self.stop_words = set([
            '的', '了', '是', '在', '我', '有', '和', '就',
            '不', '人', '都', '一', '一个', '上', '也', '很',
            '到', '说', '要', '去', '你', '会', '着', '没有',
            '看', '好', '自己', '这', '那', '他', '她', '它',
            '啊', '吧', '呢', '吗', '呀', '哦', '嗯', '哈'
        ])
    
    def preprocess_text(self, text):
        if not text:
            return ''
        text = re.sub(r'[^\u4e00-\u9fa5a-zA-Z0-9\s]', '', text)
        words = jieba.cut(text)
        filtered_words = [w for w in words if w not in self.stop_words and w.strip()]
        return ' '.join(filtered_words)
    
    def build_item_features(self, item):
        features = []
        if item.title:
            features.append(item.title)
        if item.description:
            features.append(item.description)
        if item.item_type:
            features.append(item.item_type)
        if item.color:
            features.append(item.color)
        if item.brand:
            features.append(item.brand)
        if item.location:
            features.append(item.location)
        return ' '.join(features)
    
    def calculate_similarity(self, item1, item2):
        text1 = self.preprocess_text(self.build_item_features(item1))
        text2 = self.preprocess_text(self.build_item_features(item2))
        
        if not text1.strip() or not text2.strip():
            return 0.0
        
        if item1.item_type != item2.item_type:
            return 0.0
        
        vectorizer = TfidfVectorizer()
        try:
            tfidf_matrix = vectorizer.fit_transform([text1, text2])
            similarity = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:2])[0][0]
            
            if item1.color and item2.color:
                color_sim = 1.0 if item1.color == item2.color else 0.3
                similarity = similarity * 0.7 + color_sim * 0.3
            
            return float(similarity)
        except:
            return 0.0
    
    def find_matches_for_item(self, new_item):
        threshold = get_config_value('similarity_threshold', 0.6)
        matches = []
        
        if new_item.item_category == 'lost':
            candidates = Item.query.filter_by(
                item_category='found',
                status='active'
            ).all()
        else:
            candidates = Item.query.filter_by(
                item_category='lost',
                status='active'
            ).all()
        
        for candidate in candidates:
            if candidate.id == new_item.id:
                continue
            
            existing_match = Match.query.filter(
                ((Match.item_id == new_item.id) & (Match.matched_item_id == candidate.id)) |
                ((Match.item_id == candidate.id) & (Match.matched_item_id == new_item.id))
            ).first()
            
            if existing_match:
                continue
            
            score = self.calculate_similarity(new_item, candidate)
            
            if score >= threshold:
                match = Match(
                    item_id=new_item.id,
                    matched_item_id=candidate.id,
                    similarity_score=score
                )
                matches.append(match)
                
                self._create_notifications(new_item, candidate, score)
        
        return matches
    
    def _create_notifications(self, item1, item2, score):
        message1 = f"发现可能匹配的物品！您发布的\"{item1.title}\"与\"{item2.title}\"的匹配度为{int(score*100)}%。"
        message2 = f"发现可能匹配的物品！您发布的\"{item2.title}\"与\"{item1.title}\"的匹配度为{int(score*100)}%。"
        
        notification1 = Notification(
            user_id=item1.user_id,
            message=message1,
            item_id=item2.id,
            notification_type='match'
        )
        
        notification2 = Notification(
            user_id=item2.user_id,
            message=message2,
            item_id=item1.id,
            notification_type='match'
        )
        
        db.session.add(notification1)
        db.session.add(notification2)

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

def get_config_value(key, default=None):
    config = SystemConfig.query.filter_by(key=key).first()
    if config:
        if config.value.lower() == 'true':
            return True
        elif config.value.lower() == 'false':
            return False
        try:
            return float(config.value)
        except ValueError:
            return config.value
    return default

def send_email_notification(user, subject, html_body, text_body=None):
    if not get_config_value('enable_email_notification', True):
        return False
    
    if not user.email:
        return False
    
    try:
        msg = Message(
            subject=subject,
            recipients=[user.email],
            html=html_body,
            body=text_body
        )
        mail.send(msg)
        return True
    except Exception as e:
        current_app.logger.error(f"邮件发送失败: {str(e)}")
        return False

def send_match_notification(user, matched_item, similarity_score):
    subject = "【校园失物招领】发现可能匹配的物品！"
    
    item_type = "寻物启事" if matched_item.item_category == 'lost' else "失物招领"
    
    html_body = f"""
    <html>
    <body>
        <h3>亲爱的 {user.username}：</h3>
        <p>系统发现了一个可能与您发布的物品匹配的{ item_type }。</p>
        <div style="background-color: #f8f9fa; padding: 15px; border-radius: 5px; margin: 15px 0;">
            <h4>{ matched_item.title }</h4>
            <p><strong>类型：</strong>{ matched_item.item_type }</p>
            <p><strong>地点：</strong>{ matched_item.location }</p>
            <p><strong>匹配度：</strong><span style="color: #28a745; font-weight: bold;">{ int(similarity_score * 100) }%</span></p>
        </div>
        <p>请登录系统查看详情：<a href="{ url_for('main.item_detail', item_id=matched_item.id, _external=True) }">点击查看</a></p>
        <hr>
        <p style="color: #6c757d; font-size: 12px;">此邮件由系统自动发送，请勿回复。</p>
    </body>
    </html>
    """
    
    return send_email_notification(user, subject, html_body)

def send_claim_notification(claimant, item, is_approved, reject_reason=None):
    if is_approved:
        subject = "【校园失物招领】您的认领申请已通过！"
        html_body = f"""
        <html>
        <body>
            <h3>亲爱的 {claimant.username}：</h3>
            <p>恭喜！您对物品 <strong>"{ item.title }"</strong> 的认领申请已通过。</p>
            <div style="background-color: #d4edda; padding: 15px; border-radius: 5px; margin: 15px 0;">
                <h4>领取码：<span style="color: #155724; font-size: 24px; font-weight: bold;">{ item.claim_code }</span></h4>
                <p class="text-muted">请凭此领取码与发布者联系完成交接</p>
            </div>
            <hr>
            <p style="color: #6c757d; font-size: 12px;">此邮件由系统自动发送，请勿回复。</p>
        </body>
        </html>
        """
    else:
        subject = "【校园失物招领】您的认领申请未通过"
        html_body = f"""
        <html>
        <body>
            <h3>亲爱的 {claimant.username}：</h3>
            <p>您对物品 <strong>"{ item.title }"</strong> 的认领申请未通过。</p>
            <div style="background-color: #f8d7da; padding: 15px; border-radius: 5px; margin: 15px 0;">
                <p><strong>拒绝原因：</strong>{ reject_reason or '请补充更多验证信息' }</p>
            </div>
            <p>您可以补充更多信息后重新申请认领。</p>
            <hr>
            <p style="color: #6c757d; font-size: 12px;">此邮件由系统自动发送，请勿回复。</p>
        </body>
        </html>
        """
    
    return send_email_notification(claimant, subject, html_body)

def archive_old_items(app):
    with app.app_context():
        archive_days = get_config_value('archive_days', 30)
        cutoff_date = datetime.utcnow() - timedelta(days=int(archive_days))
        
        items_to_archive = Item.query.filter(
            Item.status == 'active',
            Item.created_at < cutoff_date
        ).all()
        
        archived_count = 0
        for item in items_to_archive:
            item.status = 'archived'
            item.archived_at = datetime.utcnow()
            archived_count += 1
            
            audit_log = AuditLog(
                user_id=None,
                action='archive_item',
                target_type='Item',
                target_id=item.id,
                details=f"系统自动归档物品：{item.title}"
            )
            db.session.add(audit_log)
        
        db.session.commit()
        
        if archived_count > 0:
            app.logger.info(f"自动归档任务完成：已归档 {archived_count} 个物品")

def search_items(keyword, category=None, item_type=None, status='active', page=1, per_page=20):
    if not keyword or not keyword.strip():
        query = Item.query.filter_by(status=status)
    else:
        query = Item.query.filter(
            Item.status == status,
            db.or_(
                Item.title.contains(keyword),
                Item.description.contains(keyword),
                Item.location.contains(keyword),
                Item.color.contains(keyword),
                Item.brand.contains(keyword),
                Item.item_type.contains(keyword),
                Item.search_vector.contains(keyword)
            )
        )
    
    if category and category in ['lost', 'found']:
        query = query.filter_by(item_category=category)
    
    if item_type and item_type in Item.ITEM_TYPES:
        query = query.filter_by(item_type=item_type)
    
    return query.order_by(Item.created_at.desc()).paginate(page=page, per_page=per_page)

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']

def save_uploaded_file(file, folder='uploads'):
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S%f')
        ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else 'jpg'
        new_filename = f"{timestamp}.{ext}"
        
        upload_path = os.path.join(current_app.root_path, 'static', folder)
        os.makedirs(upload_path, exist_ok=True)
        
        filepath = os.path.join(upload_path, new_filename)
        file.save(filepath)
        
        return f"{folder}/{new_filename}"
    return None

def get_location_statistics(days=30, category=None):
    start_date = datetime.utcnow() - timedelta(days=days)
    
    query = db.session.query(
        Item.location,
        Item.latitude,
        Item.longitude,
        Item.item_category,
        func.count(Item.id).label('count')
    ).filter(
        Item.status == 'active',
        Item.created_at >= start_date
    )
    
    if category:
        query = query.filter_by(item_category=category)
    
    results = query.group_by(
        Item.location,
        Item.latitude,
        Item.longitude,
        Item.item_category
    ).order_by(desc('count')).all()
    
    return results

from sqlalchemy import func, desc
