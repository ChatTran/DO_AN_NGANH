from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
import os
from werkzeug.utils import secure_filename
import joblib  # Hoặc import pickle nếu dùng

app = Flask(__name__)
app.secret_key = 'super_secret_key'  # Cho session
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # Giới hạn upload 16MB

# Đảm bảo thư mục uploads tồn tại
if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

# Load mô hình ML (giả định model.pkl dùng joblib; thay bằng pickle nếu cần)
# model = joblib.load('model.pkl')

# Kết nối DB và tạo bảng nếu chưa có
def init_db():
    db_path = os.path.join('database', 'players.db')
    os.makedirs('database', exist_ok=True)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS players (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            age INTEGER,
            position TEXT,
            nationality TEXT,
            club TEXT,
            description TEXT,
            price REAL,
            image_path TEXT,
            is_sold INTEGER DEFAULT 0
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

init_db()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/cau-thu')
def players():
    conn = sqlite3.connect('database/players.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM players WHERE is_sold = 0')
    player_list = cursor.fetchall()
    conn.close()
    return render_template('list.html', players=player_list)

@app.route('/chi-tiet/<int:id>')
def detail(id):
    conn = sqlite3.connect('database/players.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM players WHERE id = ?', (id,))
    player = cursor.fetchone()
    conn.close()
    if player:
        return render_template('detail.html', player=player)
    return "Cầu thủ không tồn tại"

@app.route('/dang-ban', methods=['GET', 'POST'])
def sell():
    if request.method == 'POST':
        name = request.form['name']
        age = request.form['age']
        position = request.form['position']
        nationality = request.form['nationality']
        club = request.form['club']
        description = request.form['description']
        image = request.files['image']

        if image:
            filename = secure_filename(image.filename)
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            image.save(image_path)

            # Tính giá bằng ML (giả định; uncomment khi có model)
            # input_data = [age, position_code, ...]
            # price = model.predict([input_data])[0]
            price = 0  # Tạm thời 0

            conn = sqlite3.connect('database/players.db')
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO players (name, age, position, nationality, club, description, price, image_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (name, age, position, nationality, club, description, price, image_path))
            conn.commit()
            conn.close()

            flash('Đăng bán thành công!')
            return redirect(url_for('players'))

    return render_template('sell.html')

@app.route('/gio-hang', methods=['GET', 'POST'])
def cart():
    if 'cart' not in session:
        session['cart'] = []

    if request.method == 'POST':
        player_id = request.form['player_id']
        session['cart'].append(player_id)
        session.modified = True
        return redirect(url_for('cart'))

    cart_players = []
    total = 0
    conn = sqlite3.connect('database/players.db')
    cursor = conn.cursor()
    for pid in session['cart']:
        cursor.execute('SELECT * FROM players WHERE id = ?', (pid,))
        player = cursor.fetchone()
        if player:
            cart_players.append(player)
            total += player[7]  # price ở cột 7
    conn.close()

    return render_template('cart.html', cart_players=cart_players, total=total)

@app.route('/thanh-toan')
def checkout():
    if 'cart' in session:
        conn = sqlite3.connect('database/players.db')
        cursor = conn.cursor()
        for pid in session['cart']:
            cursor.execute('UPDATE players SET is_sold = 1 WHERE id = ?', (pid,))
        conn.commit()
        conn.close()
        session.pop('cart')
    flash('Thanh toán thành công!')
    return redirect(url_for('index'))

@app.route('/dang-nhap', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = sqlite3.connect('database/players.db')
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE username = ? AND password = ?', (username, password))
        user = cursor.fetchone()
        conn.close()
        if user:
            session['user_id'] = user[0]
            flash('Đăng nhập thành công!')
            return redirect(url_for('index'))
        flash('Sai tên đăng nhập hoặc mật khẩu!')
    return render_template('login.html')

@app.route('/dang-ky', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = sqlite3.connect('database/players.db')
        cursor = conn.cursor()
        try:
            cursor.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, password))
            conn.commit()
            flash('Đăng ký thành công! Hãy đăng nhập.')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Tên đăng nhập đã tồn tại!')
        conn.close()
    return render_template('signup.html')

if __name__ == '__main__':
    init_db()
    app.run(debug=True)