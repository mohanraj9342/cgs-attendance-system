-- Supabase SQL Schema for CGS Attendance System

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
    compoff_balance INTEGER DEFAULT 0,
    work_mode TEXT DEFAULT 'Office',
    remote_address TEXT,
    remote_lat REAL,
    remote_lon REAL,
    vacation_days_total INTEGER DEFAULT 20,
    sick_days_total INTEGER DEFAULT 12,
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
    attendance_type TEXT DEFAULT 'Regular',
    image_path_checkin TEXT,
    image_path_checkout TEXT,
    compoff_credited INTEGER DEFAULT 0,
    -- Session 2 Fields
    s2_check_in_time TIME,
    s2_check_out_time TIME,
    s2_check_in_photo TEXT,
    s2_check_out_photo TEXT,
    s2_check_in_location TEXT,
    s2_check_out_location TEXT,
    s2_check_in_address TEXT,
    s2_check_out_address TEXT,
    s2_check_in_latitude REAL,
    s2_check_in_longitude REAL,
    s2_check_out_latitude REAL,
    s2_check_out_longitude REAL,
    s2_image_path_checkin TEXT,
    s2_image_path_checkout TEXT,
    -- Session 3 Fields
    s3_check_in_time TIME,
    s3_check_out_time TIME,
    s3_check_in_photo TEXT,
    s3_check_out_photo TEXT,
    s3_check_in_location TEXT,
    s3_check_out_location TEXT,
    s3_check_in_address TEXT,
    s3_check_out_address TEXT,
    s3_check_in_latitude REAL,
    s3_check_in_longitude REAL,
    s3_check_out_latitude REAL,
    s3_check_out_longitude REAL,
    s3_image_path_checkin TEXT,
    s3_image_path_checkout TEXT,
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


-- 12. Create holidays table
CREATE TABLE IF NOT EXISTS holidays (
    holiday_id SERIAL PRIMARY KEY,
    holiday_name TEXT NOT NULL,
    holiday_date DATE NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 12. Insert Demo Users (Optional: generate hashes with werkzeug.security.generate_password_hash)
-- INSERT INTO users (username, password, employee_name, role) VALUES ('admin', '<scrypt-or-pbkdf2-hash>', 'System Admin', 'admin') ON CONFLICT (username) DO NOTHING;
