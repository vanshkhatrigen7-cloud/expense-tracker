from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import sqlite3
import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__, static_folder="frontend")
CORS(app)

# Setup Gemini AI
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-2.5-flash")  # Free model

DB = "expenses.db"

# ──────────────────────────────────────────
# Create database tables + sample data
# ──────────────────────────────────────────
def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()

    # Users table
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            name     TEXT NOT NULL,
            email    TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    # Expenses table
    c.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id  INTEGER NOT NULL,
            title    TEXT NOT NULL,
            amount   REAL NOT NULL,
            category TEXT NOT NULL,
            date     TEXT NOT NULL,
            note     TEXT DEFAULT ''
        )
    """)

    # Insert default user if none exist
    c.execute("SELECT COUNT(*) FROM users")
    if c.fetchone()[0] == 0:
        c.execute("INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                  ("Alex Kumar", "alex@demo.com", "demo123"))

    # Insert sample expenses if none exist
    c.execute("SELECT COUNT(*) FROM expenses")
    if c.fetchone()[0] == 0:
        samples = [
            (1, "Zomato Dinner",    850,  "Food",          "2026-02-24", "Biryani night"),
            (1, "Ola Cab",          320,  "Travel",        "2026-02-23", "Office commute"),
            (1, "Netflix",          649,  "Entertainment", "2026-02-22", "Monthly sub"),
            (1, "D-Mart Grocery",  2100,  "Shopping",      "2026-02-21", ""),
            (1, "Coffee",           280,  "Food",          "2026-02-20", "Third Wave cafe"),
            (1, "Amazon Order",    1299,  "Shopping",      "2026-02-19", "Earphones"),
            (1, "Rapido Bike",       95,  "Travel",        "2026-02-18", ""),
            (1, "Movie Tickets",    750,  "Entertainment", "2026-02-17", "IMAX"),
            (1, "Swiggy Lunch",     420,  "Food",          "2026-02-16", ""),
            (1, "Gym Membership",  1200,  "Health",        "2026-02-15", "Monthly fee"),
        ]
        c.executemany(
            "INSERT INTO expenses (user_id,title,amount,category,date,note) VALUES (?,?,?,?,?,?)",
            samples
        )

    conn.commit()
    conn.close()


def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row  # Makes rows work like dictionaries
    return conn


# ──────────────────────────────────────────
# Serve the frontend HTML page
# ──────────────────────────────────────────
@app.route("/")
def index():
    return send_from_directory("frontend", "index.html")


# ──────────────────────────────────────────
# AUTH ROUTES
# ──────────────────────────────────────────
@app.route("/api/login", methods=["POST"])
def login():
    data     = request.get_json()
    email    = data.get("email", "")
    password = data.get("password", "")

    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE email=? AND password=?", (email, password)
    ).fetchone()
    conn.close()

    if not user:
        return jsonify({"error": "Wrong email or password"}), 401

    return jsonify({"user_id": user["id"], "name": user["name"], "email": user["email"]})


@app.route("/api/register", methods=["POST"])
def register():
    data     = request.get_json()
    name     = data.get("name", "")
    email    = data.get("email", "")
    password = data.get("password", "")

    if not all([name, email, password]):
        return jsonify({"error": "All fields are required"}), 400

    conn = get_db()
    try:
        conn.execute("INSERT INTO users (name, email, password) VALUES (?,?,?)",
                     (name, email, password))
        conn.commit()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()
        return jsonify({"user_id": user["id"], "name": user["name"], "email": user["email"]})
    except Exception:
        conn.close()
        return jsonify({"error": "Email already registered"}), 409


# ──────────────────────────────────────────
# EXPENSE ROUTES
# ──────────────────────────────────────────
@app.route("/api/expenses", methods=["GET"])
def get_expenses():
    user_id  = request.args.get("user_id")
    category = request.args.get("category")

    conn  = get_db()
    query = "SELECT * FROM expenses WHERE user_id=?"
    args  = [user_id]

    if category:
        query += " AND category=?"
        args.append(category)

    query += " ORDER BY date DESC"
    rows  = conn.execute(query, args).fetchall()
    conn.close()

    return jsonify([dict(r) for r in rows])


@app.route("/api/expenses", methods=["POST"])
def add_expense():
    data = request.get_json()

    conn = get_db()
    conn.execute(
        "INSERT INTO expenses (user_id,title,amount,category,date,note) VALUES (?,?,?,?,?,?)",
        (data["user_id"], data["title"], float(data["amount"]),
         data["category"], data["date"], data.get("note", ""))
    )
    conn.commit()
    new_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    row    = conn.execute("SELECT * FROM expenses WHERE id=?", (new_id,)).fetchone()
    conn.close()

    return jsonify(dict(row)), 201


@app.route("/api/expenses/<int:exp_id>", methods=["DELETE"])
def delete_expense(exp_id):
    user_id = request.args.get("user_id")
    conn    = get_db()
    conn.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (exp_id, user_id))
    conn.commit()
    conn.close()
    return jsonify({"message": "Deleted"})


# ──────────────────────────────────────────
# SUMMARY / ANALYTICS
# ──────────────────────────────────────────
@app.route("/api/summary", methods=["GET"])
def summary():
    user_id = request.args.get("user_id")

    conn     = get_db()
    expenses = conn.execute(
        "SELECT * FROM expenses WHERE user_id=?", (user_id,)
    ).fetchall()
    conn.close()

    total = sum(e["amount"] for e in expenses)

    by_category = {}
    for e in expenses:
        by_category[e["category"]] = by_category.get(e["category"], 0) + e["amount"]

    return jsonify({
        "total":            total,
        "by_category":      by_category,
        "transaction_count": len(expenses)
    })


# ──────────────────────────────────────────
# AI CHAT ROUTE (Gemini)
# ──────────────────────────────────────────
@app.route("/api/chat", methods=["POST"])
def chat():
    data       = request.get_json()
    user_id    = data.get("user_id")
    message    = data.get("message", "")
    history    = data.get("history", [])   # previous messages

    # 1. Get this user's data from the database
    conn     = get_db()
    user     = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    expenses = conn.execute(
        "SELECT * FROM expenses WHERE user_id=? ORDER BY date DESC", (user_id,)
    ).fetchall()
    conn.close()

    # 2. Build a spending summary to give Gemini context
    total = sum(e["amount"] for e in expenses)
    by_cat = {}
    for e in expenses:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + e["amount"]

    recent = expenses[:5]
    recent_text = "\n".join(
        f"- {e['title']}: ₹{e['amount']} ({e['category']}) on {e['date']}"
        for e in recent
    )
    cat_text = "\n".join(f"- {cat}: ₹{amt:,.0f}" for cat, amt in by_cat.items())

    # 3. System prompt — this is how Gemini knows about the user
    system_prompt = f"""
