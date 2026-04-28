import os
from datetime import datetime
from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app.models import Item, Match, Claim, Notification, db
from app.utils import SimilarityMatcher

main = Blueprint('main', __name__)

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']

def save_file(file, folder):
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        filename = f"{timestamp}_{filename}"
        filepath = os.path.join(current_app.root_path, 'static', folder, filename)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        file.save(filepath)
        return f"{folder}/{filename}"
    return None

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
    
    matches = Match.query.filter(
        (Match.item_id == item_id) | (Match.matched_item_id == item_id)
    ).order_by(Match.similarity_score.desc()).all()
    
    claims = Claim.query.filter_by(item_id=item_id).order_by(Claim.created_at.desc()).all()
    
    return render_template('items/detail.html', 
                         item=item, 
                         matches=matches,
                         claims=claims)

@main.route('/items/post', methods=['GET', 'POST'])
@login_required
def post_item():
    if request.method == 'POST':
        item_category = request.form.get('item_category')
        title = request.form.get('title')
        description = request.form.get('description')
        item_type = request.form.get('item_type')
        color = request.form.get('color')
        brand = request.form.get('brand')
        location = request.form.get('location')
        event_time_str = request.form.get('event_time')
        
        try:
            event_time = datetime.strptime(event_time_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('请选择正确的时间', 'danger')
            return render_template('items/post.html', item_types=Item.ITEM_TYPES)
        
        image_path = None
        if 'image' in request.files:
            file = request.files['image']
            if file.filename:
                image_path = save_file(file, 'uploads')
        
        item = Item(
            item_category=item_category,
            title=title,
            description=description,
            item_type=item_type,
            color=color,
            brand=brand,
            location=location,
            event_time=event_time,
            image_path=image_path,
            user_id=current_user.id
        )
        
        if item_category == 'found':
            item.generate_claim_code()
        
        db.session.add(item)
        db.session.commit()
        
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
    
    return render_template('items/post.html', item_types=Item.ITEM_TYPES)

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
        
        notification = Notification(
            user_id=item.user_id,
            message=f'用户 {current_user.username} 申请认领您发布的\"{item.title}\"',
            item_id=item.id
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
    
    notification = Notification(
        user_id=claim.claimant_id,
        message=f'您对\"{item.title}\"的认领申请已被批准！领取码：{item.claim_code}',
        item_id=item.id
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
    
    if item.user_id != current_user.id:
        flash('您没有权限操作此认领', 'danger')
        return redirect(url_for('main.item_detail', item_id=item.id))
    
    claim.status = 'rejected'
    db.session.commit()
    
    notification = Notification(
        user_id=claim.claimant_id,
        message=f'您对\"{item.title}\"的认领申请未通过，请补充更多信息',
        item_id=item.id
    )
    db.session.add(notification)
    db.session.commit()
    
    flash('已拒绝认领申请', 'warning')
    return redirect(url_for('main.item_detail', item_id=item.id))

@main.route('/notifications')
@login_required
def notifications():
    notifications = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc()).all()
    
    return render_template('notifications/list.html', notifications=notifications)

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
