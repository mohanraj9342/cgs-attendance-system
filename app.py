from flask import Flask, request, redirect, url_for, session, jsonify, flash
import psycopg2
import psycopg2.extras
import os
from datetime import datetime, date, timedelta, time as dt_time
from zoneinfo import ZoneInfo
import base64
import requests
import json
import math
import calendar
from dotenv import load_dotenv
import logging
from werkzeug.security import generate_password_hash, check_password_hash
from flask_wtf.csrf import CSRFProtect
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import threading
import cloudinary
import cloudinary.uploader
# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)

# ✅ Custom JSON Encoder for datetime, time, and date objects
try:
    from flask.json.provider import DefaultJSONProvider
    class CustomJSONProvider(DefaultJSONProvider):
        def default(self, obj):
            if isinstance(obj, (datetime, date, dt_time)):
                return str(obj)
            if isinstance(obj, timedelta):
                return str(obj)
            return super().default(obj)
    app.json = CustomJSONProvider(app)
except ImportError:
    from flask.json import JSONEncoder
    class CustomJSONEncoder(JSONEncoder):
        def default(self, obj):
            if isinstance(obj, (datetime, date, dt_time)):
                return str(obj)
            if isinstance(obj, timedelta):
                return str(obj)
            return super().default(obj)
    app.json_encoder = CustomJSONEncoder

# ✅ Enhanced CORS for Render + Vercel production deployment
frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
CORS(app, supports_credentials=True, resources={r"/*": {
    "origins": [frontend_url, "http://localhost:3000", "http://localhost:5000", "https://cgs-attendance-system.vercel.app", "https://login.cgs-green.com"],
    "allow_headers": ["Content-Type", "X-CSRFToken", "X-Requested-With", "Accept", "Authorization", "X-User-Id", "X-User-Role", "X-Username"]
}})

# ✅ Secret Key — MUST be set via environment variable in production
_secret_key = os.getenv('SECRET_KEY')
if not _secret_key and os.getenv('FLASK_ENV') == 'production':
    raise RuntimeError('SECRET_KEY environment variable is required in production!')
app.config['SECRET_KEY'] = _secret_key or 'dev-only-secret-key-' + os.urandom(8).hex()
app.secret_key = app.config['SECRET_KEY']

# ✅ CSRF Protection — Disabled because the frontend uses JSON API calls with
# credentials:include. CSRF is mitigated by strict CORS origin checks +
# JSON Content-Type requirement (which triggers CORS preflight on all browsers).
app.config['WTF_CSRF_ENABLED'] = False

# ✅ Production-Safe Session Configuration
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'None' if os.getenv('FLASK_ENV') == 'production' else 'Lax'
app.config['SESSION_COOKIE_SECURE'] = True if os.getenv('FLASK_ENV') == 'production' else False
# For Netlify + Render: Domain should NOT be set to allow cross-origin cookies
app.config['SESSION_COOKIE_DOMAIN'] = None
app.config['SESSION_REFRESH_EACH_REQUEST'] = True  # Refresh session on each request to prevent expiry
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)

# ✅ Add CORS headers for AJAX requests with production support
@app.after_request
def after_request(response):
    # ✅ Security Headers (Hardened for Production)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'camera=(self), geolocation=(self)'
    if os.getenv('FLASK_ENV') == 'production':
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    
    # Cache control for all responses
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    
    # CORS headers - Accept Vercel frontend, localhost for dev
    origin = request.headers.get('Origin')
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
    
    allowed_origins = [
        frontend_url,
        'http://localhost:8000',
        'http://localhost:3000',
        'http://localhost:5000',
        'https://cgs-attendance-system.vercel.app',
        'https://login.cgs-green.com'
    ]
    
    # Check if origin is allowed
    is_allowed = False
    if origin:
        if origin in allowed_origins or origin.endswith('.vercel.app') or 'vercel' in origin:
            is_allowed = True
    
    if is_allowed or not origin:
        target_origin = origin if origin else 'https://cgs-attendance-system.vercel.app'
        response.headers['Access-Control-Allow-Origin'] = target_origin
        response.headers['Access-Control-Allow-Credentials'] = 'true'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type, X-CSRFToken, X-Requested-With, Accept, Authorization, X-User-Id, X-User-Role, X-Username'
    
    return response

# ✅ PostgreSQL Configuration for Render + Supabase
DATABASE_URL = os.getenv("DATABASE_URL")

# For development, provide a fallback or require it to be set
if not DATABASE_URL and os.getenv('FLASK_ENV') != 'production':
    logger.warning("DATABASE_URL not set. Set it for Supabase PostgreSQL.")

# ✅ Cloudinary Configuration for Photo Uploads
_cloudinary_cloud = os.getenv('CLOUDINARY_CLOUD_NAME')
_cloudinary_key = os.getenv('CLOUDINARY_API_KEY')
_cloudinary_secret = os.getenv('CLOUDINARY_API_SECRET')

if _cloudinary_cloud and _cloudinary_key and _cloudinary_secret:
    cloudinary.config(
        cloud_name=_cloudinary_cloud,
        api_key=_cloudinary_key,
        api_secret=_cloudinary_secret,
        secure=True
    )
    CLOUDINARY_CONFIGURED = True
    logger.info("[INIT] Cloudinary configured successfully")
else:
    CLOUDINARY_CONFIGURED = False
    logger.warning("[INIT] Cloudinary not configured. Photo uploads will be disabled.")

def upload_to_cloudinary(base64_image, user_id):
    """Upload a base64 image to Cloudinary and return the secure URL and public_id"""
    if not CLOUDINARY_CONFIGURED:
        logger.warning("[Cloudinary] Not configured, skipping upload")
        return None, None
    try:
        # Ensure proper data URI format
        if not base64_image.startswith('data:'):
            base64_image = f"data:image/jpeg;base64,{base64_image}"
        
        now = datetime.now(ZoneInfo('Asia/Kolkata'))
        public_id = f"attendance/checkin_{user_id}_{now.strftime('%Y%m%d_%H%M%S')}"
        
        result = cloudinary.uploader.upload(
            base64_image,
            public_id=public_id,
            folder="cgs-attendance",
            transformation=[
                {"width": 480, "height": 480, "crop": "limit", "quality": "auto:low"}
            ],
            resource_type="image"
        )
        
        secure_url = result.get('secure_url')
        cloud_public_id = result.get('public_id')
        logger.info(f"[Cloudinary] Uploaded photo for user {user_id}: {cloud_public_id}")
        return secure_url, cloud_public_id
    except Exception as e:
        logger.error(f"[Cloudinary] Upload error for user {user_id}: {e}")
        return None, None

def get_db_connection():
    """Create PostgreSQL database connection with proper SSL handling for Supabase"""
    try:
        if DATABASE_URL:
            # For Supabase + Render, use sslmode='require'
            # Use RealDictCursor to return rows as dictionaries instead of tuples
            conn = psycopg2.connect(DATABASE_URL, sslmode='require', cursor_factory=psycopg2.extras.RealDictCursor)
        else:
            # Fallback for local development (may not work - warn user)
            raise Exception("DATABASE_URL not configured. PostgreSQL connection required.")
        
        # Return connection with RealDictCursor factory
        return conn
    except psycopg2.OperationalError as e:
        raise

def dict_factory(cursor, row):
    """Convert PostgreSQL rows to dictionaries for compatibility"""
    d = {}
    for idx, col in enumerate([desc[0] for desc in cursor.description]):
        d[col] = row[idx]
    return d

# ✅ Enable CSRF Protection (disabled via config)
csrf = CSRFProtect(app)

# ✅ Rate Limiting — Protect against brute-force and API abuse
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per minute"],
    storage_uri="memory://",
)

# ✅ Custom Jinja2 filter to handle timedelta objects
@app.template_filter('time_format')
def time_format(time_obj, format='%H:%M:%S'):
    """Format time objects (handles both datetime and timedelta)"""
    if time_obj is None:
        return 'N/A'
    
    if isinstance(time_obj, timedelta):
        # Convert timedelta to total seconds then to hours:minutes:seconds
        total_seconds = int(time_obj.total_seconds())
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60
        
        if format == '%H:%M':
            return f"{hours:02d}:{minutes:02d}"
        else:  # Default %H:%M:%S
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    
    elif hasattr(time_obj, 'strftime'):
        # Regular datetime object
        return time_obj.strftime(format)
    
    else:
        # Convert to string as fallback
        return str(time_obj)

@app.template_filter('date_format')
def date_format(date_obj, format='%Y-%m-%d'):
    """Format date objects"""
    if date_obj is None:
        return 'N/A'
    
    if hasattr(date_obj, 'strftime'):
        return date_obj.strftime(format)
    else:
        return str(date_obj)

# ✅ Correct folder to save photos
UPLOAD_FOLDER = os.path.join(os.getcwd(), 'static', 'attendance_photos')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Helper to get authenticated user ID from session, header, or query param
def get_auth_user_id():
    return session.get('user_id') or request.headers.get('X-User-Id') or request.args.get('auth_user_id')

# Helper to get authenticated user role from session, header, or query param
def get_auth_user_role():
    role = session.get('role') or request.headers.get('X-User-Role') or request.args.get('auth_user_role')
    return (str(role).lower().strip()) if role else ''

# ✅ Admin login required decorator
def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = get_auth_user_id()
        role = get_auth_user_role()
        if not user_id or role != 'admin':
            return jsonify({
                'success': False,
                'message': 'Unauthorized: Admin privileges required.'
            }), 401
        return f(*args, **kwargs)
    return decorated_function

# ✅ Employee login required decorator
def employee_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Allow OPTIONS requests to pass through for CORS preflight
        if request.method == 'OPTIONS':
            return '', 200

        user_id = get_auth_user_id()
        role = get_auth_user_role()
        if not user_id or role not in ('employee', 'admin', 'parttime'):
            return jsonify({
                'success': False,
                'message': 'Unauthorized: Login required.'
            }), 401
        return f(*args, **kwargs)
    return decorated_function

# ✅ General login required decorator (for any logged-in user)
def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = get_auth_user_id()
        if not user_id:
            return jsonify({
                'success': False,
                'message': 'Unauthorized: Login required.'
            }), 401
        return f(*args, **kwargs)
    return decorated_function

import re

def is_raw_coordinate_str(addr):
    if not addr or not isinstance(addr, str):
        return True
    trimmed = addr.strip()
    if not trimmed or trimmed in ['Location pending', 'Unknown Location', 'N/A', 'null', 'None']:
        return True
    if trimmed.startswith('Lat:'):
        return True
    if re.match(r'^[\d\s.,\-+]+$', trimmed):
        return True
    return False

# ✅ High-Accuracy Reverse Geocoding Function (Google Maps + OSM Fallback)
def get_address_from_coords(lat, lon):
    """
    Reverse geocode coordinates to a precise street address.
    
    Primary: Google Maps Geocoding API (high accuracy)
    Fallback: OpenStreetMap Nominatim (if Google key not set or fails)
    
    Args:
        lat (float): Latitude coordinate
        lon (float): Longitude coordinate
    
    Returns:
        str: Formatted street address or coordinates if geocoding fails
    
    Configuration:
        Replace 'YOUR_GOOGLE_MAPS_API_KEY_HERE' with your actual Google Maps API key,
        or set environment variable: GOOGLE_MAPS_API_KEY
    """
    # IMPORTANT: Replace this with your actual Google Maps API key
    # You can also use: os.environ.get('GOOGLE_MAPS_API_KEY', 'YOUR_GOOGLE_MAPS_API_KEY_HERE')
    API_KEY = os.getenv('GOOGLE_MAPS_API_KEY')
    
    # Multi-tier fallback function using OpenStreetMap Nominatim and BigDataCloud
    def fallback_to_osm():
        """Fallback to OpenStreetMap & BigDataCloud if Google Maps fails or is not configured"""
        # Tier 1: OpenStreetMap Nominatim with explicit compliance User-Agent
        try:
            url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={lon}&zoom=18&addressdetails=1"
            headers = {'User-Agent': 'CGS-Attendance-App/1.0 (contact: admin@cgsholdings.com)'}
            response = requests.get(url, timeout=4, headers=headers)
            if response.status_code == 200:
                data = response.json()
                display_name = data.get('display_name')
                if display_name:
                    return display_name
        except Exception as e:
            logger.warning(f"[Geocoding] OSM error: {e}")

        # Tier 2: BigDataCloud Free Reverse Geocoding API
        try:
            bdc_url = f"https://api.bigdatacloud.net/data/reverse-geocode-client?latitude={lat}&longitude={lon}&localityLanguage=en"
            bdc_res = requests.get(bdc_url, timeout=4)
            if bdc_res.status_code == 200:
                bdata = bdc_res.json()
                locality = bdata.get('locality', '')
                city = bdata.get('city') or bdata.get('principalSubdivision', '')
                country = bdata.get('countryName', '')
                parts = [p for p in [locality, city, country] if p]
                if parts:
                    return ", ".join(parts)
        except Exception as e:
            logger.warning(f"[Geocoding] BDC error: {e}")

        # Tier 3: No raw coordinates fallback
        return None
    
    # Check if Google API key is configured
    if not API_KEY or API_KEY == "YOUR_GOOGLE_MAPS_API_KEY_HERE":
        return fallback_to_osm()
    
    # Try Google Maps Geocoding API first (for high accuracy)
    try:
        google_url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {
            'latlng': f"{lat},{lon}",
            'key': API_KEY,
            'result_type': 'street_address|premise|subpremise|route|neighborhood',
            'language': 'en'
        }
        
        
        response = requests.get(google_url, params=params, timeout=8)
        
        # Check HTTP status code
        if response.status_code != 200:
            return fallback_to_osm()
        
        data = response.json()
        api_status = data.get('status', 'UNKNOWN')
        
        # Handle different Google API response statuses
        if api_status == 'OK':
            results = data.get('results', [])
            if results and len(results) > 0:
                formatted_address = results[0].get('formatted_address', '')
                if formatted_address:
                    return formatted_address
                else:
                    pass  # placeholder
            else:
                pass  # placeholder
        
        elif api_status == 'ZERO_RESULTS':
            pass  # placeholder
        
        elif api_status == 'REQUEST_DENIED':
            error_msg = data.get('error_message', 'N/A')
        
        elif api_status == 'INVALID_REQUEST':
            pass  # placeholder
        
        elif api_status == 'OVER_QUERY_LIMIT':
            pass  # placeholder
        
        else:
            pass  # placeholder
        
        # If we reach here, Google API didn't provide a result - use fallback
        return fallback_to_osm()
    
    except requests.exceptions.Timeout:
        return fallback_to_osm()
    
    except requests.exceptions.RequestException as e:
        return fallback_to_osm()
    
    except Exception as e:
        return fallback_to_osm()

# ====================== UNIFIED GEOFENCING SYSTEM ======================
# Complete location validation system with hierarchical priority

def haversine(lat1, lon1, lat2, lon2):
    """Return distance in meters between two lat/lon pairs."""
    if None in (lat1, lon1, lat2, lon2):
        return None
    try:
        R = 6371000  # Earth radius meters
        phi1 = math.radians(float(lat1))
        phi2 = math.radians(float(lat2))
        dphi = math.radians(float(lat2) - float(lat1))
        dlambda = math.radians(float(lon2) - float(lon1))
        a = math.sin(dphi/2)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda/2)**2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
        return R * c
    except Exception:
        return None

# ====================== GOOGLE GEOCODING API ======================

