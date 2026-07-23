# fb_dao.py
from datetime import datetime
from typing import Optional, List, Dict, Any

from firebase_admin import firestore as _fs
from firebase_db import init_firebase  # dùng init đã làm ở bước 1

# ===== Helpers nội bộ =====
def _db():
    return init_firebase()

def _users():
    return _db().collection("users")

def _players():
    return _db().collection("players")

def _counters():
    return _db().collection("_meta").document("counters")

def _server_ts():
    return _fs.SERVER_TIMESTAMP

def _to_dict(doc) -> Dict[str, Any]:
    """Chuyển DocumentSnapshot -> dict có kèm 'id' (int nếu có thể)."""
    d = doc.to_dict() or {}
    # doc.id luôn là str; nếu là số, convert về int cho thống nhất với code cũ
    try:
        d["id"] = int(doc.id)
    except ValueError:
        d["id"] = doc.id
    return d

def _next_id(kind: str) -> int:
    """
    Tạo ID tăng dần cho 'user' / 'player' dùng transaction.
    Lưu tại _meta/counters:
      - next_user_id
      - next_player_id
    """
    db = _db()
    counters_ref = _counters()
    tx = db.transaction()

    @_fs.transactional
    def run(tr):
        snap = counters_ref.get(transaction=tr)
        data = snap.to_dict() or {}
        field = f"next_{kind}_id"
        nxt = int(data.get(field, 1))
        tr.set(counters_ref, {field: nxt + 1}, merge=True)
        return nxt

    return run(tx)

# ===== Users =====
def insert_user(username: str, password: str = "", role: str = "user") -> int:
    """
    Tạo user mới với password hash (hoặc rỗng), role mặc định 'user'.
    Trả về id (số nguyên).
    """
    # đảm bảo username duy nhất
    q = _users().where("username", "==", username).limit(1).get()
    if q:
        raise ValueError("Tên đăng nhập đã tồn tại.")

    user_id = _next_id("user")
    _users().document(str(user_id)).set({
        "username": username,
        "password": password,
        "role": role,
        "created_at": _server_ts(),
        "updated_at": _server_ts(),
    })
    return user_id

def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    """Lấy user theo username (trả về dict có 'id')."""
    q = _users().where("username", "==", username).limit(1).get()
    if not q:
        return None
    return _to_dict(q[0])

def ensure_admin_exists(username: str, password_hash: str):
    """
    Tạo/cập nhật tài khoản admin mặc định.
    - Nếu chưa có: insert với role='admin'
    - Nếu đã có: cập nhật mật khẩu & đảm bảo role='admin'
    """
    q = _users().where("username", "==", username).limit(1).get()
    if not q:
        user_id = _next_id("user")
        _users().document(str(user_id)).set({
            "username": username,
            "password": password_hash,
            "role": "admin",
            "created_at": _server_ts(),
            "updated_at": _server_ts(),
        })
    else:
        ref = q[0].reference
        ref.update({
            "password": password_hash,
            "role": "admin",
            "updated_at": _server_ts(),
        })

def admin_list_users(search: Optional[str] = None) -> List[Dict[str, Any]]:
    """Admin: liệt kê users, có thể lọc theo chuỗi con (client-side)."""
    docs = _users().get()
    items = [_to_dict(d) for d in docs]
    if search:
        s = search.lower()
        items = [u for u in items if s in (u.get("username","").lower())]
    # sắp xếp id giảm dần cho giống MySQL trước đây
    items.sort(key=lambda x: x.get("id", 0), reverse=True)
    return items

def admin_set_user_role(user_id: int, role: str) -> int:
    """Admin: đổi vai trò user ('user' hoặc 'admin')."""
    if role not in ("user", "admin"):
        return 0
    ref = _users().document(str(user_id))
    if not ref.get().exists: 
        return 0
    ref.update({"role": role, "updated_at": _server_ts()})
    return 1

def admin_delete_user(user_id: int) -> int:
    """
    Admin: xoá user. Các cầu thủ đã mua bởi user này được đặt owner_user_id=None.
    """
    # clear owner
    owned = _players().where("owner_user_id", "==", user_id).get()
    batch = _db().batch()
    for d in owned:
        batch.update(d.reference, {"owner_user_id": None, "updated_at": _server_ts(), "is_sold": 0})
    user_ref = _users().document(str(user_id))
    if not user_ref.get().exists:
        # vẫn commit batch update nếu có
        batch.commit()
        return 0
    batch.delete(user_ref)
    batch.commit()
    return 1

