from flask import Flask, render_template, request, redirect, url_for, session
import pandas as pd
import numpy as np
from scipy import stats
import sqlite3
from datetime import datetime
import os

app = Flask(__name__)
app.secret_key = 'predictive_maintenance_2024'

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'history.db')

SMART_COMMENTS = {
    'Pump': {
        'Normal':   {'icon': '✅', 'title': 'Pump operating normally', 'msg': 'All sensor readings are within safe limits. Continue routine monitoring every 48 hours and schedule next inspection according to maintenance plan.'},
        'Warning':  {'icon': '⚠️', 'title': 'Pump showing early warning signs', 'msg': 'Some readings are approaching threshold limits. Inspect seals and bearings, check for minor leaks, and increase monitoring frequency to every 24 hours.'},
        'Critical': {'icon': '🚨', 'title': 'Pump requires immediate attention', 'msg': 'Critical readings detected. Shut down the pump immediately if possible. Inspect impeller, seals, and bearings. Check for blockages or cavitation issues.'},
    },
    'Valve': {
        'Normal':   {'icon': '✅', 'title': 'Valve operating normally', 'msg': 'Valve performance is stable. No anomalies detected. Schedule routine lubrication and inspection as per standard maintenance schedule.'},
        'Warning':  {'icon': '⚠️', 'title': 'Valve showing abnormal readings', 'msg': 'Pressure or vibration levels are elevated. Inspect valve seat and stem for wear. Check for partial blockages or deposits affecting flow.'},
        'Critical': {'icon': '🚨', 'title': 'Valve in critical condition', 'msg': 'Valve readings exceed safe thresholds. Isolate the valve immediately. Inspect for internal leakage, seat damage, or actuator failure.'},
    },
    'Compressor': {
        'Normal':   {'icon': '✅', 'title': 'Compressor running efficiently', 'msg': 'All compression parameters are normal. Ensure lubrication oil levels are maintained and air filters are clean for continued optimal performance.'},
        'Warning':  {'icon': '⚠️', 'title': 'Compressor needs inspection', 'msg': 'Temperature or pressure is approaching limits. Check cooling system, clean heat exchangers, and inspect discharge valves. Reduce load if possible.'},
        'Critical': {'icon': '🚨', 'title': 'Compressor — critical fault detected', 'msg': 'Readings exceed critical thresholds. Stop the compressor immediately. Inspect cooling system, check for refrigerant leaks, and examine piston rings and discharge valves.'},
    },
    'Turbine': {
        'Normal':   {'icon': '✅', 'title': 'Turbine performance is stable', 'msg': 'Turbine operating within design parameters. Maintain current lubrication schedule and monitor blade condition during next planned shutdown.'},
        'Warning':  {'icon': '⚠️', 'title': 'Turbine showing early degradation', 'msg': 'Vibration or temperature trending upward. Inspect blade tips for erosion, check bearing alignment, and verify lubrication oil quality.'},
        'Critical': {'icon': '🚨', 'title': 'Turbine — critical alert', 'msg': 'Critical vibration or heat detected. Initiate emergency shutdown procedure. Inspect rotor blades for damage, check bearing condition, and inspect seals immediately.'},
    },
    'Motor': {
        'Normal':   {'icon': '✅', 'title': 'Motor running within safe limits', 'msg': 'Motor performance is optimal. Verify ventilation is unobstructed and schedule winding insulation test at next maintenance window.'},
        'Warning':  {'icon': '⚠️', 'title': 'Motor showing abnormal behavior', 'msg': 'Temperature or vibration is above normal. Check for overloading, inspect cooling fans, verify alignment with connected equipment, and test insulation resistance.'},
        'Critical': {'icon': '🚨', 'title': 'Motor — critical condition', 'msg': 'Motor readings are critical. Disconnect and de-energize immediately. Inspect windings for overheating damage, check bearing condition, and verify power supply quality.'},
    },
}