def geocode_address(address):
    """
    Convert address to coordinates using Google Maps Geocoding API
    
    Returns: dict with 'lat', 'lon', 'formatted_address' or None if failed
    """
    # IMPORTANT: Replace with your actual Google Maps API key
    GOOGLE_MAPS_API_KEY = os.getenv('GOOGLE_MAPS_API_KEY')
    
    if not GOOGLE_MAPS_API_KEY or GOOGLE_MAPS_API_KEY == "YOUR_GOOGLE_MAPS_API_KEY_HERE":
        return None
    
    try:
        import requests
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {
            'address': address,
            'key': GOOGLE_MAPS_API_KEY
        }
        
        response = requests.get(url, params=params, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            if data['status'] == 'OK' and data['results']:
                result = data['results'][0]
                location = result['geometry']['location']
                return {
                    'lat': float(location['lat']),
                    'lon': float(location['lng']),
                    'formatted_address': result['formatted_address']
                }
        
        logger.error(f"Geocoding failed: {data.get('status', 'Unknown error')}")
        return None
        
    except Exception as e:
        logger.error(f"Geocoding error: {e}")
        return None

# ====================== UNIFIED VALIDATION SYSTEM ======================

def get_company_setting(cursor, setting_key):
    """Get a company setting value"""
    try:
        cursor.execute("SELECT setting_value FROM company_settings WHERE setting_key = %s",  (setting_key,))
        result = cursor.fetchone()
        return result['setting_value'] if result else None
    except Exception:
        return None


def get_leave_balance(cursor, user_id):
    """
    Calculate dynamic leave balance for an employee.
    Rules:
    - 1 leave accrued per month the employee is active (in the current year).
    - Accrued months include all past months + the current month.
    - Resets at the start of each year (no carry-over from previous years).
    - If employee joined mid-year, accrual starts from their join month.
    Returns a dict with: accrued, taken, available, year
    """
    today = date.today()
    current_year = today.year
    current_month = today.month

    # Get employee join date
    cursor.execute("SELECT created_at FROM users WHERE user_id = %s", (user_id,))
    user_row = cursor.fetchone()
    if not user_row:
        return {'accrued': 0, 'taken': 0, 'available': 0, 'year': current_year}

    created_at_raw = user_row['created_at'] if isinstance(user_row, dict) else user_row[0]
    join_date = None
    if created_at_raw:
        if isinstance(created_at_raw, str):
            try:
                join_date = datetime.strptime(created_at_raw.split(' ')[0].split('T')[0], '%Y-%m-%d').date()
            except (ValueError, IndexError):
                join_date = date(current_year, 1, 1)
        elif isinstance(created_at_raw, datetime):
            join_date = created_at_raw.date()
        elif isinstance(created_at_raw, date):
            join_date = created_at_raw
    if not join_date:
        join_date = date(current_year, 1, 1)

    # Calculate accrued leaves for the current year
    if join_date.year < current_year:
        # Employee joined before this year — accrued = current_month (Jan=1, Feb=2, ..., Aug=8)
        accrued = current_month
    elif join_date.year == current_year:
        # Employee joined this year — accrued months from join month to current month (inclusive)
        accrued = max(0, current_month - join_date.month + 1)
    else:
        # Employee hasn't joined yet (future date)
        accrued = 0

    # Count approved leave days taken this year
    year_start = date(current_year, 1, 1)
    year_end = date(current_year, 12, 31)
    cursor.execute("""
        SELECT start_date, end_date, leave_duration FROM leave_requests
        WHERE user_id = %s AND status IN ('approved', 'Approved')
          AND start_date <= %s AND end_date >= %s
    """, (user_id, year_end, year_start))
    leave_rows = cursor.fetchall()

    taken = 0
    for row in leave_rows:
        sd = row['start_date'] if isinstance(row, dict) else row[0]
        ed = row['end_date'] if isinstance(row, dict) else row[1]
        leave_duration = row.get('leave_duration', 'full_day') if isinstance(row, dict) else (row[2] if len(row) > 2 else 'full_day')
        
        if isinstance(sd, str):
            sd = datetime.strptime(sd, '%Y-%m-%d').date()
        elif isinstance(sd, datetime):
            sd = sd.date()
        if isinstance(ed, str):
            ed = datetime.strptime(ed, '%Y-%m-%d').date()
        elif isinstance(ed, datetime):
            ed = ed.date()
        # Clamp to current year
        sd = max(sd, year_start)
        ed = min(ed, year_end)
        # Count inclusive days
        if leave_duration == 'half_day':
            taken += 0.5
        else:
            taken += (ed - sd).days + 1

    available = max(0, accrued - taken)

    return {
        'accrued': accrued,
        'taken': taken,
        'available': available,
        'year': current_year
    }

# ====================== HEALTH CHECK ======================

@app.route('/health')
def health_check():
    """Health check endpoint for database and session"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        cursor.close()
        conn.close()
        db_status = 'connected'
    except Exception as e:
        db_status = f'error: {str(e)}'
    
    return jsonify({
        'status': 'ok',
        'database': db_status,
        'session_active': 'user_id' in session,
        'timestamp': datetime.now().isoformat()
    })

# ====================== BASIC ROUTES ======================

@app.route('/')
def home():
    return jsonify({'success': True, 'message': 'CGS Attendance System API is running'})

@app.route('/login', methods=['POST'])
@limiter.limit("5 per minute")
@csrf.exempt
def login():
    # Accept both JSON and form data
    if request.is_json:
        data = request.get_json() or {}
        username = data.get('username')
        password = data.get('password')
        requested_role = data.get('role', 'employee')
        is_json_request = True
    else:
        username = request.form.get('username')
        password = request.form.get('password')
        requested_role = request.form.get('role', 'employee')
        is_json_request = False



    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check credentials AND role match (case-insensitive & whitespace-trimmed)
        if requested_role == 'employee':
            cursor.execute("SELECT * FROM users WHERE LOWER(TRIM(username)) = LOWER(TRIM(%s)) AND LOWER(TRIM(role)) IN ('employee', 'parttime')", (username,))
        else:
            cursor.execute("SELECT * FROM users WHERE LOWER(TRIM(username)) = LOWER(TRIM(%s)) AND LOWER(TRIM(role)) = LOWER(TRIM(%s))",  
                          (username, requested_role))
        user = cursor.fetchone()
        
        # Verify password (STRICT: Only hashed passwords allowed)
        if user and check_password_hash(user['password'], password):
            conn.close()
            
            # Set session with explicit values
            session.clear()
            session['user_id'] = str(user['user_id'])
            session['username'] = user['username']
            session['role'] = user['role']
            session['employee_name'] = user['employee_name'] if user['employee_name'] else user['username']
            session.permanent = True
            session.modified = True  # 🔑 CRITICAL: Force Flask to set Set-Cookie header
            
            # Log successful login

            # Return JSON for API requests, redirect for form submissions
            if is_json_request:
                return jsonify({
                    'success': True,
                    'user_id': user['user_id'],
                    'username': user['username'],
                    'role': user['role'],
                    'employee_name': user['employee_name'] or username,
                    'created_at': user['created_at']
                })
            else:
                flash(f'Welcome {user["employee_name"] or username}!', 'success')
                if user['role'] == 'admin':
                    return redirect(url_for('admin_dashboard'))
                else:
                    return redirect(url_for('dashboard'))
        else:
            conn.close()
            return jsonify({'success': False, 'message': 'username or password is wrong'}), 401
            
    except Exception as e:
        logger.error(f"Login error: {e}")
        if is_json_request:
            return jsonify({'success': False, 'message': 'Login failed. Please try again.'}), 500
        else:
            return jsonify({'success': False, 'message': 'Login failed. Please try again.'}), 500

@app.route('/logout')
def logout():
    username = session.get('username', 'User')
    session.clear()
    flash(f'Goodbye {username}!', 'success')
    return redirect(url_for('home'))

# ✅ Get current session info (for API clients)
@app.route('/session', methods=['GET'])
@login_required
def get_session():
    """Return current session information including work timings and photo requirement"""
    user_id = get_auth_user_id()
    work_from_time = '09:00'
    work_to_time = '18:00'
    requires_photo = False
    conn = None
    if user_id:
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT work_from_time, work_to_time FROM users WHERE user_id = %s", (user_id,))
            row = cursor.fetchone()
            if row:
                if isinstance(row, dict):
                    wf = row.get('work_from_time')
                    wt = row.get('work_to_time')
                else:
                    wf = row[0]
                    wt = row[1]
                if wf:
                    work_from_time = str(wf)[:5]
                if wt:
                    work_to_time = str(wt)[:5]
            
            # Photo is required for all employees during check-in
            requires_photo = True
        except Exception as e:
            logger.error(f"Error getting session work timings: {e}")
        finally:
            if conn:
                try:
                    conn.close()
                except:
                    pass

    return jsonify({
        'success': True,
        'session': {
            'user_id': user_id or session.get('user_id'),
            'username': session.get('username') or request.headers.get('X-Username'),
            'role': get_auth_user_role() or session.get('role'),
            'employee_name': session.get('employee_name'),
            'work_from_time': work_from_time if (get_auth_user_role() or session.get('role')) != 'parttime' else None,
            'work_to_time': work_to_time if (get_auth_user_role() or session.get('role')) != 'parttime' else None,
            'requires_photo': requires_photo
        }
    })

# ====================== ADMIN ROUTES ======================

@app.route('/admin')
@admin_required
def admin_dashboard():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) as total FROM users WHERE role IN ('employee', 'parttime')")
        total_employees = cursor.fetchone()['total']
        today = date.today()
        cursor.execute("SELECT COUNT(*) as today_attendance FROM attendance WHERE date = %s",  (today,))
        today_attendance = cursor.fetchone()['today_attendance']

        # Pending comp-off
        cursor.execute("SELECT COUNT(*) AS pending_compoff FROM compoff_requests WHERE status IN ('Pending', 'pending')")
        pending_compoff = cursor.fetchone()['pending_compoff']
        cursor.execute("""
            SELECT a.*, u.employee_name as employee_name 
            FROM attendance a 
            JOIN users u ON a.user_id = u.user_id 
            WHERE u.role IN ('employee', 'parttime')
            ORDER BY a.date DESC, a.check_in_time DESC 
            LIMIT 5
        """)
        recent_attendance = cursor.fetchall()
        conn.close()
        
        # Return JSON for API clients
        return jsonify({
            'success': True,
            'data': {
                'username': session.get('username'),
                'total_employees': total_employees,
                'today_attendance': today_attendance,
                'recent_attendance': recent_attendance,
                'pending_compoff': pending_compoff
            }
        })
    except Exception as e:
        logger.error(f"Admin dashboard error: {e}")
        return jsonify({
            'success': False,
            'message': f'Dashboard error: {str(e)}'
        }), 500

@app.route('/api/admin/employees', methods=['GET'])
@admin_required
def get_employees():
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT user_id, username, employee_name, employee_name as name, email, role, phone, department, work_mode, work_from_time, work_to_time, created_at,
                       COALESCE(is_active, TRUE) as is_active
                FROM users 
                WHERE role IN ('employee', 'parttime') AND COALESCE(is_active, TRUE) = TRUE
                ORDER BY user_id ASC
            """)
            employees = cursor.fetchall()
        except Exception as col_err:
            if conn:
                conn.rollback()
            logger.warning(f"Falling back get_employees query without work_from_time/work_to_time: {col_err}")
            cursor.execute("""
                SELECT user_id, username, employee_name, employee_name as name, email, role, phone, department, work_mode, created_at
                FROM users 
                WHERE role IN ('employee', 'parttime') AND COALESCE(is_active, TRUE) = TRUE
                ORDER BY user_id ASC
            """)
            employees = cursor.fetchall()
            for emp in employees:
                if isinstance(emp, dict):
                    emp['work_from_time'] = '09:00'
                    emp['work_to_time'] = '18:00'
        
        # Return JSON for API clients
        return jsonify({
            'success': True,
            'data': employees
        })
    except Exception as e:
        logger.error(f"Get employees error: {e}")
        return jsonify({
            'success': False,
            'message': f'Error loading employees: {str(e)}'
        }), 500
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

@app.route('/api/admin/employees', methods=['POST'])
@admin_required
def create_employee():
    """Create a new employee"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        name = data.get('employee_name', data.get('name', '')).strip()
        username = data.get('username', '').strip()
        password = data.get('password', '')
        department = data.get('department', 'General').strip()
        email = data.get('email', '').strip()
        phone = data.get('phone', '').strip()
        role = data.get('role', 'employee').strip()
        work_mode = data.get('work_mode', 'Office')
        remote_address = data.get('remote_address', '').strip()
        
        if not name or not username or not password:
            return jsonify({'success': False, 'message': 'Name, username, and password are required!'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check if username already exists
        cursor.execute("SELECT username FROM users WHERE username = %s", (username,))
        if cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'message': 'Username already exists! Please choose a different username.'}), 400
        
        # Generate next user_id (PostgreSQL compatible)
        cursor.execute("SELECT MAX(CAST(user_id AS INTEGER)) as max_val FROM users WHERE user_id::text ~ '^[0-9]+$'")
        result = cursor.fetchone()
        
        if isinstance(result, dict):
            max_val = result.get('max_val') or result.get('max')
        else:
            max_val = result[0] if result else 0
            
        next_id = str((max_val if max_val else 0) + 1)
        
        # Geocode remote address if provided
        remote_lat = remote_lon = None
        geocode_message = None
        if work_mode == 'Remote' and remote_address:
            geocode_result = geocode_address(remote_address)
            if geocode_result:
                remote_lat = geocode_result['lat']
                remote_lon = geocode_result['lon']
            else:
                geocode_message = 'Employee added, but unable to geocode remote address. Manual configuration needed.'
        
        work_from_time = data.get('work_from_time', '09:00').strip() or '09:00'
        work_to_time = data.get('work_to_time', '18:00').strip() or '18:00'

        # Insert new employee with geofencing support and default leave balances (20 vacation, 12 sick days)
        hashed_password = generate_password_hash(password)
        cursor.execute("""
            INSERT INTO users (employee_name, username, password, role, department, email, phone, work_mode, 
                             remote_address, remote_lat, remote_lon, work_from_time, work_to_time,
                             vacation_days_total, sick_days_total, vacation_days_taken, sick_days_taken) 
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 20, 12, 0, 0)
        """, (name, username, hashed_password, role, department, email, phone, work_mode, remote_address, remote_lat, remote_lon, work_from_time, work_to_time))
        
        conn.commit()
        conn.close()
        
        message = f'Employee {name} added successfully with ID: {next_id}!'
        if geocode_message:
            message += f' {geocode_message}'
        
        return jsonify({'success': True, 'message': message, 'employee_id': next_id}), 201
        
    except Exception as e:
        logger.error(f"Create employee error: {e}")
        return jsonify({'success': False, 'message': f'Error adding employee: {str(e)}'}), 500

@app.route('/api/admin/employees/<user_id>', methods=['DELETE'])
@admin_required
def delete_employee(user_id):
    """Soft-delete an employee (marks as inactive, preserves all attendance records)."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get employee info before deactivating
        cursor.execute(
            "SELECT employee_name FROM users WHERE user_id = %s AND role IN ('employee', 'parttime')",
            (user_id,)
        )
        employee = cursor.fetchone()
        
        if not employee:
            return jsonify({'success': False, 'message': 'Employee not found!'}), 404
        
        # Soft-delete: mark as inactive instead of deleting.
        # This preserves all attendance, leave, and other historical records.
        cursor.execute(
            "UPDATE users SET is_active = FALSE, updated_at = NOW() WHERE user_id = %s AND role IN ('employee', 'parttime')",
            (user_id,)
        )
        
        conn.commit()
        
        employee_name = employee[0] if isinstance(employee, tuple) else employee.get('employee_name', 'Unknown')
        logger.info(f"[Soft Delete] Employee '{employee_name}' (ID: {user_id}) deactivated. Attendance records preserved.")
        return jsonify({
            'success': True,
            'message': f'Employee {employee_name} has been removed. Their attendance history is preserved and can be accessed by an admin.'
        }), 200
        
    except Exception as e:
        logger.error(f"Delete employee error: {e}")
        if conn:
            try:
                conn.rollback()
            except:
                pass
        return jsonify({'success': False, 'message': f'Error removing employee: {str(e)}'}), 500
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

@app.route('/api/admin/employees/<user_id>/restore', methods=['POST'])
@admin_required
def restore_employee(user_id):
    """Restore a soft-deleted (inactive) employee back to active status."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute(
            "SELECT employee_name FROM users WHERE user_id = %s AND role IN ('employee', 'parttime') AND COALESCE(is_active, TRUE) = FALSE",
            (user_id,)
        )
        employee = cursor.fetchone()
        
        if not employee:
            return jsonify({'success': False, 'message': 'Inactive employee not found!'}), 404
        
        cursor.execute(
            "UPDATE users SET is_active = TRUE, updated_at = NOW() WHERE user_id = %s",
            (user_id,)
        )
        conn.commit()
        
        employee_name = employee[0] if isinstance(employee, tuple) else employee.get('employee_name', 'Unknown')
        logger.info(f"[Restore] Employee '{employee_name}' (ID: {user_id}) reactivated.")
        return jsonify({'success': True, 'message': f'Employee {employee_name} has been restored successfully!'}), 200
        
    except Exception as e:
        logger.error(f"Restore employee error: {e}")
        if conn:
            try:
                conn.rollback()
            except:
                pass
        return jsonify({'success': False, 'message': f'Error restoring employee: {str(e)}'}), 500
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

@app.route('/api/admin/employees/inactive', methods=['GET'])
@admin_required
def get_inactive_employees():
    """Get all inactive (soft-deleted) employees and their attendance summary."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT u.user_id, u.username, u.employee_name, u.department, u.role, u.updated_at as deactivated_at,
                   COUNT(a.attendance_id) as total_attendance_records,
                   MIN(a.date) as first_attendance,
                   MAX(a.date) as last_attendance
            FROM users u
            LEFT JOIN attendance a ON u.user_id = a.user_id
            WHERE u.role IN ('employee', 'parttime') AND COALESCE(u.is_active, TRUE) = FALSE
            GROUP BY u.user_id, u.username, u.employee_name, u.department, u.role, u.updated_at
            ORDER BY u.updated_at DESC
        """)
        inactive_employees = cursor.fetchall()
        return jsonify({'success': True, 'data': inactive_employees}), 200
    except Exception as e:
        logger.error(f"Get inactive employees error: {e}")
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

@app.route('/api/admin/employees/<user_id>', methods=['GET'])
@admin_required
def get_employee_details(user_id):
    """Get employee details"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM users WHERE user_id = %s AND role IN ('employee', 'parttime')", (user_id,))
        employee = cursor.fetchone()
        conn.close()
        
        if not employee:
            return jsonify({'success': False, 'message': 'Employee not found!'}), 404
        
        # Convert dict-like row to dict
        if isinstance(employee, dict):
            employee_data = employee
        else:
            columns = [desc[0] for desc in cursor.description]
            employee_data = dict(zip(columns, employee))
        
        return jsonify({'success': True, 'data': employee_data}), 200
        
    except Exception as e:
        logger.error(f"Get employee error: {e}")
        return jsonify({'success': False, 'message': f'Error fetching employee: {str(e)}'}), 500

