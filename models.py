from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash # <--- Добавили импорт

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True)
    role = db.Column(db.String(50)) # manager, admin
    password_hash = db.Column(db.String(128)) # <--- Новое поле

    # Метод для установки пароля (шифрует)
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    # Метод для проверки пароля
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

# ... Остальные модели (BookingNote, Booking и т.д.) оставляем без изменений ...
class BookingNote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    booking_id = db.Column(db.Integer, db.ForeignKey('booking.id'))
    author = db.Column(db.String(50), default="System")

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    client_name = db.Column(db.String(100))
    client_phone = db.Column(db.String(20))
    tour_type = db.Column(db.String(100))
    status = db.Column(db.String(20), default='new')
    priority = db.Column(db.String(10), default='medium')
    price = db.Column(db.Float, default=0.0)
    cost = db.Column(db.Float, default=0.0)
    tour_date = db.Column(db.DateTime)
    manager_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    manager = db.relationship('User', backref='bookings')
    notes = db.relationship('BookingNote', backref='booking', lazy=True)

class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender = db.Column(db.String(50))
    text = db.Column(db.String(500))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    channel = db.Column(db.String(50))
    
# --- НОВЫЕ МОДЕЛИ ДЛЯ ГРАФИКА ---

class ScheduleItem(db.Model):
    """Одиночная запись в графике (например: 689 Сердюков...)"""
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False)
    category = db.Column(db.String(50)) # line, zrd, office, other
    text = db.Column(db.String(200))    # Сам текст записи

class ScheduleConfirmation(db.Model):
    """Таблица: кто из сотрудников подтвердил, что ознакомился с графиком на конкретную дату"""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    date = db.Column(db.Date, nullable=False)
    
    # Связь, чтобы видеть имя подтвердившего
    user = db.relationship('User', backref='confirmations')
    
    # --- МОДЕЛИ ПРОДАЖ ---

class SalesTarget(db.Model):
    """План продаж на конкретный месяц (например, '2025-02')"""
    id = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.String(7), unique=True) # Формат "YYYY-MM"
    amount = db.Column(db.Float, default=1000000.0) # По умолчанию 1 млн

class SaleRecord(db.Model):
    """Конкретная продажа"""
    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(200)) # Что продали
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Кто продал
    manager_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    manager = db.relationship('User', backref='sales')