# ===== Players =====
def create_player(
    name: str,
    age: Optional[int],
    position: Optional[str],
    nationality: Optional[str],
    club: Optional[str],
    description: Optional[str],
    price: Optional[float],
    image_path: Optional[str],
) -> int:
    """Thêm cầu thủ mới CHƯA BÁN: is_sold=0, owner_user_id=None. Trả về id."""
    pid = _next_id("player")
    _players().document(str(pid)).set({
        "name": name,
        "age": age,
        "position": position,
        "nationality": nationality,
        "club": club,
        "description": description,
        "price": float(price or 0),
        "image_path": image_path,
        "is_sold": 0,
        "owner_user_id": None,
        "created_at": _server_ts(),
        "updated_at": _server_ts(),
    })
    return pid

def get_player(player_id: int) -> Optional[Dict[str, Any]]:
    """Lấy thông tin 1 cầu thủ theo id."""
    snap = _players().document(str(player_id)).get()
    if not snap.exists:
        return None
    return _to_dict(snap)

def list_players(search: Optional[str] = None, limit: int = 30, offset: int = 0, only_available: bool = False) -> List[Dict[str, Any]]:
    """
    Lấy danh sách cầu thủ.
    - only_available=True: chỉ lấy is_sold=0
    - search: lọc client-side theo name/nationality/position/club (đủ cho demo)
    - sort id DESC, rồi cắt theo offset/limit
    """
    if only_available:
        docs = _players().where("is_sold", "==", 0).get()
    else:
        docs = _players().get()
    items = [_to_dict(d) for d in docs]
    # search client-side
    if search:
        s = search.lower()
        def match(p):
            return any(s in (str(p.get(k,"")).lower()) for k in ("name","nationality","position","club"))
        items = [p for p in items if match(p)]
    items.sort(key=lambda x: x.get("id", 0), reverse=True)
    return items[offset:offset+limit]

def list_my_players(user_id: int) -> List[Dict[str, Any]]:
    """Danh sách cầu thủ đã mua bởi user (owner_user_id=user_id)."""
    docs = _players().where("owner_user_id", "==", user_id).get()
    items = [_to_dict(d) for d in docs]
    # sort updated_at desc (client-side)
    items.sort(key=lambda x: x.get("updated_at", datetime.min), reverse=True)
    return items

def purchase_player(player_id: int, user_id: int) -> int:
    """
    Mua 1 cầu thủ: set is_sold=1, owner_user_id=user_id nếu đang còn.
    Trả về 1 nếu thành công, 0 nếu đã bán trước đó hoặc không tồn tại.
    """
    db = _db()
    tx = db.transaction()
    ref = _players().document(str(player_id))

    @_fs.transactional
    def run(tr):
        snap = ref.get(transaction=tr)
        if not snap.exists:
            return 0
        data = snap.to_dict() or {}
        if int(data.get("is_sold", 0)) == 1:
            return 0
        tr.update(ref, {
            "is_sold": 1,
            "owner_user_id": user_id,
            "updated_at": _server_ts(),
        })
        return 1

    return run(tx)

def resell_player(player_id: int, user_id: int) -> int:
    """
    User đăng bán lại cầu thủ mình đang sở hữu -> is_sold=0, owner_user_id=None.
    """
    db = _db()
    tx = db.transaction()
    ref = _players().document(str(player_id))

    @_fs.transactional
    def run(tr):
        snap = ref.get(transaction=tr)
        if not snap.exists:
            return 0
        data = snap.to_dict() or {}
        if data.get("owner_user_id") != user_id:
            return 0
        tr.update(ref, {
            "is_sold": 0,
            "owner_user_id": None,
            "updated_at": _server_ts(),
        })
        return 1

    return run(tx)

# ===== Admin players =====
def admin_list_players(search: Optional[str] = None, only_unsold: bool = False) -> List[Dict[str, Any]]:
    """Admin: liệt kê cầu thủ; có thể lọc is_sold và search (client-side)."""
    if only_unsold:
        docs = _players().where("is_sold", "==", 0).get()
    else:
        docs = _players().get()
    items = [_to_dict(d) for d in docs]
    if search:
        s = search.lower()
        def match(p):
            return any(s in (str(p.get(k,"")).lower()) for k in ("name","nationality","position","club"))
        items = [p for p in items if match(p)]
    items.sort(key=lambda x: x.get("id", 0), reverse=True)
    return items

def admin_delete_player_any(player_id: int) -> int:
    """Admin: xoá cầu thủ bất kể trạng thái."""
    ref = _players().document(str(player_id))
    if not ref.get().exists:
        return 0
    ref.delete()
    return 1
