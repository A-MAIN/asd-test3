"""Κρατήσεις αιθουσών μελέτης – server.py

Πώς δουλεύει, σε 5 γραμμές:
1. Ο Flask σερβίρει τις σελίδες (index.html, kratisi.html, kratiseis.html, style.css, app.js) και ΜΟΝΟ αυτές.
2. Οι κρατήσεις αποθηκεύονται στη βάση SQLite bookings.db.
3. GET /api/rooms?date=YYYY-MM-DD&time=HH:MM -> οι αίθουσες, με πεδίο free (true/false).
4. GET /api/bookings -> όλες οι κρατήσεις, χωρίς τα email.
5. POST /api/bookings -> ελέγχει τα στοιχεία (400), αν η αίθουσα είναι πιασμένη (409),
   αλλιώς αποθηκεύει και απαντά 201 με κωδικό κράτησης (π.χ. ΚΡ-4821).

Εκκίνηση:  pip install -r requirements.txt   και μετά   python3 server.py
"""

import random
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "bookings.db"

# Τα μόνα αρχεία που επιτρέπεται να δει ο browser. Όχι server.py, όχι bookings.db.
PUBLIC_FILES = {"index.html", "kratisi.html", "kratiseis.html", "style.css", "app.js"}

# ---------- Αίθουσες (ίδιες με τη λίστα AITHOUSES στο app.js) ----------

ROOMS = [
    {"id": "A1", "name": "A1", "floor": "Ισόγειο",    "seats": 4,  "features": "Πίνακας, πρίζες"},
    {"id": "A2", "name": "A2", "floor": "Ισόγειο",    "seats": 6,  "features": "Οθόνη, πρίζες"},
    {"id": "B1", "name": "B1", "floor": "1ος όροφος", "seats": 2,  "features": "Ήσυχος χώρος"},
    {"id": "B2", "name": "B2", "floor": "1ος όροφος", "seats": 8,  "features": "Οθόνη, πίνακας"},
    {"id": "B3", "name": "B3", "floor": "1ος όροφος", "seats": 4,  "features": "Πρόσβαση με αμαξίδιο"},
    {"id": "C1", "name": "Γ1", "floor": "2ος όροφος", "seats": 10, "features": "Προβολικό"},
    {"id": "C2", "name": "Γ2", "floor": "2ος όροφος", "seats": 2,  "features": "Πρίζες"},
]
ROOM_IDS = {r["id"] for r in ROOMS}

# Κάθε κράτηση διαρκεί μία ώρα. Έναρξη από τις 09:00 έως τις 16:00.
TIMES = [f"{h:02d}:00" for h in range(9, 17)]

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

app = Flask(__name__, static_folder=None)
app.json.ensure_ascii = False                  # τα ελληνικά να φαίνονται κανονικά στο JSON
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024   # όχι τεράστια αιτήματα


# ---------- Βάση δεδομένων ----------

