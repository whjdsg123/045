import os
import json
from datetime import datetime
from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app, jsonify
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app.models import Item, Match, Claim, Notification, User, AuditLog, db
from app.utils import SimilarityMatcher, search_items, save_uploaded_file, get_location_statistics

main = Blueprint('main', __name__)

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']

def save_file(file, folder):
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S%f')
        ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else 'jpg'
        filename = f"{timestamp}.{ext}"
        filepath = os.path.join(current_app.root_path, 'static', folder, filename)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        file.save(filepath)
        return f"{folder}/{filename}"
    return None

def log_action(action, target_type=None, target_id=None, details=None):
    audit_log = AuditLog(
        user_id=current_user.id if current_user.is_authenticated else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string
    )
    db.session.add(audit_log)

@main.route('/')
def index():
    lost_items = Item.query.filter_by(
        item_category='lost', 
        status='active'
    ).order_by(Item.created_at.desc()).limit(5).all()
    
    found_items = Item.query.filter_by(
        item_category='found', 
        status='active'
    ).order_by(Item.created_at.desc()).limit(5).all()
    
    return render_template('index.html', 
                         lost_items=lost_items, 
                         found_items=found_items,
                         item_types=Item.ITEM_TYPES)

@main.route('/search')
def search():
    keyword = request.args.get('q', '').strip()
    category = request.args.get('category', '')
    item_type = request.args.get('type', '')
    page = request.args.get('page', 1, type=int)
    
    pagination = search_items(
        keyword=keyword,
        category=category,
        item_type=item_type,
        status='active',
        page=page,
        per_page=20
    )
    
    return render_template('search.html',
                         pagination=pagination,
                         keyword=keyword,
                         category=category,
                         item_type=item_type,
                         item_types=Item.ITEM_TYPES)

@main.route('/items/lost')
def lost_items():
    page = request.args.get('page', 1, type=int)
    item_type = request.args.get('type', '')
    
    query = Item.query.filter_by(item_category='lost', status='active')
    
    if item_type and item_type in Item.ITEM_TYPES:
        query = query.filter_by(item_type=item_type)
    
    pagination = query.order_by(Item.created_at.desc()).paginate(page=page, per_page=10)
    return render_template('items/list.html', 
                         pagination=pagination, 
                         title='寻物启事',
                         item_types=Item.ITEM_TYPES,
                         current_type=item_type,
                         category='lost')

@main.route('/items/found')
def found_items():
    page = request.args.get('page', 1, type=int)
    item_type = request.args.get('type', '')
    
    query = Item.query.filter_by(item_category='found', status='active')
    
    if item_type and item_type in Item.ITEM_TYPES:
        query = query.filter_by(item_type=item_type)
    
    pagination = query.order_by(Item.created_at.desc()).paginate(page=page, per_page=10)
    return render_template('items/list.html', 
                         pagination=pagination, 
                         title='失物招领',
                         item_types=Item.ITEM_TYPES,
                         current_type=item_type,
                         category='found')

@main.route('/items/<int:item_id>')
def item_detail(item_id):
    item = Item.query.get_or_404(item_id)
    
    item.view_count = (item.view_count or 0) + 1
    db.session.commit()
    
    matches = Match.query.filter(
        (Match.item_id == item_id) | (Match.matched_item_id == item_id)
    ).order_by(Match.similarity_score.desc()).all()
    
    claims = Claim.query.filter_by(item_id=item_id).order_by(Claim.created_at.desc()).all()
    
    all_images = item.get_all_images()
    
    return render_template('items/detail.html', 
                         item=item, 
                         matches=matches,
                         claims=claims,
                         all_images=all_images)

