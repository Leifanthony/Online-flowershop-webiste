# --- Imports ---
from flask import Flask, render_template, request, redirect, url_for, session, flash, g, send_from_directory
import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import json
import secrets
import sys

# --- Configuration ---
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))
DB = "database.db"

# --- Utility Functions ---
def get_db():
    try:
        db = getattr(g, "_database", None)
        if db is None:
            db = g._database = sqlite3.connect(DB)
            db.row_factory = sqlite3.Row
        return db
    except sqlite3.Error as e:
        print(f"Database error: {e}")
        return None

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()

def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'customer',
        created_at TEXT DEFAULT (datetime('now'))
    )""")

    c.execute("""
    CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        price REAL NOT NULL,
        description TEXT,
        stock INTEGER DEFAULT 100,
        image_url TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS cart_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_email TEXT,
        session_id TEXT,
        product_id INTEGER,
        qty INTEGER,
        added_at TEXT DEFAULT (datetime('now'))
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_email TEXT,
        items TEXT,
        total REAL,
        created_at TEXT DEFAULT (datetime('now'))
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT,
        message TEXT,
        created_at TEXT DEFAULT (datetime('now'))
    )
    """)

    conn.commit()

    # Insert sample products if empty
    c.execute("SELECT COUNT(*) as cnt FROM products")
    row = c.fetchone()
    if row and row[0] == 0:
        products = [
            ("Clear Skies Bouquet", 500.0, "Fresh seasonal flowers in pastel tones", 20, "images/clear_skies.jpg"),
            ("Long Stem Red Rose Bouquet", 399.0, "Classic romantic red roses", 30, "images/red_rose.jpg"),
            ("Love at First Sight Bouquet", 699.0, "Luxury mixed bouquet", 10, "images/love_first_sight.jpg"),
            ("Rainbow Tulip Bulb Garden", 1000.0, "Tulip bulbs in assorted colors", 15, "images/rainbow_tulips.jpg"),
        ]
        c.executemany("INSERT INTO products (name,price,description,stock,image_url) VALUES (?,?,?,?,?)", products)
        conn.commit()
        print("✓ Products inserted successfully")

    conn.close()

def reset_db():
    """Reset database and recreate with fresh data"""
    if os.path.exists(DB):
        os.remove(DB)
        print(f"✓ Deleted {DB}")
    init_db()
    ensure_default_admin()
    print("✓ Database reset complete!")

if not os.path.exists(DB):
    print("Creating database...")
    init_db()
else:
    print(f"✓ Database {DB} already exists")

def is_admin():
    return session.get("role") == "admin"

def current_user_email():
    return session.get("email")

def ensure_default_admin():
    with sqlite3.connect(DB) as db:
        c = db.cursor()
        c.execute("SELECT * FROM users WHERE role='admin' LIMIT 1")
        if not c.fetchone():
            admin_email = os.environ.get("ADMIN_EMAIL", "admin@example.com")
            admin_password = os.environ.get("ADMIN_PASSWORD", "admin123")
            c.execute(
                "INSERT INTO users (email, password, role) VALUES (?, ?, 'admin')",
                (admin_email, generate_password_hash(admin_password)),
            )
            db.commit()
            print(f"✓ Admin user created: {admin_email}")

def static_image_url(image_url):
    """Resolve image_url to the correct path under static/ for url_for('static', ...)."""
    import os
    if not image_url:
        return "images/default.jpg"
    # if already a path like 'images/xxx' or 'f1.jpg', check actual filesystem
    static_root = os.path.join(app.root_path, "static")
    # candidate as given
    candidate = os.path.join(static_root, image_url)
    if os.path.exists(candidate):
        # return the same relative path used by url_for
        return image_url
    # if image_url is not prefixed, check in static/images/
    candidate2 = os.path.join(static_root, "images", image_url)
    if os.path.exists(candidate2):
        return os.path.join("images", image_url).replace("\\","/")
    # if image_url already starts with images/, check that path
    if image_url.startswith("images/"):
        cand = os.path.join(static_root, image_url)
        if os.path.exists(cand):
            return image_url
    # fallback to default
    default_path = os.path.join(static_root, "images", "default.jpg")
    if os.path.exists(default_path):
        return "images/default.jpg"
    # last resort, return the original so template can try
    return image_url

def fix_product_image_urls():
    """Ensure products.image_url points to an actual static file (either static/<file> or static/images/<file>)."""
    import os, sqlite3
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    rows = c.execute("SELECT id, name, image_url FROM products").fetchall()
    static_root = os.path.join(os.path.dirname(__file__), "static")
    # mapping for the 4 sample products to possible filenames (f1..f4)
    fallback_map = {
        "Clear Skies Bouquet": ["images/clear_skies.jpg","f1.jpg","images/f1.jpg"],
        "Long Stem Red Rose Bouquet": ["images/red_rose.jpg","f2.jpg","images/f2.jpg"],
        "Love at First Sight Bouquet": ["images/love_first_sight.jpg","f3.jpg","images/f3.jpg"],
        "Rainbow Tulip Bulb Garden": ["images/rainbow_tulips.jpg","f4.jpg","images/f4.jpg"],
    }
    for prod in rows:
        pid, name, current = prod
        chosen = None
        # If current path exists, leave it
        if current:
            if os.path.exists(os.path.join(static_root, current)):
                continue
            if current.startswith("images/") and os.path.exists(os.path.join(static_root, current)):
                continue
        # try fallback candidates
        candidates = fallback_map.get(name, [])
        for cand in candidates:
            # cand may be 'images/x' or 'f1.jpg'
            cand_fs = os.path.join(static_root, cand)
            if os.path.exists(cand_fs):
                chosen = cand.replace("\\","/")
                break
            # also try without images/ prefix in filesystem
            if cand.startswith("images/"):
                short = cand.split("/",1)[1]
                if os.path.exists(os.path.join(static_root, short)):
                    chosen = short.replace("\\","/")
                    break
        if chosen:
            try:
                c.execute("UPDATE products SET image_url=? WHERE id=?", (chosen, pid))
                conn.commit()
                print(f"Updated product {name} image to {chosen}")
            except Exception:
                pass
    conn.close()

# Call fixer after DB init / at startup
if not os.path.exists(DB):
    print("Creating database...")
    init_db()
else:
    print(f"✓ Database {DB} already exists")

# ensure product image paths are valid for your static files
fix_product_image_urls()

# --- Public Routes ---
@app.route("/")
def index():
    db = get_db()
    if not db:
        flash("Database connection error", "danger")
        return render_template("index.html", products=[])
    
    products = db.execute("SELECT * FROM products").fetchall()
    products = [
        dict(row, image_url=static_image_url(row["image_url"])) for row in products
    ]
    return render_template("index.html", products=products)

@app.route("/shop")
def shop():
	db = get_db()
	if not db:
		flash("Database connection error", "danger")
		return render_template("shop.html", products=[])
	products = db.execute("SELECT * FROM products").fetchall()
	products = [ dict(row, image_url=static_image_url(row["image_url"])) for row in products ]
	return render_template("shop.html", products=products)

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/contact", methods=["GET","POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        message = request.form.get("message", "").strip()
        
        if not name or not email or not message:
            flash("All fields are required", "danger")
            return redirect(url_for("contact"))
        
        db = get_db()
        if db:
            db.execute("INSERT INTO messages (name,email,message) VALUES (?,?,?)",(name,email,message))
            db.commit()
            flash("Message received — thank you!", "success")
        return redirect(url_for("contact"))
    return render_template("contact.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()
        
        if not email or not password:
            flash("Please provide email and password", "danger")
            return redirect(url_for("register"))
        
        if len(password) < 6:
            flash("Password must be at least 6 characters", "danger")
            return redirect(url_for("register"))
        
        hashed = generate_password_hash(password)
        db = get_db()
        if db:
            try:
                db.execute("INSERT INTO users (email,password) VALUES (?,?)", (email, hashed))
                db.commit()
                flash("✓ Account created successfully! Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Email already registered", "danger")
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        
        db = get_db()
        if not db:
            flash("Database connection error", "danger")
            return redirect(url_for("login"))
        
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password"], password):
            session["email"] = user["email"]
            session["role"] = user["role"]
            flash("✓ Logged in successfully! Welcome back.", "success")
            return redirect(url_for("index"))
        flash("Invalid credentials", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out", "info")
    return redirect(url_for("index"))

@app.route("/index.html")
def index_html():
    return redirect(url_for("index"))

@app.route("/shop.html")
def shop_html():
    return redirect(url_for("shop"))

@app.route("/About.html")
def about_html():
    return redirect(url_for("about"))

@app.route("/contact.html")
def contact_html():
    return redirect(url_for("contact"))

@app.route("/checkout.html")
def checkout_html():
    return redirect(url_for("checkout"))

# Serve logo when templates reference it relatively (e.g. "f7.webp" from /about or /contact)
@app.route("/about/f7.webp")
@app.route("/contact/f7.webp")
@app.route("/checkout/f7.webp")
def serve_page_logo():
    return send_from_directory(os.path.join(app.root_path, "static"), "f7.webp")

# --- Cart Routes ---
@app.route("/cart/add", methods=["POST"])
def add_to_cart():
    # Check if user is logged in
    if not current_user_email():
        flash("Please log in to add items to cart", "warning")
        return redirect(url_for("login"))
    
    db = get_db()
    if not db:
        flash("Database error", "danger")
        return redirect(request.referrer or url_for("index"))
    
    try:
        product_id = int(request.form.get("product_id", 0))
        qty = int(request.form.get("qty", 1))
    except (TypeError, ValueError):
        flash("Invalid product or quantity", "danger")
        return redirect(request.referrer or url_for("index"))

    if qty <= 0:
        flash("Quantity must be at least 1", "danger")
        return redirect(request.referrer or url_for("index"))

    product = db.execute("SELECT stock FROM products WHERE id=?", (product_id,)).fetchone()
    if not product:
        flash("Product not found", "danger")
        return redirect(request.referrer or url_for("index"))
    
    if qty > product["stock"]:
        flash(f"Only {product['stock']} items in stock", "danger")
        return redirect(request.referrer or url_for("index"))

    user_email = current_user_email()
    session_id = session.get("session_id")
    if not session_id:
        session_id = secrets.token_hex(16)
        session["session_id"] = session_id

    if user_email:
        existing = db.execute(
            "SELECT * FROM cart_items WHERE user_email=? AND product_id=?",
            (user_email, product_id)
        ).fetchone()
        if existing:
            new_qty = existing["qty"] + qty
            if new_qty > product["stock"]:
                flash(f"Only {product['stock']} items available", "danger")
                return redirect(request.referrer or url_for("index"))
            db.execute(
                "UPDATE cart_items SET qty = ? WHERE id = ?",
                (new_qty, existing["id"])
            )
        else:
            db.execute(
                "INSERT INTO cart_items (user_email, product_id, qty) VALUES (?, ?, ?)",
                (user_email, product_id, qty)
            )
    else:
        existing = db.execute(
            "SELECT * FROM cart_items WHERE session_id=? AND product_id=?",
            (session_id, product_id)
        ).fetchone()
        if existing:
            new_qty = existing["qty"] + qty
            if new_qty > product["stock"]:
                flash(f"Only {product['stock']} items available", "danger")
                return redirect(request.referrer or url_for("index"))
            db.execute(
                "UPDATE cart_items SET qty = ? WHERE id = ?",
                (new_qty, existing["id"])
            )
        else:
            db.execute(
                "INSERT INTO cart_items (session_id, product_id, qty) VALUES (?, ?, ?)",
                (session_id, product_id, qty)
            )

    db.commit()
    flash("Added to cart", "success")
    return redirect(request.referrer or url_for("index"))

@app.route("/cart")
def view_cart():
    db = get_db()
    if not db:
        return render_template("cartsummary.html", cart_items=[], total=0)
    
    user_email = current_user_email()
    session_id = session.get("session_id")

    if user_email:
        rows = db.execute("""
            SELECT ci.id, ci.qty, p.id as product_id, p.name, p.price, p.image_url
            FROM cart_items ci
            JOIN products p ON p.id = ci.product_id
            WHERE ci.user_email = ?
        """, (user_email,)).fetchall()
    elif session_id:
        rows = db.execute("""
            SELECT ci.id, ci.qty, p.id as product_id, p.name, p.price, p.image_url
            FROM cart_items ci
            JOIN products p ON p.id = ci.product_id
            WHERE ci.session_id = ?
        """, (session_id,)).fetchall()
    else:
        rows = []

    cart_items = [
        dict(row, image_url=static_image_url(row["image_url"])) for row in rows
    ]
    total = sum(row["price"] * row["qty"] for row in cart_items) if cart_items else 0
    return render_template("cartsummary.html", cart_items=cart_items, total=total)

@app.route("/cart/update", methods=["POST"])
def update_cart():
    db = get_db()
    if not db:
        flash("Database error", "danger")
        return redirect(url_for("view_cart"))
    
    try:
        cart_id = int(request.form.get("cart_id", 0))
        qty = int(request.form.get("qty", 1))
        
        if cart_id <= 0 or qty <= 0:
            db.execute("DELETE FROM cart_items WHERE id=?", (cart_id,))
        else:
            db.execute("UPDATE cart_items SET qty=? WHERE id=?", (qty, cart_id))
    except (ValueError, TypeError):
        flash("Invalid quantity", "danger")
        return redirect(url_for("view_cart"))
    
    db.commit()
    flash("Cart updated", "success")
    return redirect(url_for("view_cart"))

@app.route("/cart/remove/<int:cart_id>", methods=["POST"])
def remove_cart_item(cart_id):
    db = get_db()
    if db:
        db.execute("DELETE FROM cart_items WHERE id=?", (cart_id,))
        db.commit()
    flash("Item removed", "info")
    return redirect(url_for("view_cart"))

@app.route("/checkout", methods=["GET","POST"])
def checkout():
    db = get_db()
    if not db:
        flash("Database error", "danger")
        return redirect(url_for("view_cart"))
    
    user_email = current_user_email()
    session_id = session.get("session_id")

    if user_email:
        items_rows = db.execute("""
            SELECT ci.qty, p.id as product_id, p.name, p.price, p.image_url
            FROM cart_items ci JOIN products p ON p.id = ci.product_id
            WHERE ci.user_email = ?
        """, (user_email,)).fetchall()
    else:
        items_rows = db.execute("""
            SELECT ci.qty, p.id as product_id, p.name, p.price, p.image_url
            FROM cart_items ci JOIN products p ON p.id = ci.product_id
            WHERE ci.session_id = ?
        """, (session_id or "",)).fetchall()

    items_rows = [
        dict(row, image_url=static_image_url(row["image_url"])) for row in items_rows
    ]

    if request.method == "POST":
        if not items_rows:
            flash("Cart is empty", "warning")
            return redirect(url_for("view_cart"))
        
        items = []
        total = 0.0
        for r in items_rows:
            items.append({
                "product_id": r["product_id"],
                "name": r["name"],
                "price": r["price"],
                "qty": r["qty"]
            })
            total += r["price"] * r["qty"]

        db.execute("INSERT INTO orders (customer_email, items, total, created_at) VALUES (?,?,?,?)",
            (user_email or "guest", json.dumps(items), total, datetime.utcnow().isoformat()))

        if user_email:
            db.execute("DELETE FROM cart_items WHERE user_email=?", (user_email,))
        else:
            db.execute("DELETE FROM cart_items WHERE session_id=?", (session_id or "",))

        db.commit()
        flash("Order placed — thank you!", "success")
        return redirect(url_for("index"))

    total = sum(r["price"] * r["qty"] for r in items_rows) if items_rows else 0
    return render_template("checkout.html", items=items_rows, total=total)

# --- Admin Routes ---
@app.route("/admin")
def admin_dashboard():
    if not is_admin():
        flash("Admin only area", "danger")
        return redirect(url_for("login"))
    db = get_db()
    if not db:
        return render_template("admin_dashboard.html", users=[], orders=[], messages=[])
    
    users = db.execute("SELECT id,email,role,created_at FROM users").fetchall()
    orders = db.execute("SELECT id, customer_email, items, total, created_at FROM orders ORDER BY created_at DESC").fetchall()
    messages = db.execute("SELECT id,name,email,message,created_at FROM messages ORDER BY created_at DESC").fetchall()
    return render_template("admin_dashboard.html", users=users, orders=orders, messages=messages)

@app.route("/admin/delete_user/<int:user_id>", methods=["POST"])
def admin_delete_user(user_id):
    if not is_admin():
        flash("Admin only", "danger")
        return redirect(url_for("index"))
    db = get_db()
    if db:
        db.execute("DELETE FROM users WHERE id=?", (user_id,))
        db.commit()
        flash("User deleted", "info")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/delete_order/<int:order_id>", methods=["POST"])
def admin_delete_order(order_id):
    if not is_admin():
        flash("Admin only", "danger")
        return redirect(url_for("index"))
    db = get_db()
    if db:
        db.execute("DELETE FROM orders WHERE id=?", (order_id,))
        db.commit()
        flash("Order deleted", "info")
    return redirect(url_for("admin_dashboard"))

@app.route("/order/<int:order_id>")
def view_order(order_id):
    db = get_db()
    if not db:
        flash("Database error", "danger")
        return redirect(url_for("index"))
    
    order = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not order:
        flash("Order not found", "danger")
        return redirect(url_for("index"))
    items = json.loads(order["items"]) if order["items"] else []
    return render_template("order_view.html", order=order, items=items)

@app.route("/debug/images")
def debug_images():
    """Debug route to check if images exist and database is correct"""
    db = get_db()
    if not db:
        return "<h1>Database Error</h1>"
    
    products = db.execute("SELECT id, name, image_url FROM products").fetchall()
    result = "<h1>Debug: Product Images</h1><ul>"
    for product in products:
        image_path = os.path.join("static", product["image_url"])
        exists = os.path.exists(image_path)
        status = "✓" if exists else "✗"
        result += f"<li>{status} {product['name']}: {product['image_url']}</li>"
    result += "</ul>"
    return result

# --- Main Execution ---
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--reset-db":
        reset_db()
        sys.exit(0)
    
    ensure_default_admin()
    app.run(debug=True, host="0.0.0.0")

