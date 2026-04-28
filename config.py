import os

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'lost-and-found-secret-key-2024'
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///lost_and_found.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = 'static/uploads'
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
    SIMILARITY_THRESHOLD = 0.6
    ARCHIVE_DAYS = 30