@app.route('/api/admin/employees/<user_id>', methods=['PUT'])
@admin_required
def update_employee(user_id):
    """Update employee details"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        name = data.get('employee_name', data.get('name', '')).strip()
        password = data.get('password', '').strip()
        department = data.get('department', '').strip()
        email = data.get('email', '').strip()
        phone = data.get('phone', '').strip()
        work_mode = data.get('work_mode', 'Office')
        remote_address = data.get('remote_address', '').strip()
        
        if not name:
            return jsonify({'success': False, 'message': 'Employee name is required!'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Geocode remote address if provided
        remote_lat = remote_lon = None
        geocode_message = None
        if work_mode == 'Remote' and remote_address:
            geocode_result = geocode_address(remote_address)
            if geocode_result:
                remote_lat = geocode_result['lat']
                remote_lon = geocode_result['lon']
            else:
                geocode_message = 'Employee updated, but unable to geocode remote address. Manual configuration needed.'
        
        work_from_time = data.get('work_from_time')
        work_to_time = data.get('work_to_time')
        
        # Update employee
        if password:
            hashed_password = generate_password_hash(password)
            cursor.execute("""
                UPDATE users 
                SET employee_name = %s, password = %s, department = %s, email = %s, phone = %s, work_mode = %s,
                    remote_address = %s, remote_lat = %s, remote_lon = %s,
                    work_from_time = COALESCE(%s, work_from_time), work_to_time = COALESCE(%s, work_to_time)
                WHERE user_id = %s AND role IN ('employee', 'parttime')
            """, (name, hashed_password, department, email, phone, work_mode, remote_address, remote_lat, remote_lon, work_from_time, work_to_time, user_id))
        else:
            cursor.execute("""
                UPDATE users 
                SET employee_name = %s, department = %s, email = %s, phone = %s, work_mode = %s,
                    remote_address = %s, remote_lat = %s, remote_lon = %s,
                    work_from_time = COALESCE(%s, work_from_time), work_to_time = COALESCE(%s, work_to_time)
                WHERE user_id = %s AND role IN ('employee', 'parttime')
            """, (name, department, email, phone, work_mode, remote_address, remote_lat, remote_lon, work_from_time, work_to_time, user_id))
        
        conn.commit()
        conn.close()
        
        message = f'Employee {name} updated successfully!'
        if geocode_message:
            message += f' {geocode_message}'
        
        return jsonify({'success': True, 'message': message}), 200
        
    except Exception as e:
        logger.error(f"Update employee error: {e}")
        return jsonify({'success': False, 'message': f'Error updating employee: {str(e)}'}), 500

import time

def backfill_geocoding_background():
    # Phase 1: Fetch records that need backfilling
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT attendance_id, check_in_latitude, check_in_longitude FROM attendance WHERE (check_in_address IS NULL OR check_in_address = 'Location pending' OR check_in_address LIKE 'Lat:%') AND check_in_latitude IS NOT NULL LIMIT 20")
        in_records = cursor.fetchall()
        
        cursor.execute("SELECT attendance_id, check_out_latitude, check_out_longitude FROM attendance WHERE (check_out_address IS NULL OR check_out_address = 'Location pending' OR check_out_address LIKE 'Lat:%') AND check_out_latitude IS NOT NULL LIMIT 20")
        out_records = cursor.fetchall()
    except Exception as e:
        logger.error(f"Background fetch error: {e}")
        return
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
                
    # Phase 2: Process check-ins
    for r in in_records:
        att_id = r.get('attendance_id') if isinstance(r, dict) else r[0]
        lat = r.get('check_in_latitude') if isinstance(r, dict) else r[1]
        lon = r.get('check_in_longitude') if isinstance(r, dict) else r[2]
        
        address = get_address_from_coords(lat, lon)
        if address and not address.startswith('Lat:') and address != 'Location pending':
            # Open brief connection to update
            update_conn = None
            try:
                update_conn = get_db_connection()
                update_cursor = update_conn.cursor()
                update_cursor.execute("UPDATE attendance SET check_in_address = %s WHERE attendance_id = %s", (address, att_id))
                update_conn.commit()
            except Exception as e:
                logger.error(f"Background update error (in): {e}")
            finally:
                if update_conn:
                    try:
                        update_conn.close()
                    except:
                        pass
        time.sleep(1.5)  # Respect OpenStreetMap rate limit
        
    # Phase 3: Process check-outs
    for r in out_records:
        att_id = r.get('attendance_id') if isinstance(r, dict) else r[0]
        lat = r.get('check_out_latitude') if isinstance(r, dict) else r[1]
        lon = r.get('check_out_longitude') if isinstance(r, dict) else r[2]
        
        address = get_address_from_coords(lat, lon)
        if address and not address.startswith('Lat:') and address != 'Location pending':
            update_conn = None
            try:
                update_conn = get_db_connection()
                update_cursor = update_conn.cursor()
                update_cursor.execute("UPDATE attendance SET check_out_address = %s WHERE attendance_id = %s", (address, att_id))
                update_conn.commit()
            except Exception as e:
                logger.error(f"Background update error (out): {e}")
            finally:
                if update_conn:
                    try:
                        update_conn.close()
                    except:
                        pass
        time.sleep(1.5)  # Respect OpenStreetMap rate limit

@app.route('/api/admin/attendance', methods=['GET'])
@admin_required
def get_attendance():
    threading.Thread(target=backfill_geocoding_background).start()
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get all employees for dropdown
        cursor.execute("SELECT user_id, employee_name FROM users WHERE role IN ('employee', 'parttime') ORDER BY employee_name")
        emp_records = cursor.fetchall()
        if emp_records and not isinstance(emp_records[0], dict):
            emp_cols = [desc[0] for desc in cursor.description]
            employees = [dict(zip(emp_cols, e)) for e in emp_records]
        else:
            employees = list(emp_records)
        
        # Get selected employee and date range
        selected_employee = request.args.get('employee_id', '')
        start_date = request.args.get('start_date', '')
        end_date = request.args.get('end_date', '')
        
        # Build query
        query = """
            SELECT a.*, u.employee_name as employee_name, u.username as username, u.role as role
            FROM attendance a 
            JOIN users u ON a.user_id = u.user_id 
            WHERE u.role IN ('employee', 'parttime')
        """
        params = []
        
        if selected_employee:
            query += " AND a.user_id = %s"
            params.append(selected_employee)
        
        if start_date:
            query += " AND a.date >= %s"
            params.append(start_date)
        else:
            # Default: show last 90 days (3 months)
            query += " AND a.date >= (CURRENT_DATE - INTERVAL '90 days')"
        
        if end_date:
            query += " AND a.date <= %s"
            params.append(end_date)
        
        query += " ORDER BY a.date DESC, a.check_in_time DESC"
        
        cursor.execute(query, params)
        attendance_records = cursor.fetchall()
        # Dynamically map columns to dictionaries to prevent IndexError
        if attendance_records and not isinstance(attendance_records[0], dict):
            columns = [desc[0] for desc in cursor.description]
            mapped_records = [dict(zip(columns, r)) for r in attendance_records]
            for r in mapped_records:
                r['date'] = str(r['date']) if r.get('date') else None
                r['check_in_time'] = str(r['check_in_time']) if r.get('check_in_time') else None
                r['check_out_time'] = str(r['check_out_time']) if r.get('check_out_time') else None
                r['s2_check_in_time'] = str(r['s2_check_in_time']) if r.get('s2_check_in_time') else None
                r['s2_check_out_time'] = str(r['s2_check_out_time']) if r.get('s2_check_out_time') else None
                r['s3_check_in_time'] = str(r['s3_check_in_time']) if r.get('s3_check_in_time') else None
                r['s3_check_out_time'] = str(r['s3_check_out_time']) if r.get('s3_check_out_time') else None
        else:
            mapped_records = list(attendance_records)
            for r in mapped_records:
                r['date'] = str(r.get('date')) if r.get('date') else None
                r['check_in_time'] = str(r.get('check_in_time')) if r.get('check_in_time') else None
                r['check_out_time'] = str(r.get('check_out_time')) if r.get('check_out_time') else None
                r['s2_check_in_time'] = str(r.get('s2_check_in_time')) if r.get('s2_check_in_time') else None
                r['s2_check_out_time'] = str(r.get('s2_check_out_time')) if r.get('s2_check_out_time') else None
                r['s3_check_in_time'] = str(r.get('s3_check_in_time')) if r.get('s3_check_in_time') else None
                r['s3_check_out_time'] = str(r.get('s3_check_out_time')) if r.get('s3_check_out_time') else None
        
        # Calculate hours worked for each record and backfill missing addresses
        for record in mapped_records:
            try:
                # Note: Geocoding backfill is now handled asynchronously by a background thread
                pass

                # 2. Calculate durations robustly
                total_minutes = 0
                for i, (in_key, out_key, min_key) in enumerate([
                    ('check_in_time', 'check_out_time', 's1_minutes'),
                    ('s2_check_in_time', 's2_check_out_time', 's2_minutes'),
                    ('s3_check_in_time', 's3_check_out_time', 's3_minutes')
                ]):
                    record[min_key] = 0
                    if record.get(in_key) and record.get(out_key):
                        try:
                            c_in = str(record[in_key]).split('.')[0]
                            if ' ' in c_in: c_in = c_in.split(' ')[-1]
                            c_out = str(record[out_key]).split('.')[0]
                            if ' ' in c_out: c_out = c_out.split(' ')[-1]
                            in_dt = datetime.strptime(c_in, "%H:%M:%S")
                            out_dt = datetime.strptime(c_out, "%H:%M:%S")
                            diff_secs = (out_dt - in_dt).total_seconds()
                            if diff_secs < 0: diff_secs += 24 * 3600
                            mins = int(diff_secs / 60)
                            record[min_key] = mins
                            total_minutes += mins
                        except Exception as e:
                            pass

                if total_minutes > 0:
                    record['hours_worked'] = round(total_minutes / 60, 1)
                    record['duration_minutes'] = total_minutes
                else:
                    record['hours_worked'] = None
                    record['duration_minutes'] = None
            except Exception as e:
                logger.error(f"Error calculating metrics for admin record: {e}")
        
        # Return JSON for API clients
        return jsonify({
            'success': True,
            'data': mapped_records
        })
        
    except Exception as e:
        logger.error(f"View attendance error: {e}")
        return jsonify({
            'success': False,
            'message': f'Error loading attendance: {str(e)}'
        }), 500
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

@app.route('/api/admin/employees/<user_id>/report', methods=['GET'])
@admin_required
def get_employee_report(user_id):
    """Get employee attendance report"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get employee details
        cursor.execute("SELECT * FROM users WHERE user_id = %s AND role IN ('employee', 'parttime')", (user_id,))
        employee = cursor.fetchone()
        
        if not employee:
            conn.close()
            return jsonify({'success': False, 'message': 'Employee not found!'}), 404
        
        # Get attendance records for last 30 days
        cursor.execute("""
            SELECT * FROM attendance 
            WHERE user_id = %s 
            ORDER BY date DESC 
            LIMIT 30
        """, (user_id,))
        attendance_records = cursor.fetchall()
        
        # Calculate hours worked for each record
        processed_records = []
        for record in attendance_records:
            try:
                record_dict = dict(record) if isinstance(record, dict) else {
                    'date': record[1],
                    'check_in_time': record[2],
                    'check_out_time': record[3],
                    'status': record[4]
                }
                
                if record_dict.get('check_in_time') and record_dict.get('check_out_time'):
                    checkin_str = str(record_dict['check_in_time']).split('.')[0]
                    checkout_str = str(record_dict['check_out_time']).split('.')[0]
                    checkin_dt = datetime.strptime(checkin_str, "%H:%M:%S")
                    checkout_dt = datetime.strptime(checkout_str, "%H:%M:%S")
                    time_diff = checkout_dt - checkin_dt
                    record_dict['hours_worked'] = round(time_diff.total_seconds() / 3600, 1)
                    if record_dict.get('duration_minutes') is None:
                        record_dict['duration_minutes'] = int(time_diff.total_seconds() / 60)
                else:
                    record_dict['hours_worked'] = None
                    if record_dict.get('duration_minutes') is None:
                        record_dict['duration_minutes'] = None
                
                processed_records.append(record_dict)
            except (ValueError, TypeError) as e:
                logger.error(f"Error calculating hours for employee report: {e}")
                record_dict['hours_worked'] = None
                if record_dict.get('duration_minutes') is None:
                    record_dict['duration_minutes'] = None
                processed_records.append(record_dict)
        
        # Get monthly stats
        cursor.execute("""
            SELECT 
                TO_CHAR(date, 'YYYY-MM') as month,
                COUNT(*) as days_present,
                AVG(EXTRACT(HOUR FROM check_in_time)::INTEGER) as avg_checkin_hour
            FROM attendance 
            WHERE user_id = %s AND check_in_time IS NOT NULL
            GROUP BY TO_CHAR(date, 'YYYY-MM')
            ORDER BY month DESC
            LIMIT 6
        """, (user_id,))
        monthly_stats = cursor.fetchall()
        
        # Prepare chart data
        # Prepare chart data
        if monthly_stats:
            if isinstance(monthly_stats[0], dict):
                months = [stat.get('month', '2025-08') for stat in monthly_stats]
                attendance_counts = [stat.get('days_present', 0) for stat in monthly_stats]
                avg_checkin_hours = [float(stat.get('avg_checkin_hour')) if stat.get('avg_checkin_hour') else 9.0 for stat in monthly_stats]
            else:
                months = [stat[0] for stat in monthly_stats]
                attendance_counts = [stat[1] for stat in monthly_stats]
                avg_checkin_hours = [float(stat[2]) if stat[2] else 9.0 for stat in monthly_stats]
        else:
            months, attendance_counts, avg_checkin_hours = ['2025-08'], [0], [9.0]
        
        chart_data = {
            'months': months,
            'attendance': attendance_counts,
            'avg_checkin_time': avg_checkin_hours
        }
        
        conn.close()
        
        employee_data = dict(employee) if isinstance(employee, dict) else {
            'user_id': employee[0],
            'employee_name': employee[1],
            'username': employee[2],
            'role': employee[3]
        }
        
        return jsonify({
            'success': True,
            'data': {
                'employee': employee_data,
                'attendance_records': processed_records,
                'chart_data': chart_data
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Employee report error: {e}")
        return jsonify({'success': False, 'message': f'Error generating report: {str(e)}'}), 500

@app.route('/api/admin/monthly-report', methods=['GET'])
@admin_required
def get_monthly_report():
    """Get monthly attendance report for all employees"""
    try:
        month_str = request.args.get('month')  # Expected format: YYYY-MM
        if not month_str:
            now = date.today()
            month_str = now.strftime('%Y-%m')

        try:
            year, month = int(month_str.split('-')[0]), int(month_str.split('-')[1])
        except (ValueError, IndexError):
            return jsonify({'success': False, 'message': 'Invalid month format. Use YYYY-MM'}), 400

        # Calculate month boundaries
        first_day = date(year, month, 1)
        last_day_num = calendar.monthrange(year, month)[1]
        last_day = date(year, month, last_day_num)

        # If the selected month is the current month, cap at today
        today = date.today()
        if last_day > today:
            last_day = today

        # If the first day of the month is in the future, return empty
        if first_day > today:
            return jsonify({'success': True, 'data': {'month': month_str, 'report': [], 'working_days': 0}}), 200

        conn = get_db_connection()
        cursor = conn.cursor()

        # Fetch company holidays for this month
        cursor.execute("""
            SELECT holiday_date FROM holidays
            WHERE holiday_date BETWEEN %s AND %s
        """, (first_day, last_day))
        holiday_rows = cursor.fetchall()
        holiday_dates = set()
        for h in holiday_rows:
            hd = h['holiday_date'] if isinstance(h, dict) else h[0]
            if isinstance(hd, str):
                hd = datetime.strptime(hd, '%Y-%m-%d').date()
            holiday_dates.add(hd)

        # Calculate working days (exclude Sundays, 4th Saturdays, and holidays)
        working_days = 0
        d = first_day
        while d <= last_day:
            is_sunday = d.weekday() == 6
            is_4th_saturday = d.weekday() == 5 and 22 <= d.day <= 28
            is_holiday = d in holiday_dates
            if not is_sunday and not is_4th_saturday and not is_holiday:
                working_days += 1
            d += timedelta(days=1)

        # Fetch all employees (include created_at for join date)
        cursor.execute("""
            SELECT user_id, employee_name, username, department, created_at
            FROM users WHERE role IN ('employee', 'parttime') ORDER BY user_id ASC
        """)
        employees = cursor.fetchall()

        # Fetch attendance records for this month
        cursor.execute("""
            SELECT user_id, date
            FROM attendance
            WHERE date BETWEEN %s AND %s AND check_in_time IS NOT NULL
        """, (first_day, last_day))
        attendance_rows = cursor.fetchall()
        attendance_map = {}
        for row in attendance_rows:
            uid = row['user_id'] if isinstance(row, dict) else row[0]
            d = row['date'] if isinstance(row, dict) else row[1]
            if isinstance(d, str):
                d = datetime.strptime(d, '%Y-%m-%d').date()
            elif isinstance(d, datetime):
                d = d.date()
            if uid not in attendance_map:
                attendance_map[uid] = set()
            attendance_map[uid].add(d)

        # Fetch approved leave days per employee for this month
        cursor.execute("""
            SELECT user_id, start_date, end_date
            FROM leave_requests
            WHERE status IN ('approved', 'Approved')
              AND start_date <= %s AND end_date >= %s
        """, (last_day, first_day))
        leave_rows = cursor.fetchall()

        leave_map = {}
        for row in leave_rows:
            uid = row['user_id'] if isinstance(row, dict) else row[0]
            sd = row['start_date'] if isinstance(row, dict) else row[1]
            ed = row['end_date'] if isinstance(row, dict) else row[2]
            if isinstance(sd, str):
                sd = datetime.strptime(sd, '%Y-%m-%d').date()
            elif isinstance(sd, datetime):
                sd = sd.date()
            if isinstance(ed, str):
                ed = datetime.strptime(ed, '%Y-%m-%d').date()
            elif isinstance(ed, datetime):
                ed = ed.date()
            # Clamp to month boundaries
            sd = max(sd, first_day)
            ed = min(ed, last_day)
            # Add only working days within the leave range
            ld = sd
            while ld <= ed:
                is_sun = ld.weekday() == 6
                is_4sat = ld.weekday() == 5 and 22 <= ld.day <= 28
                is_hol = ld in holiday_dates
                if not is_sun and not is_4sat and not is_hol:
                    if uid not in leave_map:
                        leave_map[uid] = set()
                    leave_map[uid].add(ld)
                ld += timedelta(days=1)

        conn.close()

        # Build report (per-employee working days based on join date)
        report = []
        for emp in employees:
            uid = emp['user_id'] if isinstance(emp, dict) else emp[0]
            name = emp['employee_name'] if isinstance(emp, dict) else emp[1]
            uname = emp['username'] if isinstance(emp, dict) else emp[2]
            dept = emp['department'] if isinstance(emp, dict) else emp[3]
            created_at_raw = emp['created_at'] if isinstance(emp, dict) else emp[4]

            # Determine employee join date
            emp_join_date = first_day
            if created_at_raw:
                if isinstance(created_at_raw, str):
                    try:
                        emp_join_date = datetime.strptime(created_at_raw.split(' ')[0].split('T')[0], '%Y-%m-%d').date()
                    except (ValueError, IndexError):
                        emp_join_date = first_day
                elif isinstance(created_at_raw, datetime):
                    emp_join_date = created_at_raw.date()
                elif isinstance(created_at_raw, date):
                    emp_join_date = created_at_raw

            # Employee's effective start for this month (max of month start and join date)
            emp_start = max(first_day, emp_join_date)

            # If employee joined after this month ends, skip them or show 0
            if emp_start > last_day:
                report.append({
                    'user_id': uid,
                    'employee_name': name,
                    'username': uname,
                    'department': dept or 'General',
                    'total_present': 0,
                    'approved_leave': 0,
                    'absent': 0,
                    'working_days': 0,
                    'leave_dates': [],
                    'absent_dates': []
                })
                continue

            present_dates = attendance_map.get(uid, set())
            leave_dates = leave_map.get(uid, set())

            # Calculate per-employee working days and absent dates from their effective start
            emp_working_days = 0
            absent_dates = []
            d = emp_start
            while d <= last_day:
                is_sunday = d.weekday() == 6
                is_4th_saturday = d.weekday() == 5 and 22 <= d.day <= 28
                is_holiday = d in holiday_dates
                is_company_working_day = not is_sunday and not is_4th_saturday and not is_holiday
                is_present = d in present_dates
                if is_company_working_day or is_present:
                    emp_working_days += 1
                    if not is_present and d not in leave_dates:
                        absent_dates.append(d.strftime('%Y-%m-%d'))
                d += timedelta(days=1)

            if emp_working_days < len(present_dates):
                emp_working_days = len(present_dates)

            report.append({
                'user_id': uid,
                'employee_name': name,
                'username': uname,
                'department': dept or 'General',
                'total_present': len(present_dates),
                'approved_leave': len(leave_dates),
                'absent': len(absent_dates),
                'working_days': emp_working_days,
                'leave_dates': sorted([ld.strftime('%Y-%m-%d') for ld in leave_dates]),
                'absent_dates': absent_dates
            })

        return jsonify({
            'success': True,
            'data': {
                'month': month_str,
                'working_days': working_days,
                'report': report
            }
        }), 200

    except Exception as e:
        logger.error(f"Monthly report error: {e}")
        return jsonify({'success': False, 'message': f'Error generating monthly report: {str(e)}'}), 500

# ====================== MONTHLY ATTENDANCE XLSX EXPORT ======================

@app.route('/api/admin/monthly-report/export', methods=['GET'])
@admin_required
def export_monthly_attendance_xlsx():
    """
    Export a continuous monthly attendance report for ALL employees into a single XLSX sheet.

    Query parameters (all optional):
      - from_month  : Start month in YYYY-MM format (default: January of current year)
      - to_month    : End   month in YYYY-MM format (default: current month)

    The sheet columns are:
      Employee Name | Username | Department | Month | Working Days |
      Present | Approved Leave | Absent | Attendance % | Absent Dates | Leave Dates
    """
    try:
        import io
        import openpyxl
        from openpyxl.styles import (
            PatternFill, Font, Alignment, Border, Side, GradientFill
        )
        from openpyxl.utils import get_column_letter
        from flask import send_file

        today = date.today()

        mode = request.args.get('mode') or request.args.get('type')
        if mode == 'daily':
            return export_monthly_daily_attendance_xlsx()

        # ---- Parse date range ----
        from_month_str = request.args.get('from_month', f"{today.year}-01")
        to_month_str   = request.args.get('to_month',   today.strftime('%Y-%m'))

        try:
            from_year,  from_month = int(from_month_str.split('-')[0]), int(from_month_str.split('-')[1])
            to_year,    to_month   = int(to_month_str.split('-')[0]),   int(to_month_str.split('-')[1])
        except (ValueError, IndexError):
            return jsonify({'success': False, 'message': 'Invalid month format. Use YYYY-MM'}), 400

        from_date = date(from_year, from_month, 1)
        to_last   = date(to_year, to_month, calendar.monthrange(to_year, to_month)[1])
        if to_last > today:
            to_last = today

        if from_date > today:
            return jsonify({'success': False, 'message': 'from_month is in the future'}), 400

        # Build ordered list of (year, month) tuples
        months_list = []
        y, m = from_year, from_month
        while (y, m) <= (to_year, to_month):
            months_list.append((y, m))
            m += 1
            if m > 12:
                m = 1
                y += 1

        conn = get_db_connection()
        cursor = conn.cursor()

        # ---- Fetch holidays for the full range ----
        cursor.execute("""
            SELECT holiday_date FROM holidays
            WHERE holiday_date BETWEEN %s AND %s
        """, (from_date, to_last))
        holiday_dates = set()
        for h in cursor.fetchall():
            hd = h['holiday_date'] if isinstance(h, dict) else h[0]
            if isinstance(hd, str):
                hd = datetime.strptime(hd, '%Y-%m-%d').date()
            elif isinstance(hd, datetime):
                hd = hd.date()
            holiday_dates.add(hd)

        # ---- Fetch all employees ----
        cursor.execute("""
            SELECT user_id, employee_name, username, department, created_at
            FROM users
            WHERE role IN ('employee', 'parttime')
              AND (deleted_at IS NULL OR deleted_at > %s)
            ORDER BY employee_name ASC
        """, (from_date,))
        employees = cursor.fetchall()

        # ---- Fetch ALL attendance in range ----
        cursor.execute("""
            SELECT user_id, date
            FROM attendance
            WHERE date BETWEEN %s AND %s AND check_in_time IS NOT NULL
        """, (from_date, to_last))
        attendance_map = {}   # uid -> set of dates
        for row in cursor.fetchall():
            uid = row['user_id'] if isinstance(row, dict) else row[0]
            d   = row['date']    if isinstance(row, dict) else row[1]
            if isinstance(d, str):
                d = datetime.strptime(d, '%Y-%m-%d').date()
            elif isinstance(d, datetime):
                d = d.date()
            attendance_map.setdefault(uid, set()).add(d)

        # ---- Fetch ALL approved leaves in range ----
        cursor.execute("""
            SELECT user_id, start_date, end_date
            FROM leave_requests
            WHERE status IN ('approved', 'Approved')
              AND start_date <= %s AND end_date >= %s
        """, (to_last, from_date))
        leave_map = {}  # uid -> set of working dates on leave
        for row in cursor.fetchall():
            uid = row['user_id']    if isinstance(row, dict) else row[0]
            sd  = row['start_date'] if isinstance(row, dict) else row[1]
            ed  = row['end_date']   if isinstance(row, dict) else row[2]
            for raw, attr in [(sd, 'sd'), (ed, 'ed')]:
                if isinstance(raw, str):
                    raw = datetime.strptime(raw, '%Y-%m-%d').date()
                elif isinstance(raw, datetime):
                    raw = raw.date()
                if attr == 'sd':
                    sd = raw
                else:
                    ed = raw
            sd = max(sd, from_date)
            ed = min(ed, to_last)
            ld = sd
            while ld <= ed:
                if ld.weekday() != 6 and not (ld.weekday() == 5 and 22 <= ld.day <= 28) and ld not in holiday_dates:
                    leave_map.setdefault(uid, set()).add(ld)
                ld += timedelta(days=1)

        conn.close()

        # ---- Build rows ----
        rows = []
        for emp in employees:
            uid           = emp['user_id']       if isinstance(emp, dict) else emp[0]
            name          = emp['employee_name'] if isinstance(emp, dict) else emp[1]
            uname         = emp['username']      if isinstance(emp, dict) else emp[2]
            dept          = (emp['department']   if isinstance(emp, dict) else emp[3]) or 'General'
            created_raw   = emp['created_at']    if isinstance(emp, dict) else emp[4]

            # Resolve join date
            join_date = date(from_year, from_month, 1)
            if created_raw:
                if isinstance(created_raw, str):
                    try:
                        join_date = datetime.strptime(created_raw.split('T')[0].split(' ')[0], '%Y-%m-%d').date()
                    except (ValueError, IndexError):
                        pass
                elif isinstance(created_raw, datetime):
                    join_date = created_raw.date()
                elif isinstance(created_raw, date):
                    join_date = created_raw

            present_dates = attendance_map.get(uid, set())
            leave_dates   = leave_map.get(uid, set())

            for (yr, mo) in months_list:
                m_first = date(yr, mo, 1)
                m_last  = date(yr, mo, calendar.monthrange(yr, mo)[1])
                if m_last > today:
                    m_last = today
                if m_first > today:
                    continue  # future month, skip

                emp_start = max(m_first, join_date)
                if emp_start > m_last:
                    continue  # employee hadn't joined yet

                # Working days in the month (from emp effective start)
                working_days = 0
                absent_dates = []
                d = emp_start
                while d <= m_last:
                    is_sunday    = d.weekday() == 6
                    is_4th_sat   = d.weekday() == 5 and 22 <= d.day <= 28
                    is_holiday   = d in holiday_dates
                    is_company_working_day = not is_sunday and not is_4th_sat and not is_holiday
                    is_present   = d in present_dates
                    if is_company_working_day or is_present:
                        working_days += 1
                        if not is_present and d not in leave_dates:
                            absent_dates.append(d.strftime('%d-%b'))
                    d += timedelta(days=1)

                month_present     = len([dd for dd in present_dates if dd.year == yr and dd.month == mo])
                month_leave       = len([dd for dd in leave_dates   if dd.year == yr and dd.month == mo])
                month_absent      = len(absent_dates)
                if working_days < month_present:
                    working_days = month_present
                attendance_pct    = round((month_present / working_days * 100), 1) if working_days > 0 else 0.0
                month_leave_dates = ', '.join(sorted(
                    dd.strftime('%d-%b') for dd in leave_dates if dd.year == yr and dd.month == mo
                ))

                rows.append({
                    'employee_name':  name,
                    'username':       uname,
                    'department':     dept,
                    'month':          f"{yr}-{mo:02d}",
                    'working_days':   working_days,
                    'present':        month_present,
                    'approved_leave': month_leave,
                    'absent':         month_absent,
                    'attendance_pct': attendance_pct,
                    'absent_dates':   ', '.join(absent_dates),
                    'leave_dates':    month_leave_dates,
                })

        # ---- Build XLSX ----
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Monthly Attendance Report"
        ws.sheet_view.showGridLines = True

        # --- Colour palette ---
        HEADER_BG    = "1F3A5F"   # Deep navy
        HEADER_FG    = "FFFFFF"
        SUBHDR_BG    = "2E86AB"   # Accent blue
        SUBHDR_FG    = "FFFFFF"
        ALT_ROW_BG   = "EBF4FA"   # Very light blue
        GOOD_FILL    = "D4EDDA"   # Green tint  (≥90 %)
        WARN_FILL    = "FFF3CD"   # Amber tint  (70–89 %)
        BAD_FILL     = "F8D7DA"   # Red tint    (<70 %)
        BORDER_COLOR = "BFCCD6"

        thin_border = Border(
            left   = Side(style='thin', color=BORDER_COLOR),
            right  = Side(style='thin', color=BORDER_COLOR),
            top    = Side(style='thin', color=BORDER_COLOR),
            bottom = Side(style='thin', color=BORDER_COLOR),
        )

        def make_fill(hex_color):
            return PatternFill(start_color=hex_color, end_color=hex_color, fill_type='solid')

        # ---- Title row ----
        title_text = (
            f"CGS Attendance — Monthly Report  "
            f"({from_month_str}  to  {to_month_str})"
        )
        ws.merge_cells('A1:K1')
        title_cell = ws['A1']
        title_cell.value     = title_text
        title_cell.font      = Font(bold=True, size=15, color=HEADER_FG, name='Calibri')
        title_cell.fill      = make_fill(HEADER_BG)
        title_cell.alignment = Alignment(horizontal='center', vertical='center')
        ws.row_dimensions[1].height = 32

        # ---- Sub-header: generated timestamp ----
        ws.merge_cells('A2:K2')
        gen_cell = ws['A2']
        gen_cell.value     = f"Generated: {datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%d %b %Y, %I:%M %p IST')}"
        gen_cell.font      = Font(italic=True, size=10, color="555555", name='Calibri')
        gen_cell.fill      = make_fill("F0F6FC")
        gen_cell.alignment = Alignment(horizontal='right', vertical='center')
        ws.row_dimensions[2].height = 18

        # ---- Column headers ----
        headers = [
            "Employee Name", "Username", "Department", "Month",
            "Working Days", "Days Present", "Approved Leave", "Days Absent",
            "Attendance %", "Absent Dates", "Leave Dates"
        ]
        COL_WIDTHS = [24, 16, 18, 12, 13, 13, 15, 13, 13, 40, 40]

        header_row = 3
        for col_idx, (hdr, width) in enumerate(zip(headers, COL_WIDTHS), start=1):
            cell = ws.cell(row=header_row, column=col_idx, value=hdr)
            cell.font      = Font(bold=True, size=11, color=SUBHDR_FG, name='Calibri')
            cell.fill      = make_fill(SUBHDR_BG)
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            cell.border    = thin_border
            ws.column_dimensions[get_column_letter(col_idx)].width = width
        ws.row_dimensions[header_row].height = 30

        # Freeze panes: keep header + first 3 cols visible while scrolling
        ws.freeze_panes = ws['D4']

        # ---- Data rows ----
        prev_employee = None
        for row_idx, row in enumerate(rows, start=header_row + 1):
            is_alt = (row_idx % 2 == 0)

            # Per-column values
            values = [
                row['employee_name'],
                row['username'],
                row['department'],
                row['month'],
                row['working_days'],
                row['present'],
                row['approved_leave'],
                row['absent'],
                row['attendance_pct'],
                row['absent_dates'],
                row['leave_dates'],
            ]

            for col_idx, val in enumerate(values, start=1):
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.border    = thin_border
                cell.font      = Font(size=10, name='Calibri')
                cell.alignment = Alignment(
                    horizontal='center' if col_idx > 3 else 'left',
                    vertical='center',
                    wrap_text=(col_idx in (10, 11))
                )

                # Background fill
                base_fill = ALT_ROW_BG if is_alt else "FFFFFF"

                # Attendance % column: colour-code the entire row
                if col_idx == 9:
                    pct = val or 0
                    if pct >= 90:
                        cell.fill = make_fill(GOOD_FILL)
                    elif pct >= 70:
                        cell.fill = make_fill(WARN_FILL)
                    else:
                        cell.fill = make_fill(BAD_FILL)
                    cell.font = Font(bold=True, size=10, name='Calibri')
                else:
                    cell.fill = make_fill(base_fill)

            ws.row_dimensions[row_idx].height = 18

        # ---- Summary section (appended after data) ----
        if rows:
            summary_start = header_row + len(rows) + 2
            ws.merge_cells(
                start_row=summary_start, start_column=1,
                end_row=summary_start, end_column=11
            )
            s_cell = ws.cell(row=summary_start, column=1, value="─── OVERALL SUMMARY ───")
            s_cell.font      = Font(bold=True, size=11, color=HEADER_FG, name='Calibri')
            s_cell.fill      = make_fill(HEADER_BG)
            s_cell.alignment = Alignment(horizontal='center', vertical='center')
            ws.row_dimensions[summary_start].height = 22

            # Summaries: unique employees, months covered, total present days, avg attendance %
            total_present    = sum(r['present']        for r in rows)
            total_absent     = sum(r['absent']         for r in rows)
            total_leave      = sum(r['approved_leave'] for r in rows)
            total_working    = sum(r['working_days']   for r in rows)
            avg_attendance   = round(total_present / total_working * 100, 1) if total_working else 0
            unique_employees = len({r['username'] for r in rows})
            months_covered   = len(months_list)

            summary_data = [
                ("Total Employees",      unique_employees),
                ("Months Covered",        months_covered),
                ("Total Present Days",    total_present),
                ("Total Absent Days",     total_absent),
                ("Total Leave Days",      total_leave),
                ("Overall Attendance %",  f"{avg_attendance}%"),
            ]
            for offset, (label, value) in enumerate(summary_data):
                r = summary_start + 1 + offset
                lc = ws.cell(row=r, column=1, value=label)
                lc.font      = Font(bold=True, size=10, name='Calibri')
                lc.fill      = make_fill("EBF4FA")
                lc.border    = thin_border
                lc.alignment = Alignment(horizontal='left', vertical='center')

                vc = ws.cell(row=r, column=2, value=value)
                vc.font      = Font(size=10, name='Calibri')
                vc.fill      = make_fill("FFFFFF")
                vc.border    = thin_border
                vc.alignment = Alignment(horizontal='center', vertical='center')
                ws.row_dimensions[r].height = 18

        # ---- Stream response ----
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        filename = f"CGS_Attendance_{from_month_str}_to_{to_month_str}.xlsx"
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"[XLSX Export] Error: {e}", exc_info=True)
        return jsonify({'success': False, 'message': f'Export failed: {str(e)}'}), 500

# ====================== ALL EMPLOYEES DAILY ATTENDANCE XLSX EXPORT ======================

@app.route('/api/admin/monthly-daily-attendance/export', methods=['GET'])
@admin_required
def export_monthly_daily_attendance_xlsx():
    """
    Export all employees' complete daily attendance of the month into a single XLSX sheet,
    with each employee's daily attendance records followed by the next employee,
    and a consolidated monthly summary table for all employees at the end.

    Query parameters:
      - month : Target month in YYYY-MM format (e.g. 2026-10). Defaults to current month.
    """
    try:
        import io
        from flask import send_file
        from export_monthly_daily_attendance import build_monthly_daily_attendance_workbook

        today = date.today()
        month_str = request.args.get('month') or request.args.get('to_month') or today.strftime('%Y-%m')
        try:
            target_year, target_month = int(month_str.split('-')[0]), int(month_str.split('-')[1])
        except (ValueError, IndexError):
            return jsonify({'success': False, 'message': 'Invalid month format. Use YYYY-MM'}), 400

        first_day = date(target_year, target_month, 1)
        last_day  = date(target_year, target_month, calendar.monthrange(target_year, target_month)[1])

        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Holidays
        cursor.execute("""
            SELECT holiday_name, holiday_date FROM holidays
            WHERE holiday_date BETWEEN %s AND %s
        """, (first_day, last_day))
        holidays = cursor.fetchall()

        # 2. Employees (include active staff who joined by or during the month)
        cursor.execute("""
            SELECT user_id, employee_name, username, department, role, work_mode, created_at
            FROM users
            WHERE role IN ('employee', 'parttime')
              AND (deleted_at IS NULL OR deleted_at >= %s)
            ORDER BY employee_name ASC
        """, (first_day,))
        employees = cursor.fetchall()

        # 3. Attendance records with all session times and locations
        cursor.execute("""
            SELECT attendance_id, user_id, date, check_in_time, check_out_time, duration_minutes,
                   check_in_address, check_out_address,
                   s2_check_in_time, s2_check_out_time, s3_check_in_time, s3_check_out_time,
                   status, attendance_type
            FROM attendance
            WHERE date BETWEEN %s AND %s
        """, (first_day, last_day))
        attendance_records = cursor.fetchall()

        # 4. Approved Leaves
        cursor.execute("""
            SELECT user_id, leave_type, start_date, end_date, status, is_half_day, half_day_period
            FROM leave_requests
            WHERE status IN ('approved', 'Approved')
              AND start_date <= %s AND end_date >= %s
        """, (last_day, first_day))
        leaves = cursor.fetchall()

        # 5. Approved Remote / WFH requests
        remote_requests = []
        try:
            cursor.execute("""
                SELECT user_id, start_date, end_date, status
                FROM remote_work_requests
                WHERE status IN ('approved', 'Approved')
                  AND start_date <= %s AND end_date >= %s
            """, (last_day, first_day))
            remote_requests = cursor.fetchall()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass

        conn.close()

        wb = build_monthly_daily_attendance_workbook(
            employees=employees,
            attendance_records=attendance_records,
            holidays=holidays,
            leaves=leaves,
            remote_requests=remote_requests,
            target_year=target_year,
            target_month=target_month
        )

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        filename = f"CGS_Daily_Attendance_All_Employees_{month_str}.xlsx"
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        logger.error(f"[Daily XLSX Export] Error: {e}", exc_info=True)
        return jsonify({'success': False, 'message': f'Export failed: {str(e)}'}), 500

@app.route('/api/admin/settings', methods=['GET'])
@admin_required
def get_admin_settings():
    """Get company settings"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get all company settings
        cursor.execute("SELECT * FROM company_settings ORDER BY setting_key")
        settings = cursor.fetchall()
        
        conn.close()
        return jsonify({'success': True, 'data': settings}), 200
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error loading settings: {str(e)}'}), 500

@app.route('/api/admin/settings', methods=['PUT', 'POST'])
@admin_required
def update_admin_settings():
    """Update company settings"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        if request.is_json:
            data = request.get_json()
            office_address = data.get('office_address', '').strip()
            office_radius = data.get('office_radius', '200')
        else:
            office_address = request.form.get('office_address', '').strip()
            office_radius = request.form.get('office_radius', '200')
        
        # Update basic settings
        cursor.execute("""
            UPDATE company_settings 
            SET setting_value = %s 
            WHERE setting_key = 'office_address'
        """,  (office_address,))
        
        cursor.execute("""
            UPDATE company_settings 
            SET setting_value = %s 
            WHERE setting_key = 'office_radius'
        """,  (office_radius,))
        
        # Geocode office address if provided
        geocode_message = None
        if office_address:
            geocode_result = geocode_address(office_address)
            if geocode_result:
                cursor.execute("""
                    UPDATE company_settings 
                    SET setting_value = %s 
                    WHERE setting_key = 'office_lat'
                """,  (str(geocode_result['lat']),))
                
                cursor.execute("""
                    UPDATE company_settings 
                    SET setting_value = %s 
                    WHERE setting_key = 'office_lon'
                """,  (str(geocode_result['lon']),))
                
                geocode_message = f'Settings updated! Office coordinates: {geocode_result["lat"]:.6f}, {geocode_result["lon"]:.6f}'
            else:
                geocode_message = 'Settings updated, but unable to geocode office address. Please verify the address.'
        else:
            geocode_message = 'Settings updated successfully!'
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': geocode_message}), 200
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error updating settings: {str(e)}'}), 500

@app.route('/api/admin/sites', methods=['GET'])
@admin_required
def get_sites():
    """Get all sites"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.site_id, s.site_name, s.latitude, s.longitude, s.radius_km, s.status,
                   COUNT(sv.visit_id) as total_visits,
                   SUM(CASE WHEN sv.status IN ('Pending', 'pending') THEN 1 ELSE 0 END) as pending_visits
            FROM sites s
            LEFT JOIN site_visits sv ON s.site_id = sv.site_id
            GROUP BY s.site_id, s.site_name, s.latitude, s.longitude, s.radius_km, s.status
            ORDER BY s.site_name
        """)
        sites = cursor.fetchall()
        conn.close()
        
        sites_list = []
        for site in sites:
            if isinstance(site, dict):
                sites_list.append({
                    'id': site.get('site_id'),
                    'site_name': site.get('site_name'),
                    'site_address': 'Map Location',
                    'site_lat': site.get('latitude'),
                    'site_lon': site.get('longitude'),
                    'site_radius': (site.get('radius_km', 0.2) or 0.2) * 1000,
                    'site_description': 'Company Site',
                    'is_active': site.get('status') == 'active',
                    'total_visits': site.get('total_visits', 0),
                    'pending_visits': site.get('pending_visits', 0)
                })
            else:
                sites_list.append({
                    'id': site[0],
                    'site_name': site[1],
                    'site_address': 'Map Location',
                    'site_lat': site[2],
                    'site_lon': site[3],
                    'site_radius': (site[4] or 0.2) * 1000,
                    'site_description': 'Company Site',
                    'is_active': site[5] == 'active',
                    'total_visits': site[6],
                    'pending_visits': site[7]
                })
        
        return jsonify({'success': True, 'data': sites_list}), 200
    except Exception as e:
        logger.error(f"Error loading sites: {e}")
        return jsonify({'success': False, 'message': f'Error loading sites: {str(e)}'}), 500


@app.route('/api/admin/sites', methods=['POST'])
@admin_required
def create_site():
    """Create new site"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        site_name = data.get('site_name', '').strip()
        site_address = data.get('site_address', '').strip() or 'Map Location'
        try:
            site_radius = int(data.get('site_radius')) if data.get('site_radius') else 200
        except (ValueError, TypeError):
            site_radius = 200
            
        site_lat = data.get('site_lat')
        site_lon = data.get('site_lon')
        
        if not site_name:
            return jsonify({'success': False, 'message': 'Site name is required'}), 400
            
        if not site_lat or not site_lon:
            if not site_address or site_address == 'Map Location':
                return jsonify({'success': False, 'message': 'Site address or Latitude/Longitude is required'}), 400
            # Geocode the address
            geocode_result = geocode_address(site_address)
            if not geocode_result:
                return jsonify({'success': False, 'message': 'Unable to geocode the address. Please verify and try again.'}), 400
            site_lat = geocode_result['lat']
            site_lon = geocode_result['lon']
        else:
            try:
                site_lat = float(site_lat)
                site_lon = float(site_lon)
            except (ValueError, TypeError):
                return jsonify({'success': False, 'message': 'Invalid latitude or longitude'}), 400
        
        # Convert radius to km
        radius_km = float(site_radius) / 1000.0
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check if site name already exists to avoid unique constraint violations
        cursor.execute("SELECT site_id FROM sites WHERE site_name = %s", (site_name,))
        existing = cursor.fetchone()
        
        if existing:
            new_site_id = existing['site_id'] if isinstance(existing, dict) else existing[0]
            cursor.execute("""
                UPDATE sites 
                SET latitude = %s, longitude = %s, radius_km = %s, status = 'active'
                WHERE site_id = %s
            """, (site_lat, site_lon, radius_km, new_site_id))
        else:
            cursor.execute("""
                INSERT INTO sites (site_name, latitude, longitude, radius_km, status)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING site_id
            """, (site_name, site_lat, site_lon, radius_km, 'active'))
            row = cursor.fetchone()
            new_site_id = row['site_id'] if isinstance(row, dict) else row[0]
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True, 
            'message': f'Site "{site_name}" updated/added successfully!',
            'site_id': new_site_id
        }), 201
        
    except Exception as e:
        logger.error(f"Error adding site: {str(e)}")
        return jsonify({'success': False, 'message': 'Error adding site'}), 500

@app.route('/api/admin/sites/<int:site_id>/toggle', methods=['POST'])
@admin_required
def toggle_site_status(site_id):
    """Toggle site active/inactive status"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT status FROM sites WHERE site_id = %s", (site_id,))
        site = cursor.fetchone()
        
        if not site:
            conn.close()
            return jsonify({'success': False, 'message': 'Site not found'}), 404
        
        current_status = site[0] if isinstance(site, tuple) else site.get('status')
        new_status = 'inactive' if current_status == 'active' else 'active'
        
        cursor.execute("UPDATE sites SET status = %s WHERE site_id = %s", (new_status, site_id))
        conn.commit()
        conn.close()
        
        status_text = "activated" if new_status else "deactivated"
        return jsonify({'success': True, 'message': f'Site {status_text} successfully!', 'new_status': new_status}), 200
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error updating site status: {str(e)}'}), 500


