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
CORS(app, supports_credentials=True, resources={r"/*": {"origins": [frontend_url, "http://localhost:3000", "http://localhost:5000", "https://cgs-attendance-system.vercel.app"]}})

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
    
    # Get frontend URL from environment variable (set in Render dashboard)
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
    
    # Allowed origins list
    allowed_origins = [
        frontend_url,
        'http://localhost:8000',
        'http://localhost:3000',
        'http://localhost:5000'
    ]
    
    # PRODUCTION MODE: Use explicit Vercel production origin
    is_production = os.getenv('FLASK_ENV') == 'production'
    
    if is_production:
        # In production, accept only configured frontend URL and the specific Vercel domain
        allowed_prod_origins = [frontend_url, 'https://cgs-attendance-system.vercel.app']
        if origin in allowed_prod_origins:
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Credentials'] = 'true'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type, X-CSRFToken, X-Requested-With, Accept, Authorization'
        elif origin:
            pass  # Rejected CORS origin in production
    else:
        # Development mode - be more permissive
        if origin in allowed_origins or origin == 'https://cgs-attendance-system.vercel.app':
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Credentials'] = 'true'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, PATCH'
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type, X-CSRFToken, X-Requested-With, Accept, Authorization'
    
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

# ✅ Admin login required decorator
def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'role' not in session or session.get('role') != 'admin':
            # Log the failed auth attempt for debugging
            # Return JSON for API clients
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

        if 'role' not in session or session.get('role') not in ('employee', 'admin'):
            # Log the failed auth attempt for debugging
            # Return JSON for API clients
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
        if 'user_id' not in session:
            # Return JSON for API clients
            return jsonify({
                'success': False,
                'message': 'Unauthorized: Login required.'
            }), 401
        return f(*args, **kwargs)
    return decorated_function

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

        # Tier 3: Formatted coordinates fallback
        return f"{lat:.5f}, {lon:.5f}"
    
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