# ── Database ──────────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role     TEXT NOT NULL DEFAULT 'user'
        );
        CREATE TABLE IF NOT EXISTS equipment (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            name                TEXT UNIQUE NOT NULL,
            icon                TEXT DEFAULT '⚙',
            description         TEXT,
            temp_threshold      REAL DEFAULT 100,
            pressure_threshold  REAL DEFAULT 20,
            vibration_threshold REAL DEFAULT 5
        );
        CREATE TABLE IF NOT EXISTS analyses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER,
            username    TEXT,
            equipment   TEXT,
            temperature REAL,
            pressure    REAL,
            vibration   REAL,
            status      TEXT,
            timestamp   TEXT
        );
        CREATE TABLE IF NOT EXISTS service_requests (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER,
            username    TEXT,
            equipment   TEXT,
            description TEXT,
            status      TEXT DEFAULT 'Pending',
            created_at  TEXT,
            admin_note  TEXT
        );
    ''')

    # Add missing columns safely
    for col in [
        ('analyses', 'user_id', 'INTEGER'),
        ('analyses', 'username', 'TEXT'),
    ]:
        try:
            conn.execute(f'ALTER TABLE {col[0]} ADD COLUMN {col[1]} {col[2]}')
        except: pass

    # Default users
    for username, password, role in [
        ('admin', '1234', 'admin'),
        ('user',  '5678', 'user'),
        ('Asaad', '2002', 'employee'),
    ]:
        try:
            conn.execute('INSERT INTO users (username, password, role) VALUES (?,?,?)',
                         (username, password, role))
        except: pass

    # Default equipment
    defaults = [
        ('Pump',       '💧', 'Monitors fluid transfer systems for pressure drops, overheating & flow anomalies', 85,  10,  5),
        ('Valve',      '🔩', 'Detects leaks, blockages & abnormal pressure in flow control valves',              75,  15,  3),
        ('Compressor', '🌀', 'Tracks high-pressure gas compression units for vibration & thermal faults',        100, 25,  7),
        ('Turbine',    '⚡', 'Analyzes rotating turbine blades for imbalance, wear & critical heat spikes',      120, 30,  8),
        ('Motor',      '⚙',  'Monitors electric motors for overload, bearing failure & excessive vibration',     90,  8,   6),
    ]
    for eq in defaults:
        try:
            conn.execute('INSERT INTO equipment (name,icon,description,temp_threshold,pressure_threshold,vibration_threshold) VALUES (?,?,?,?,?,?)', eq)
        except: pass

    conn.commit()
    conn.close()

init_db()

# ── Helpers ───────────────────────────────────────────────────────────────────
from functools import wraps

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user' not in session or session.get('role') != 'admin':
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated

def get_equipment_list():
    conn = get_db()
    rows = conn.execute('SELECT * FROM equipment ORDER BY id').fetchall()
    conn.close()
    return rows

def get_thresholds(name):
    conn = get_db()
    row = conn.execute('SELECT * FROM equipment WHERE name=?', (name,)).fetchone()
    conn.close()
    if row:
        return {'temperature': row['temp_threshold'], 'pressure': row['pressure_threshold'], 'vibration': row['vibration_threshold']}
    return {'temperature': 100, 'pressure': 20, 'vibration': 5}

def get_smart_comment(equipment, status):
    if equipment in SMART_COMMENTS:
        return SMART_COMMENTS[equipment][status]
    defaults = {
        'Normal':   {'icon': '✅', 'title': 'Equipment operating normally', 'msg': 'All readings within safe limits. Continue routine monitoring.'},
        'Warning':  {'icon': '⚠️', 'title': 'Equipment needs attention', 'msg': 'Some readings are elevated. Inspect and increase monitoring frequency.'},
        'Critical': {'icon': '🚨', 'title': 'Critical condition detected', 'msg': 'Immediate action required. Shut down and inspect the equipment.'},
    }
    return defaults[status]

def analyze_row(row, limits):
    score = 0
    if row['temperature'] > limits['temperature'] * 0.95: score += 2
    elif row['temperature'] > limits['temperature'] * 0.80: score += 1
    if row['pressure'] > limits['pressure'] * 0.95: score += 2
    elif row['pressure'] > limits['pressure'] * 0.80: score += 1
    if row['vibration'] > limits['vibration'] * 0.95: score += 2
    elif row['vibration'] > limits['vibration'] * 0.80: score += 1
    if score >= 4:   return 'Critical'
    elif score >= 1: return 'Warning'
    return 'Normal'

def get_trend(equipment, current_status, user_id=None):
    conn = get_db()
    if user_id:
        rows = conn.execute('SELECT status FROM analyses WHERE equipment=? AND user_id=? ORDER BY id DESC LIMIT 2', (equipment, user_id)).fetchall()
    else:
        rows = conn.execute('SELECT status FROM analyses WHERE equipment=? ORDER BY id DESC LIMIT 2', (equipment,)).fetchall()
    conn.close()
    if len(rows) < 2: return 'New'
    order = {'Normal': 0, 'Warning': 1, 'Critical': 2}
    diff  = order.get(current_status, 0) - order.get(rows[1]['status'], 0)
    return 'Worsening' if diff > 0 else ('Improving' if diff < 0 else 'Stable')

def get_stats(user_id=None):
    conn = get_db()
    if user_id:
        total    = conn.execute('SELECT COUNT(*) FROM analyses WHERE user_id=?', (user_id,)).fetchone()[0]
        normal   = conn.execute("SELECT COUNT(*) FROM analyses WHERE user_id=? AND status='Normal'",   (user_id,)).fetchone()[0]
        warning  = conn.execute("SELECT COUNT(*) FROM analyses WHERE user_id=? AND status='Warning'",  (user_id,)).fetchone()[0]
        critical = conn.execute("SELECT COUNT(*) FROM analyses WHERE user_id=? AND status='Critical'", (user_id,)).fetchone()[0]
    else:
        total    = conn.execute('SELECT COUNT(*) FROM analyses').fetchone()[0]
        normal   = conn.execute("SELECT COUNT(*) FROM analyses WHERE status='Normal'").fetchone()[0]
        warning  = conn.execute("SELECT COUNT(*) FROM analyses WHERE status='Warning'").fetchone()[0]
        critical = conn.execute("SELECT COUNT(*) FROM analyses WHERE status='Critical'").fetchone()[0]
    conn.close()
    return {'total': total, 'normal': normal, 'warning': warning, 'critical': critical}

# ── Auth ──────────────────────────────────────────────────────────────────────
@app.route('/', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE username=? AND password=?', (username, password)).fetchone()
        conn.close()
        if user:
            session['user']    = user['username']
            session['role']    = user['role']
            session['user_id'] = user['id']
            return redirect(url_for('dashboard'))
        error = 'Invalid username or password'
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ── Dashboard ─────────────────────────────────────────────────────────────────
@app.route('/dashboard')
@login_required
def dashboard():
    equipment_list = get_equipment_list()
    user_id = session.get('user_id')
    stats   = get_stats(user_id)
    conn    = get_db()
    pending = conn.execute("SELECT COUNT(*) FROM service_requests WHERE status='Pending'").fetchone()[0]
    conn.close()
    return render_template('dashboard.html',
        equipment_list=equipment_list,
        stats=stats,
        pending=pending,
        role=session.get('role'))

# ── Analyze ───────────────────────────────────────────────────────────────────
@app.route('/analyze', methods=['POST'])
@login_required
def analyze():
    equipment = request.form.get('equipment', 'Pump')
    limits    = get_thresholds(equipment)
    user_id   = session.get('user_id')
    username  = session.get('user')

    if 'csv_file' in request.files and request.files['csv_file'].filename:
        file = request.files['csv_file']
        df   = pd.read_csv(file)
        df.columns = [c.strip().lower() for c in df.columns]
        df = df.dropna().drop_duplicates()
        for col in ['temperature', 'pressure', 'vibration']:
            df[col] = pd.to_numeric(df[col], errors='coerce')
        df = df.dropna()
    else:
        try:
            temp  = float(request.form.get('temperature', 0))
            press = float(request.form.get('pressure', 0))
            vib   = float(request.form.get('vibration', 0))
        except ValueError:
            return redirect(url_for('dashboard'))
        df = pd.DataFrame([{'temperature': temp, 'pressure': press, 'vibration': vib}])

    results = []
    for _, row in df.iterrows():
        status = analyze_row(row, limits)
        results.append({
            'temperature': round(float(row['temperature']), 2),
            'pressure':    round(float(row['pressure']), 2),
            'vibration':   round(float(row['vibration']), 2),
            'status':      status,
        })

    if any(r['status'] == 'Critical' for r in results): overall = 'Critical'
    elif any(r['status'] == 'Warning' for r in results): overall = 'Warning'
    else: overall = 'Normal'

    conn = get_db()
    conn.execute('INSERT INTO analyses (user_id, username, equipment, temperature, pressure, vibration, status, timestamp) VALUES (?,?,?,?,?,?,?,?)',
                 (user_id, username, equipment,
                  results[0]['temperature'], results[0]['pressure'], results[0]['vibration'],
                  overall, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit()
    conn.close()

    comment   = get_smart_comment(equipment, overall)
    trend     = get_trend(equipment, overall, user_id)
    timestamp = datetime.now().strftime('%B %d, %Y · %I:%M %p')

    conn   = get_db()
    eq_row = conn.execute('SELECT * FROM equipment WHERE name=?', (equipment,)).fetchone()
    conn.close()
    eq_info = {'icon': eq_row['icon'] if eq_row else '⚙', 'desc': eq_row['description'] if eq_row else ''}

    return render_template('results.html',
        equipment=equipment, overall=overall, results=results,
        comment=comment, trend=trend, limits=limits,
        timestamp=timestamp, eq_info=eq_info, role=session.get('role'))

# ── History ───────────────────────────────────────────────────────────────────
@app.route('/history')
@login_required
def history():
    conn    = get_db()
    user_id = session.get('user_id')
    role    = session.get('role')
    if role == 'admin':
        rows = conn.execute('SELECT * FROM analyses ORDER BY id DESC').fetchall()
    else:
        rows = conn.execute('SELECT * FROM analyses WHERE user_id=? ORDER BY id DESC', (user_id,)).fetchall()
    conn.close()
    stats    = get_stats(None if role == 'admin' else user_id)
    eq_list  = get_equipment_list()
    eq_icons = {e['name']: e['icon'] for e in eq_list}
    history_data = [dict(r) | {'icon': eq_icons.get(r['equipment'], '⚙')} for r in rows]
    return render_template('history.html', history=history_data, stats=stats, role=role)

@app.route('/clear_history', methods=['POST'])
@login_required
def clear_history():
    conn = get_db()
    if session.get('role') == 'admin':
        conn.execute('DELETE FROM analyses')
    else:
        conn.execute('DELETE FROM analyses WHERE user_id=?', (session.get('user_id'),))
    conn.commit()
    conn.close()
    return redirect(url_for('history'))

# ── Manage Equipment ──────────────────────────────────────────────────────────
@app.route('/manage_equipment')
@admin_required
def manage_equipment():
    return render_template('manage_equipment.html',
        equipment_list=get_equipment_list(), role=session.get('role'))

@app.route('/add_equipment', methods=['POST'])
@admin_required
def add_equipment():
    try:
        conn = get_db()
        conn.execute('INSERT INTO equipment (name,icon,description,temp_threshold,pressure_threshold,vibration_threshold) VALUES (?,?,?,?,?,?)',
            (request.form.get('name','').strip(),
             request.form.get('icon','⚙').strip(),
             request.form.get('description','').strip(),
             float(request.form.get('temp_threshold',100)),
             float(request.form.get('pressure_threshold',20)),
             float(request.form.get('vibration_threshold',5))))
        conn.commit()
        conn.close()
    except: pass
    return redirect(url_for('manage_equipment'))

@app.route('/edit_equipment/<int:eq_id>', methods=['POST'])
@admin_required
def edit_equipment(eq_id):
    conn = get_db()
    conn.execute('UPDATE equipment SET name=?,icon=?,description=?,temp_threshold=?,pressure_threshold=?,vibration_threshold=? WHERE id=?',
        (request.form.get('name','').strip(),
         request.form.get('icon','⚙').strip(),
         request.form.get('description','').strip(),
         float(request.form.get('temp_threshold',100)),
         float(request.form.get('pressure_threshold',20)),
         float(request.form.get('vibration_threshold',5)),
         eq_id))
    conn.commit()
    conn.close()
    return redirect(url_for('manage_equipment'))

@app.route('/delete_equipment/<int:eq_id>', methods=['POST'])
@admin_required
def delete_equipment(eq_id):
    conn = get_db()
    conn.execute('DELETE FROM equipment WHERE id=?', (eq_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('manage_equipment'))

# ── Reports ───────────────────────────────────────────────────────────────────
@app.route('/reports')
@admin_required
def reports():
    conn  = get_db()
    stats = get_stats()
    eq_stats = conn.execute('''
        SELECT equipment,
               COUNT(*) as total,
               SUM(CASE WHEN status="Normal"   THEN 1 ELSE 0 END) as normal,
               SUM(CASE WHEN status="Warning"  THEN 1 ELSE 0 END) as warning,
               SUM(CASE WHEN status="Critical" THEN 1 ELSE 0 END) as critical,
               AVG(temperature) as avg_temp,
               AVG(pressure)    as avg_press,
               AVG(vibration)   as avg_vib
        FROM analyses GROUP BY equipment ORDER BY total DESC
    ''').fetchall()
    user_stats = conn.execute('''
        SELECT u.username, u.role, COUNT(a.id) as total_analyses
        FROM users u LEFT JOIN analyses a ON u.id=a.user_id
        GROUP BY u.id ORDER BY total_analyses DESC
    ''').fetchall()
    recent = conn.execute('SELECT * FROM analyses ORDER BY id DESC LIMIT 10').fetchall()
    conn.close()
    eq_icons = {e['name']: e['icon'] for e in get_equipment_list()}
    return render_template('reports.html',
        stats=stats,
        eq_stats=[dict(r) for r in eq_stats],
        user_stats=[dict(r) for r in user_stats],
        recent=[dict(r) for r in recent],
        eq_icons=eq_icons,
        role=session.get('role'))

# ── Manage Users ──────────────────────────────────────────────────────────────
@app.route('/manage_users')
@admin_required
def manage_users():
    conn  = get_db()
    users = conn.execute('SELECT * FROM users ORDER BY id').fetchall()
    conn.close()
    return render_template('manage_users.html', users=users, role=session.get('role'))

@app.route('/add_user', methods=['POST'])
@admin_required
def add_user():
    try:
        conn = get_db()
        conn.execute('INSERT INTO users (username,password,role) VALUES (?,?,?)',
            (request.form.get('username','').strip(),
             request.form.get('password','').strip(),
             request.form.get('role','user')))
        conn.commit()
        conn.close()
    except: pass
    return redirect(url_for('manage_users'))

@app.route('/delete_user/<int:user_id>', methods=['POST'])
@admin_required
def delete_user(user_id):
    conn = get_db()
    conn.execute('DELETE FROM users WHERE id=?', (user_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('manage_users'))

# ── Service Requests ──────────────────────────────────────────────────────────
@app.route('/book_service', methods=['GET', 'POST'])
@login_required
def book_service():
    if session.get('role') not in ['employee', 'admin']:
        return redirect(url_for('dashboard'))
    equipment_list = get_equipment_list()
    if request.method == 'POST':
        equipment   = request.form.get('equipment','')
        description = request.form.get('description','').strip()
        if equipment and description:
            conn = get_db()
            conn.execute('INSERT INTO service_requests (user_id,username,equipment,description,status,created_at) VALUES (?,?,?,?,?,?)',
                (session['user_id'], session['user'], equipment, description, 'Pending',
                 datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
            conn.commit()
            conn.close()
            return redirect(url_for('my_bookings'))
    return render_template('book_service.html', equipment_list=equipment_list, role=session.get('role'))

@app.route('/my_bookings')
@login_required
def my_bookings():
    if session.get('role') not in ['employee', 'admin']:
        return redirect(url_for('dashboard'))
    conn     = get_db()
    bookings = conn.execute('SELECT * FROM service_requests WHERE user_id=? ORDER BY id DESC', (session['user_id'],)).fetchall()
    conn.close()
    return render_template('my_bookings.html', bookings=bookings, role=session.get('role'))

@app.route('/service_requests')
@admin_required
def service_requests():
    conn     = get_db()
    requests = conn.execute('SELECT * FROM service_requests ORDER BY id DESC').fetchall()
    conn.close()
    return render_template('service_requests.html', requests=requests, role=session.get('role'))

@app.route('/update_request/<int:req_id>', methods=['POST'])
@admin_required
def update_request(req_id):
    conn = get_db()
    conn.execute('UPDATE service_requests SET status=?,admin_note=? WHERE id=?',
        (request.form.get('status'),
         request.form.get('admin_note','').strip(),
         req_id))
    conn.commit()
    conn.close()
    return redirect(url_for('service_requests'))

if __name__ == '__main__':
    app.run(debug=True)