@app.route('/api/admin/visit-requests', methods=['GET'])
@admin_required
def get_visit_requests():
    """Get visit requests"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT sv.*, s.site_name, s.site_address, u.employee_name as employee_name
            FROM site_visits sv
            JOIN sites s ON sv.site_id = s.id
            JOIN users u ON sv.user_id = u.user_id
            ORDER BY sv.requested_at DESC, sv.visit_date DESC
        """)
        visit_requests = cursor.fetchall()
        conn.close()
        
        requests_list = [dict(r) if isinstance(r, dict) else {
            'id': r[0],
            'user_id': r[1],
            'site_id': r[2],
            'visit_date': r[3],
            'status': r[4],
            'reason': r[5],
            'admin_notes': r[6],
            'approved_by': r[7],
            'approved_date': r[8],
            'requested_at': r[9],
            'site_name': r[10],
            'site_address': r[11],
            'employee_name': r[12]
        } for r in visit_requests]
        
        return jsonify({'success': True, 'data': requests_list}), 200
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error loading visit requests: {str(e)}'}), 500

@app.route('/api/admin/visit-requests/<int:request_id>', methods=['POST'])
@admin_required
def update_visit_request(request_id):
    """Approve or reject visit request"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        action = data.get('action')
        admin_notes = data.get('admin_notes', '').strip()
        
        if action not in ['approve', 'reject']:
            return jsonify({'success': False, 'message': 'Invalid action'}), 400
        
        new_status = 'Approved' if action == 'approve' else 'Rejected'
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            UPDATE site_visits 
            SET status = %s, admin_notes = %s, approved_by = %s, approved_date = CURRENT_TIMESTAMP
            WHERE id = %s
        """, (new_status, admin_notes, session['user_id'], request_id))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': f'Visit request {new_status.lower()} successfully!'}), 200
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error updating visit request: {str(e)}'}), 500