@main.route('/items/post', methods=['GET', 'POST'])
@login_required
def post_item():
    max_images = current_app.config.get('MAX_IMAGES_PER_ITEM', 5)
    
    if request.method == 'POST':
        item_category = request.form.get('item_category')
        title = request.form.get('title')
        description = request.form.get('description')
        item_type = request.form.get('item_type')
        color = request.form.get('color')
        brand = request.form.get('brand')
        location = request.form.get('location')
        latitude = request.form.get('latitude', type=float)
        longitude = request.form.get('longitude', type=float)
        event_time_str = request.form.get('event_time')
        
        try:
            event_time = datetime.strptime(event_time_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('请选择正确的时间', 'danger')
            return render_template('items/post.html', item_types=Item.ITEM_TYPES, max_images=max_images)
        
        image_path = None
        additional_images = []
        
        if 'image' in request.files:
            file = request.files['image']
            if file.filename:
                image_path = save_file(file, 'uploads')
        
        for i in range(1, max_images):
            field_name = f'additional_image_{i}'
            if field_name in request.files:
                file = request.files[field_name]
                if file.filename:
                    saved_path = save_file(file, 'uploads')
                    if saved_path:
                        additional_images.append(saved_path)
        
        item = Item(
            item_category=item_category,
            title=title,
            description=description,
            item_type=item_type,
            color=color,
            brand=brand,
            location=location,
            latitude=latitude,
            longitude=longitude,
            event_time=event_time,
            image_path=image_path,
            additional_images=additional_images,
            user_id=current_user.id
        )
        
        item.update_search_vector()
        
        if item_category == 'found':
            item.generate_claim_code()
        
        db.session.add(item)
        db.session.commit()
        
        log_action('create_item', 'Item', item.id, f"创建物品：{title}")
        
        matcher = SimilarityMatcher()
        matches = matcher.find_matches_for_item(item)
        
        for match in matches:
            match.notified = True
            db.session.add(match)
        
        db.session.commit()
        
        if matches:
            flash(f'发布成功！已找到 {len(matches)} 个可能的匹配物品', 'success')
        else:
            flash('发布成功！', 'success')
        
        return redirect(url_for('main.item_detail', item_id=item.id))
    
    return render_template('items/post.html', item_types=Item.ITEM_TYPES, max_images=max_images)

@main.route('/items/<int:item_id>/claim', methods=['GET', 'POST'])
@login_required
def claim_item(item_id):
    item = Item.query.get_or_404(item_id)
    
    if item.user_id == current_user.id:
        flash('您不能认领自己发布的物品', 'warning')
        return redirect(url_for('main.item_detail', item_id=item_id))
    
    if item.status != 'active':
        flash('该物品已被认领或已归档', 'warning')
        return redirect(url_for('main.item_detail', item_id=item_id))
    
    existing_claim = Claim.query.filter_by(
        item_id=item_id,
        claimant_id=current_user.id
    ).first()
    
    if existing_claim:
        flash('您已提交过认领申请', 'warning')
        return redirect(url_for('main.item_detail', item_id=item_id))
    
    if request.method == 'POST':
        proof_description = request.form.get('proof_description')
        detail_features = request.form.get('detail_features')
        
        proof_image_path = None
        if 'proof_image' in request.files:
            file = request.files['proof_image']
            if file.filename:
                proof_image_path = save_file(file, 'proofs')
        
        claim = Claim(
            item_id=item_id,
            claimant_id=current_user.id,
            proof_description=proof_description,
            detail_features=detail_features,
            proof_image_path=proof_image_path
        )
        
        db.session.add(claim)
        db.session.commit()
        
        log_action('claim_item', 'Claim', claim.id, f"申请认领物品：{item.title}")
        
        notification = Notification(
            user_id=item.user_id,
            message=f'用户 {current_user.username} 申请认领您发布的\"{item.title}\"',
            item_id=item.id,
            notification_type='claim'
        )
        db.session.add(notification)
        db.session.commit()
        
        flash('认领申请已提交，请等待发布者验证', 'success')
        return redirect(url_for('main.item_detail', item_id=item_id))
    
    return render_template('items/claim.html', item=item)

@main.route('/claims/<int:claim_id>/approve')
@login_required
def approve_claim(claim_id):
    claim = Claim.query.get_or_404(claim_id)
    item = claim.item
    
    if item.user_id != current_user.id:
        flash('您没有权限操作此认领', 'danger')
        return redirect(url_for('main.item_detail', item_id=item.id))
    
    claim.status = 'approved'
    item.status = 'claimed'
    db.session.commit()
    
    log_action('approve_claim', 'Claim', claim.id, f"批准认领：{item.title}")
    
    notification = Notification(
        user_id=claim.claimant_id,
        message=f'您对\"{item.title}\"的认领申请已被批准！领取码：{item.claim_code}',
        item_id=item.id,
        notification_type='claim'
    )
    db.session.add(notification)
    db.session.commit()
    
    flash('已批准认领，领取码已发送给认领人', 'success')
    return redirect(url_for('main.item_detail', item_id=item.id))

@main.route('/claims/<int:claim_id>/reject', methods=['POST'])
@login_required
def reject_claim(claim_id):
    claim = Claim.query.get_or_404(claim_id)
    item = claim.item
    reject_reason = request.form.get('reject_reason', '')
    
    if item.user_id != current_user.id:
        flash('您没有权限操作此认领', 'danger')
        return redirect(url_for('main.item_detail', item_id=item.id))
    
    claim.status = 'rejected'
    claim.reject_reason = reject_reason
    db.session.commit()
    
    log_action('reject_claim', 'Claim', claim.id, f"拒绝认领：{item.title}，原因：{reject_reason}")
    
    notification = Notification(
        user_id=claim.claimant_id,
        message=f'您对\"{item.title}\"的认领申请未通过，请补充更多信息',
        item_id=item.id,
        notification_type='claim'
    )
    db.session.add(notification)
    db.session.commit()
    
    flash('已拒绝认领申请', 'warning')
    return redirect(url_for('main.item_detail', item_id=item.id))

@main.route('/notifications')
@login_required
def notifications():
    page = request.args.get('page', 1, type=int)
    
    pagination = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc()).paginate(page=page, per_page=20)
    
    return render_template('notifications/list.html', pagination=pagination)

