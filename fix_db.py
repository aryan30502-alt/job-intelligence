import sqlite3
import database

def fix_scrape_logs():
    print("Dropping legacy scrape_logs table...")
    with database.get_connection() as conn:
        conn.execute("DROP TABLE IF EXISTS scrape_logs")
    
    print("Re-initializing database schema...")
    database.init_db()
    print("Database schema fixed successfully!")

if __name__ == "__main__":
    fix_scrape_logs()