@app.route('/api/admin/remote-requests', methods=['GET'])
@admin_required
def get_remote_requests():
    """Get remote work requests"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT r.*, u.employee_name as employee_name
            FROM remote_work_requests r
            JOIN users u ON r.user_id = u.user_id
            ORDER BY r.start_date DESC, r.created_at DESC
        """)
        remote_requests = cursor.fetchall()
        conn.close()
        
        requests_list = [dict(r) if isinstance(r, dict) else {
            'id': r[0],
            'user_id': r[1],
            'start_date': r[2],
            'end_date': r[3],
            'reason': r[4],
            'status': r[5],
            'created_at': r[6],
            'updated_at': r[7],
            'employee_name': r[8]
        } for r in remote_requests]
        
        return jsonify({'success': True, 'data': requests_list}), 200
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error loading remote requests: {str(e)}'}), 500

@app.route('/api/admin/remote-requests/<int:request_id>', methods=['POST'])
@admin_required
def update_remote_request(request_id):
    """Approve or reject remote work request"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        action = data.get('action')
        if action:
            action = action.strip().lower()
            if 'approve' in action:
                action = 'approve'
            elif 'reject' in action:
                action = 'reject'
        
        review_notes = data.get('review_notes', '').strip()
        
        if action not in ['approve', 'reject']:
            return jsonify({'success': False, 'message': 'Invalid action'}), 400
        
        new_status = 'Approved' if action == 'approve' else 'Rejected'
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            UPDATE remote_work_requests 
            SET status = %s, updated_at = CURRENT_TIMESTAMP
            WHERE request_id = %s
        """, (new_status, request_id))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': f'Remote request {new_status.lower()} successfully!'}), 200
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error updating remote request: {str(e)}'}), 500

# ====================== EMPLOYEE GEOFENCING ROUTES ======================

@app.route('/api/employee/visit-requests', methods=['GET'])
@login_required
def get_employee_visit_requests():
    """Get employee's visit requests"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get active sites
        cursor.execute("SELECT site_id, site_name, latitude, longitude, radius_km, status FROM sites WHERE status = 'active' ORDER BY site_name")
        sites = cursor.fetchall()
        
        # Get user's pending/approved requests
        cursor.execute("""
            SELECT sv.*, s.site_name
            FROM site_visits sv
            JOIN sites s ON sv.site_id = s.site_id
            WHERE sv.user_id = %s 
            AND sv.visit_date >= CURRENT_DATE
            ORDER BY sv.visit_date DESC
        """, (session['user_id'],))
        my_requests = cursor.fetchall()
        
        conn.close()
        
        sites_list = []
        for s in sites:
            if isinstance(s, dict):
                sites_list.append({
                    'id': s.get('site_id'),
                    'site_name': s.get('site_name'),
                    'site_address': 'Map Location',
                    'site_lat': s.get('latitude'),
                    'site_lon': s.get('longitude'),
                    'site_radius': (s.get('radius_km', 0.2) or 0.2) * 1000,
                    'site_description': 'Company Site',
                    'is_active': s.get('status') == 'active'
                })
            else:
                sites_list.append({
                    'id': s[0],
                    'site_name': s[1],
                    'site_address': 'Map Location',
                    'site_lat': s[2],
                    'site_lon': s[3],
                    'site_radius': (s[4] or 0.2) * 1000,
                    'site_description': 'Company Site',
                    'is_active': s[5] == 'active'
                })
        
        requests_list = [dict(r) if isinstance(r, dict) else {
            'id': r[0],
            'user_id': r[1],
            'site_id': r[2],
            'visit_date': r[3],
            'status': r[4],
            'reason': r[5],
            'admin_notes': r[6],
            'approved_by': r[7],
            'approved_date': r[8],
            'requested_at': r[9],
            'site_name': r[10],
            'site_address': r[11]
        } for r in my_requests]
        
        return jsonify({'success': True, 'data': {'sites': sites_list, 'my_requests': requests_list}}), 200
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error loading visit requests: {str(e)}'}), 500

@app.route('/api/employee/visit-requests', methods=['POST'])
@login_required
def submit_visit_request():
    """Submit new visit request"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        site_id = data.get('site_id')
        visit_date = data.get('visit_date')
        purpose = data.get('purpose', '').strip()
        
        if not site_id or not visit_date or not purpose:
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        
        # Validate date is not in the past
        try:
            visit_date_obj = datetime.strptime(visit_date, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid date format. Use YYYY-MM-DD'}), 400
        
        if visit_date_obj < date.today():
            return jsonify({'success': False, 'message': 'Visit date cannot be in the past'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check for existing request for same date
        cursor.execute("""
            SELECT id FROM site_visits 
            WHERE user_id = %s AND visit_date = %s
        """, (session['user_id'], visit_date))
        
        if cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'message': 'You already have a visit request for this date'}), 400
        
        # Insert new request
        cursor.execute("""
            INSERT INTO site_visits (user_id, site_id, visit_date, purpose, status, requested_at)
            VALUES (%s, %s, %s, %s, 'Pending', CURRENT_TIMESTAMP)
        """, (session['user_id'], site_id, visit_date, purpose))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Visit request submitted successfully! Awaiting admin approval.'}), 201
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error submitting visit request: {str(e)}'}), 500

@app.route('/api/employee/remote-requests', methods=['GET'])
@login_required
def get_employee_remote_requests():
    user_id = request.args.get('user_id') or session.get('user_id')
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM remote_work_requests 
            WHERE user_id = %s 
            ORDER BY start_date DESC
        """, (user_id,))
        requests_list = cursor.fetchall()
        
        conn.close()
        
        requests_data = [dict(r) if isinstance(r, dict) else {
            'id': r[0],
            'user_id': r[1],
            'start_date': r[2],
            'end_date': r[3],
            'reason': r[4],
            'status': r[5],
            'created_at': r[6]
        } for r in requests_list]
        
        return jsonify({'success': True, 'data': requests_data}), 200
        
    except Exception as e:
        logger.error(f"[ERROR] get_employee_remote_requests failed: {e}")
        return jsonify({'success': False, 'message': f'Error loading remote requests: {str(e)}'}), 500

@app.route('/api/employee/remote-requests', methods=['POST'])
@login_required
def submit_remote_request():
    """Submit new remote work request"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        start_date = data.get('start_date')
        end_date = data.get('end_date')
        reason = data.get('reason', '').strip()
        
        if not start_date or not end_date or not reason:
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        
        # Validate date format
        try:
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid date format. Use YYYY-MM-DD'}), 400
        
        if start_date_obj < date.today():
            return jsonify({'success': False, 'message': 'Start date cannot be in the past'}), 400
            
        if end_date_obj < start_date_obj:
            return jsonify({'success': False, 'message': 'End date cannot be before start date'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check for overlapping requests
        cursor.execute("""
            SELECT request_id FROM remote_work_requests 
            WHERE user_id = %s 
            AND (
                (start_date <= %s AND end_date >= %s)
            )
        """, (session['user_id'], end_date, start_date))
        
        if cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'message': 'You already have a remote work request overlapping with this period'}), 400
        
        # Insert new request
        cursor.execute("""
            INSERT INTO remote_work_requests (user_id, start_date, end_date, reason, status)
            VALUES (%s, %s, %s, %s, 'pending')
        """, (session['user_id'], start_date, end_date, reason))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Remote work request submitted successfully! Awaiting admin approval.'}), 201
        
    except Exception as e:
        logger.error(f"[ERROR] submit_remote_request failed: {e}")
        return jsonify({'success': False, 'message': f'Error submitting remote request: {str(e)}'}), 500
        
    except Exception as e:
        flash(f'Error submitting remote request: {str(e)}', 'error')
    
    return redirect(url_for('request_remote'))

# ====================== EMPLOYEE ROUTES ======================

@app.route('/api/employee/attendance')
@login_required
def get_employee_attendance_api():
    user_id = request.args.get('user_id') or session.get('user_id')
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM attendance
            WHERE user_id = %s AND date >= (CURRENT_DATE - INTERVAL '90 days')
            ORDER BY date DESC
        """, (user_id,))
        records = cursor.fetchall()
        
        # Convert to dicts to allow mutation
        mapped_records = [dict(r) if not isinstance(r, dict) else r for r in records]
        
        for record in mapped_records:
            try:
                # Note: Geocoding backfill is handled asynchronously
                pass
                
                # 2. Calculate durations robustly
                total_minutes = 0
                for i, (in_key, out_key, min_key) in enumerate([
                    ('check_in_time', 'check_out_time', 's1_minutes'),
                    ('s2_check_in_time', 's2_check_out_time', 's2_minutes'),
                    ('s3_check_in_time', 's3_check_out_time', 's3_minutes')
                ]):
                    record[min_key] = 0
                    if record.get(in_key) and record.get(out_key):
                        try:
                            c_in = str(record[in_key]).split('.')[0]
                            if ' ' in c_in: c_in = c_in.split(' ')[-1]
                            c_out = str(record[out_key]).split('.')[0]
                            if ' ' in c_out: c_out = c_out.split(' ')[-1]
                            in_dt = datetime.strptime(c_in, "%H:%M:%S")
                            out_dt = datetime.strptime(c_out, "%H:%M:%S")
                            diff_secs = (out_dt - in_dt).total_seconds()
                            if diff_secs < 0: diff_secs += 24 * 3600
                            mins = int(diff_secs / 60)
                            record[min_key] = mins
                            total_minutes += mins
                        except Exception as e:
                            pass

                if total_minutes > 0:
                    record['duration_minutes'] = total_minutes
                else:
                    record['duration_minutes'] = None
                    
                # Format time strings (all sessions)
                record['date'] = str(record['date']) if record.get('date') else None
                record['check_in_time'] = str(record['check_in_time']) if record.get('check_in_time') else None
                record['check_out_time'] = str(record['check_out_time']) if record.get('check_out_time') else None
                record['s2_check_in_time'] = str(record['s2_check_in_time']) if record.get('s2_check_in_time') else None
                record['s2_check_out_time'] = str(record['s2_check_out_time']) if record.get('s2_check_out_time') else None
                record['s3_check_in_time'] = str(record['s3_check_in_time']) if record.get('s3_check_in_time') else None
                record['s3_check_out_time'] = str(record['s3_check_out_time']) if record.get('s3_check_out_time') else None
            except Exception as e:
                logger.error(f"Error processing employee record: {e}")
                
        conn.close()
        return jsonify(mapped_records)
    except Exception as e:
        logger.error(f"Employee attendance API error: {e}")
        return jsonify([])

@app.route('/api/employee/leave-requests')
@login_required
def get_employee_leave_requests_api():
    user_id = request.args.get('user_id') or session.get('user_id')
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT leave_request_id as leave_id, leave_type, start_date, end_date, reason, status, created_at, reviewed_by, review_date, leave_duration, half_day_session
            FROM leave_requests 
            WHERE user_id=%s
            ORDER BY created_at DESC 
            LIMIT 100
        """, (user_id,))
        records = cursor.fetchall()
        conn.close()
        return jsonify({'success': True, 'data': records})
    except Exception as e:
        logger.error(f"Employee leave API error: {e}")
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/employee/leave-balance')
@login_required
def get_employee_leave_balance():
    """Return dynamic leave balance for the current employee."""
    user_id = request.args.get('user_id') or session.get('user_id')
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        balance = get_leave_balance(cursor, user_id)
        conn.close()
        return jsonify({'success': True, 'data': balance})
    except Exception as e:
        logger.error(f"Leave balance API error: {e}")
        return jsonify({'success': False, 'message': str(e)})

