# app.py
import os
from flask import Flask
from dotenv import load_dotenv
from firebase_db import init_firebase  # chỉ khởi tạo client, KHÔNG seed

load_dotenv()

def create_app():
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.secret_key = os.getenv("SECRET_KEY", "change_me")
    app.config["UPLOAD_FOLDER"] = os.getenv("UPLOAD_FOLDER", "static/uploads")
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # Khởi tạo Firebase một lần khi app start (để lần request đầu không bị chậm)
    try:
        init_firebase()
        print("✅ Firebase ready")
    except Exception as e:
        print("⚠️ Firebase init error:", e)

    # Đăng ký blueprint
    from web_routes import main_bp
    app.register_blueprint(main_bp)

    return app

if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)
