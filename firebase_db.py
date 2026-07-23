# firebase_db.py
import os, json
from dotenv import load_dotenv
import firebase_admin
from firebase_admin import credentials, firestore

load_dotenv()

_app = None
_db = None

def init_firebase():
    """
    Khởi tạo Firebase app + Firestore client 1 lần.
    Ưu tiên:
      - FIREBASE_JSON: chứa toàn bộ nội dung JSON (string)
      - FIREBASE_CREDENTIALS: đường dẫn tới file serviceAccount.json
    """
    global _app, _db
    if _db:
        return _db

    cred = None

    # 1) Nếu bạn để JSON thẳng trong .env (FIREBASE_JSON)
    raw_json = os.getenv("FIREBASE_JSON", "").strip()
    if raw_json:
        try:
            cred_dict = json.loads(raw_json)
            cred = credentials.Certificate(cred_dict)
        except Exception as e:
            raise RuntimeError(f"FIREBASE_JSON không hợp lệ: {e}")

    # 2) Nếu dùng file đường dẫn FIREBASE_CREDENTIALS
    if cred is None:
        path = os.getenv("FIREBASE_CREDENTIALS", "").strip().strip('"').strip("'")
        if not path:
            raise RuntimeError("Thiếu biến môi trường FIREBASE_CREDENTIALS hoặc FIREBASE_JSON")

        # Chuẩn hoá -> tuyệt đối
        path = os.path.abspath(os.path.expanduser(os.path.expandvars(path)))
        print(f"[Firebase] Using credential file: {path}")  # <== log hỗ trợ debug

        if not os.path.isfile(path):
            raise RuntimeError(f"FIREBASE_CREDENTIALS trỏ tới file KHÔNG TỒN TẠI: {path}")
        cred = credentials.Certificate(path)

    # Khởi tạo app (idempotent)
    try:
        _app = firebase_admin.get_app()
    except ValueError:
        _app = firebase_admin.initialize_app(cred, {
            "projectId": os.getenv("FIREBASE_PROJECT_ID"),
            "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET"),
        })

    _db = firestore.client(_app)
    return _db
