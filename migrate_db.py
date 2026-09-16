import os
import psycopg2
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    print("Error: DATABASE_URL environment variable is missing.")
    exit(1)

def migrate():
    print(f"Connecting to database...")
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        conn.autocommit = True
        cursor = conn.cursor()
        
        columns_to_add = [
            ("s2_check_in_time", "TIME"),
            ("s2_check_out_time", "TIME"),
            ("s2_check_in_photo", "TEXT"),
            ("s2_check_out_photo", "TEXT"),
            ("s2_check_in_location", "TEXT"),
            ("s2_check_out_location", "TEXT"),
            ("s2_check_in_address", "TEXT"),
            ("s2_check_out_address", "TEXT"),
            ("s2_check_in_latitude", "REAL"),
            ("s2_check_in_longitude", "REAL"),
            ("s2_check_out_latitude", "REAL"),
            ("s2_check_out_longitude", "REAL"),
            ("s2_image_path_checkin", "TEXT"),
            ("s2_image_path_checkout", "TEXT"),
            
            ("s3_check_in_time", "TIME"),
            ("s3_check_out_time", "TIME"),
            ("s3_check_in_photo", "TEXT"),
            ("s3_check_out_photo", "TEXT"),
            ("s3_check_in_location", "TEXT"),
            ("s3_check_out_location", "TEXT"),
            ("s3_check_in_address", "TEXT"),
            ("s3_check_out_address", "TEXT"),
            ("s3_check_in_latitude", "REAL"),
            ("s3_check_in_longitude", "REAL"),
            ("s3_check_out_latitude", "REAL"),
            ("s3_check_out_longitude", "REAL"),
            ("s3_image_path_checkin", "TEXT"),
            ("s3_image_path_checkout", "TEXT")
        ]
        
        for col_name, col_type in columns_to_add:
            try:
                cursor.execute(f"ALTER TABLE attendance ADD COLUMN {col_name} {col_type};")
                print(f"Added column {col_name}")
            except psycopg2.errors.DuplicateColumn:
                print(f"Column {col_name} already exists, skipping.")
            except Exception as e:
                print(f"Error adding {col_name}: {e}")
        
        print("Migration completed successfully.")
        
    except Exception as e:
        print(f"Connection failed: {e}")
    finally:
        if 'conn' in locals() and conn:
            conn.close()

if __name__ == '__main__':
    migrate()
