-- ============================================================
-- CGS Attendance System: Soft Delete Migration
-- Run this in your Supabase SQL Editor (Dashboard > SQL Editor)
-- ============================================================

-- Step 1: Add is_active column to users table
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;

-- Step 2: Make sure all existing users are marked as active
UPDATE users SET is_active = TRUE WHERE is_active IS NULL;

-- Done! Now 'deleting' an employee just sets is_active = FALSE,
-- preserving all their attendance, leave, and other records.

-- ============================================================
-- HOW TO ACCESS THE DELETED EMPLOYEE'S ATTENDANCE RECORDS:
-- Use these queries directly in the Supabase SQL Editor
-- ============================================================

-- List all inactive (soft-deleted) employees:
SELECT user_id, username, employee_name, department, updated_at AS deactivated_at
FROM users
WHERE COALESCE(is_active, TRUE) = FALSE
ORDER BY updated_at DESC;

-- View attendance records for a specific inactive employee (replace USER_ID):
-- SELECT * FROM attendance WHERE user_id = USER_ID ORDER BY date DESC;

-- View ALL attendance records including inactive employees:
SELECT u.employee_name, u.username, a.date, a.check_in_time, a.check_out_time,
       a.status, a.duration_minutes
FROM attendance a
JOIN users u ON a.user_id = u.user_id
WHERE COALESCE(u.is_active, TRUE) = FALSE
ORDER BY a.date DESC;
