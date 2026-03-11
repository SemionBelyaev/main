from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_login import LoginManager, login_user, login_required, logout_user, current_user

from models import (
    db, User, Booking, ChatMessage, BookingNote,
    ScheduleItem, ScheduleConfirmation, SalesTarget, SaleRecord
)

from datetime import datetime, timedelta
import random
import time

app = Flask(__name__)
app.config['SECRET_KEY'] = 'city-sightseeing-secret'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///crm_v2.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True}  # полезно для sqlite в долгоживущих приложениях

db.init_app(app)

# ── Настройка flask-login ────────────────────────────────────────────────
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Пожалуйста, войдите в систему'


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (ValueError, TypeError):
        return None


# ── Глобальные данные для карты и автобусов ─────────────────────────────
MOSCOW_ROUTE = [
    [55.746098, 37.617466],   # ~ Большой театр
    [55.739620, 37.625110],
    [55.755826, 37.617300],   # Красная площадь
    [55.761600, 37.609000],   # Александровский сад
    [55.752023, 37.593310],   # Храм Христа Спасителя
    # добавьте реальные точки маршрута
]

BUS_STATE = {}  # {bus_id: {'pax': int, ...}}


def get_current_position(offset_seconds=0):
    lap_time = 180              # полный круг за 3 минуты (для демо)
    if len(MOSCOW_ROUTE) < 2:
        return MOSCOW_ROUTE[0] if MOSCOW_ROUTE else [55.7558, 37.6173]

    total_segments = len(MOSCOW_ROUTE) - 1
    current_time = time.time() + offset_seconds
    progress = (current_time % lap_time) / lap_time
    segment_idx = int(progress * total_segments)
    segment_progress = (progress * total_segments) - segment_idx

    current_idx = segment_idx % total_segments
    next_idx = (current_idx + 1) % len(MOSCOW_ROUTE)

    lat1, lon1 = MOSCOW_ROUTE[current_idx]
    lat2, lon2 = MOSCOW_ROUTE[next_idx]

    return [
        lat1 + (lat2 - lat1) * segment_progress,
        lon1 + (lon2 - lon1) * segment_progress
    ]


# ── Авторизация ─────────────────────────────────────────────────────────
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('index'))
        flash('Неверный логин или пароль', 'error')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


# ── Основные страницы ───────────────────────────────────────────────────
@app.route('/')
@login_required
def index():
    # Сортировка: сначала high priority, потом по дате
    all_bookings = Booking.query.order_by(
        Booking.priority.desc(), Booking.tour_date.asc()
    ).all()

    bookings_new      = [b for b in all_bookings if b.status == 'new']
    bookings_conf     = [b for b in all_bookings if b.status in ('confirmed', 'in_progress')]
    bookings_paid     = [b for b in all_bookings if b.status == 'paid']
    bookings_completed = [b for b in all_bookings if b.status == 'completed']

    total_income = sum(b.price or 0 for b in all_bookings)
    total_cost   = sum(b.cost  or 0 for b in all_bookings)
    stats = {
        'income': total_income,
        'cost': total_cost,
        'margin': total_income - total_cost - (total_income * 0.15)  # пример комиссии 15%
    }

    last_messages = ChatMessage.query.order_by(ChatMessage.timestamp.desc()).limit(20).all()
    chat_history = last_messages[::-1]  # от старого к новому

    managers = User.query.filter(User.role.in_(['manager', 'admin'])).all()

    return render_template(
        'dashboard.html',
        bookings_new=bookings_new,
        bookings_conf=bookings_conf,
        bookings_paid=bookings_paid,
        bookings_done=bookings_completed,
        stats=stats,
        chat_history=chat_history,
        managers=managers,
        user=current_user
    )


@app.route('/bookings')
@login_required
def bookings_page():
    bookings = Booking.query.order_by(Booking.id.desc()).all()
    return render_template('bookings.html', bookings=bookings, user=current_user)


