# CGS Attendance System

A full-stack employee attendance, leave, work-from-home (WFH), site-visit, and comp-off management system built with **Flask**, **PostgreSQL (Supabase)**, **Cloudinary**, and a **Vanilla JS / HTML / CSS** frontend.

---

## Features

- **Role-Based Access Control:** Separate workflows for `admin`, `employee`, and `parttime` (multi-session check-in/check-out) accounts.
- **Photo & Geolocation Check-In/Out:**
  - Captures attendance photos and uploads them to **Cloudinary** (with an automatic 90-day background cleanup job).
  - 3-tier geolocation fallback (high-accuracy GPS, network/low-accuracy, cached) for compatibility across modern and older mobile devices.
  - Reverse geocoding via **Google Maps Geocoding API** with an **OpenStreetMap Nominatim** fallback.
- **Leave Management & Dynamic Accrual:**
  - Monthly leave accrual (1 leave/month) with automatic yearly reset and half-day/full-day support.
  - Real-time balance warnings when an employee's request exceeds accrued leaves.
- **WFH, Site Visits & Comp-Off:** Submit and approve remote work requests, site visits, and compensatory off requests/credits.
- **Admin Dashboard & Reporting:** Manage employees, holidays, company settings, attendance grids, and monthly reports.
- **Supabase Keepalive Automation:** GitHub Actions workflow (`.github/workflows/keepalive.yml`) pings `/api/ping` twice daily so the free-tier Supabase database stays active.

---

## Tech Stack

- **Backend:** Python, Flask, Gunicorn, `psycopg2`, Flask-CORS, Flask-Limiter
- **Database:** PostgreSQL (Supabase)
- **Media Storage:** Cloudinary
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (deployed on Vercel)
- **CI/Automation:** GitHub Actions

---

## Security Highlights

- **Password Hashing:** `werkzeug.security` (`generate_password_hash` / `check_password_hash`).
- **Authentication:** `HttpOnly` / `SameSite=None` / `Secure` session cookies paired with **HMAC-SHA256 signed Bearer tokens** for cross-origin reliability.
- **Rate Limiting:** Login endpoint protected with `@limiter.limit("5 per minute")`.
- **SQL Injection Protection:** Parameterized `%s` queries throughout `app.py`.
- **Strict CORS:** Exact-match origin allowlist configured via `FRONTEND_URL` and production domains.

---

## Project Structure

```text
.
├── .github/workflows/
│   └── keepalive.yml        # Scheduled Supabase keepalive ping
├── frontend/
│   ├── css/styles.css       # Shared styles
│   ├── js/
│   │   ├── api.js           # API client & Bearer token handling
│   │   ├── auth.js          # Auth guards & UI helpers
│   │   ├── common.js        # Shared utilities & geolocation helpers
│   │   ├── admin-app.js     # Admin dashboard logic
│   │   └── employee-app.js  # Employee dashboard logic
│   ├── index.html           # Login entry point
│   ├── dashboard.html       # Employee dashboard
│   ├── attendance.html      # Attendance history view
│   └── admin.html           # Admin panel
├── app.py                   # Flask API server
├── migrate_db.py            # Part-time session DB migration helper
├── supabase_schema.sql      # PostgreSQL schema
├── update_schema.sql        # Incremental SQL schema updates
├── requirements.txt         # Python dependencies
├── Procfile                 # Render/Gunicorn start command
└── .env.example             # Environment variable template
```

---

## Local Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/mohanraj9342/cgs-attendance-system.git
   cd cgs-attendance-system
   ```

2. **Install Python dependencies:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Fill in your values in `.env`:
   - `FLASK_ENV` (`development` locally, `production` on Render)
   - `SECRET_KEY` (strong random string — required in production)
   - `DATABASE_URL` (Supabase PostgreSQL connection URI)
   - `FRONTEND_URL` (e.g. `http://localhost:3000` locally or your Vercel URL)
   - `GOOGLE_MAPS_API_KEY` *(optional — falls back to OpenStreetMap Nominatim)*
   - `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` *(optional — for photo uploads)*

4. **Initialize the database:**
   Run `supabase_schema.sql` (and `update_schema.sql` if needed) in your Supabase SQL Editor.

5. **Run the backend:**
   ```bash
   python app.py
   ```
   Serve the `frontend/` directory with any static server (e.g. `python3 -m http.server 3000` inside `frontend/`).

---

## Deployment

- **Backend (Render):** Uses `Procfile` (`gunicorn app:app`). Set `FLASK_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, `FRONTEND_URL`, and Cloudinary/Maps keys in Render environment variables.
- **Frontend (Vercel):** Deploy the `frontend/` directory.
- **Keepalive Action:** Add `APP_URL` (your Render backend URL) under **GitHub → Settings → Secrets and variables → Actions** to enable `.github/workflows/keepalive.yml`.