def validate_location_unified(cursor, user_id, current_lat, current_lon, check_date=None):
    """
    Validate employee's check-in location against their assigned geofence.
    - If the employee has an active geofence assignment, check distance + time.
    - If no assignment exists, allow the check-in (no restriction).
    """
    try:
        now = datetime.now(ZoneInfo('Asia/Kolkata'))
        current_time = now.time()
        today = now.date()
        
        # Get active geofence assignments for this employee for TODAY
        cursor.execute("""
            SELECT ga.assignment_id, ga.start_time, ga.end_time,
                   s.site_name, s.latitude, s.longitude, s.radius_km
            FROM geofence_assignments ga
            JOIN sites s ON ga.site_id = s.site_id
            WHERE ga.user_id = %s AND ga.assigned_date = %s AND ga.is_active = TRUE
        """, (user_id, today))
        assignments = cursor.fetchall()
        
        if not assignments or len(assignments) == 0:
            # No geofence assigned for today — allow check-in freely
            return {
                'valid': True,
                'message': 'Location validated (no geofence assigned)',
                'location_type': 'unassigned',
                'geofence_status': 'unassigned'
            }
        
        # Check each assignment — employee is valid if they match ANY assigned site
        for assignment in assignments:
            if isinstance(assignment, dict):
                site_name = assignment.get('site_name', 'Unknown')
                site_lat = assignment.get('latitude')
                site_lon = assignment.get('longitude')
                site_radius = (assignment.get('radius_km', 0.2) or 0.2) * 1000  # meters
                start_time = assignment.get('start_time')
                end_time = assignment.get('end_time')
            else:
                site_name = assignment[3]
                site_lat = assignment[4]
                site_lon = assignment[5]
                site_radius = (assignment[6] or 0.2) * 1000  # meters
                start_time = assignment[1]
                end_time = assignment[2]
            
            # Calculate distance from assigned site
            distance = haversine(current_lat, current_lon, site_lat, site_lon)
            if distance is None:
                continue
            
            # Convert start_time / end_time to time objects if they are strings
            if isinstance(start_time, str):
                parts = start_time.split(':')
                from datetime import time as dt_time
                start_time = dt_time(int(parts[0]), int(parts[1]))
            if isinstance(end_time, str):
                parts = end_time.split(':')
                from datetime import time as dt_time
                end_time = dt_time(int(parts[0]), int(parts[1]))
            
            # Check if within radius (site_radius is in meters)
            if distance <= float(site_radius):
                # Within radius — now check timing
                if start_time and end_time and not (start_time <= current_time <= end_time):
                    return {
                        'valid': True,
                        'message': f'Within {site_name} but outside mandatory time ({start_time.strftime("%I:%M %p")} - {end_time.strftime("%I:%M %p")})',
                        'location_type': 'assigned',
                        'geofence_status': 'outside_time',
                        'site_name': site_name,
                        'distance': round(distance, 1)
                    }
                return {
                    'valid': True,
                    'message': f'Location validated at {site_name}',
                    'location_type': 'assigned',
                    'geofence_status': 'valid',
                    'site_name': site_name,
                    'distance': round(distance, 1)
                }
        
        # Not within any assigned geofence radius
        site_names = []
        for a in assignments:
            if isinstance(a, dict):
                site_names.append(a.get('site_name', 'Unknown'))
            else:
                site_names.append(a[3])
        
        return {
            'valid': True,
            'message': f'Outside assigned geofence ({", ".join(site_names)}). Check-in recorded with flag.',
            'location_type': 'outside',
            'geofence_status': 'violation',
            'details': f'You are not within the radius of your assigned location(s): {", ".join(site_names)}'
        }
        
    except Exception as e:
        logger.error(f"Geofence validation error: {e}")
        try:
            cursor.connection.rollback()
        except:
            pass
        return {
            'valid': True,
            'message': 'Location validated (geofence check error)',
            'location_type': 'error',
            'geofence_status': 'valid'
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
        data = request.get_json()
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
        
        # Check credentials AND role match
        cursor.execute("SELECT * FROM users WHERE username = %s AND role = %s",  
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
                    'employee_name': user['employee_name'] or username
                })
            else:
                flash(f'Welcome {user["employee_name"] or username}!', 'success')
                if user['role'] == 'admin':
                    return redirect(url_for('admin_dashboard'))
                else:
                    return redirect(url_for('dashboard'))
        else:
            conn.close()
            # Return JSON for API requests, render template for form submissions
            if is_json_request:
                return jsonify({'success': False, 'message': f'Invalid {requested_role} credentials!'}), 401
            else:
                return jsonify({'success': False, 'message': f'Invalid {requested_role} credentials!'}), 401
            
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
    user_id = session.get('user_id')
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
            
            # Check if user has an active geofence assignment today
            today = datetime.now(ZoneInfo('Asia/Kolkata')).date()
            try:
                cursor.execute("""
                    SELECT 1 FROM geofence_assignments 
                    WHERE user_id = %s AND assigned_date = %s AND is_active = TRUE
                    LIMIT 1
                """, (user_id, today))
                if cursor.fetchone():
                    requires_photo = True
            except Exception:
                pass  # Table may not exist yet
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
            'user_id': session.get('user_id'),
            'username': session.get('username'),
            'role': session.get('role'),
            'employee_name': session.get('employee_name'),
            'work_from_time': work_from_time,
            'work_to_time': work_to_time,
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
        cursor.execute("SELECT COUNT(*) as total FROM users WHERE role = 'employee'")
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
            WHERE u.role = 'employee'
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
                SELECT user_id, username, employee_name, employee_name as name, email, role, phone, department, work_mode, work_from_time, work_to_time, created_at
                FROM users 
                WHERE role = 'employee' 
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
                WHERE role = 'employee' 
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
    """Delete an employee"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get employee name before deletion
        cursor.execute("SELECT employee_name FROM users WHERE user_id = %s AND role = 'employee'", (user_id,))
        employee = cursor.fetchone()
        
        if not employee:
            conn.close()
            return jsonify({'success': False, 'message': 'Employee not found!'}), 404
        
        # Delete employee's attendance records first (foreign key constraint)
        cursor.execute("DELETE FROM attendance WHERE user_id = %s", (user_id,))
        
        # Delete employee
        cursor.execute("DELETE FROM users WHERE user_id = %s AND role = 'employee'", (user_id,))
        
        conn.commit()
        conn.close()
        
        employee_name = employee[0] if isinstance(employee, tuple) else employee.get('employee_name', 'Unknown')
        return jsonify({'success': True, 'message': f'Employee {employee_name} deleted successfully!'}), 200
        
    except Exception as e:
        logger.error(f"Delete employee error: {e}")
        return jsonify({'success': False, 'message': f'Error deleting employee: {str(e)}'}), 500

@app.route('/api/admin/employees/<user_id>', methods=['GET'])
@admin_required
def get_employee_details(user_id):
    """Get employee details"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM users WHERE user_id = %s AND role = 'employee'", (user_id,))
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
                WHERE user_id = %s AND role = 'employee'
            """, (name, hashed_password, department, email, phone, work_mode, remote_address, remote_lat, remote_lon, work_from_time, work_to_time, user_id))
        else:
            cursor.execute("""
                UPDATE users 
                SET employee_name = %s, department = %s, email = %s, phone = %s, work_mode = %s,
                    remote_address = %s, remote_lat = %s, remote_lon = %s,
                    work_from_time = COALESCE(%s, work_from_time), work_to_time = COALESCE(%s, work_to_time)
                WHERE user_id = %s AND role = 'employee'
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
        cursor.execute("SELECT user_id, employee_name FROM users WHERE role = 'employee' ORDER BY employee_name")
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
            SELECT a.*, u.employee_name as employee_name, u.username as username 
            FROM attendance a 
            JOIN users u ON a.user_id = u.user_id 
            WHERE u.role = 'employee'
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
        else:
            mapped_records = list(attendance_records)
            for r in mapped_records:
                r['date'] = str(r.get('date')) if r.get('date') else None
                r['check_in_time'] = str(r.get('check_in_time')) if r.get('check_in_time') else None
                r['check_out_time'] = str(r.get('check_out_time')) if r.get('check_out_time') else None
        
        # Calculate hours worked for each record and backfill missing addresses
        for record in mapped_records:
            try:
                # Note: Geocoding backfill is now handled asynchronously by a background thread
                pass

                # 2. Calculate duration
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
                logger.error(f"Error calculating metrics for admin record: {e}")
                record['hours_worked'] = None
                if record.get('duration_minutes') is None:
                    record['duration_minutes'] = None
        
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
        cursor.execute("SELECT * FROM users WHERE user_id = %s AND role = 'employee'", (user_id,))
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