@app.route('/finance')
@login_required
def finance_page():
    bookings = Booking.query.all()
    income = sum(b.price or 0 for b in bookings)
    expenses = sum(b.cost or 0 for b in bookings)
    return render_template('finance.html', income=income, expenses=expenses, user=current_user)


@app.route('/settings')
@login_required
def settings_page():
    return render_template('settings.html', user=current_user)


# ── Карта и положение автобусов ─────────────────────────────────────────
@app.route('/map')
@login_required
def map_page():
    return render_template('map.html')


@app.route('/api/bus_locations')
@login_required
def get_bus_locations():
    fleet_config = [
        {'id': 101, 'name': 'Red Bus #1',  'driver': 'Андрей',  'steward': 'Павел',  'offset': 0,   'status': 'active'},
        {'id': 102, 'name': 'Green Bus #2','driver': 'Сергей',  'steward': 'Анна',   'offset': 40,  'status': 'active'},
        {'id': 104, 'name': 'Red Bus #4',  'driver': 'Дмитрий', 'steward': 'Ольга',  'offset': 80,  'status': 'active'},
        {'id': 105, 'name': 'Red Bus #5',  'driver': 'Алексей', 'steward': 'Мария',  'offset': 120, 'status': 'active'},
        {'id': 106, 'name': 'Blue Bus #6', 'driver': 'Иван',    'steward': '-',      'offset': 160, 'status': 'active'},
        {'id': 103, 'name': 'Reserve #3',  'driver': 'Михаил',  'steward': '-',      'offset': 0,   'status': 'parked'},
    ]

    result = []
    for bus in fleet_config:
        bus_id = bus['id']
        if bus_id not in BUS_STATE:
            BUS_STATE[bus_id] = {'pax': random.randint(10, 45)}

        # небольшая симуляция изменения кол-ва пассажиров
        if bus['status'] == 'active' and random.random() > 0.65:
            delta = random.choice([-2, -1, 0, 1, 2])
            pax = BUS_STATE[bus_id]['pax'] + delta
            BUS_STATE[bus_id]['pax'] = max(0, min(55, pax))

        bus_data = bus.copy()
        bus_data['coords'] = get_current_position(bus['offset']) if bus['status'] == 'active' else MOSCOW_ROUTE[0]
        bus_data['passengers'] = BUS_STATE[bus_id]['pax']
        result.append(bus_data)

    return jsonify({
        'route': MOSCOW_ROUTE,
        'buses': result
    })


# ── Работа с заявками (Bookings) ────────────────────────────────────────
@app.route('/api/booking/<int:id>/details')
@login_required
def get_booking_details(id):
    booking = db.session.get(Booking, id)
    if not booking:
        return jsonify({'error': 'Not found'}), 404

    notes = [
        {
            'author': n.author,
            'text': n.text,
            'date': n.created_at.strftime('%d.%m %H:%M')
        }
        for n in booking.notes
    ]

    return jsonify({
        'id': booking.id,
        'client': booking.client_name,
        'phone': booking.client_phone,
        'tour': booking.tour_type,
        'price': booking.price,
        'priority': booking.priority,
        'manager_id': booking.manager_id,
        'date': booking.tour_date.strftime('%Y-%m-%d') if booking.tour_date else None,
        'notes': notes
    })


@app.route('/api/booking/update', methods=['POST'])
@login_required
def update_booking():
    data = request.json
    if not data or 'id' not in data:
        return jsonify({'success': False, 'message': 'Нет id'}), 400

    booking = db.session.get(Booking, int(data['id']))
    if not booking:
        return jsonify({'success': False, 'message': 'Заявка не найдена'}), 404

    try:
        if 'client' in data:     booking.client_name = data['client']
        if 'tour' in data:       booking.tour_type   = data['tour']
        if 'priority' in data:   booking.priority    = data['priority']
        if 'price' in data:
            try: booking.price = float(data['price'])
            except: pass
        if 'manager_id' in data:
            booking.manager_id = int(data['manager_id']) if data['manager_id'] else None
        if 'date' in data and data['date']:
            try: booking.tour_date = datetime.strptime(data['date'], '%Y-%m-%d')
            except: pass

        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/booking/add_note', methods=['POST'])
