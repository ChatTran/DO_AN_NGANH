# bootstrap_fb.py
"""
Bootstrap Firestore: tạo admin (nếu thiếu) + nạp dữ liệu mẫu players.
Chạy 1 lần: python bootstrap_fb.py
"""

import os
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv()

from firebase_db import init_firebase
from fb_dao import ensure_admin_exists, create_player

def main():
    # Khởi tạo Firebase client
    init_firebase()

    # 1) Tạo/cập nhật admin mặc định
    admin_user = os.getenv("ADMIN_USERNAME", "admin")
    admin_pass = os.getenv("ADMIN_PASSWORD", "admin123")
    ensure_admin_exists(admin_user, generate_password_hash(admin_pass))
    print(f"✔ Admin ok: {admin_user}")

    # 2) Seed players mẫu (đặt ảnh tương ứng trong static/uploads/)
    sample_players = [
        {
            "name": "Cristiano Ronaldo", "age": 39, "position": "ST",
            "nationality": "Portugal", "club": "Al Nassr",
            "description": "Sát thủ vòng cấm", "price": 120000000,
            "image_path": "uploads/ronaldo.jpg",
        },
        {
            "name": "Paulo Dybala", "age": 30, "position": "SS",
            "nationality": "Argentina", "club": "AS Roma",
            "description": "Kỹ thuật + sáng tạo", "price": 95000000,
            "image_path": "uploads/dybala.jpg",
        },
        {
            "name": "Mesut Özil", "age": 35, "position": "CAM",
            "nationality": "Germany", "club": "Arsenal (leg.)",
            "description": "Nhạc trưởng kiến tạo", "price": 60000000,
            "image_path": "uploads/ozil.jpg",
        },
        {
            "name": "Sergio Ramos", "age": 38, "position": "CB",
            "nationality": "Spain", "club": "Sevilla",
            "description": "Thủ lĩnh hàng thủ", "price": 50000000,
            "image_path": "uploads/ramos.jpg",
        },
    ]

    for p in sample_players:
        new_id = create_player(
            name=p["name"], age=p["age"], position=p["position"],
            nationality=p["nationality"], club=p["club"],
            description=p["description"], price=p["price"],
            image_path=p["image_path"],
        )
        print(f"✔ Inserted player id={new_id}: {p['name']}")

if __name__ == "__main__":
    main()