@app.route('/api/admin/geofence-requests', methods=['GET'])
@admin_required
def get_geofence_requests():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT gr.request_id, gr.user_id, u.employee_name, u.username, gr.latitude, gr.longitude,
                   gr.request_date, gr.status
            FROM geofence_requests gr
            JOIN users u ON gr.user_id = u.user_id
            ORDER BY gr.request_date DESC
        """)
        requests_list = cursor.fetchall()
        conn.close()
        return jsonify({'success': True, 'data': requests_list})
    except Exception as e:
        logger.error(f"Admin geofence list error: {e}")
        flash(f'Error: {str(e)}', 'error')
        return redirect(url_for('admin_dashboard'))

@app.route('/api/admin/geofence-requests/<int:request_id>', methods=['POST', 'PUT'])
@admin_required
def review_geofence_request(request_id):
    decision = request.form.get('decision')
    admin_id = session.get('user_id')
    if decision not in ('approve','reject'):
        flash('Invalid decision','error')
        return redirect(url_for('admin_geofence_requests'))
    try:
        conn = get_db_connection(); cursor = conn.cursor()
        cursor.execute("SELECT * FROM geofence_requests WHERE request_id = %s",  (request_id,))
        req = cursor.fetchone()
        if not req:
            conn.close(); flash('Request not found','error'); return redirect(url_for('admin_geofence_requests'))
        if req['status'] != 'pending':
            conn.close(); flash('Request already reviewed','error'); return redirect(url_for('admin_geofence_requests'))
        cursor2 = conn.cursor()
        if decision == 'approve':
            cursor2.execute("UPDATE geofence_requests SET status='approved', reviewed_by=%s, review_date=CURRENT_TIMESTAMP WHERE request_id=%s", (admin_id, request_id))
            cursor2.execute("UPDATE users SET geofence_status='approved', geofence_lat=%s, geofence_lon=%s WHERE user_id=%s", (req['latitude'], req['longitude'], req['user_id']))
            flash('Geofence approved','success')
        else:
            cursor2.execute("UPDATE geofence_requests SET status='rejected', reviewed_by=%s, review_date=CURRENT_TIMESTAMP WHERE request_id=%s", (admin_id, request_id))
            cursor2.execute("UPDATE users SET geofence_status='rejected' WHERE user_id=%s", (req['user_id'],))
            flash('Geofence rejected','info')
        conn.commit(); conn.close()
        return redirect(url_for('admin_geofence_requests'))
    except Exception as e:
        logger.error(f"Admin review geofence error: {e}")
        flash(f'Error: {str(e)}','error')
        return redirect(url_for('admin_geofence_requests'))

# ====================== ADMIN GEOFENCING ROUTES ======================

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
            geofencing_enabled = data.get('geofencing_enabled', False)
        else:
            office_address = request.form.get('office_address', '').strip()
            office_radius = request.form.get('office_radius', '200')
            geofencing_enabled = 'geofencing_enabled' in request.form
        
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
        
        cursor.execute("""
            UPDATE company_settings 
            SET setting_value = %s 
            WHERE setting_key = 'geofencing_enabled'
        """,  ('true' if geofencing_enabled else 'false',))
        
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
                    'site_description': 'Geofence Site',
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
                    'site_description': 'Geofence Site',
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

# ==================== GEOFENCE ASSIGNMENTS ====================

@app.route('/api/admin/geofence-assignments', methods=['GET'])
@admin_required
def get_geofence_assignments():
    """Get all geofence assignments with employee and site details"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT ga.assignment_id, ga.user_id, ga.site_id, ga.assigned_date, ga.start_time, ga.end_time, ga.is_active,
                   u.employee_name, u.username,
                   s.site_name, s.latitude, s.longitude, s.radius_km
            FROM geofence_assignments ga
            JOIN users u ON ga.user_id = u.user_id
            JOIN sites s ON ga.site_id = s.site_id
            ORDER BY ga.assigned_date DESC, u.employee_name, s.site_name
        """)
        rows = cursor.fetchall()
        conn.close()
        
        assignments = []
        for r in rows:
            if isinstance(r, dict):
                item = dict(r)
                item['assigned_date'] = str(item.get('assigned_date', ''))
                item['start_time'] = str(item.get('start_time', '')) if item.get('start_time') else '09:00'
                item['end_time'] = str(item.get('end_time', '')) if item.get('end_time') else '18:00'
                # Map columns
                item['site_lat'] = item.pop('latitude', None)
                item['site_lon'] = item.pop('longitude', None)
                item['site_radius'] = (item.pop('radius_km', 0.2) or 0.2) * 1000
                item['site_address'] = 'Map Location'
            else:
                item = {
                    'assignment_id': r[0], 'user_id': r[1], 'site_id': r[2],
                    'assigned_date': str(r[3]) if r[3] else '',
                    'start_time': str(r[4]) if r[4] else '09:00',
                    'end_time': str(r[5]) if r[5] else '18:00',
                    'is_active': r[6],
                    'employee_name': r[7], 'username': r[8],
                    'site_name': r[9],
                    'site_address': 'Map Location',
                    'site_lat': r[10], 'site_lon': r[11], 'site_radius': (r[12] or 0.2) * 1000
                }
            assignments.append(item)
        
        return jsonify({'success': True, 'data': assignments}), 200
    except Exception as e:
        logger.error(f"Get geofence assignments error: {e}")
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500

@app.route('/api/admin/geofence-assignments', methods=['POST'])
@admin_required
def create_geofence_assignment():
    """Assign an employee to a geofence site with mandatory timings"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        site_id = data.get('site_id')
        assigned_date = data.get('assigned_date')
        start_time = data.get('start_time', '09:00')
        end_time = data.get('end_time', '18:00')
        
        if not user_id or not site_id or not assigned_date:
            return jsonify({'success': False, 'message': 'Employee, site, and date are required'}), 400
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check if assignment already exists for this user on this date
        cursor.execute("SELECT assignment_id FROM geofence_assignments WHERE user_id = %s AND assigned_date = %s", (user_id, assigned_date))
        existing = cursor.fetchone()
        
        if existing:
            # Update existing assignment
            cursor.execute("""
                UPDATE geofence_assignments SET site_id = %s, start_time = %s, end_time = %s, is_active = TRUE, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND assigned_date = %s
            """, (site_id, start_time, end_time, user_id, assigned_date))
            message = 'Geofence assignment updated successfully!'
        else:
            cursor.execute("""
                INSERT INTO geofence_assignments (user_id, site_id, assigned_date, start_time, end_time)
                VALUES (%s, %s, %s, %s, %s)
            """, (user_id, site_id, assigned_date, start_time, end_time))
            message = 'Employee assigned to geofence successfully!'
        
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': message}), 200
        
    except Exception as e:
        logger.error(f"Create geofence assignment error: {e}")
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500