@login_required
def add_note():
    data = request.json
    if not data or not data.get('text') or not data.get('booking_id'):
        return jsonify({'success': False, 'message': 'Недостаточно данных'}), 400

    note = BookingNote(
        text=data['text'],
        booking_id=data['booking_id'],
        author=current_user.username
    )
    db.session.add(note)
    db.session.commit()

    return jsonify({
        'success': True,
        'date': note.created_at.strftime('%d.%m %H:%M'),
        'author': note.author
    })


@app.route('/api/booking/status', methods=['POST'])
@login_required
def update_status():
    data = request.json
    if not data or 'id' not in data or 'status' not in data:
        return jsonify({'success': False, 'message': 'Недостаточно данных'}), 400

    booking = db.session.get(Booking, int(data['id']))
    if not booking:
        return jsonify({'success': False, 'message': 'Заявка не найдена'}), 404

    booking.status = data['status']
    db.session.commit()
    return jsonify({'success': True})


@app.route('/create_quick_booking', methods=['POST'])
@login_required
def create_quick_booking():
    booking = Booking(
        client_name=f'Клиент {random.randint(100,999)}',
        client_phone='+7 (9XX) XXX-XX-XX',
        tour_type='Hop-On Hop-Off',
        status='new',
        priority='medium',
        price=15000,
        cost=5000,
        tour_date=datetime.now() + timedelta(days=2),
        manager_id=current_user.id
    )
    db.session.add(booking)
    db.session.commit()
    return redirect(url_for('index'))


# ── Чат ─────────────────────────────────────────────────────────────────
@app.route('/api/chat/send', methods=['POST'])
@login_required
def send_message():
    data = request.json
    if not data or not data.get('text'):
        return jsonify({'success': False, 'message': 'Текст обязателен'}), 400

    msg = ChatMessage(
        sender=current_user.username,
        text=data['text'],
        channel='general'
    )
    db.session.add(msg)
    db.session.commit()
    return jsonify({'success': True})


# ── График / Расписание ─────────────────────────────────────────────────
@app.route('/schedule')
@login_required
def schedule_page():
    today = datetime.now().date()
    start_of_week = today - timedelta(days=today.weekday())
    week_dates = [start_of_week + timedelta(days=i) for i in range(7)]

    schedule_data = {}
    for date in week_dates:
        events = ScheduleItem.query.filter_by(date=date).order_by(ScheduleItem.id).all()
        confirms = ScheduleConfirmation.query.filter_by(date=date).all()
        confirmed_usernames = {c.user.username for c in confirms}   # set для быстрой проверки

        schedule_data[date] = {
            'events': events,
            'confirmed_names': list(confirmed_usernames),
            'is_read': current_user.username in confirmed_usernames
        }

    return render_template(
        'schedule.html',
        week_dates=week_dates,
        schedule_data=schedule_data,
        today=today,
        user=current_user
    )


@app.route('/api/schedule/add', methods=['POST'])
@login_required
def add_schedule_item():
    if current_user.role not in ('admin', 'manager'):
        return jsonify({'success': False, 'message': 'Нет прав'}), 403

    data = request.json
    if not all(k in data for k in ('date', 'category', 'text')):
        return jsonify({'success': False, 'message': 'Недостаточно данных'}), 400

    try:
        date_obj = datetime.strptime(data['date'], '%Y-%m-%d').date()
        item = ScheduleItem(
            date=date_obj,
            category=data['category'],
            text=data['text']
        )
        db.session.add(item)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400


