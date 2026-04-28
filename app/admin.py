from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify, abort
from flask_login import login_required, current_user
from app import db
from app.models import User, Item, Match, Claim, Notification, AuditLog, SystemConfig, ClaimCodeVerification
from app.utils import get_config_value, send_claim_notification

admin = Blueprint('admin', __name__)

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.url))
        if not current_user.is_admin():
            abort(403)
        return f(*args, **kwargs)
    return decorated_function

def log_admin_action(action, target_type=None, target_id=None, details=None):
    audit_log = AuditLog(
        user_id=current_user.id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string
    )
    db.session.add(audit_log)
    db.session.commit()

@admin.route('/')
@login_required
@admin_required
def index():
    user_count = User.query.count()
    item_count = Item.query.filter_by(status='active').count()
    lost_count = Item.query.filter_by(item_category='lost', status='active').count()
    found_count = Item.query.filter_by(item_category='found', status='active').count()
    claim_count = Claim.query.filter_by(status='pending').count()
    match_count = Match.query.count()
    
    recent_items = Item.query.order_by(Item.created_at.desc()).limit(10).all()
    recent_users = User.query.order_by(User.created_at.desc()).limit(10).all()
    
    return render_template('admin/index.html',
                         user_count=user_count,
                         item_count=item_count,
                         lost_count=lost_count,
                         found_count=found_count,
                         claim_count=claim_count,
                         match_count=match_count,
                         recent_items=recent_items,
                         recent_users=recent_users)

@admin.route('/users')
@login_required
@admin_required
def users():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    role = request.args.get('role', '')
    
    query = User.query
    
    if search:
        query = query.filter(
            db.or_(
                User.username.contains(search),
                User.email.contains(search),
                User.real_name.contains(search)
            )
        )
    
    if role:
        query = query.filter_by(role=role)
    
    pagination = query.order_by(User.created_at.desc()).paginate(page=page, per_page=20)
    
    return render_template('admin/users.html',
                         pagination=pagination,
                         search=search,
                         role=role)

@admin.route('/users/<int:user_id>/toggle-status', methods=['POST'])
@login_required
@admin_required
def toggle_user_status(user_id):
    user = User.query.get_or_404(user_id)
    
    if user.is_admin():
        flash('不能禁用管理员账户', 'danger')
        return redirect(url_for('admin.users'))
    
    user.is_active = not user.is_active
    db.session.commit()
    
    status = '启用' if user.is_active else '禁用'
    log_admin_action(
        action='ban_user' if not user.is_active else 'unban_user',
        target_type='User',
        target_id=user.id,
        details=f"{status}用户：{user.username}"
    )
    
    flash(f'用户 {user.username} 已{status}', 'success')
    return redirect(url_for('admin.users'))

@admin.route('/users/<int:user_id>/toggle-role', methods=['POST'])
@login_required
@admin_required
def toggle_user_role(user_id):
    user = User.query.get_or_404(user_id)
    
    if user.id == current_user.id:
        flash('不能修改自己的角色', 'danger')
        return redirect(url_for('admin.users'))
    
    user.role = 'admin' if user.role == 'user' else 'user'
    db.session.commit()
    
    role_name = '管理员' if user.role == 'admin' else '普通用户'
    log_admin_action(
        action='update_config',
        target_type='User',
        target_id=user.id,
        details=f"修改用户 {user.username} 角色为 {role_name}"
    )
    
    flash(f'用户 {user.username} 角色已修改为 {role_name}', 'success')
    return redirect(url_for('admin.users'))

@admin.route('/items')
@login_required
@admin_required
def items():
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    category = request.args.get('category', '')
    search = request.args.get('search', '')
    
    query = Item.query
    
    if search:
        query = query.filter(
            db.or_(
                Item.title.contains(search),
                Item.description.contains(search),
                Item.location.contains(search)
            )
        )
    
    if status:
        query = query.filter_by(status=status)
    
    if category:
        query = query.filter_by(item_category=category)
    
    pagination = query.order_by(Item.created_at.desc()).paginate(page=page, per_page=20)
    
    return render_template('admin/items.html',
                         pagination=pagination,
                         status=status,
                         category=category,
                         search=search)

