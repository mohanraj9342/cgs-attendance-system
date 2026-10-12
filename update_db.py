import os
import psycopg2
from dotenv import load_dotenv

load_dotenv()
DATABASE_URL = os.getenv('DATABASE_URL')

try:
    conn = psycopg2.connect(DATABASE_URL, sslmode='require')
    conn.autocommit = True
    cursor = conn.cursor()
    
    queries = [
        "ALTER TABLE leave_requests ADD COLUMN IF NOT EXISTS leave_duration VARCHAR(50) DEFAULT 'full_day';",
        "ALTER TABLE leave_requests ADD COLUMN IF NOT EXISTS half_day_session VARCHAR(50);"
    ]
    
    for q in queries:
        cursor.execute(q)
        print(f'Executed: {q}')
    
    print('DB updated successfully.')
except Exception as e:
    print(f'Error: {e}')
finally:
    if 'conn' in locals() and conn:
        conn.close()
