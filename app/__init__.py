import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_mail import Mail
from flask_apscheduler import APScheduler
from config import Config

db = SQLAlchemy()
mail = Mail()
scheduler = APScheduler()

login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message = '请先登录以访问此页面'

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    db.init_app(app)
    mail.init_app(app)
    login_manager.init_app(app)
    
    with app.app_context():
        from app.models import User, Item, SystemConfig
        db.create_all()
        
        from app.utils import archive_old_items
        if not scheduler.running:
            scheduler.init_app(app)
            scheduler.start()
            
            if not scheduler.get_job('archive_old_items'):
                scheduler.add_job(
                    id='archive_old_items',
                    func=archive_old_items,
                    trigger='cron',
                    hour=2,
                    minute=0,
                    args=[app]
                )
        
        admin_username = app.config.get('ADMIN_USERNAME', 'admin')
        admin = User.query.filter_by(username=admin_username).first()
        if not admin:
            admin = User(
                username=admin_username,
                email=app.config.get('ADMIN_EMAIL', 'admin@example.com'),
                role='admin',
                is_active=True
            )
            admin.set_password(app.config.get('ADMIN_PASSWORD', 'admin123'))
            db.session.add(admin)
            db.session.commit()
        
        default_configs = [
            ('site_name', '校园失物招领系统', '网站名称'),
            ('similarity_threshold', '0.6', '相似度匹配阈值'),
            ('archive_days', '30', '自动归档天数'),
            ('max_images_per_item', '5', '每个物品最多图片数'),
            ('enable_email_notification', 'True', '启用邮件通知'),
            ('require_email_verification', 'False', '要求邮箱验证'),
        ]
        
        for key, value, description in default_configs:
            if not SystemConfig.query.filter_by(key=key).first():
                config = SystemConfig(key=key, value=value, description=description)
                db.session.add(config)
        
        db.session.commit()
    
    from app.auth import auth as auth_blueprint
    app.register_blueprint(auth_blueprint, url_prefix='/auth')
    
    from app.main import main as main_blueprint
    app.register_blueprint(main_blueprint)
    
    from app.api import api as api_blueprint
    app.register_blueprint(api_blueprint, url_prefix='/api')
    
    from app.admin import admin as admin_blueprint
    app.register_blueprint(admin_blueprint, url_prefix='/admin')
    
    return app
