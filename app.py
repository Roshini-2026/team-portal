import csv
import io
import json
import os
import secrets
import threading
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, send_file, send_from_directory, session, url_for
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
UPLOADS = BASE / "uploads"
FILES = {
    "users": DATA / "users.json",
    "groups": DATA / "groups.json",
    "messages": DATA / "messages.json",
    "attendance": DATA / "attendance.json",
}

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-before-deployment")
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE
socketio = SocketIO(app, cors_allowed_origins=[], async_mode="threading")
lock = threading.RLock()


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_data(kind):
    path = FILES[kind]
    with lock:
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except (FileNotFoundError, json.JSONDecodeError):
            return []


def write_data(kind, data):
    path = FILES[kind]
    with lock:
        temp = path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        temp.replace(path)


def update_data(kind, updater):
    with lock:
        data = read_data(kind)
        result = updater(data)
        write_data(kind, data)
        return result


def public_user(user):
    return {
        k: user[k]
        for k in ("id", "username", "name", "role")
    } | {"active": user.get("active", True)}


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return next((u for u in read_data("users") if u["id"] == uid), None)


def login_required(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                if request.path.startswith("/api/"):
                    return jsonify(error="Please log in again."), 401
                return redirect(url_for("login"))
            if role and user["role"] != role:
                return jsonify(error="Not authorized."), 403
            return fn(*args, **kwargs)
        return wrapped
    return decorator


def ensure_files():
    DATA.mkdir(exist_ok=True)
    UPLOADS.mkdir(exist_ok=True)
    for path in FILES.values():
        if not path.exists():
            path.write_text("[]", encoding="utf-8")

    users = read_data("users")
    if not any(u.get("role") == "admin" for u in users):
        # Change these credentials after the first login.
        users.append({
            "id": "admin",
            "username": os.environ.get("ADMIN_USERNAME", "admin"),
            "name": "Administrator",
            "role": "admin",
            "password": generate_password_hash(os.environ.get("ADMIN_PASSWORD", "Admin@123"))
        })
        write_data("users", users)


@app.route("/")
def index():
    return redirect(url_for("dashboard") if current_user() else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if current_user():
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    user = next((u for u in read_data("users") if u["username"].lower() == username.lower()), None)
    if (
    not user
    or not user.get("active", True)
    or not check_password_hash(user["password"], password)
    ):
        return render_template("login.html", error="Invalid username or password.")

    session.clear()
    session["user_id"] = user["id"]
    session.permanent = True
    attendance = read_data("attendance")
    attendance.append({"id": secrets.token_hex(8), "user_id": user["id"], "name": user["name"],
                       "login": now(), "logout": None})
    write_data("attendance", attendance)
    return redirect(url_for("dashboard"))


@app.route("/dashboard")
@login_required()
def dashboard():
    user = current_user()
    return render_template("admin.html" if user["role"] == "admin" else "member.html",
                           user=public_user(user))


@app.route("/logout", methods=["POST"])
@login_required()
def logout():
    user = current_user()
    attendance = read_data("attendance")
    for row in reversed(attendance):
        if row["user_id"] == user["id"] and row.get("logout") is None:
            row["logout"] = now()
            break
    write_data("attendance", attendance)
    session.clear()
    return redirect(url_for("login"))


@app.get("/api/me")
@login_required()
def api_me():
    return jsonify(public_user(current_user()))


@app.get("/api/admin/employees")
@login_required("admin")
def employees():
    return jsonify([public_user(u) for u in read_data("users") if u["role"] == "member"])


@app.post("/api/admin/employees")
@login_required("admin")
def create_employee():
    body = request.get_json(silent=True) or {}
    name = body.get("name", "").strip()
    username = body.get("username", "").strip()
    pin = str(body.get("pin", "")).strip()
    if not name or not username or not (len(pin) == 5 and pin.isdigit()):
        return jsonify(error="Enter name, username and a unique 5-digit PIN."), 400

    users = read_data("users")
    if any(u["username"].lower() == username.lower() for u in users):
        return jsonify(error="Username already exists."), 409
    if any(u["role"] == "member" and check_password_hash(u["password"], pin) for u in users):
        return jsonify(error="This PIN is already in use. Choose another."), 409

    user = {
    "id": secrets.token_hex(8),
    "username": username,
    "name": name,
    "role": "member",
    "password": generate_password_hash(pin),
    "active": True
    }
    users.append(user)
    write_data("users", users)
    return jsonify(public_user(user)), 201


@app.post("/api/admin/employees/<member_id>/status")
@login_required("admin")
def update_employee_status(member_id):
    body = request.get_json(silent=True) or {}
    active = body.get("active")

    if not isinstance(active, bool):
        return jsonify(error="Invalid account status."), 400

    users = read_data("users")
    member = next(
        (u for u in users if u["id"] == member_id and u["role"] == "member"),
        None
    )

    if not member:
        return jsonify(error="Employee not found."), 404

    member["active"] = active
    write_data("users", users)

    return jsonify(message="Account status updated.", active=active)

@app.post("/api/admin/employees/<member_id>/reset-pin")
@login_required("admin")
def reset_employee_pin(member_id):
    body = request.get_json(silent=True) or {}
    pin = str(body.get("pin", "")).strip()

    if len(pin) != 5 or not pin.isdigit():
        return jsonify(error="PIN must contain exactly 5 digits."), 400

    users = read_data("users")

    member = next(
        (u for u in users if u["id"] == member_id and u["role"] == "member"),
        None
    )

    if not member:
        return jsonify(error="Employee not found."), 404

    for user in users:
        if (
            user["id"] != member_id
            and user["role"] == "member"
            and check_password_hash(user["password"], pin)
        ):
            return jsonify(error="This PIN is already assigned to another member."), 409

    member["password"] = generate_password_hash(pin)
    write_data("users", users)

    return jsonify(message="PIN reset successfully.")


@app.get("/api/admin/groups")
@login_required("admin")
def admin_groups():
    groups = read_data("groups")
    users = {u["id"]: u for u in read_data("users")}
    return jsonify([{"id": g["id"], "name": g["name"],
                     "members": [public_user(users[mid]) for mid in g["members"] if mid in users]}
                    for g in groups])


@app.post("/api/admin/groups")
@login_required("admin")
def create_group():
    body = request.get_json(silent=True) or {}
    name = body.get("name", "").strip()
    member_ids = list(dict.fromkeys(body.get("members", [])))
    valid_ids = {u["id"] for u in read_data("users") if u["role"] == "member"}
    if not name or not member_ids or any(mid not in valid_ids for mid in member_ids):
        return jsonify(error="Enter a group name and select at least one valid member."), 400
    group = {"id": secrets.token_hex(8), "name": name, "members": member_ids}
    groups = read_data("groups")
    groups.append(group)
    write_data("groups", groups)
    return jsonify({"id": group["id"], "name": group["name"], "members": member_ids}), 201


@app.delete("/api/admin/groups/<group_id>/members/<member_id>")
@login_required("admin")
def remove_group_member(group_id, member_id):
    groups = read_data("groups")

    group = next(
        (g for g in groups if g["id"] == group_id),
        None
    )

    if not group:
        return jsonify(error="Group not found."), 404

    if member_id not in group["members"]:
        return jsonify(error="Member is not in this group."), 404

    group["members"].remove(member_id)
    write_data("groups", groups)

    return jsonify(message="Member removed from group.")

@app.delete("/api/admin/employees/<member_id>")
@login_required("admin")
def delete_employee(member_id):
    users = read_data("users")
    member = next(
        (u for u in users if u["id"] == member_id and u["role"] == "member"),
        None
    )

    if not member:
        return jsonify(error="Employee not found."), 404

    if member.get("active", True):
        return jsonify(error="Deactivate the employee before deleting."), 400

    write_data("users", [u for u in users if u["id"] != member_id])

    groups = read_data("groups")
    for group in groups:
        group["members"] = [mid for mid in group["members"] if mid != member_id]
    write_data("groups", groups)

    return jsonify(message="Employee deleted successfully.")

@app.delete("/api/admin/groups/<group_id>")
@login_required("admin")
def delete_group(group_id):
    groups = read_data("groups")
    updated = [g for g in groups if g["id"] != group_id]

    if len(updated) == len(groups):
        return jsonify(error="Group not found."), 404

    write_data("groups", updated)
    return jsonify(message="Group deleted successfully.")


@app.get("/api/groups")
@login_required()
def visible_groups():
    user = current_user()
    groups = read_data("groups")
    if user["role"] == "member":
        groups = [g for g in groups if user["id"] in g["members"]]
    return jsonify([{"id": g["id"], "name": g["name"]} for g in groups])


def can_access_room(user, room):
    if user["role"] == "member" and not user.get("active", True):
      return False
    if room.startswith("group:"):
        group_id = room.split(":", 1)[1]
        group = next((g for g in read_data("groups") if g["id"] == group_id), None)
        return bool(group and (user["role"] == "admin" or user["id"] in group["members"]))
    if room.startswith("direct:"):
        other_id = room.split(":", 1)[1]
        return user["role"] == "admin" and any(
            u["id"] == other_id and u["role"] == "member" for u in read_data("users"))
    return False


def room_messages(room):
    return [m for m in read_data("messages") if m["room"] == room]


@app.get("/api/messages")
@login_required()
def get_messages():
    user = current_user()
    room = request.args.get("room", "")
    if not can_access_room(user, room):
        return jsonify(error="You cannot access this conversation."), 403
    return jsonify(room_messages(room))


@socketio.on("join")
def socket_join(data):
    user = current_user()
    room = (data or {}).get("room", "")
    if not user or not can_access_room(user, room):
        emit("error_message", {"error": "You cannot access this conversation."})
        return
    join_room(room)
    emit("history", room_messages(room))


@socketio.on("send_message")
def socket_send(data):
    user = current_user()
    data = data or {}
    room = data.get("room", "")
    message = str(data.get("message", "")).strip()[:3000]
    if not user or not can_access_room(user, room) or not message:
        emit("error_message", {"error": "Message could not be sent."})
        return
    item = {"id": secrets.token_hex(8), "room": room, "user_id": user["id"],
            "sender": user["name"], "message": message, "file": None, "time": now()}
    messages = read_data("messages")
    messages.append(item)
    write_data("messages", messages)
    socketio.emit("new_message", item, to=room)


@app.post("/api/upload")
@login_required()
def upload():
    user = current_user()
    room = request.form.get("room", "")
    file = request.files.get("file")
    if not can_access_room(user, room) or not file or not file.filename:
        return jsonify(error="Invalid upload or conversation access."), 400
    original = secure_filename(file.filename)
    if not original:
       return jsonify(error="Invalid filename."), 400
    file_id = secrets.token_hex(12)
    stored_name = file_id + "_" + original
    file.save(UPLOADS / stored_name)
    item = {"id": secrets.token_hex(8), "room": room, "user_id": user["id"],
            "sender": user["name"], "message": "", "file": {"id": file_id, "name": original},
            "time": now()}
    messages = read_data("messages")
    messages.append(item)
    write_data("messages", messages)
    socketio.emit("new_message", item, to=room)
    return jsonify(ok=True)


@app.get("/api/files/<file_id>")
@login_required()
def download(file_id):
    user = current_user()
    item = next((m for m in read_data("messages")
                 if m.get("file") and m["file"]["id"] == file_id), None)
    if not item or not can_access_room(user, item["room"]):
        return jsonify(error="File not found or access denied."), 404
    stored = next((p for p in UPLOADS.iterdir() if p.name.startswith(file_id + "_")), None)
    if not stored:
        return jsonify(error="File is missing."), 404
    return send_from_directory(UPLOADS, stored.name, as_attachment=True,
                               download_name=item["file"]["name"])


@app.get("/api/admin/attendance")
@login_required("admin")
def attendance_report():
    month = request.args.get("month", datetime.now().strftime("%Y-%m"))

    if len(month) != 7 or month[4] != "-":
        return jsonify(error="Invalid month."), 400

    member_ids = {
        u["id"] for u in read_data("users")
        if u["role"] == "member"
    }

    rows = [
        r for r in read_data("attendance")
        if r["user_id"] in member_ids
        and r["login"].startswith(month)
    ]

    return jsonify(rows)


@app.get("/api/admin/attendance.csv")
@login_required("admin")
def attendance_csv():
    month = request.args.get("month", datetime.now().strftime("%Y-%m"))

    member_ids = {
        u["id"] for u in read_data("users")
        if u["role"] == "member"
    }

    rows = [
        r for r in read_data("attendance")
        if r["user_id"] in member_ids
        and r["login"].startswith(month)
    ]

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(["Employee", "Login", "Logout"])

    for row in rows:
        writer.writerow([
            row["name"],
            row["login"],
            row.get("logout") or "Not recorded"
        ])

    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"attendance_{month}.csv"
    )


ensure_files()

if __name__ == "__main__":
    socketio.run(app, host="127.0.0.1", port=5000, debug=True)