@app.route('/api/schedule/delete', methods=['POST'])
@login_required
def delete_schedule_item():
    if current_user.role not in ('admin', 'manager'):
        return jsonify({'success': False, 'message': 'Нет прав'}), 403

    data = request.json
    if 'id' not in data:
        return jsonify({'success': False, 'message': 'Нет id'}), 400

    item = db.session.get(ScheduleItem, int(data['id']))
    if not item:
        return jsonify({'success': False, 'message': 'Не найдено'}), 404

    db.session.delete(item)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/schedule/confirm', methods=['POST'])
@login_required
def confirm_schedule():
    data = request.json
    if 'date' not in data:
        return jsonify({'success': False, 'message': 'Нет даты'}), 400

    try:
        date_obj = datetime.strptime(data['date'], '%Y-%m-%d').date()
        exists = ScheduleConfirmation.query.filter_by(
            user_id=current_user.id,
            date=date_obj
        ).first()

        if not exists:
            conf = ScheduleConfirmation(user_id=current_user.id, date=date_obj)
            db.session.add(conf)
            db.session.commit()

        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


# ── Продажи / План-факт ─────────────────────────────────────────────────
@app.route('/sales')
@login_required
def sales_page():
    now = datetime.now()
    current_month = now.strftime('%Y-%m')

    target_obj = SalesTarget.query.filter_by(month=current_month).first()
    if not target_obj:
        target_obj = SalesTarget(month=current_month, amount=1000000.0)
        db.session.add(target_obj)
        db.session.commit()

    target = target_obj.amount

    sales = SaleRecord.query.filter(
        db.func.strftime('%Y-%m', SaleRecord.created_at) == current_month
    ).order_by(SaleRecord.created_at.desc()).all()

    fact = sum(s.amount or 0 for s in sales)
    left = target - fact
    percent = round((fact / target * 100) if target > 0 else 0)

    # Новые переменные для удобства в шаблоне
    plan_achieved = fact >= target
    achieved_text = "План выполнен!" if plan_achieved else "В работе"
    status_class = "success" if plan_achieved else "warning"
    over = fact - target if plan_achieved else 0

    month_name = now.strftime('%B %Y')

    return render_template(
        'sales.html',
        target=target,
        fact=fact,
        left=left,
        percent=percent,
        month=month_name,
        sales=sales,
        user=current_user,
        plan_achieved=plan_achieved,
        achieved_text=achieved_text,
        status_class=status_class,
        over=over
    )


@app.route('/api/sales/add', methods=['POST'])
@login_required
def add_sale():
    data = request.json
    if not all(k in data for k in ('amount', 'description')):
        return jsonify({'success': False, 'message': 'Недостаточно данных'}), 400

    try:
        amount = float(data['amount'])
        if amount <= 0:
            raise ValueError("Сумма должна быть положительной")

        sale = SaleRecord(
            amount=amount,
            description=data['description'],
            manager_id=current_user.id
        )
        db.session.add(sale)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400


@app.route('/api/sales/set_target', methods=['POST'])
@login_required
def set_sales_target():
    if current_user.role != 'admin':
        return jsonify({'success': False, 'message': 'Только администратор'}), 403

    data = request.json
    if 'amount' not in data:
        return jsonify({'success': False, 'message': 'Нет суммы'}), 400

    try:
        current_month = datetime.now().strftime('%Y-%m')
        target = SalesTarget.query.filter_by(month=current_month).first()

        if target:
            target.amount = float(data['amount'])
        else:
            target = SalesTarget(month=current_month, amount=float(data['amount']))
            db.session.add(target)

        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400


# ── Инициализация БД и тестовые данные ──────────────────────────────────
def create_initial_data():
    with app.app_context():
        db.create_all()

        if User.query.count() == 0:
            print("Создаём начальных пользователей...")
            admin = User(username='admin', role='admin')
            admin.set_password('admin123')

            manager = User(username='manager', role='manager')
            manager.set_password('12345')

            db.session.add_all([admin, manager])
            db.session.commit()
            print("Начальные пользователи созданы.")


if __name__ == '__main__':
    create_initial_data()
    app.run(debug=True, host='0.0.0.0', port=5000)