@app.route('/dashboard')
@employee_required
def dashboard():
    user_id = session.get('user_id')
    today = date.today()
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM attendance WHERE user_id = %s AND date = %s",  (user_id, today))
        today_attendance = cursor.fetchone()
        cursor.execute("SELECT compoff_balance FROM users WHERE user_id = %s",  (user_id,))
        row = cursor.fetchone()
        compoff_balance = row.get('compoff_balance',0) if row else 0
        conn.close()
        
        # Return JSON for API clients
        return jsonify({
            'success': True,
            'data': {
                'username': session.get('username'),
                'employee_name': session.get('employee_name'),
                'today_attendance': today_attendance,
                'compoff_balance': compoff_balance
            }
        })
    except Exception as e:
        logger.error(f"Dashboard error: {e}")
        return jsonify({
            'success': False,
            'message': f'Dashboard error: {str(e)}'
        }), 500
        return redirect(url_for('home'))

@app.route('/mark')
@employee_required
def mark_attendance():
    user_id = session.get('user_id')
    today = date.today()
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM attendance WHERE user_id = %s AND date = %s", 
            (user_id, today)
        )
        today_attendance = cursor.fetchone()
        conn.close()
        
        return jsonify({
                'success': True,
                'data': {
                    'username': session['username'],
                    'employee_name': session['employee_name'],
                    'today_attendance': today_attendance
                }
            })
    except Exception as e:
        logger.error(f"Mark attendance error: {e}")
        flash(f'Error: {str(e)}', 'error')
        return redirect(url_for('dashboard'))

@app.route('/checkin', methods=['POST', 'OPTIONS'])
@csrf.exempt
@employee_required
def checkin():
    """
    SIMPLIFIED CHECK-IN LOGIC (v2)
    - Returns 200 OK for ALL outcomes to prevent browser 'Network Error'
    - Uses 'status' field in JSON to indicate success/failure
    """
    
    # Handle CORS Preflight
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200

    # 1. Safe Data Extraction
    try:
        user_id = get_auth_user_id()
        if not user_id:
            return jsonify({'status': 'error', 'success': False, 'message': 'Session expired. Please login again.'}), 200

        # Handle Data (JSON or FormData)
        if request.is_json:
            data = request.get_json() or {}
            lat = data.get('latitude')
            lon = data.get('longitude')
            image_data = data.get('image')
            client_address = data.get('address')
        else:
            lat = request.form.get('latitude')
            lon = request.form.get('longitude')
            image_data = request.form.get('image')
            client_address = request.form.get('address')
        

        if not lat or not lon:
            return jsonify({'status': 'error', 'message': 'Location data missing.'}), 200
            
        try:
            latitude = float(lat)
            longitude = float(lon)
        except:
            return jsonify({'status': 'error', 'message': 'Invalid coordinates format.'}), 200

    except Exception as e:
        logger.error(f"[CHECKIN v2] Input Error: {e}")
        return jsonify({'status': 'error', 'message': 'Invalid request data.'}), 200

    # 2. Database Operations
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        now = datetime.now(ZoneInfo('Asia/Kolkata'))
        today = now.date()

        # Check existing
        cursor.execute("SELECT * FROM attendance WHERE user_id=%s AND date=%s",  (user_id, str(today)))
        existing = cursor.fetchone()
        
        user_role = get_auth_user_role()
        
        # Determine session target
        target_session = 1
        if existing:
            if existing.get('check_in_time') and not existing.get('check_out_time'):
                return jsonify({'status': 'error', 'message': 'Already checked in (Session 1). Please check out first.'}), 200
            
            if user_role == 'parttime':
                if existing.get('check_in_time') and existing.get('check_out_time'):
                    if not existing.get('s2_check_in_time'):
                        target_session = 2
                    elif not existing.get('s2_check_out_time'):
                        return jsonify({'status': 'error', 'message': 'Already checked in (Session 2). Please check out first.'}), 200
                    elif not existing.get('s3_check_in_time'):
                        target_session = 3
                    elif not existing.get('s3_check_out_time'):
                        return jsonify({'status': 'error', 'message': 'Already checked in (Session 3). Please check out first.'}), 200
                    else:
                        return jsonify({'status': 'error', 'message': 'Maximum sessions (3) reached for today.'}), 200
            else:
                if existing.get('check_in_time'):
                    return jsonify({'status': 'error', 'message': 'Already checked in today.'}), 200


        # Upload photo to Cloudinary for all employee check-ins
        image_filename = None
        if CLOUDINARY_CONFIGURED:
            if not image_data:
                return jsonify({'status': 'error', 'message': 'Photo required before check-in. Please capture a photo.'}), 200
            photo_url, photo_public_id = upload_to_cloudinary(image_data, user_id)
            if photo_url:
                image_filename = photo_url
            else:
                logger.warning(f"[CHECKIN] Photo upload failed for user {user_id}, allowing check-in without photo")
        else:
            logger.warning(f"[CHECKIN] Cloudinary not configured, skipping photo upload for user {user_id}")

        # Get Address
        address = None
        if client_address and isinstance(client_address, str) and not is_raw_coordinate_str(client_address):
            address = client_address.strip()
        else:
            try:
                address = get_address_from_coords(latitude, longitude)
                if address and is_raw_coordinate_str(address):
                    address = None
            except Exception as e:
                logger.warning(f"[CHECKIN] Geocoding exception: {e}")
                address = None

        # Determine attendance type
        cursor.execute("SELECT 1 FROM compoff_requests WHERE user_id=%s AND work_date=%s AND status='Approved'",  (user_id, str(today)))
        is_compoff = cursor.fetchone()
        attendance_type = 'Comp-Off' if is_compoff else 'Regular'

        # Insert/Update DB
        if existing:
            if target_session == 1:
                cursor.execute("""
                    UPDATE attendance SET 
                    check_in_time=%s, check_in_latitude=%s, check_in_longitude=%s, 
                    check_in_address=%s, image_path_checkin=%s, attendance_type=%s
                    WHERE user_id=%s AND date=%s
                """,  (str(now), latitude, longitude, address, image_filename, attendance_type, user_id, str(today)))
            elif target_session == 2:
                cursor.execute("""
                    UPDATE attendance SET 
                    s2_check_in_time=%s, s2_check_in_latitude=%s, s2_check_in_longitude=%s, 
                    s2_check_in_address=%s, s2_image_path_checkin=%s
                    WHERE user_id=%s AND date=%s
                """,  (str(now), latitude, longitude, address, image_filename, user_id, str(today)))
            elif target_session == 3:
                cursor.execute("""
                    UPDATE attendance SET 
                    s3_check_in_time=%s, s3_check_in_latitude=%s, s3_check_in_longitude=%s, 
                    s3_check_in_address=%s, s3_image_path_checkin=%s
                    WHERE user_id=%s AND date=%s
                """,  (str(now), latitude, longitude, address, image_filename, user_id, str(today)))
        else:
            cursor.execute("""
                INSERT INTO attendance 
                (user_id, date, check_in_time, check_in_latitude, check_in_longitude, 
                 check_in_address, image_path_checkin, attendance_type)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,  (user_id, str(today), str(now), latitude, longitude, address, image_filename, attendance_type))
        
        conn.commit()
        
        # Build response message
        checkin_msg = 'Check-in Successful!'
        
        return jsonify({
            'status': 'success', 
            'success': True,
            'message': checkin_msg,
            'time': now.strftime('%H:%M:%S')
        }), 200

    except Exception as e:
        logger.error(f"[CHECKIN v2] System Error: {e}")
        import traceback
        # traceback logged above
        return jsonify({'status': 'error', 'message': f'System Error: {str(e)}'}), 200
    
    finally:
        if conn:
            conn.close()

@app.route('/checkout', methods=['POST'])
@csrf.exempt
@employee_required
def checkout():
    """Handle employee check-out with photo and location"""
    user_id = get_auth_user_id()
    now = datetime.now(ZoneInfo('Asia/Kolkata'))
    today = now.date()
    
    
    conn = None
    try:
        # Get database connection
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check if checked in
        cursor.execute(
            "SELECT * FROM attendance WHERE user_id = %s AND date = %s",
            (user_id, str(today))
        )
        existing = cursor.fetchone()
        
        if not existing or not existing.get('check_in_time'):
            return jsonify({
                'status': 'error',
                'message': 'Please check-in first!'
            }), 400
            
        user_role = get_auth_user_role()
        target_session = 1
        
        if user_role == 'parttime':
            if existing.get('check_in_time') and not existing.get('check_out_time'):
                target_session = 1
            elif existing.get('s2_check_in_time') and not existing.get('s2_check_out_time'):
                target_session = 2
            elif existing.get('s3_check_in_time') and not existing.get('s3_check_out_time'):
                target_session = 3
            else:
                return jsonify({'status': 'error', 'message': 'No active session to check out of.'}), 400
        else:
            if existing.get('check_out_time'):
                return jsonify({
                    'status': 'error',
                    'message': 'Already checked out today!'
                }), 400
        
        # Get request data - handle both JSON and form data
        if request.is_json:
            data = request.get_json() or {}
            image_data = data.get('image', '')
            raw_lat = data.get('latitude', 0)
            raw_lon = data.get('longitude', 0)
            client_address = data.get('address')
        else:
            image_data = request.form.get('image', '')
            raw_lat = request.form.get('latitude', 0)
            raw_lon = request.form.get('longitude', 0)
            client_address = request.form.get('address')
        
        try:
            latitude = float(raw_lat)
            longitude = float(raw_lon)
        except (ValueError, TypeError):
            return jsonify({
                'status': 'error',
                'message': 'Invalid location data'
            }), 400
        
        if latitude == 0 and longitude == 0:
            return jsonify({
                'status': 'error',
                'message': 'Location data missing. Please enable GPS.'
            }), 400
        
        
        
        # Upload photo to Cloudinary for checkout
        image_filename = None
        if CLOUDINARY_CONFIGURED:
            if not image_data:
                return jsonify({'status': 'error', 'message': 'Photo required before check-out. Please capture a photo.'}), 400
            photo_url, photo_public_id = upload_to_cloudinary(image_data, user_id)
            if photo_url:
                image_filename = photo_url
            else:
                logger.warning(f"[CHECKOUT] Photo upload failed for user {user_id}, allowing check-out without photo")
        else:
            logger.warning(f"[CHECKOUT] Cloudinary not configured, skipping photo upload for user {user_id}")
        
        # Get address with fallback
        address = None
        if client_address and isinstance(client_address, str) and not is_raw_coordinate_str(client_address):
            address = client_address.strip()
        else:
            try:
                address = get_address_from_coords(latitude, longitude)
                if address and is_raw_coordinate_str(address):
                    address = None
            except Exception as addr_e:
                logger.error(f"[CHECKOUT] Address geocoding error: {addr_e}")
                address = None
        
        # Update database
        if target_session == 1:
            cursor.execute("""
                UPDATE attendance SET 
                check_out_time = %s, check_out_latitude = %s, check_out_longitude = %s,
                check_out_address = %s, image_path_checkout = %s, duration_minutes = %s,
                status = 'completed'
                WHERE user_id = %s AND date = %s
            """, (str(now), latitude, longitude, address, image_filename, None, user_id, str(today)))
        elif target_session == 2:
            cursor.execute("""
                UPDATE attendance SET 
                s2_check_out_time = %s, s2_check_out_latitude = %s, s2_check_out_longitude = %s,
                s2_check_out_address = %s, s2_image_path_checkout = %s
                WHERE user_id = %s AND date = %s
            """, (str(now), latitude, longitude, address, image_filename, user_id, str(today)))
        elif target_session == 3:
            cursor.execute("""
                UPDATE attendance SET 
                s3_check_out_time = %s, s3_check_out_latitude = %s, s3_check_out_longitude = %s,
                s3_check_out_address = %s, s3_image_path_checkout = %s
                WHERE user_id = %s AND date = %s
            """, (str(now), latitude, longitude, address, image_filename, user_id, str(today)))
        
        conn.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Check-out successful!',
            'time': now.strftime('%H:%M:%S'),
            'address': address
        }), 200
        
    except Exception as e:
        import traceback
        # traceback logged above
        
        return jsonify({
            'status': 'error',
            'message': f'Check-out failed: {str(e)}'
        }), 500
        
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

@app.route('/view_attendance')
@employee_required
def view_attendance():
    user_id = session.get('user_id')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get attendance records
        cursor.execute("""
            SELECT * FROM attendance 
            WHERE user_id = %s 
            ORDER BY date DESC 
            LIMIT 30
        """,  (user_id,))
        attendance_records = cursor.fetchall()
        
        # Get monthly statistics for charts
        cursor.execute("""
            SELECT 
                TO_CHAR(date, 'YYYY-MM') as month,
                COUNT(*) as days_present
            FROM attendance 
            WHERE user_id = %s AND check_in_time IS NOT NULL
            GROUP BY TO_CHAR(date, 'YYYY-MM')
            ORDER BY month DESC
            LIMIT 6
        """,  (user_id,))
        monthly_stats = cursor.fetchall()
        
        # Get average check-in times
        cursor.execute("""
            SELECT 
                TO_CHAR(date, 'YYYY-MM') as month,
                AVG(EXTRACT(HOUR FROM check_in_time)::INTEGER) as avg_hour
            FROM attendance 
            WHERE user_id = %s AND check_in_time IS NOT NULL
            GROUP BY TO_CHAR(date, 'YYYY-MM')
            ORDER BY month DESC
            LIMIT 6
        """,  (user_id,))
        checkin_stats = cursor.fetchall()
        
        conn.close()
        
        # Calculate hours worked for each record
        for record in attendance_records:
            try:
                if record['check_in_time'] and record['check_out_time']:
                    checkin_str = str(record['check_in_time']).split('.')[0]
                    checkout_str = str(record['check_out_time']).split('.')[0]
                    checkin_dt = datetime.strptime(checkin_str, "%H:%M:%S")
                    checkout_dt = datetime.strptime(checkout_str, "%H:%M:%S")
                    time_diff = checkout_dt - checkin_dt
                    record['hours_worked'] = round(time_diff.total_seconds() / 3600, 1)
                    if record.get('duration_minutes') is None:
                        record['duration_minutes'] = int(time_diff.total_seconds() / 60)
                else:
                    record['hours_worked'] = None
                    if record.get('duration_minutes') is None:
                        record['duration_minutes'] = None
            except (ValueError, TypeError) as e:
                logger.error(f"Error calculating hours for record: {e}")
                record['hours_worked'] = None
                if record.get('duration_minutes') is None:
                    record['duration_minutes'] = None
        
        # Prepare chart data
        months = [stat['month'] for stat in monthly_stats] if monthly_stats else ['2025-08', '2025-07', '2025-06']
        attendance_counts = [stat['days_present'] for stat in monthly_stats] if monthly_stats else [5, 8, 6]
        avg_checkin_hours = [float(stat['avg_hour']) if stat['avg_hour'] else 9.0 for stat in checkin_stats] if checkin_stats else [9.2, 9.1, 9.3]
        
        chart_data = {
            'months': months,
            'attendance': attendance_counts,
            'avg_checkin_time': avg_checkin_hours
        }
        
        return jsonify({'success': True, 'data': {'records': mapped_records, 'total_hours': total_hours, 'total_days': total_days}})
    except Exception as e:
        logger.error(f"View attendance error: {e}")
        flash(f'Error: {str(e)}', 'error')
        return redirect(url_for('dashboard'))

# ====================== EMPLOYEE LEAVE ROUTES ======================
@app.route('/myleave')
@employee_required
def myleave():
    """Employee self-service leave page: balances + history."""
    user_id = session.get('user_id')
    try:
        conn = get_db_connection(); cursor = conn.cursor()
        # Fetch balances
        cursor.execute("""
            SELECT vacation_days_total, sick_days_total,
                   vacation_days_taken, sick_days_taken
            FROM users WHERE user_id=%s
        """,  (user_id,))
        balances = cursor.fetchone() or {}
        # Fetch history (latest 25)
        cursor.execute("""
            SELECT leave_request_id as leave_id, leave_type, start_date, end_date, reason, status, created_at, reviewed_by, review_date
            FROM leave_requests WHERE user_id=%s
            ORDER BY created_at DESC LIMIT 25
        """,  (user_id,))
        history = cursor.fetchall()
        conn.close()
        # Compute remaining
        if balances:
            if isinstance(balances, dict):
                vac_total = balances.get('vacation_days_total', 20) or 20
                if vac_total == 0: vac_total = 20
                sick_total = balances.get('sick_days_total', 12) or 12
                if sick_total == 0: sick_total = 12
                vac_taken = balances.get('vacation_days_taken', 0) or 0
                sick_taken = balances.get('sick_days_taken', 0) or 0
            else:
                # Tuple fallback
                vac_total = balances[0] or 20
                if vac_total == 0: vac_total = 20
                sick_total = balances[1] or 12
                if sick_total == 0: sick_total = 12
                vac_taken = balances[2] or 0
                sick_taken = balances[3] or 0
        else:
            vac_total = 20
            sick_total = 12
            vac_taken = sick_taken = 0
            
        vac_remaining = vac_total - vac_taken
        sick_remaining = sick_total - sick_taken

        # Status counters
        status_counts = {'Approved':0,'Rejected':0,'Pending':0}
        for r in history:
            if r['status'] in status_counts:
                status_counts[r['status']] += 1
        return jsonify({'success': True, 'data': leave_records})
    except Exception as e:
        logger.error(f"MyLeave error: {e}")
        import traceback
        # traceback logged above
        flash(f'Leave page error: {str(e)}','error')
        return redirect(url_for('dashboard'))

@app.route('/request_leave', methods=['POST'])
@employee_required
def request_leave():
    """Handle submission of a leave request with validation and balance checks."""
    user_id = session.get('user_id')
    
    # Handle JSON and form data
    is_json = request.is_json
    data = request.json if is_json else request.form
    
    # Map frontend types to backend types if necessary
    raw_type = data.get('leave_type', '')
    leave_type_map = {
        'full_day': 'Vacation',
        'half_day': 'Personal Day',
        'sick_leave': 'Sick Leave'
    }
    leave_type = leave_type_map.get(raw_type, raw_type)
    
    start_date_str = data.get('start_date')
    end_date_str = data.get('end_date')
    reason = (data.get('reason') or '').strip()
    leave_duration = data.get('leave_duration', 'full_day')
    half_day_session = data.get('half_day_session')

    def error_response(msg):
        if is_json:
            return jsonify({'success': False, 'message': msg}), 400
        flash(msg, 'error')
        return redirect(url_for('myleave'))
        
    def success_response(msg):
        if is_json:
            return jsonify({'success': True, 'message': msg}), 200
        flash(msg, 'success')
        return redirect(url_for('myleave'))

    # Basic presence validation
    if not leave_type or not start_date_str or not end_date_str or not reason:
        return error_response('All fields are required.')
        
    try:
        start_dt = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_dt = datetime.strptime(end_date_str, '%Y-%m-%d').date()
    except ValueError:
        return error_response('Invalid date format.')

    if end_dt < start_dt:
        return error_response('End date cannot be before start date.')

    # Duration (inclusive days)
    if leave_duration == 'half_day':
        days_requested = 0.5
    else:
        days_requested = (end_dt - start_dt).days + 1
        
    if days_requested <= 0:
        return error_response('Invalid date range.')

    # Only allow current year for simplicity (optional business rule)
    if start_dt.year != end_dt.year:
        return error_response('Cross-year leave not supported in this version. Submit separate requests.')

    allowed_types = {'Vacation': 'vacation', 'Sick Leave': 'sick', 'Personal Day': 'vacation'}
    if leave_type not in allowed_types:
        return error_response('Invalid leave type.')

    try:
        conn = get_db_connection(); cursor = conn.cursor()

        # Use dynamic leave balance
        balance = get_leave_balance(cursor, user_id)
        available = balance['available']
        accrued = balance['accrued']
        taken = balance['taken']

        # Overlap check: existing approved or pending requests (simple date range overlap)
        cursor.execute("""
            SELECT COUNT(*) AS cnt FROM leave_requests
            WHERE user_id=%s AND status IN ('Pending', 'pending', 'Approved', 'approved')
              AND NOT (end_date < %s OR start_date > %s)
        """,  (user_id, start_dt, end_dt))
        overlap = cursor.fetchone()['cnt']
        if overlap:
            conn.close()
            return error_response('You already have a pending/approved leave overlapping these dates.')

        # Insert request
        cursor2 = conn.cursor()
        cursor2.execute("""
            INSERT INTO leave_requests (user_id, leave_type, start_date, end_date, reason, leave_duration, half_day_session)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (user_id, leave_type, start_dt, end_dt, reason, leave_duration, half_day_session))
        conn.commit()

        # Build response with balance info
        new_remaining = max(0, available - days_requested)
        if days_requested > available:
            msg = f'Leave request submitted for {days_requested} day(s). Warning: You have only {available} leave(s) available. Extra {days_requested - available} day(s) may result in salary deduction.'
        else:
            msg = f'Leave request submitted for {days_requested} day(s). Remaining leave balance: {new_remaining} day(s).'

        conn.close()
        return success_response(msg)
    except Exception as e:
        logger.error(f"Request leave error: {e}")
        if is_json:
            return jsonify({'success': False, 'message': 'Failed to submit leave request.'}), 500
        flash('Failed to submit leave request.', 'error')
        return redirect(url_for('myleave'))

