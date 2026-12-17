import sqlite3
import os

def _db_path():
    explicit = os.environ.get("DB_PATH")
    if explicit:
        return explicit
    # FadeHost keeps /data across deploys and restarts; fall back to the code dir elsewhere.
    if os.path.isdir("/data") and os.access("/data", os.W_OK):
        return "/data/bot_database.db"
    return "bot_database.db"


DB_NAME = _db_path()

def get_connection():
    return sqlite3.connect(DB_NAME, check_same_thread=False)

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # إنشاء جدول المستخدمين
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            is_banned INTEGER DEFAULT 0,
            join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            downloads_count INTEGER DEFAULT 0
        )
    ''')
    
    # محاولة إضافة عمود is_admin إذا لم يكن موجوداً
    try:
        cursor.execute('ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0')
    except sqlite3.OperationalError:
        # العمود موجود بالفعل
        pass

    conn.commit()
    conn.close()

def add_user(user_id, username, first_name):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT OR IGNORE INTO users (user_id, username, first_name)
        VALUES (?, ?, ?)
    ''', (user_id, username, first_name))
    
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    
    conn.close()
    return user

def is_banned(user_id):
    user = get_user(user_id)
    if user and user[3] == 1: # user[3] is is_banned
        return True
    return False

def is_admin(user_id):
    user = get_user(user_id)
    # IndexError in case user was fetched before is_admin column was added, but our try-except in init_db handles it
    if user and len(user) > 6 and user[6] == 1: 
        return True
    return False

def promote_admin(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET is_admin = 1 WHERE user_id = ?', (user_id,))
    rows_affected = cursor.rowcount
    
    conn.commit()
    conn.close()
    return rows_affected > 0

def demote_admin(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET is_admin = 0 WHERE user_id = ?', (user_id,))
    rows_affected = cursor.rowcount
    
    conn.commit()
    conn.close()
    return rows_affected > 0

def ban_user(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET is_banned = 1 WHERE user_id = ?', (user_id,))
    rows_affected = cursor.rowcount
    
    conn.commit()
    conn.close()
    return rows_affected > 0

def unban_user(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET is_banned = 0 WHERE user_id = ?', (user_id,))
    rows_affected = cursor.rowcount
    
    conn.commit()
    conn.close()
    return rows_affected > 0

def increment_download(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET downloads_count = downloads_count + 1 WHERE user_id = ?', (user_id,))
    
    conn.commit()
    conn.close()

def get_stats():
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT COUNT(*) FROM users')
    total_users = cursor.fetchone()[0]
    
    cursor.execute('SELECT SUM(downloads_count) FROM users')
    total_downloads = cursor.fetchone()[0]
    if not total_downloads:
        total_downloads = 0
        
    cursor.execute('SELECT COUNT(*) FROM users WHERE is_admin = 1')
    total_admins = cursor.fetchone()[0]
        
    conn.close()
    return {"total_users": total_users, "total_downloads": total_downloads, "total_admins": total_admins}

def get_all_users():
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT user_id FROM users')
    users = cursor.fetchall()
    
    conn.close()
    return [u[0] for u in users]

def get_users_page(limit=10, offset=0):
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT user_id, first_name, username FROM users ORDER BY join_date DESC LIMIT ? OFFSET ?', (limit, offset))
    users = cursor.fetchall()
    
    cursor.execute('SELECT COUNT(*) FROM users')
    total_count = cursor.fetchone()[0]
    
    conn.close()
    return users, total_count

