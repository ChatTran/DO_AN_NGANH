# web_routes/main.py
import os, secrets
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, abort, current_app, flash
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

import json
import joblib
import numpy as np
import pandas as pd
from functools import lru_cache
from pathlib import Path
from flask import jsonify

# đường dẫn artifact/dataset/schema
MODEL_PATH  = Path("artifacts/player_value_model.joblib")
SCHEMA_PATH = Path("data/processed/feature_schema.json")
DATA_PATH   = Path("data/processed/players_clean.csv")

@lru_cache(maxsize=1)
def _load_artifacts():
    """Load model pipeline + schema + data (cache 1 lần)."""
    pipe = joblib.load(MODEL_PATH)
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    df = pd.read_csv(DATA_PATH)
    return pipe, schema, df

# Các hàm làm việc với DB
from fb_dao import (
    list_players,
    get_player,
    list_my_players,
    purchase_player,
    create_player,
    get_user_by_username,
    insert_user,
    resell_player,
    admin_list_players,
    admin_list_users, admin_set_user_role, admin_delete_user,
    admin_delete_player_any,
)

main_bp = Blueprint("main", __name__)

# ======================================
# Decorators & quyền truy cập
# ======================================

def login_required(view):
    """Decorator: bắt buộc đăng nhập; nếu chưa đăng nhập -> chuyển tới /dang-nhap?next=<path>"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("main.login", next=request.full_path or request.path))
        return view(*args, **kwargs)
    return wrapped

def admin_required(view):
    """Decorator: chỉ cho phép user có role='admin' truy cập"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("main.login", next=request.full_path or request.path))
        if session.get("role") != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped

# ======================================
# Trang công khai (landing) & trang danh sách (chỉ khi đã login)
# ======================================

@main_bp.route("/", endpoint="home")
def home():
    return render_template("landing.html")

@main_bp.route("/cau-thu", endpoint="players")
@login_required
def players():
    """Trang danh sách cầu thủ (chỉ hiện cầu thủ còn bán: is_sold=0); có ô tìm kiếm q"""
    q = request.args.get("q", "").strip() or None
    players = list_players(search=q, limit=60, only_available=True)
    return render_template("players.html", players=players, q=q)


# ======================================
# Dự đoán
# ======================================
@main_bp.route("/du-doan", endpoint="dudoan")
@login_required
def predict_page():
    pipe, schema, df = _load_artifacts()
    NUMS, CATS = schema["numeric"], schema["categorical"]

    # tách cờ vị trí
    flag_cols = [c for c in NUMS if c.startswith("can_play_")]
    other_nums = [c for c in NUMS if c not in flag_cols]

    # meta cho numeric (min/max/median, kiểu int-ish?)
    num_meta = {}
    for c in other_nums:
        s = df[c]
        num_meta[c] = {
            "min": float(s.quantile(0.01)) if pd.api.types.is_numeric_dtype(s) else None,
            "max": float(s.quantile(0.99)) if pd.api.types.is_numeric_dtype(s) else None,
            "default": float(s.median()) if pd.api.types.is_numeric_dtype(s) else 0.0,
            "is_int": s.dropna().map(lambda x: float(x).is_integer()).all() if pd.api.types.is_numeric_dtype(s) else False,
        }

    # danh sách vị trí từ flag
    flag_positions = [c.replace("can_play_", "") for c in flag_cols]

    # options cho categorical (top 100 giá trị)
    cats_options = {}
    for c in CATS:
        vals = df[c].dropna().astype(str).value_counts().head(100).index.tolist()
        cats_options[c] = vals or [""]

    return render_template(
        "dudoan.html",
        num_meta=num_meta,
        flag_positions=flag_positions,
        cats_options=cats_options,
        all_num_keys=other_nums,
        all_cat_keys=CATS,
    )

@main_bp.route("/api/predict", methods=["POST"], endpoint="api_predict")
@login_required
def api_predict():
    pipe, schema, df = _load_artifacts()
    NUMS, CATS = schema["numeric"], schema["categororical"] if "categororical" in schema else schema["categorical"]

    try:
        payload = request.get_json(force=True) or {}
        row = {}

        # 1) numeric không phải cờ vị trí
        for c in NUMS:
            if not c.startswith("can_play_"):
                v = payload.get("num", {}).get(c, None)
                row[c] = float(v) if v is not None and str(v) != "" else np.nan

        # 2) các cờ vị trí can_play_*
        picked = payload.get("flags", []) or []  # danh sách vị trí người dùng chọn
        for c in NUMS:
            if c.startswith("can_play_"):
                pos = c.replace("can_play_", "")
                row[c] = 1 if pos in picked else 0

        # 3) categorical
        for c in CATS:
            v = payload.get("cat", {}).get(c, None)
            row[c] = (None if v in [None, "", "None", "nan"] else str(v))

        # 4) tạo DataFrame đúng thứ tự cột
        X_new = pd.DataFrame([row], columns=NUMS + CATS)

        # 5) predict → expm1 → làm tròn 1 chữ số
        y_log = pipe.predict(X_new)
        y = float(np.expm1(y_log)[0])
        y_1dp = float(np.round(y, 1))

        return jsonify({"ok": True, "price": y_1dp})

    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400