@main.route('/notifications/<int:notification_id>/read')
@login_required
def mark_notification_read(notification_id):
    notification = Notification.query.get_or_404(notification_id)
    
    if notification.user_id != current_user.id:
        flash('您没有权限操作此通知', 'danger')
        return redirect(url_for('main.notifications'))
    
    notification.read = True
    db.session.commit()
    
    return redirect(url_for('main.item_detail', item_id=notification.item_id) if notification.item_id else url_for('main.notifications'))

@main.route('/notifications/mark-all-read')
@login_required
def mark_all_read():
    Notification.query.filter_by(
        user_id=current_user.id,
        read=False
    ).update({'read': True})
    db.session.commit()
    
    flash('所有通知已标记为已读', 'success')
    return redirect(url_for('main.notifications'))

@main.route('/profile')
@login_required
def profile():
    return render_template('profile.html', user=current_user)

@main.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    if request.method == 'POST':
        email = request.form.get('email')
        phone = request.form.get('phone')
        real_name = request.form.get('real_name')
        student_id = request.form.get('student_id')
        bio = request.form.get('bio')
        
        existing_user = User.query.filter_by(email=email).first()
        if existing_user and existing_user.id != current_user.id:
            flash('邮箱已被使用', 'danger')
            return render_template('profile_edit.html', user=current_user)
        
        current_user.email = email
        current_user.phone = phone
        current_user.real_name = real_name
        current_user.student_id = student_id
        current_user.bio = bio
        
        if 'avatar' in request.files:
            file = request.files['avatar']
            if file.filename:
                avatar_path = save_file(file, 'avatars')
                if avatar_path:
                    current_user.avatar_path = avatar_path
        
        db.session.commit()
        
        log_action('update_item', 'User', current_user.id, "更新个人资料")
        
        flash('资料已更新', 'success')
        return redirect(url_for('main.profile'))
    
    return render_template('profile_edit.html', user=current_user)

@main.route('/profile/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        old_password = request.form.get('old_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        
        if not current_user.check_password(old_password):
            flash('原密码错误', 'danger')
            return render_template('change_password.html')
        
        if new_password != confirm_password:
            flash('两次密码输入不一致', 'danger')
            return render_template('change_password.html')
        
        if len(new_password) < 6:
            flash('密码长度至少6位', 'danger')
            return render_template('change_password.html')
        
        current_user.set_password(new_password)
        db.session.commit()
        
        log_action('update_item', 'User', current_user.id, "修改密码")
        
        flash('密码已修改', 'success')
        return redirect(url_for('main.profile'))
    
    return render_template('change_password.html')

@main.route('/my-items')
@login_required
def my_items():
    my_lost = Item.query.filter_by(
        user_id=current_user.id,
        item_category='lost'
    ).order_by(Item.created_at.desc()).all()
    
    my_found = Item.query.filter_by(
        user_id=current_user.id,
        item_category='found'
    ).order_by(Item.created_at.desc()).all()
    
    my_claims = Claim.query.filter_by(
        claimant_id=current_user.id
    ).order_by(Claim.created_at.desc()).all()
    
    return render_template('items/my_items.html',
                         my_lost=my_lost,
                         my_found=my_found,
                         my_claims=my_claims)

@main.route('/statistics')
def statistics():
    return render_template('statistics.html', item_types=Item.ITEM_TYPES)

@main.route('/api/location-statistics')
def api_location_statistics():
    days = request.args.get('days', 30, type=int)
    category = request.args.get('category', '')
    
    results = get_location_statistics(days=days, category=category if category else None)
    
    data = []
    for r in results:
        data.append({
            'location': r.location,
            'latitude': r.latitude,
            'longitude': r.longitude,
            'category': r.item_category,
            'count': r.count
        })
    
    return jsonify({'success': True, 'data': data})