def get_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def create_table():
    """Δημιουργεί τον πίνακα, αν δεν υπάρχει ήδη."""
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                code    TEXT NOT NULL UNIQUE,
                room    TEXT NOT NULL,
                date    TEXT NOT NULL,
                time    TEXT NOT NULL,
                name    TEXT NOT NULL,
                email   TEXT NOT NULL,
                purpose TEXT NOT NULL DEFAULT '',
                UNIQUE(room, date, time)
            )
            """
        )


# ---------- Έλεγχοι ----------

def check_date_time(d, t):
    """Επιστρέφει μήνυμα λάθους, ή None αν η ημερομηνία και η ώρα είναι έγκυρες."""
    if not isinstance(d, str) or not DATE_RE.match(d):
        return "Η ημερομηνία πρέπει να έχει τη μορφή ΕΕΕΕ-ΜΜ-ΗΗ."
    try:
        dt = datetime.strptime(d, "%Y-%m-%d").date()
    except ValueError:
        return "Η ημερομηνία δεν υπάρχει."
    if dt < date.today():
        return "Η ημερομηνία έχει περάσει. Διαλέξτε σημερινή ή μελλοντική ημέρα."
    if dt.weekday() == 6:
        return "Η βιβλιοθήκη είναι κλειστή την Κυριακή."
    if t not in TIMES:
        return "Η ώρα πρέπει να είναι από 09:00 έως 16:00, ακριβώς στην ώρα."
    return None


def new_code(db):
    """Νέος κωδικός κράτησης, π.χ. ΚΡ-4821, που δεν υπάρχει ήδη."""
    while True:
        code = f"ΚΡ-{random.randint(1000, 9999)}"
        if db.execute("SELECT 1 FROM bookings WHERE code = ?", (code,)).fetchone() is None:
            return code


# ---------- Σελίδες ----------

@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/<path:filename>")
def public_file(filename):
    if filename not in PUBLIC_FILES:
        abort(404)
    return send_from_directory(BASE_DIR, filename)


# ---------- Αίθουσες ----------

@app.get("/api/rooms")
def list_rooms():
    d = request.args.get("date", "")
    t = request.args.get("time", "")
    error = check_date_time(d, t)
    if error:
        return jsonify({"error": error}), 400

    with get_db() as db:
        rows = db.execute("SELECT room FROM bookings WHERE date = ? AND time = ?", (d, t)).fetchall()
    taken = {row["room"] for row in rows}
    return jsonify([{**r, "free": r["id"] not in taken} for r in ROOMS])


# ---------- Κρατήσεις ----------

@app.get("/api/bookings")
def list_bookings():
    with get_db() as db:
        rows = db.execute(
            "SELECT code, room, date, time, name, purpose FROM bookings ORDER BY date, time, room"
        ).fetchall()
    return jsonify([dict(row) for row in rows])          # χωρίς τα email


@app.post("/api/bookings")
def create_booking():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Τα στοιχεία πρέπει να σταλούν ως JSON."}), 400

@app.delete("/api/bookings")
def cancel_booking():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Τα στοιχεία πρέπει να σταλούν ως JSON."}), 400

    room = str(data.get("room", "")).strip()
    d = str(data.get("date", "")).strip()
    t = str(data.get("time", "")).strip()
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip()
    purpose = str(data.get("purpose", "")).strip()

    # Ο server ελέγχει ξανά ό,τι έλεγξε η φόρμα: δεν εμπιστεύεται τον browser.
    if not name or len(name) > 100:
        return jsonify({"error": "Συμπληρώστε ονοματεπώνυμο (έως 100 χαρακτήρες)."}), 400
    if not EMAIL_RE.match(email) or len(email) > 254:
        return jsonify({"error": "Γράψτε ένα έγκυρο email, π.χ. it2xxxx@hua.gr."}), 400
    if room not in ROOM_IDS:
        return jsonify({"error": "Η αίθουσα δεν υπάρχει."}), 400
    error = check_date_time(d, t)
    if error:
        return jsonify({"error": error}), 400
    if len(purpose) > 100:
        return jsonify({"error": "Ο σκοπός είναι έως 100 χαρακτήρες."}), 400

    with get_db() as db:
        code = new_code(db)
        try:
            # Παραμετρικό ερώτημα: τα ? τα γεμίζει η βάση, όχι ένωση κειμένου.
            db.execute(
                "INSERT INTO bookings (code, room, date, time, name, email, purpose) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (code, room, d, t, name, email, purpose),
            )
        except sqlite3.IntegrityError:
            # UNIQUE(room, date, time): κάποιος άλλος την έκλεισε πρώτος
            return jsonify({"error": "Η αίθουσα μόλις κρατήθηκε από κάποιον άλλο. Διαλέξτε άλλη ώρα."}), 409
        
        row = db.execute("SELECT email FROM bookings WHERE code = ?", (code,)).fetchone()
        if row is None:
            return jsonify({"error": "Δεν υπάρχει κράτηση με αυτόν τον κωδικό."}), 404
        db.execute("DELETE FROM bookings WHERE code = ?", (code,))''
        if row["email"].lower() != email.lower():
            return jsonify({"error": "Το email δεν ταιριάζει με της κράτησης."}), 403
        db.execute("DELETE FROM bookings WHERE code = ?", (code,))
        return jsonify({"message": f"Η κράτηση {code} ακυρώθηκε."}), 200

    return jsonify({"code": code, "room": room, "date": d, "time": t, "name": name}), 201



# ---------- Σφάλματα ----------

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Δεν υπάρχει αυτή η διεύθυνση του API."}), 404
    return "404 – Η σελίδα δεν βρέθηκε.", 404

@app.errorhandler(403)
def access_denied(e):
    return "403 – access to this page is denied.", 403

@app.errorhandler(405)
def not_allowed(e):
    return jsonify({"error": "Αυτή η μέθοδος δεν επιτρέπεται εδώ."}), 405


if __name__ == "__main__":
    create_table()
    # debug=True: ο server ξαναφορτώνει μόνος του όταν αλλάζει το server.py.
    # Μόνο για το εργαστήριο, όχι για πραγματική χρήση.
    app.run(host="0.0.0.0", port=8000, debug=True)