@app.route('/api/admin/geofence-assignments/<int:assignment_id>', methods=['DELETE'])
@admin_required
def delete_geofence_assignment(assignment_id):
    """Remove a geofence assignment"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM geofence_assignments WHERE assignment_id = %s", (assignment_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Assignment removed'}), 200
    except Exception as e:
        logger.error(f"Delete geofence assignment error: {e}")
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500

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
                    'site_description': 'Geofence Site',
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
                    'site_description': 'Geofence Site',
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
                
                # 2. Calculate duration
                if record.get('check_in_time') and record.get('check_out_time'):
                    checkin_str = str(record['check_in_time']).split('.')[0]
                    checkout_str = str(record['check_out_time']).split('.')[0]
                    checkin_dt = datetime.strptime(checkin_str, "%H:%M:%S")
                    checkout_dt = datetime.strptime(checkout_str, "%H:%M:%S")
                    time_diff = checkout_dt - checkin_dt
                    record['duration_minutes'] = int(time_diff.total_seconds() / 60)
                else:
                    record['duration_minutes'] = None
                    
                # Format time strings
                record['date'] = str(record['date']) if record.get('date') else None
                record['check_in_time'] = str(record['check_in_time']) if record.get('check_in_time') else None
                record['check_out_time'] = str(record['check_out_time']) if record.get('check_out_time') else None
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
            SELECT leave_request_id as leave_id, leave_type, start_date, end_date, reason, status, created_at, reviewed_by, review_date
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
        cursor.execute("SELECT geofence_status, compoff_balance FROM users WHERE user_id = %s",  (user_id,))
        row = cursor.fetchone()
        geofence_status = row['geofence_status'] if row else 'none'
        compoff_balance = row.get('compoff_balance',0) if row else 0
        conn.close()
        
        # Return JSON for API clients
        return jsonify({
            'success': True,
            'data': {
                'username': session.get('username'),
                'employee_name': session.get('employee_name'),
                'today_attendance': today_attendance,
                'geofence_status': geofence_status,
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
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'status': 'error', 'message': 'Session expired. Please login again.'}), 200

        # Handle Data (JSON or FormData)
        if request.is_json:
            data = request.get_json()
            lat = data.get('latitude')
            lon = data.get('longitude')
            image_data = data.get('image')
        else:
            lat = request.form.get('latitude')
            lon = request.form.get('longitude')
            image_data = request.form.get('image')
        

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
        cursor.execute("SELECT check_in_time FROM attendance WHERE user_id=%s AND date=%s",  (user_id, str(today)))
        existing = cursor.fetchone()
        if existing and (existing.get('check_in_time') if isinstance(existing, dict) else existing[0]):
            return jsonify({'status': 'error', 'message': 'Already checked in today.'}), 200

        # Validate Location (Unified Logic)
        try:
            loc_valid = validate_location_unified(cursor, user_id, latitude, longitude, today)
            if not loc_valid['valid']:
                return jsonify({
                    'status': 'error', 
                    'message': loc_valid['message'],
                    'details': loc_valid.get('details')
                }), 200
        except Exception as loc_e:
            logger.error(f"[CHECKIN v2] Location Validation Error: {loc_e}")
            return jsonify({'status': 'error', 'message': 'Location validation error. Contact admin.'}), 200

        # Get geofence status from validation
        geo_status = loc_valid.get('geofence_status', 'valid')

        # Check if employee has a geofence assignment and requires photo
        has_geofence = False
        try:
            cursor.execute("""
                SELECT 1 FROM geofence_assignments 
                WHERE user_id = %s AND assigned_date = %s AND is_active = TRUE
                LIMIT 1
            """, (user_id, today))
            has_geofence = cursor.fetchone() is not None
        except Exception:
            pass

        # Upload photo to Cloudinary if geofenced employee
        image_filename = None
        if has_geofence and CLOUDINARY_CONFIGURED:
            if not image_data:
                return jsonify({'status': 'error', 'message': 'Photo required for geofenced check-in. Please capture a photo.'}), 200
            photo_url, photo_public_id = upload_to_cloudinary(image_data, user_id)
            if photo_url:
                image_filename = photo_url
            else:
                logger.warning(f"[CHECKIN] Photo upload failed for user {user_id}, allowing check-in without photo")
        elif has_geofence and not CLOUDINARY_CONFIGURED:
            logger.warning(f"[CHECKIN] Geofenced user {user_id} but Cloudinary not configured, skipping photo")

        # Get Address
        address = "Unknown Location"
        try:
            address = get_address_from_coords(latitude, longitude)
        except:
            pass

        # Determine attendance type
        cursor.execute("SELECT 1 FROM compoff_requests WHERE user_id=%s AND work_date=%s AND status='Approved'",  (user_id, str(today)))
        is_compoff = cursor.fetchone()
        attendance_type = 'Comp-Off' if is_compoff else 'Regular'

        # Insert/Update DB
        if existing:
            cursor.execute("""
                UPDATE attendance SET 
                check_in_time=%s, check_in_latitude=%s, check_in_longitude=%s, 
                check_in_address=%s, image_path_checkin=%s, attendance_type=%s, geofence_status=%s
                WHERE user_id=%s AND date=%s
            """,  (str(now), latitude, longitude, address, image_filename, attendance_type, geo_status, user_id, str(today)))
        else:
            cursor.execute("""
                INSERT INTO attendance 
                (user_id, date, check_in_time, check_in_latitude, check_in_longitude, 
                 check_in_address, image_path_checkin, attendance_type, geofence_status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,  (user_id, str(today), str(now), latitude, longitude, address, image_filename, attendance_type, geo_status))
        
        conn.commit()
        
        # Build response message
        checkin_msg = 'Check-in Successful!'
        if geo_status == 'violation':
            checkin_msg += ' ⚠️ ' + loc_valid.get('message', '')
        elif geo_status == 'outside_time':
            checkin_msg += ' ⏰ ' + loc_valid.get('message', '')
        
        return jsonify({
            'status': 'success', 
            'message': checkin_msg,
            'time': now.strftime('%H:%M:%S'),
            'geofence_status': geo_status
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
    user_id = session.get('user_id')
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
        
        if existing.get('check_out_time'):
            return jsonify({
                'status': 'error',
                'message': 'Already checked out today!'
            }), 400
        
        # Get request data - handle both JSON and form data
        if request.is_json:
            data = request.get_json()
            image_data = data.get('image', '')
            raw_lat = data.get('latitude', 0)
            raw_lon = data.get('longitude', 0)
        else:
            image_data = request.form.get('image', '')
            raw_lat = request.form.get('latitude', 0)
            raw_lon = request.form.get('longitude', 0)
        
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
        
        
        # Validate location
        validation_result = validate_location_unified(cursor, user_id, latitude, longitude, today)
        
        if not validation_result['valid']:
            return jsonify({
                'status': 'error',
                'message': validation_result['message'],
                'location_type': validation_result.get('location_type'),
                'details': validation_result.get('details')
            }), 400
        
        
        # Save photo (DISABLED - Demo Mode)
        image_filename = None
        # Photo saving is disabled in demo mode
        
        # Get address with fallback
        address = 'Location pending'
        try:
            address = get_address_from_coords(latitude, longitude)
        except Exception as addr_e:
            logger.error(f"[CHECKOUT] Address geocoding error: {addr_e}")
        
        # Update database
        cursor.execute("""
            UPDATE attendance SET 
            check_out_time = %s, check_out_latitude = %s, check_out_longitude = %s,
            check_out_address = %s, image_path_checkout = %s
            WHERE user_id = %s AND date = %s
        """,  (str(now), latitude, longitude, address, image_filename, user_id, str(today)))
        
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

@app.route('/request_geofence', methods=['POST'])
@employee_required
def request_geofence():
    user_id = session.get('user_id')
    try:
        data = request.get_json() or request.form
        lat = data.get('latitude')
        lon = data.get('longitude')
        if lat is None or lon is None:
            flash('Geofence request failed: coordinates missing','error')
            return jsonify({'status': 'error', 'message': 'Latitude & longitude required'}), 400
        lat = float(lat); lon = float(lon)
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT geofence_status FROM users WHERE user_id = %s",  (user_id,))
        row = cursor.fetchone()
        if not row:
            conn.close(); flash('Geofence request failed: user not found','error')
            return jsonify({'status': 'error', 'message': 'User not found'}), 404
        if row['geofence_status'] != 'none':
            conn.close(); flash('You have already submitted a geofence request','info')
            return jsonify({'status': 'error', 'message': 'Geofence already requested or decided'}), 400
        cursor2 = conn.cursor()
        cursor2.execute("""
            INSERT INTO geofence_requests (user_id, requested_lat, requested_lon)
            VALUES (%s, %s, %s)
        """, (user_id, lat, lon))
        cursor2.execute("UPDATE users SET geofence_status = 'pending' WHERE user_id = %s", (user_id,))
        conn.commit(); conn.close()
        flash('Geofence request submitted. Await admin approval.','success')
        return jsonify({'status': 'success', 'message': 'Geofence request submitted', 'new_status': 'pending'})
    except Exception as e:
        logger.error(f"[ERROR] Geofence request: {e}")
        flash('Geofence request failed','error')
        return jsonify({'status': 'error', 'message': str(e)}), 500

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
        cursor.execute("""
            SELECT vacation_days_total, sick_days_total,
                   vacation_days_taken, sick_days_taken
            FROM users WHERE user_id=%s
        """,  (user_id,))
        balances = cursor.fetchone()
        if not balances:
            conn.close()
            return error_response('User not found for leave.')

        if isinstance(balances, dict):
            vac_total = balances.get('vacation_days_total', 20) or 20
            if vac_total == 0: vac_total = 20
            sick_total = balances.get('sick_days_total', 12) or 12
            if sick_total == 0: sick_total = 12
            vac_taken = balances.get('vacation_days_taken', 0) or 0
            sick_taken = balances.get('sick_days_taken', 0) or 0
        else:
            vac_total = balances[0] or 20
            if vac_total == 0: vac_total = 20
            sick_total = balances[1] or 12
            if sick_total == 0: sick_total = 12
            vac_taken = balances[2] or 0
            sick_taken = balances[3] or 0

        if leave_type in ('Vacation','Personal Day'):
            remaining = vac_total - vac_taken
            if days_requested > remaining:
                conn.close()
                return error_response(f'Insufficient vacation balance. You have {remaining} day(s) left.')
        elif leave_type == 'Sick Leave':
            remaining = sick_total - sick_taken
            if days_requested > remaining:
                conn.close()
                return error_response(f'Insufficient sick leave balance. You have {remaining} day(s) left.')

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
            INSERT INTO leave_requests (user_id, leave_type, start_date, end_date, reason)
            VALUES (%s, %s, %s, %s, %s)
        """, (user_id, leave_type, start_dt, end_dt, reason))
        conn.commit(); conn.close()
        return success_response(f'Leave request submitted for {days_requested} day(s).')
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
                   lr.start_date, lr.end_date, lr.reason, lr.status, lr.created_at as request_date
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
            'request_date': req[9]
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
        cursor.execute("SELECT user_id FROM users WHERE user_id = %s AND role = 'employee'",  (user_id,))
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
            WHERE role = 'employee' AND (vacation_days_total = 0 OR vacation_days_total IS NULL)
        """)
        updated_count = cursor.rowcount
        if updated_count > 0:
            conn.commit()
        
        conn.close()
    except Exception as e:
        pass  # placeholder
# Run self-healing check on startup (runs under Gunicorn and development server)
init_db_leave_balances()

def init_geofence_assignments_table():
    """Auto-create geofence_assignments table if it doesn't exist"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS geofence_assignments (
                assignment_id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                site_id INTEGER NOT NULL REFERENCES sites(site_id) ON DELETE CASCADE,
                assigned_date DATE NOT NULL,
                start_time TIME NOT NULL DEFAULT '09:00',
                end_time TIME NOT NULL DEFAULT '18:00',
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, assigned_date)
            )
        """)
        conn.commit()
        conn.close()
        logger.info("[INIT] geofence_assignments table ensured")
    except Exception as e:
        logger.error(f"[INIT] geofence_assignments table error: {e}")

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
init_geofence_assignments_table()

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