# ======================================
# Chi tiết / Mua ngay / Giỏ hàng (đã mua)
# ======================================

@main_bp.route("/chi-tiet/<int:player_id>", endpoint="detail")
@login_required
def detail(player_id: int):
    """Trang chi tiết 1 cầu thủ (chỉ khi đã đăng nhập)"""
    p = get_player(player_id)
    if not p:
        abort(404)
    return render_template("detail.html", p=p)

@main_bp.route("/them-gio-hang/<int:player_id>", methods=["POST"], endpoint="buy_now")
@login_required
def buy_now(player_id: int):
    """Mua NGAY 1 cầu thủ (không trạng thái chờ); sau khi mua chuyển về trang giỏ hàng (đã mua)"""
    user_id = session.get("user_id")
    purchase_player(player_id, user_id)  # nếu đã bán, hàm sẽ không thay đổi gì (rowcount=0)
    return redirect(url_for("main.cart"))

@main_bp.route("/gio-hang", endpoint="cart")
@login_required
def cart():
    """Trang giỏ hàng = danh sách các cầu thủ đã mua bởi user hiện tại"""
    user_id = session.get("user_id")
    purchased = list_my_players(user_id)
    total = sum(float(p.get("price") or 0) for p in purchased)
    return render_template("cart.html", purchased=purchased, total=total)

@main_bp.route("/ban-lai/<int:player_id>", methods=["POST"], endpoint="resell")
@login_required
def resell(player_id: int):
    """
    Cho phép user đăng bán lại (trả về thị trường) cầu thủ đang ở giỏ hàng của mình:
    - Kiểm tra quyền sở hữu (owner_user_id = user hiện tại)
    - Chuyển is_sold=0, owner_user_id=NULL
    """
    user_id = session.get("user_id")
    affected = resell_player(player_id, user_id)
    if affected:
        flash("Đã đưa cầu thủ về thị trường.", "success")
    else:
        flash("Không thể đăng bán lại: cầu thủ không thuộc quyền sở hữu của bạn.", "error")
    return redirect(url_for("main.cart"))


# ======================================
# Đăng bán cầu thủ (upload ảnh + insert DB)
# ======================================

ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

@main_bp.route("/dang-ban", methods=["GET", "POST"], endpoint="sell")
@login_required
def sell():
    """Form đăng bán cầu thủ mới: upload ảnh -> lưu vào static/uploads -> insert DB (is_sold=0)"""
    if request.method == "POST":
        # --- Lấy dữ liệu form ---
        name = (request.form.get("name") or "").strip()
        age = request.form.get("age")
        position = (request.form.get("position") or "").strip()
        nationality = (request.form.get("nationality") or "").strip()
        club = (request.form.get("club") or "").strip()
        description = (request.form.get("description") or "").strip()
        price = request.form.get("price")
        img = request.files.get("image")

        # --- Validate cơ bản ---
        errors = []
        if not name: errors.append("Tên cầu thủ bắt buộc.")
        if not price: errors.append("Giá bắt buộc.")
        if not img or img.filename == "": errors.append("Ảnh bắt buộc.")
        if errors:
            return render_template("sell.html", errors=errors, form=request.form)

        # --- Ép kiểu ---
        age = int(age) if (age and str(age).isdigit()) else None
        try:
            price = float(price)
        except ValueError:
            return render_template("sell.html", errors=["Giá không hợp lệ."], form=request.form)

        # --- Lưu ảnh ---
        filename = secure_filename(img.filename)        # vd: messi.jpg
        ext = os.path.splitext(filename)[1].lower()     # .jpg/.png/.webp
        if ext not in ALLOWED_EXTS:
            return render_template("sell.html", errors=["Ảnh phải là JPG/PNG/WebP."], form=request.form)

        unique = f"{secrets.token_hex(8)}{ext}"         # tên file ngẫu nhiên
        save_dir = current_app.config["UPLOAD_FOLDER"]  # 'static/uploads'
        os.makedirs(save_dir, exist_ok=True)
        img.save(os.path.join(save_dir, unique))

        image_path = f"uploads/{unique}"                # dùng cho url_for('static', filename=image_path)

        # --- Insert DB: is_sold=0, owner_user_id=NULL ---
        new_id = create_player(
            name=name, age=age, position=position, nationality=nationality,
            club=club, description=description, price=price, image_path=image_path
        )
        # Chuyển qua trang chi tiết cầu thủ mới đăng
        return redirect(url_for("main.detail", player_id=new_id))

    # GET -> render form
    return render_template("sell.html", errors=None, form={})

# ======================================
# Auth: Đăng ký / Đăng nhập / Đăng xuất
# ======================================

