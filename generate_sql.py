from werkzeug.security import generate_password_hash

DEMO_USERS = [
    {'username': 'francis', 'password': 'francis123', 'employee_name': 'Francis Johnson', 'role': 'admin'},
    {'username': 'pradeep', 'password': 'pradeep123', 'employee_name': 'Pradeep Kumar', 'role': 'employee'},
    {'username': 'sounthar', 'password': 'sounthar123', 'employee_name': 'Sounthar S', 'role': 'employee'},
    {'username': 'aadhi', 'password': 'aadhi123', 'employee_name': 'Aadhi P', 'role': 'employee'},
]

sql = """-- Supabase SQL Schema for CGS Attendance System

-- 1. Create users table
CREATE TABLE IF NOT EXISTS users (
    user_id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    employee_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'employee',
    email TEXT,
    phone TEXT,
    department TEXT DEFAULT 'General',
    geofence_status TEXT DEFAULT 'none',
    compoff_balance INTEGER DEFAULT 0,
    work_mode TEXT DEFAULT 'Office',
    remote_address TEXT,
    remote_lat REAL,
    remote_lon REAL,
    vacation_days_total INTEGER DEFAULT 0,
    sick_days_total INTEGER DEFAULT 0,
    vacation_days_taken INTEGER DEFAULT 0,
    sick_days_taken INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Create attendance table
CREATE TABLE IF NOT EXISTS attendance (
    attendance_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    date DATE NOT NULL,
    check_in_time TIME,
    check_out_time TIME,
    check_in_photo TEXT,
    check_out_photo TEXT,
    check_in_location TEXT,
    check_out_location TEXT,
    check_in_address TEXT,
    check_out_address TEXT,
    check_in_latitude REAL,
    check_in_longitude REAL,
    check_out_latitude REAL,
    check_out_longitude REAL,
    check_in_timestamp TIMESTAMP,
    check_out_timestamp TIMESTAMP,
    duration_minutes INTEGER,
    status TEXT DEFAULT 'pending',
    geofence_status TEXT DEFAULT 'valid',
    attendance_type TEXT DEFAULT 'Regular',
    image_path_checkin TEXT,
    image_path_checkout TEXT,
    compoff_credited INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, date)
);

-- 3. Create leaves table
CREATE TABLE IF NOT EXISTS leaves (
    leave_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    leave_type TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4. Create geofence_requests table
CREATE TABLE IF NOT EXISTS geofence_requests (
    request_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    request_date DATE NOT NULL,
    latitude REAL,
    longitude REAL,
    location_name TEXT,
    reason TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Create compoff_requests table
CREATE TABLE IF NOT EXISTS compoff_requests (
    request_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    work_date DATE,
    request_date DATE NOT NULL,
    reason TEXT,
    status TEXT DEFAULT 'pending',
    review_date TIMESTAMP,
    reviewed_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 6. Create leave_requests table
CREATE TABLE IF NOT EXISTS leave_requests (
    leave_request_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    leave_type TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason TEXT,
    status TEXT DEFAULT 'pending',
    reviewed_by INTEGER,
    review_date TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 7. Create remote_work_requests table
CREATE TABLE IF NOT EXISTS remote_work_requests (
    request_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 8. Create site_visits table
CREATE TABLE IF NOT EXISTS site_visits (
    visit_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    site_name TEXT NOT NULL,
    visit_date DATE,
    purpose TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 9. Create sites table
CREATE TABLE IF NOT EXISTS sites (
    site_id SERIAL PRIMARY KEY,
    site_name TEXT NOT NULL UNIQUE,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    radius_km REAL DEFAULT 1.0,
    status TEXT DEFAULT 'active',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 10. Create company_settings table
CREATE TABLE IF NOT EXISTS company_settings (
    setting_id SERIAL PRIMARY KEY,
    setting_key TEXT NOT NULL UNIQUE,
    setting_value TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 11. Create holidays table
CREATE TABLE IF NOT EXISTS holidays (
    holiday_id SERIAL PRIMARY KEY,
    holiday_name TEXT NOT NULL,
    holiday_date DATE NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 12. Insert Demo Users (Passwords are hashed with scrypt for Flask compatibility)
"""

for user in DEMO_USERS:
    hashed_password = generate_password_hash(user['password'], method='scrypt')
    sql += f"INSERT INTO users (username, password, employee_name, role) VALUES ('{user['username']}', '{hashed_password}', '{user['employee_name']}', '{user['role']}') ON CONFLICT (username) DO NOTHING;\n"

with open('supabase_schema.sql', 'w') as f:
    f.write(sql)
    
print("Successfully generated supabase_schema.sql")
