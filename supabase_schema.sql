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
    geofence_status TEXT DEFAULT 'none',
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

-- 11. Create geofence_assignments table
CREATE TABLE IF NOT EXISTS geofence_assignments (
    assignment_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    assigned_date DATE NOT NULL,
    start_time TIME NOT NULL DEFAULT '09:00',
    end_time TIME NOT NULL DEFAULT '18:00',
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, assigned_date)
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

-- 12. Insert Demo Users (Passwords are hashed with scrypt for Flask compatibility)
INSERT INTO users (username, password, employee_name, role) VALUES ('francis', 'scrypt:32768:8:1$8JAisXN5cx5cLrEi$19ddbfdc7bcc44c915f5d27a4fc50c30757857291a79278ab6924c9b8dc89fe81f4b18266a861f6ec880cb258521e0d3cb34abd8cd375f01ae6ca30e63b25094', 'Francis Johnson', 'admin') ON CONFLICT (username) DO NOTHING;
INSERT INTO users (username, password, employee_name, role) VALUES ('pradeep', 'scrypt:32768:8:1$J3wsHmWEvrL7IdeS$a578cf4dcd80ee53c45d237b15115a23424aea637fa532d77fabf475662fb6722f86d1c9c23758f0972b08ce8d0ea1119315e3a307ceebc3146f644173765e16', 'Pradeep', 'employee') ON CONFLICT (username) DO NOTHING;
INSERT INTO users (username, password, employee_name, role) VALUES ('sounthar', 'scrypt:32768:8:1$vGLkCDu04g1lSaX8$7d99668df0e01198db92147691941a3e9212d07b693ef96f1a8644fe20a8a6884fd0073d6a4e3e11ef0c95b42a99668deb7a25bb6756357022eca588fd63c75b', 'Sounthar', 'employee') ON CONFLICT (username) DO NOTHING;
INSERT INTO users (username, password, employee_name, role) VALUES ('aadhi', 'scrypt:32768:8:1$3Tal5g2sUy7dpsWJ$40003676fe139bcfa0f34f973aa9ed837996797b4748d44f4015d7d54de6cfcc4fcbb8c26899ce12a61dbc518752cf4cba176498c80c65a7a6f14cd0c13de612', 'Aadhi', 'employee') ON CONFLICT (username) DO NOTHING;