@main_bp.route("/dang-ky", methods=["GET", "POST"], endpoint="signup")
def signup():
    """
    Đăng ký tài khoản:
    - Kiểm tra nhập liệu + xác nhận mật khẩu
    - Lưu mật khẩu dạng hash vào DB
    - Không auto-login; render lại chính trang đăng ký với thông báo 'thành công'
    """
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm  = request.form.get("confirm_password") or ""

        errors = []
        if not username:
            errors.append("Vui lòng nhập tên đăng nhập.")
        if not password:
            errors.append("Vui lòng nhập mật khẩu.")
        if password and password != confirm:
            errors.append("Mật khẩu xác nhận không khớp.")
        if get_user_by_username(username):
            errors.append("Tên đăng nhập đã tồn tại.")

        if errors:
            # Trả về form với danh sách lỗi, giữ lại giá trị người dùng đã nhập
            return render_template("signup.html", errors=errors, form=request.form, success_msg=None)

        # Tạo tài khoản
        pwd_hash = generate_password_hash(password)
        insert_user(username, pwd_hash)

        # Hiển thị thông báo thành công, và render lại form rỗng
        success_msg = "Đăng ký thành công! Bạn có thể bấm 'Đăng nhập' để vào hệ thống."
        return render_template("signup.html", errors=None, form={}, success_msg=success_msg)

    # GET: hiển thị form trống
    return render_template("signup.html", errors=None, form={}, success_msg=None)

@main_bp.route("/dang-nhap", methods=["GET", "POST"], endpoint="login")
def login():
    """Đăng nhập: kiểm tra username/password (hash); thành công -> set session & vào danh sách"""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = get_user_by_username(username)
        if not user or not check_password_hash(user["password"], password):
            return render_template("login.html", errors=["Sai tên đăng nhập hoặc mật khẩu."], form=request.form)

        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user.get("role", "user")
        session.modified = True

        nxt = request.args.get("next") or url_for("main.players")
        return redirect(nxt)

    return render_template("login.html", errors=None, form={})

@main_bp.route("/dang-xuat", endpoint="logout")
def logout():
    """Đăng xuất: xóa session và quay lại trang giới thiệu"""
    session.clear()
    return redirect(url_for("main.home"))

# =======================
# KHU VỰC ADMIN
# =======================

@main_bp.route("/admin", endpoint="admin_dashboard")
@admin_required
def admin_dashboard():
    return redirect(url_for("main.admin_players"))

@main_bp.route("/admin/players", endpoint="admin_players")
@admin_required
def admin_players():
    q = request.args.get("q", "").strip() or None
    only_unsold = request.args.get("only_unsold") == "1"
    players = admin_list_players(q, only_unsold=only_unsold)
    # dùng ad_players.html theo đúng file bạn đã tạo
    return render_template("ad_players.html", players=players, q=q, only_unsold=only_unsold)

@main_bp.route("/admin/players/<int:player_id>/delete", methods=["POST"], endpoint="admin_player_delete")
@admin_required
def admin_player_delete(player_id: int):
    affected = admin_delete_player_any(player_id)   # << dùng ANY
    if affected:
        flash("Đã xoá cầu thủ.", "success")
    else:
        flash("Không tìm thấy cầu thủ để xoá.", "error")
    return redirect(url_for(
        "main.admin_players",
        q=request.args.get("q", ""),
        only_unsold=request.args.get("only_unsold", "0")
    ))


@main_bp.route("/admin/users", endpoint="admin_users")
@admin_required
def admin_users():
    q = request.args.get("q", "").strip() or None
    users = admin_list_users(q)
    return render_template("ad_users.html", users=users, q=q)

@main_bp.route("/admin/users/<int:user_id>/role", methods=["POST"], endpoint="admin_user_role")
@admin_required
def admin_user_role(user_id: int):
    if user_id == session.get("user_id"):
        flash("Không thể đổi vai trò của chính bạn.", "error")
        return redirect(url_for("main.admin_users", q=request.args.get("q","")))
    role = request.form.get("role","user")
    admin_set_user_role(user_id, role)
    flash("Đã cập nhật vai trò.", "success")
    return redirect(url_for("main.admin_users", q=request.args.get("q","")))

@main_bp.route("/admin/users/<int:user_id>/delete", methods=["POST"], endpoint="admin_user_delete")
@admin_required
def admin_user_delete(user_id: int):
    if user_id == session.get("user_id"):
        flash("Không thể xoá chính bạn.", "error")
        return redirect(url_for("main.admin_users", q=request.args.get("q","")))
    if request.form.get("username") == "admin":
        flash("Không thể xoá tài khoản 'admin' mặc định.", "error")
        return redirect(url_for("main.admin_users", q=request.args.get("q","")))
    admin_delete_user(user_id)
    flash("Đã xoá user.", "success")
    return redirect(url_for("main.admin_users", q=request.args.get("q","")))


#TEST FIREBASE
@main_bp.route("/_fb_ping")
def fb_ping():
    """Test kết nối Firestore: ghi/đọc 1 document."""
    from firebase_db import ping_write_read
    res = ping_write_read()
    return ("FIREBASE OK\n" + str(res["doc"])) if res.get("ok") else ("FIREBASE ERROR\n" + res.get("error",""))