@app.route('/myleave/export')
@employee_required
def myleave_export():
    """Export full leave history as CSV."""
    import csv, io
    user_id = session.get('user_id')
    try:
        conn = get_db_connection(); cursor = conn.cursor()
        cursor.execute("""
            SELECT leave_request_id as leave_id, leave_type, start_date, end_date, reason, status, created_at as request_date, reviewed_by, review_date
            FROM leave_requests WHERE user_id=%s ORDER BY created_at DESC
        """,  (user_id,))
        rows = cursor.fetchall(); conn.close()
        output = io.StringIO(); writer = csv.writer(output)
        writer.writerow(['leave_id','leave_type','start_date','end_date','days','status','reason','request_date','reviewed_by','review_date'])
        for r in rows:
            days = (r['end_date'] - r['start_date']).days + 1 if r['start_date'] and r['end_date'] else ''
            writer.writerow([r['leave_id'], r['leave_type'], r['start_date'], r['end_date'], days, r['status'], r['reason'], r['request_date'], r['reviewed_by'], r['review_date']])
        from flask import make_response
        resp = make_response(output.getvalue())
        resp.headers['Content-Type'] = 'text/csv'
        resp.headers['Content-Disposition'] = f'attachment; filename=leave_history_{user_id}.csv'
        return resp
    except Exception as e:
        logger.error(f"Leave export error: {e}")
        flash('Export failed','error')
        return redirect(url_for('myleave'))