You are a friendly personal finance assistant called SenseBot for {user['name']}.

=== {user['name']}'s REAL SPENDING DATA ===
Total Spent: ₹{total:,.0f}
Number of Transactions: {len(expenses)}

By Category:
{cat_text}

Recent Transactions:
{recent_text}

=== YOUR RULES ===
- Always use the user's real data above when answering
- Be friendly and use their first name
- Use ₹ (Indian Rupee) for all amounts
- Keep answers short and helpful (max 4-5 lines)
- Add a helpful tip when relevant
- Never make up data
"""

    # 4. Build conversation history for Gemini
    gemini_history = []
    for msg in history:
        role    = "user" if msg["role"] == "user" else "model"
        gemini_history.append({"role": role, "parts": [msg["content"]]})

    # 5. Call Gemini API
    try:
        chat_session = model.start_chat(history=gemini_history)
        full_message = system_prompt + "\n\nUser asked: " + message
        response     = chat_session.send_message(full_message)
        reply        = response.text
    except Exception as e:
        reply = f"AI error: {str(e)}"

    return jsonify({"reply": reply})


# ──────────────────────────────────────────
# START THE SERVER
# ──────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    print("\n✅ Database ready!")
    print("🚀 Server running at: http://localhost:5000\n")
    app.run(debug=True, port=5000)