@admin.route('/items/<int:item_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_item(item_id):
    item = Item.query.get_or_404(item_id)
    
    log_admin_action(
        action='delete_item',
        target_type='Item',
        target_id=item.id,
        details=f"删除物品：{item.title}"
    )
    
    item.status = 'deleted'
    db.session.commit()
    
    flash('物品已删除', 'success')
    return redirect(url_for('admin.items'))

@admin.route('/items/<int:item_id>/restore', methods=['POST'])
@login_required
@admin_required
def restore_item(item_id):
    item = Item.query.get_or_404(item_id)
    
    item.status = 'active'
    db.session.commit()
    
    log_admin_action(
        action='update_item',
        target_type='Item',
        target_id=item.id,
        details=f"恢复物品：{item.title}"
    )
    
    flash('物品已恢复', 'success')
    return redirect(url_for('admin.items'))

@admin.route('/claims')
@login_required
@admin_required
def claims():
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    
    query = Claim.query
    
    if status:
        query = query.filter_by(status=status)
    
    pagination = query.order_by(Claim.created_at.desc()).paginate(page=page, per_page=20)
    
    return render_template('admin/claims.html',
                         pagination=pagination,
                         status=status)

@admin.route('/config')
@login_required
@admin_required
def config():
    configs = SystemConfig.query.order_by(SystemConfig.key).all()
    return render_template('admin/config.html', configs=configs)

@admin.route('/config/update', methods=['POST'])
@login_required
@admin_required
def update_config():
    config_key = request.form.get('key')
    config_value = request.form.get('value')
    
    config = SystemConfig.query.filter_by(key=config_key).first()
    if config:
        old_value = config.value
        config.value = config_value
        db.session.commit()
        
        log_admin_action(
            action='update_config',
            target_type='SystemConfig',
            target_id=config.id,
            details=f"修改配置 {config_key}：{old_value} -> {config_value}"
        )
        
        flash('配置已更新', 'success')
    
    return redirect(url_for('admin.config'))

@admin.route('/audit-logs')
@login_required
@admin_required
def audit_logs():
    page = request.args.get('page', 1, type=int)
    action = request.args.get('action', '')
    user_id = request.args.get('user_id', 0, type=int)
    
    query = AuditLog.query
    
    if action:
        query = query.filter_by(action=action)
    
    if user_id > 0:
        query = query.filter_by(user_id=user_id)
    
    pagination = query.order_by(AuditLog.created_at.desc()).paginate(page=page, per_page=30)
    
    return render_template('admin/audit_logs.html',
                         pagination=pagination,
                         action=action,
                         user_id=user_id)

@admin.route('/verify-claim-code', methods=['GET', 'POST'])
@login_required
@admin_required
def verify_claim_code():
    if request.method == 'POST':
        claim_code = request.form.get('claim_code', '').strip().upper()
        
        item = Item.query.filter_by(claim_code=claim_code).first()
        
        if not item:
            flash('领取码无效，请检查后重试', 'danger')
            return render_template('admin/verify_code.html')
        
        if item.claim_code_used:
            flash('此领取码已被使用', 'warning')
            return render_template('admin/verify_code.html', item=item, already_used=True)
        
        approved_claim = Claim.query.filter_by(
            item_id=item.id,
            status='approved'
        ).first()
        
        return render_template('admin/verify_code.html',
                             item=item,
                             claim=approved_claim,
                             valid=True)
    
    return render_template('admin/verify_code.html')

@admin.route('/verify-claim-code/<int:item_id>/confirm', methods=['POST'])
@login_required
@admin_required
def confirm_claim_code(item_id):
    item = Item.query.get_or_404(item_id)
    
    if item.claim_code_used:
        flash('此领取码已被使用', 'warning')
        return redirect(url_for('admin.verify_claim_code'))
    
    claim = Claim.query.filter_by(
        item_id=item.id,
        status='approved'
    ).first()
    
    if claim:
        item.claim_code_used = True
        claim.status = 'completed'
        claim.completed_at = datetime.utcnow()
        
        verification = ClaimCodeVerification(
            item_id=item.id,
            claim_id=claim.id,
            claimant_id=claim.claimant_id,
            claim_code=item.claim_code,
            verified=True,
            verified_at=datetime.utcnow(),
            verifier_id=current_user.id
        )
        db.session.add(verification)
        
        log_admin_action(
            action='verify_code',
            target_type='Item',
            target_id=item.id,
            details=f"验证并使用领取码：{item.claim_code}，物品：{item.title}"
        )
        
        db.session.commit()
        
        flash('领取码验证成功！物品交接已完成', 'success')
    else:
        flash('该物品没有待确认的认领申请', 'warning')
    
    return redirect(url_for('admin.verify_claim_code'))

@admin.route('/api/stats')
@login_required
@admin_required
def api_stats():
    from datetime import datetime, timedelta
    from sqlalchemy import func
    
    days = request.args.get('days', 7, type=int)
    start_date = datetime.utcnow() - timedelta(days=days)
    
    daily_items = db.session.query(
        func.date(Item.created_at).label('date'),
        func.count(Item.id).label('count')
    ).filter(Item.created_at >= start_date).group_by(func.date(Item.created_at)).all()
    
    daily_claims = db.session.query(
        func.date(Claim.created_at).label('date'),
        func.count(Claim.id).label('count')
    ).filter(Claim.created_at >= start_date).group_by(func.date(Claim.created_at)).all()
    
    daily_users = db.session.query(
        func.date(User.created_at).label('date'),
        func.count(User.id).label('count')
    ).filter(User.created_at >= start_date).group_by(func.date(User.created_at)).all()
    
    return jsonify({
        'items': [{'date': str(r.date), 'count': r.count} for r in daily_items],
        'claims': [{'date': str(r.date), 'count': r.count} for r in daily_claims],
        'users': [{'date': str(r.date), 'count': r.count} for r in daily_users]
    })