# ====================== ADMIN LEAVE ROUTES ======================
@app.route('/api/admin/leave-requests', methods=['GET'])
@admin_required
def get_leave_requests():
    """Get pending leave requests"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT lr.leave_request_id, lr.user_id, u.employee_name, u.username, lr.leave_type,
                   lr.start_date, lr.end_date, lr.reason, lr.status, lr.created_at as request_date,
                   lr.leave_duration, lr.half_day_session
            FROM leave_requests lr
            JOIN users u ON lr.user_id = u.user_id
            ORDER BY lr.created_at DESC
            LIMIT 100
        """)
        pending = cursor.fetchall()
        
        cursor.execute("SELECT COUNT(*) AS total_pending FROM leave_requests WHERE status IN ('Pending', 'pending')")
        stats = cursor.fetchone()
        conn.close()
        
        pending_list = [dict(req) if isinstance(req, dict) else {
            'leave_id': req[0],
            'user_id': req[1],
            'employee_name': req[2],
            'username': req[3],
            'leave_type': req[4],
            'start_date': req[5],
            'end_date': req[6],
            'reason': req[7],
            'status': req[8],
            'request_date': req[9],
            'leave_duration': req[10],
            'half_day_session': req[11]
        } for req in pending]
        
        return jsonify({
            'success': True,
            'data': {
                'pending_requests': pending_list,
                'stats': {'total_pending': stats[0] if isinstance(stats, tuple) else stats.get('total_pending', 0)}
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get leave requests error: {e}")
        return jsonify({'success': False, 'message': f'Error loading leave requests: {str(e)}'}), 500

@app.route('/api/admin/leave-requests/<int:leave_id>', methods=['POST'])
@admin_required
def review_leave_request(leave_id):
    """Approve or reject a leave request"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        decision = data.get('decision')  # 'Approve' or 'Reject'
        if decision:
            decision = decision.strip().lower()
            if 'approve' in decision:
                decision = 'Approve'
            elif 'reject' in decision:
                decision = 'Reject'
                
        if decision not in ('Approve', 'Reject'):
            return jsonify({'success': False, 'message': 'Invalid decision.'}), 400
        
        admin_id = session.get('user_id')
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM leave_requests WHERE leave_request_id = %s", (leave_id,))
        req = cursor.fetchone()
        
        if not req:
            conn.close()
            return jsonify({'success': False, 'message': 'Leave request not found.'}), 404
        
        req_status = req['status'] if isinstance(req, dict) else req[6]
        if req_status not in ('Pending', 'pending'):
            conn.close()
            return jsonify({'success': False, 'message': 'Request already processed.'}), 400
        
        # Calculate days
        start_date = req['start_date'] if isinstance(req, dict) else req[3]
        end_date = req['end_date'] if isinstance(req, dict) else req[4]
        leave_type = req['leave_type'] if isinstance(req, dict) else req[2]
        user_id = req['user_id'] if isinstance(req, dict) else req[1]
        
        from datetime import datetime
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        
        days = (end_date - start_date).days + 1
        
        cursor2 = conn.cursor()
        if decision == 'Approve':
            cursor2.execute("""
                UPDATE leave_requests SET status='Approved', reviewed_by=%s, review_date=CURRENT_TIMESTAMP
                WHERE leave_request_id=%s
            """, (admin_id, leave_id))
            
            # Update user balances (increment taken)
            if leave_type in ('Vacation', 'Personal Day'):
                cursor2.execute("""
                    UPDATE users SET vacation_days_taken = vacation_days_taken + %s
                    WHERE user_id=%s
                """, (days, user_id))
            elif leave_type == 'Sick Leave':
                cursor2.execute("""
                    UPDATE users SET sick_days_taken = sick_days_taken + %s
                    WHERE user_id=%s
                """, (days, user_id))
            
            message = f'Leave request #{leave_id} approved for {days} day(s).'
        else:
            cursor2.execute("""
                UPDATE leave_requests SET status='Rejected', reviewed_by=%s, review_date=CURRENT_TIMESTAMP
                WHERE leave_request_id=%s
            """, (admin_id, leave_id))
            message = f'Leave request #{leave_id} rejected.'
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': message}), 200
        
    except Exception as e:
        logger.error(f"Review leave request error: {e}")
        return jsonify({'success': False, 'message': f'Error processing leave request: {str(e)}'}), 500

@app.route('/api/employee/holidays', methods=['GET'])
@employee_required
def get_employee_holidays():
    """Get holidays for the year for employees"""
    try:
        year = int(request.args.get('year', date.today().year))
        start_date = date(year, 1, 1)
        end_date = date(year, 12, 31)

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM holidays 
            WHERE holiday_date BETWEEN %s AND %s 
            ORDER BY holiday_date
        """, (start_date, end_date))
        holidays = cursor.fetchall()
        conn.close()

        holidays_list = [dict(h) if isinstance(h, dict) else {
            'holiday_id': h[0],
            'holiday_date': h[1],
            'holiday_name': h[2]
        } for h in holidays]

        return jsonify({'success': True, 'data': {'holidays': holidays_list, 'year': year}}), 200
    except Exception as e:
        logger.error(f"Get employee holidays error: {e}")
        return jsonify({'success': False, 'message': f'Error loading holidays: {str(e)}'}), 500

@app.route('/api/admin/holidays', methods=['GET'])
@admin_required
def get_holidays():
    """Get holidays for the year"""
    try:
        year = int(request.args.get('year', date.today().year))
        start = date(year, 1, 1)
        end = date(year, 12, 31)
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM holidays 
            WHERE holiday_date BETWEEN %s AND %s 
            ORDER BY holiday_date
        """, (start, end))
        holidays = cursor.fetchall()
        conn.close()
        
        holidays_list = [dict(h) if isinstance(h, dict) else {
            'holiday_id': h[0],
            'holiday_date': h[1],
            'holiday_name': h[2]
        } for h in holidays]
        
        return jsonify({'success': True, 'data': {'holidays': holidays_list, 'year': year}}), 200
        
    except Exception as e:
        logger.error(f"Get holidays error: {e}")
        return jsonify({'success': False, 'message': f'Error loading holidays: {str(e)}'}), 500

@app.route('/api/admin/holidays', methods=['POST'])
@admin_required
def create_holiday():
    """Add new holiday"""
    try:
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        date_str = data.get('holiday_date', '')
        name = data.get('holiday_name', '').strip()
        
        if not date_str or not name:
            return jsonify({'success': False, 'message': 'Holiday date and name required'}), 400
        
        try:
            hdate = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid holiday date format. Use YYYY-MM-DD'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO holidays (holiday_date, holiday_name) 
            VALUES (%s, %s)
        """, (hdate, name))
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Holiday saved'}), 201
        
    except Exception as e:
        logger.error(f"Create holiday error: {e}")
        return jsonify({'success': False, 'message': f'Error saving holiday: {str(e)}'}), 500

@app.route('/api/admin/holidays/<int:holiday_id>', methods=['DELETE'])
@admin_required
def delete_holiday(holiday_id):
    """Delete a holiday"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("DELETE FROM holidays WHERE holiday_id = %s", (holiday_id,))
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Holiday deleted'}), 200
        
    except Exception as e:
        logger.error(f"Delete holiday error: {e}")
        return jsonify({'success': False, 'message': f'Error deleting holiday: {str(e)}'}), 500

@app.route('/admin/employee_attendance_data/<user_id>')
@admin_required
def employee_attendance_data(user_id):
    start_date_str = request.args.get('start_date')
    end_date_str = request.args.get('end_date')
    try:
        today = date.today()
        if not start_date_str:
            start_date = today.replace(day=1)
        else:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        if not end_date_str:
            # last day of current month
            next_month = (start_date.replace(day=28) + timedelta(days=4)).replace(day=1)
            end_date = next_month - timedelta(days=1)
        else:
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        if end_date < start_date:
            return jsonify({'error':'Invalid range'}), 400
        conn = get_db_connection(); cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = %s AND role IN ('employee', 'parttime')",  (user_id,))
        if not cursor.fetchone():
            conn.close(); return jsonify({'error':'User not found'}), 404
        # Attendance rows (include type)
        cursor.execute("""
            SELECT date, attendance_type
            FROM attendance
            WHERE user_id=%s AND date BETWEEN %s AND %s AND check_in_time IS NOT NULL
        """,  (user_id, start_date, end_date))
        att_rows = cursor.fetchall()
        # Approved leave days with type
        cursor.execute("""
            SELECT leave_type, start_date, end_date FROM leave_requests
            WHERE user_id=%s AND status='Approved' AND NOT (end_date < %s OR start_date > %s)
        """,  (user_id, start_date, end_date))
        leave_rows = cursor.fetchall()
        conn.close()
        present_dates = {}
        for r in att_rows:
            if r['attendance_type'] == 'Comp-Off':
                present_dates[r['date']] = 'comp_off'
            else:
                present_dates[r['date']] = 'present'
        leave_map = {}
        for lr in leave_rows:
            cur = max(lr['start_date'], start_date)
            last = min(lr['end_date'], end_date)
            while cur <= last:
                if cur not in present_dates:  # do not override worked days
                    leave_map[cur] = lr['leave_type']
                cur += timedelta(days=1)
        data = []
        for d, st in sorted(present_dates.items()):
            if st == 'comp_off':
                data.append({'date': d.strftime('%Y-%m-%d'), 'status': 'comp_off'})
            else:
                data.append({'date': d.strftime('%Y-%m-%d'), 'status': 'present'})
        for d, ltype in sorted(leave_map.items()):
            data.append({'date': d.strftime('%Y-%m-%d'), 'status': 'on_leave', 'leave_type': ltype})
        return jsonify(data)
    except Exception as e:
        logger.error(f"Attendance data API error: {e}")
        return jsonify({'error':'Server error'}), 500

# ====================== ERROR HANDLERS ======================

@app.errorhandler(404)
def not_found(error):
    return jsonify({'success': False, 'message': 'Not found'}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.errorhandler(429)
def ratelimit_handler(e):
    return jsonify({'success': False, 'message': 'Too many requests. Please try again later.'}), 429


# ====================== COMP-OFF / HOLIDAY HELPERS ======================

def is_sunday(d: date) -> bool:
    return d.weekday() == 6  # Monday=0 .. Sunday=6


def get_holidays_between(cursor, start_d: date, end_d: date):
    """Return set of holiday dates between range inclusive."""
    cursor.execute("SELECT holiday_date FROM holidays WHERE holiday_date BETWEEN %s AND %s",  (start_d, end_d))
    return {row['holiday_date'] for row in cursor.fetchall()}


def is_holiday(cursor, d: date) -> bool:
    cursor.execute("SELECT 1 FROM holidays WHERE holiday_date = %s",  (d,))
    return cursor.fetchone() is not None


def is_non_working_day(cursor, d: date) -> bool:
    """Company non-working day definition: Sunday OR defined holiday."""
    return is_sunday(d) or is_holiday(cursor, d)


def get_upcoming_non_working_days(cursor, days_ahead: int = 45):
    """Compute list of upcoming non-working days (next N days) including today.
    Only include days that do not already have an approved / pending comp-off request for the current user (filtered later).
    Returns list[date]."""
    today = date.today()
    end = today + timedelta(days=days_ahead)
    holidays = get_holidays_between(cursor, today, end)
    results = []
    cur = today
    while cur <= end:
        if cur.weekday() == 6 or cur in holidays:  # Sunday or known holiday
            results.append(cur)
        cur += timedelta(days=1)
    return results

# ====================== COMP-OFF ROUTES (Employee) ======================

@app.route('/request_compoff', methods=['GET', 'POST'])
@employee_required
def request_compoff():
    """Employee requests permission to work on an upcoming non-working day (Sunday/holiday).
    POST: validate date is future non-working day and not already requested/approved; insert pending request.
    GET: list valid upcoming non-working days and recent request history."""
    user_id = session.get('user_id')
    try:
        conn = get_db_connection(); cursor = conn.cursor()
        if request.method == 'POST':
            date_str = request.form.get('work_date')
            reason = (request.form.get('reason') or '').strip()
            if not date_str or not reason:
                flash('Date and reason required','error'); conn.close(); return redirect(url_for('request_compoff'))
            try:
                work_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                flash('Invalid date format','error'); conn.close(); return redirect(url_for('request_compoff'))
            today = date.today()
            if work_date < today:
                flash('Date must be in the future or today','error'); conn.close(); return redirect(url_for('request_compoff'))
            # Must be non-working day
            if not is_non_working_day(cursor, work_date):
                flash('Selected date is not a company non-working day','error'); conn.close(); return redirect(url_for('request_compoff'))
            # No duplicate pending/approved
            cursor.execute("""
                SELECT 1 FROM compoff_requests
                WHERE user_id=%s AND work_date=%s AND status IN ('Pending', 'pending', 'Approved', 'approved')
            """,  (user_id, work_date))
            if cursor.fetchone():
                flash('You already have a pending/approved request for this date','info'); conn.close(); return redirect(url_for('request_compoff'))
            cursor2 = conn.cursor()
            cursor2.execute("""
                INSERT INTO compoff_requests (user_id, work_date, reason)
                VALUES (%s,%s,%s)
            """, (user_id, work_date, reason))
            conn.commit(); conn.close(); flash('Comp-off request submitted','success'); return redirect(url_for('request_compoff'))
        # GET flow
        # Compute upcoming valid non-working days
        upcoming = get_upcoming_non_working_days(cursor, 60)
        # Filter out those with existing pending/approved requests
        if upcoming:
            cursor.execute("""
                SELECT work_date, status FROM compoff_requests
                WHERE user_id=%s AND work_date BETWEEN %s AND %s
            """,  (user_id, min(upcoming), max(upcoming)))
            existing = {row['work_date'] for row in cursor.fetchall()}
            valid_dates = [d for d in upcoming if d not in existing]
        else:
            valid_dates = []
        # Recent history (latest 15)
        cursor.execute("""
            SELECT request_id, work_date, status, reason, request_date, review_date
            FROM compoff_requests
            WHERE user_id=%s
            ORDER BY request_date DESC
            LIMIT 15
        """,  (user_id,))
        history = cursor.fetchall(); conn.close()
        return jsonify({'success': True, 'data': {'valid_dates': valid_dates, 'history': history}})
    except Exception as e:
        logger.error(f"Request comp-off error: {e}")
        import traceback
        # traceback logged above
        flash(f'Comp-off page error: {str(e)}','error')
        return redirect(url_for('dashboard'))

# ====================== COMP-OFF ROUTES (Admin) ======================

@app.route('/admin/compoff_requests')
@admin_required
def admin_compoff_requests():
    try:
        conn = get_db_connection(); cursor = conn.cursor()
        # Pending list
        cursor.execute("""
            SELECT cr.request_id, cr.user_id, u.employee_name, u.username, cr.work_date, cr.reason, cr.status, cr.request_date
            FROM compoff_requests cr
            JOIN users u ON cr.user_id = u.user_id
            WHERE cr.status IN ('Pending', 'pending')
            ORDER BY cr.request_date ASC
        """)
        pending = cursor.fetchall()
        # Recent decisions (last 10 approved/rejected)
        cursor.execute("""
            SELECT cr.request_id, u.employee_name, cr.work_date, cr.status, cr.review_date
            FROM compoff_requests cr
            JOIN users u ON cr.user_id = u.user_id
            WHERE cr.status IN ('Approved','Rejected')
            ORDER BY cr.review_date DESC
            LIMIT 10
        """)
        recent = cursor.fetchall()
        # Counts
        cursor.execute("SELECT COUNT(*) AS pending_count FROM compoff_requests WHERE status IN ('Pending', 'pending')")
        counts = cursor.fetchone() or {'pending_count':0}
        conn.close()
        return jsonify({'success': True, 'data': {'pending': pending, 'recent': recent, 'counts': counts}})
    except Exception as e:
        logger.error(f"Admin comp-off list error: {e}")
        flash('Failed to load comp-off requests','error')
        return redirect(url_for('admin_dashboard'))

@app.route('/admin/review_compoff/<int:request_id>', methods=['POST'])
@admin_required
def review_compoff(request_id):
    decision = request.form.get('decision')  # Approve / Reject
    if decision:
        decision = decision.strip().lower()
        if 'approve' in decision:
            decision = 'Approve'
        elif 'reject' in decision:
            decision = 'Reject'
            
    if decision not in ('Approve','Reject'):
        flash('Invalid decision','error'); return redirect(url_for('admin_compoff_requests'))
    admin_id = session.get('user_id')
    try:
        conn = get_db_connection(); cursor = conn.cursor()
        cursor.execute("SELECT * FROM compoff_requests WHERE request_id = %s",  (request_id,))
        req = cursor.fetchone()
        if not req:
            conn.close(); flash('Request not found','error'); return redirect(url_for('admin_compoff_requests'))
        
        req_status = req['status'] if isinstance(req, dict) else req[5]
        if req_status not in ('Pending', 'pending'):
            conn.close(); flash('Already reviewed','info'); return redirect(url_for('admin_compoff_requests'))
        cursor2 = conn.cursor()
        if decision == 'Approve':
            cursor2.execute("""
                UPDATE compoff_requests
                SET status='Approved', reviewed_by=%s, review_date=CURRENT_TIMESTAMP
                WHERE request_id=%s
            """, (admin_id, request_id))
            flash(f'Comp-off request #{request_id} approved','success')
        else:
            cursor2.execute("""
                UPDATE compoff_requests
                SET status='Rejected', reviewed_by=%s, review_date=CURRENT_TIMESTAMP
                WHERE request_id=%s
            """, (admin_id, request_id))
            flash(f'Comp-off request #{request_id} rejected','info')
        conn.commit(); conn.close()
        return redirect(url_for('admin_compoff_requests'))
    except Exception as e:
        logger.error(f"Review comp-off error: {e}")
        flash('Error processing comp-off request','error')
        return redirect(url_for('admin_compoff_requests'))

@app.route('/admin/credit_compoff/<int:attendance_id>', methods=['POST'])
@admin_required
def credit_compoff(attendance_id):
    """Admin credits a worked comp-off day: mark attendance row credited and increment employee balance once."""
    try:
        conn = get_db_connection(); cursor = conn.cursor()
        # Get attendance record, ensure type comp-off and not credited
        cursor.execute("""
            SELECT a.attendance_id, a.user_id, a.date, a.attendance_type, a.compoff_credited,
                   a.check_in_time, a.check_out_time
            FROM attendance a
            WHERE a.attendance_id=%s
        """,  (attendance_id,))
        att = cursor.fetchone()
        if not att:
            conn.close(); flash('Attendance record not found','error'); return redirect(request.referrer or url_for('admin_dashboard'))
        att_type = att['attendance_type'] if isinstance(att, dict) else att[3]
        credited = att['compoff_credited'] if isinstance(att, dict) else att[4]
        check_in = att['check_in_time'] if isinstance(att, dict) else att[5]
        check_out = att['check_out_time'] if isinstance(att, dict) else att[6]
        user_id = att['user_id'] if isinstance(att, dict) else att[1]

        if att_type != 'Comp-Off':
            conn.close(); flash('Not a Comp-Off attendance day','error'); return redirect(request.referrer or url_for('admin_dashboard'))
        if credited:
            conn.close(); flash('Already credited','info'); return redirect(request.referrer or url_for('admin_dashboard'))
        # Require checkout completed (worked day)
        if not check_in or not check_out:
            conn.close(); flash('Incomplete attendance cannot be credited','error'); return redirect(request.referrer or url_for('admin_dashboard'))
        cursor2 = conn.cursor()
        cursor2.execute("UPDATE attendance SET compoff_credited=1 WHERE attendance_id=%s", (attendance_id,))
        cursor2.execute("UPDATE users SET compoff_balance = compoff_balance + 1 WHERE user_id=%s", (user_id,))
        conn.commit(); conn.close(); flash('Comp-off day credited','success')
        return redirect(request.referrer or url_for('admin_dashboard'))
    except Exception as e:
        logger.error(f"Credit comp-off error: {e}")
        flash('Failed to credit comp-off','error')
        return redirect(request.referrer or url_for('admin_dashboard'))

@app.route('/admin/compoff_report')
@admin_required
def admin_compoff_report():
    """Admin page showing detailed comp-off report table (history of all requests)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Fetch ALL requests joined with user names
        cursor.execute("""
            SELECT r.request_id, r.user_id, r.request_date, r.reason, r.status, r.reviewed_by, r.review_date, r.created_at, r.work_date, u.employee_name as employee_name 
            FROM compoff_requests r 
            JOIN users u ON r.user_id = u.user_id 
            ORDER BY r.created_at DESC
        """)
        requests = cursor.fetchall()
        
        report_data = []
        for req in requests:
            # Determine lifecycle status
            lifecycle_status = req['status']
            badge_class = 'secondary'
            
            # Formatting dates (handle both string and datetime objects)
            try:
                formatted_work_date = req['work_date'] if isinstance(req['work_date'], str) else req['work_date'].strftime('%Y-%m-%d') if req['work_date'] else '-'
            except (AttributeError, TypeError):
                formatted_work_date = '-'
            
            try:
                formatted_review_date = req['review_date'] if isinstance(req['review_date'], str) else req['review_date'].strftime('%Y-%m-%d %H:%M') if req['review_date'] else '-'
            except (AttributeError, TypeError):
                formatted_review_date = '-'
            
            if req['status'] == 'Pending':
                badge_class = 'warning'
                lifecycle_status = 'Pending Approval'
            elif req['status'] == 'Rejected':
                badge_class = 'danger'
                lifecycle_status = 'Rejected'
            elif req['status'] == 'Approved':
                lifecycle_status = 'Approved (Pending Work)'
                badge_class = 'info'
                
                # Check if work was done for this approved date
                cursor.execute("""
                    SELECT attendance_id, compoff_credited, check_in_time, check_out_time 
                    FROM attendance 
                    WHERE user_id = %s AND date = %s AND attendance_type = 'Comp-Off'
                """,  (req['user_id'], req['work_date']))
                att = cursor.fetchone()
                
                if att:
                    if att['compoff_credited']:
                        lifecycle_status = 'Credited to Balance'
                        badge_class = 'success'
                    elif att['check_in_time'] and att['check_out_time']:
                        lifecycle_status = 'Work Done (Pending Credit)'
                        badge_class = 'primary'
                    elif att['check_in_time']:
                        lifecycle_status = 'Work In Progress'
                        badge_class = 'primary'

            report_data.append({
                'id': req['request_id'],
                'employee': req['employee_name'],
                'date': formatted_work_date,
                'reason': req['reason'],
                'status': req['status'],
                'lifecycle_status': lifecycle_status,
                'badge_class': badge_class,
                'reviewed': formatted_review_date
            })
        
        conn.close()
        
        return jsonify({'success': True, 'data': report_data})
                             
    except Exception as e:
        logger.error(f"Comp-off report error: {e}")
        flash('Failed to load comp-off report', 'error')
        return redirect(url_for('admin_dashboard'))

@app.route('/admin/compoff_history/<user_id>')
@admin_required
def admin_compoff_history(user_id):
    """API endpoint returning JSON history of comp-off days earned by specific employee"""
    user_id = user_id.strip() # Clean input
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # We need to show:
        # 1. Approved requests that haven't been worked yet (Incomplete)
        # 2. Worked days (Completed/Credited or Pending Credit)
        
        history = []
        
        # 1. Get ALL requests (Pending, Approved, Rejected)
        cursor.execute("""
            SELECT request_id, request_date, reason, status, review_date, reviewed_by, work_date
            FROM compoff_requests 
            WHERE user_id = %s 
            ORDER BY request_date DESC
        """,  (user_id,))
        requests = cursor.fetchall()
        
        for req in requests:
            # Check for attendance ONLY if Approved
            att = None
            if req['status'] == 'Approved':
                cursor.execute("""
                    SELECT attendance_id, check_in_time, check_out_time, compoff_credited, check_in_address, check_out_address
                    FROM attendance
                    WHERE user_id = %s AND date = %s AND attendance_type = 'Comp-Off'
                """,  (user_id, req['work_date']))
                att = cursor.fetchone()
            
            # Handle both string and datetime for work_date
            date_str = req['work_date'] if isinstance(req['work_date'], str) else req['work_date'].strftime('%Y-%m-%d') if req['work_date'] else 'N/A'
            date_formatted = req['work_date'] if isinstance(req['work_date'], str) else req['work_date'].strftime('%B %d, %Y') if req['work_date'] else 'N/A'
            
            entry = {
                'date': date_str,
                'date_formatted': date_formatted,
                'reason': req['reason'] or 'No reason provided',
                'check_in_time': 'N/A',
                'check_out_time': 'N/A',
                'check_in_address': 'N/A',
                'check_out_address': 'N/A',
                'credited': False,
                'request_status': req['status'],
                'status': req['status'], # Default status is the request status
                'badge_class': 'secondary'
            }

            if req['status'] == 'Pending':
                entry['badge_class'] = 'warning'
                entry['status'] = 'Request Pending'
            elif req['status'] == 'Rejected':
                entry['badge_class'] = 'danger'
                entry['status'] = 'Request Rejected'
            elif req['status'] == 'Approved':
                entry['badge_class'] = 'info'
                entry['status'] = 'Approved (Pending Work)'
                
                if att:
                    entry['check_in_time'] = str(att['check_in_time']) if att['check_in_time'] else 'N/A'
                    entry['check_out_time'] = str(att['check_out_time']) if att['check_out_time'] else 'N/A'
                    entry['check_in_address'] = att['check_in_address'] or 'N/A'
                    entry['check_out_address'] = att['check_out_address'] or 'N/A'
                    entry['credited'] = bool(att['compoff_credited'])
                    
                    if att['compoff_credited']:
                        entry['status'] = 'Added to Leave Balance'
                        entry['badge_class'] = 'success'
                    elif att['check_in_time'] and att['check_out_time']:
                       entry['status'] = 'Work Completed (Pending Credit)'
                       entry['badge_class'] = 'primary'
                    elif att['check_in_time']:
                        entry['status'] = 'Work In Progress'
                        entry['badge_class'] = 'primary'
            
            history.append(entry)
            
        conn.close()
        return jsonify(history)
        
    except Exception as e:
        logger.error(f"Comp-off history API error: {e}")
        return jsonify({'error': 'Failed to fetch history'}), 500


# ====================== RUN APPLICATION ======================


def init_db_leave_balances():
    """Self-healing function to initialize default leave balances for existing users"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 1. Update existing users with 0 or NULL leave balances to have 20 vacation and 12 sick days
        cursor.execute("""
            UPDATE users 
            SET vacation_days_total = 20, sick_days_total = 12 
            WHERE role IN ('employee', 'parttime') AND (vacation_days_total = 0 OR vacation_days_total IS NULL)
        """)
        updated_count = cursor.rowcount
        if updated_count > 0:
            conn.commit()
        
        conn.close()
    except Exception as e:
        pass  # placeholder
# Run self-healing check on startup (runs under Gunicorn and development server)
init_db_leave_balances()


def init_work_time_columns():
    """Auto-add work_from_time and work_to_time columns if they don't exist"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            ALTER TABLE users ADD COLUMN IF NOT EXISTS work_from_time TIME DEFAULT '09:00:00';
            ALTER TABLE users ADD COLUMN IF NOT EXISTS work_to_time TIME DEFAULT '18:00:00';
        """)
        conn.commit()
        conn.close()
        logger.info("[INIT] work_from_time and work_to_time columns ensured")
    except Exception as e:
        logger.error(f"[INIT] work time columns error: {e}")

init_work_time_columns()

# ✅ 3-Month Cyclic Cleanup: Delete old attendance records + Cloudinary images
def cleanup_old_data():
    """Background job to delete attendance records and Cloudinary images older than 90 days"""
    import time as time_module
    time_module.sleep(60)  # Wait 60 seconds after startup before running cleanup
    
    logger.info("[CLEANUP] Starting 3-month cyclic cleanup...")
    conn = None
    deleted_images = 0
    deleted_records = 0
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Step 1: Find old records with Cloudinary images
        cursor.execute("""
            SELECT attendance_id, image_path_checkin, image_path_checkout 
            FROM attendance 
            WHERE date < (CURRENT_DATE - INTERVAL '90 days')
            AND (image_path_checkin IS NOT NULL OR image_path_checkout IS NOT NULL)
        """)
        old_image_records = cursor.fetchall()
        
        # Step 2: Delete images from Cloudinary
        for record in old_image_records:
            if isinstance(record, dict):
                checkin_img = record.get('image_path_checkin')
                checkout_img = record.get('image_path_checkout')
            else:
                checkin_img = record[1]
                checkout_img = record[2]
            
            for img_url in [checkin_img, checkout_img]:
                if img_url and 'cloudinary' in str(img_url).lower():
                    try:
                        # Extract public_id from Cloudinary URL
                        # URL format: https://res.cloudinary.com/cloud/image/upload/v123/folder/public_id.jpg
                        parts = img_url.split('/upload/')
                        if len(parts) > 1:
                            public_id_with_ext = parts[1]
                            # Remove version prefix (v123456/)
                            if public_id_with_ext.startswith('v'):
                                public_id_with_ext = '/'.join(public_id_with_ext.split('/')[1:])
                            # Remove file extension
                            public_id = public_id_with_ext.rsplit('.', 1)[0]
                            if CLOUDINARY_CONFIGURED:
                                cloudinary.uploader.destroy(public_id, resource_type="image")
                                deleted_images += 1
                                logger.info(f"[CLEANUP] Deleted Cloudinary image: {public_id}")
                    except Exception as img_err:
                        logger.warning(f"[CLEANUP] Failed to delete Cloudinary image: {img_err}")
            
            time_module.sleep(0.5)  # Rate limit Cloudinary API calls
        
        # Step 3: Delete old attendance records from database
        cursor.execute("""
            DELETE FROM attendance 
            WHERE date < (CURRENT_DATE - INTERVAL '90 days')
        """)
        deleted_records = cursor.rowcount
        conn.commit()
        
        logger.info(f"[CLEANUP] Completed: {deleted_records} old attendance records deleted, {deleted_images} Cloudinary images removed")
        
    except Exception as e:
        logger.error(f"[CLEANUP] Error during cleanup: {e}")
        if conn:
            try:
                conn.rollback()
            except:
                pass
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass

# Start cleanup job in background thread on server startup
cleanup_thread = threading.Thread(target=cleanup_old_data, daemon=True)
cleanup_thread.start()
logger.info("[INIT] 3-month cleanup background job scheduled")

if __name__ == '__main__':
    
    # Force auto-reload for development ease
    debug_mode = os.getenv('FLASK_ENV') != 'production'
    app.run(debug=debug_mode, host='0.0.0.0', port=5000)