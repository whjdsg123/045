from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from flask_login import login_required, current_user
from sqlalchemy import func, desc
from app.models import Item, Match, Notification, db
from app import db

api = Blueprint('api', __name__)

@api.route('/statistics/type-chart')
def type_chart():
    category = request.args.get('category', 'all')
    
    query = db.session.query(
        Item.item_type,
        func.count(Item.id).label('count')
    ).filter(Item.status == 'active')
    
    if category == 'lost':
        query = query.filter(Item.item_category == 'lost')
    elif category == 'found':
        query = query.filter(Item.item_category == 'found')
    
    results = query.group_by(Item.item_type).order_by(desc('count')).all()
    
    data = [{'type': r.item_type, 'count': r.count} for r in results]
    
    return jsonify({'success': True, 'data': data})

@api.route('/statistics/location-chart')
def location_chart():
    category = request.args.get('category', 'all')
    days = request.args.get('days', 30, type=int)
    
    start_date = datetime.utcnow() - timedelta(days=days)
    
    query = db.session.query(
        Item.location,
        func.count(Item.id).label('count')
    ).filter(
        Item.status == 'active',
        Item.created_at >= start_date
    )
    
    if category == 'lost':
        query = query.filter(Item.item_category == 'lost')
    elif category == 'found':
        query = query.filter(Item.item_category == 'found')
    
    results = query.group_by(Item.location).order_by(desc('count')).limit(20).all()
    
    data = [{'location': r.location, 'count': r.count} for r in results]
    
    return jsonify({'success': True, 'data': data})

@api.route('/statistics/trend')
def trend_chart():
    days = request.args.get('days', 30, type=int)
    
    end_date = datetime.utcnow().date()
    start_date = end_date - timedelta(days=days)
    
    lost_results = db.session.query(
        func.date(Item.created_at).label('date'),
        func.count(Item.id).label('count')
    ).filter(
        Item.item_category == 'lost',
        func.date(Item.created_at) >= start_date,
        func.date(Item.created_at) <= end_date
    ).group_by(func.date(Item.created_at)).all()
    
    found_results = db.session.query(
        func.date(Item.created_at).label('date'),
        func.count(Item.id).label('count')
    ).filter(
        Item.item_category == 'found',
        func.date(Item.created_at) >= start_date,
        func.date(Item.created_at) <= end_date
    ).group_by(func.date(Item.created_at)).all()
    
    lost_dict = {r.date.isoformat(): r.count for r in lost_results}
    found_dict = {r.date.isoformat(): r.count for r in found_results}
    
    dates = []
    current = start_date
    while current <= end_date:
        dates.append(current.isoformat())
        current += timedelta(days=1)
    
    lost_data = [lost_dict.get(d, 0) for d in dates]
    found_data = [found_dict.get(d, 0) for d in dates]
    
    return jsonify({
        'success': True,
        'dates': dates,
        'lost': lost_data,
        'found': found_data
    })

@api.route('/notifications/unread-count')
@login_required
def unread_count():
    count = Notification.query.filter_by(
        user_id=current_user.id,
        read=False
    ).count()
    
    return jsonify({'success': True, 'count': count})

@api.route('/items/<int:item_id>/matches')
def item_matches(item_id):
    matches = Match.query.filter(
        (Match.item_id == item_id) | (Match.matched_item_id == item_id)
    ).order_by(Match.similarity_score.desc()).limit(10).all()
    
    data = []
    for match in matches:
        other_item = match.matched_item if match.item_id == item_id else Item.query.get(match.item_id)
        if other_item:
            data.append({
                'id': other_item.id,
                'title': other_item.title,
                'type': other_item.item_type,
                'category': other_item.item_category,
                'location': other_item.location,
                'similarity': round(match.similarity_score * 100, 1),
                'image_path': other_item.image_path
            })
    
    return jsonify({'success': True, 'data': data})

@api.route('/archive/run')
def run_archive():
    from config import Config
    archive_days = Config.ARCHIVE_DAYS
    cutoff_date = datetime.utcnow() - timedelta(days=archive_days)
    
    archived_count = Item.query.filter(
        Item.status == 'active',
        Item.created_at < cutoff_date
    ).update({'status': 'archived'}, synchronize_session=False)
    
    db.session.commit()
    
    return jsonify({
        'success': True,
        'archived_count': archived_count,
        'cutoff_date': cutoff_date.isoformat()
    })
