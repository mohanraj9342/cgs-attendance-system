/**
 * Common Utilities
 */

// Modal Helpers
let isModalPhotoFlipped = false;

function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('active');
  if (id === 'photoViewerModal') {
    isModalPhotoFlipped = false;
    const img = document.getElementById('photoViewerImage');
    if (img) img.style.transform = 'none';
  }
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove('active');
  if (id === 'photoViewerModal') {
    isModalPhotoFlipped = false;
    const img = document.getElementById('photoViewerImage');
    if (img) img.style.transform = 'none';
  }
}

function toggleModalPhotoFlip() {
  const img = document.getElementById('photoViewerImage');
  if (!img) return;
  isModalPhotoFlipped = !isModalPhotoFlipped;
  img.style.transform = isModalPhotoFlipped ? 'scaleX(-1)' : 'none';
}

// Helper to check if string is raw coordinates or invalid placeholder
function isRawCoordinateOrPending(str) {
  if (!str) return true;
  const s = String(str).trim();
  if (
    !s ||
    s === 'Location pending' ||
    s === 'Unknown Location' ||
    s === 'N/A' ||
    s === 'null' ||
    s === 'undefined' ||
    s.startsWith('Lat:') ||
    /^[\d\s.,\-+]+$/.test(s)
  ) {
    return true;
  }
  return false;
}

// Format address, ensuring NO raw lat/lon coordinates or "Location pending" ever display
function formatAddress(addr) {
  if (isRawCoordinateOrPending(addr)) return '--';
  return String(addr).trim();
}

// Format address for multi-line HTML display
function formatAddressMultiline(addr) {
  let formatted = formatAddress(addr);
  if (formatted === '--') return '--';
  return formatted.split(',').map(s => s.trim()).filter(s => s).join(',<br>');
}

const clientAddressCache = {};

async function reverseGeocodeCoords(lat, lon) {
  if (!lat || !lon || Number(lat) === 0 || Number(lon) === 0) return null;
  const key = `${parseFloat(lat).toFixed(4)},${parseFloat(lon).toFixed(4)}`;
  if (clientAddressCache[key]) return clientAddressCache[key];

  try {
    const url = `https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}&zoom=18&addressdetails=1`;
    const res = await fetch(url, { headers: { 'User-Agent': 'CGS-Attendance-App/1.0' } });
    if (res.ok) {
      const data = await res.json();
      if (data && data.display_name) {
        clientAddressCache[key] = data.display_name;
        return data.display_name;
      }
    }
  } catch (e) {}

  try {
    const url2 = `https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${lat}&longitude=${lon}&localityLanguage=en`;
    const res2 = await fetch(url2);
    if (res2.ok) {
      const bdata = await res2.json();
      const locality = bdata.locality || bdata.city || bdata.principalSubdivision || '';
      const country = bdata.countryName || '';
      const parts = [locality, country].filter(Boolean);
      if (parts.length > 0) {
        const addr = parts.join(', ');
        clientAddressCache[key] = addr;
        return addr;
      }
    }
  } catch (e) {}

  return null;
}

// Async auto-resolver for location table cells
async function autoResolveGeoAddresses() {
  const elements = document.querySelectorAll('.geo-address-cell[data-lat][data-lon]');
  for (const el of elements) {
    const lat = el.getAttribute('data-lat');
    const lon = el.getAttribute('data-lon');
    const multiline = el.getAttribute('data-multiline') === 'true';
    if (lat && lon && lat !== '0' && lon !== '0') {
      const resolved = await reverseGeocodeCoords(lat, lon);
      if (resolved && !isRawCoordinateOrPending(resolved)) {
        if (multiline) {
          el.innerHTML = resolved.split(',').map(s => s.trim()).filter(s => s).join(',<br>');
        } else {
          el.textContent = resolved;
        }
      }
    }
  }
}

// Get geolocation (with fallback retry for slow GPS devices)
async function getLocation() {
    function tryGetPosition(options) {
        return new Promise((resolve, reject) => {
            if (!navigator.geolocation) {
                reject(new Error("Geolocation not supported"));
                return;
            }
            navigator.geolocation.getCurrentPosition(
                (position) => {
                    resolve({
                        latitude: position.coords.latitude,
                        longitude: position.coords.longitude,
                        accuracy: position.coords.accuracy
                    });
                },
                (error) => {
                    reject(error);
                },
                options
            );
        });
    }

    // Attempt 1: High accuracy with 15s timeout
    try {
        return await tryGetPosition({ enableHighAccuracy: true, timeout: 15000, maximumAge: 10000 });
    } catch (err1) {
        if (err1.code === 1) { // PERMISSION_DENIED
            throw new Error("Location permission denied. Please allow location access in your browser settings.");
        }
        
        // Attempt 2: Lower accuracy (cell/WiFi) with 30s timeout — works on slow GPS phones
        try {
            return await tryGetPosition({ enableHighAccuracy: false, timeout: 30000, maximumAge: 300000 }); // 5 min age
        } catch (err2) {
            if (err2.code === 1) {
                throw new Error("Location permission denied. Please allow location access in your browser settings.");
            }
            
            // Attempt 3: Any cached location from the last 15 minutes as a last resort
            try {
                return await tryGetPosition({ enableHighAccuracy: false, timeout: 10000, maximumAge: 900000 });
            } catch (err3) {
                 let msg = "Unable to get your location. Please ensure GPS/Location is enabled and try again outside.";
                 if (err3.code === 3) msg += " (Timeout error)";
                 else if (err3.code === 2) msg += " (Position unavailable)";
                 throw new Error(msg);
            }
        }
    }
}

// Capture photo from camera via input
async function capturePhotoInput() {
    return new Promise((resolve, reject) => {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = "image/*";
        input.capture = "environment";

        input.onchange = (e) => {
            const file = e.target.files[0];
            if (!file) {
                reject(new Error("No file selected"));
                return;
            }

            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = () => reject(new Error("Failed to read file"));
            reader.readAsDataURL(file);
        };

        input.click();
    });
}

// Format date
function formatDate(date) {
    if (!date) return "";
    if (typeof date === "string") date = new Date(date);
    return date.toISOString().split("T")[0];
}

// Format time
function formatTime(timeStr) {
    if (!timeStr) return "";
    try {
        if (typeof timeStr !== "string") {
            timeStr = timeStr.toString();
        }
        const parts = timeStr.split('.')[0].split(':');
        let hours = parseInt(parts[0], 10);
        const minutes = parts[1] || '00';
        const ampm = hours >= 12 ? 'PM' : 'AM';
        hours = hours % 12 || 12;
        return `${hours}:${minutes} ${ampm}`;
    } catch (e) {
        return timeStr;
    }
}

// Format datetime
function formatDateTime(datetime) {
    if (!datetime) return "";
    if (typeof datetime === "string") datetime = new Date(datetime);
    return datetime.toLocaleString();
}

// Calculate duration in minutes
function calculateDuration(checkIn, checkOut) {
    if (!checkIn || !checkOut) return 0;
    
    function parseToMinutes(tStr) {
        if (!tStr) return 0;
        try {
            if (tStr.includes('T')) tStr = tStr.split('T')[1];
            else if (tStr.includes(' ') && tStr.includes('-')) tStr = tStr.split(' ')[1];
            
            let ampm = '';
            if (tStr.toLowerCase().includes('pm')) ampm = 'pm';
            if (tStr.toLowerCase().includes('am')) ampm = 'am';
            
            tStr = tStr.replace(/[ap]m/i, '').trim();
            const parts = tStr.split(':');
            let h = parseInt(parts[0] || '0', 10);
            let m = parseInt(parts[1] || '0', 10);
            
            if (ampm === 'pm' && h < 12) h += 12;
            if (ampm === 'am' && h === 12) h = 0;
            
            return (h * 60) + m;
        } catch (e) {
            return 0;
        }
    }
    
    const startMins = parseToMinutes(checkIn);
    const endMins = parseToMinutes(checkOut);
    
    if (!startMins || !endMins) return 0;
    
    let diff = endMins - startMins;
    if (diff < 0) diff += 24 * 60; // Handle overnight shift
    return diff;
}

// Format duration
function formatDuration(minutes) {
    if (!minutes) return "0h 0m";
    const hours = Math.floor(minutes / 60);
    const mins = minutes % 60;
    return `${hours}h ${mins}m`;
}

// Create table from data
function createTable(data, columns) {
    if (!data || data.length === 0) {
        return "<p>No data available</p>";
    }

    let html = '<table class="table table-striped table-hover">';
    html += '<thead class="table-dark"><tr>';
    
    columns.forEach(col => {
        html += `<th>${col.label}</th>`;
    });
    
    html += '</tr></thead><tbody>';

    data.forEach(row => {
        html += '<tr>';
        columns.forEach(col => {
            let value = row[col.key];
            
            if (col.format) {
                value = col.format(value, row);
            }
            
            html += `<td>${value || "—"}</td>`;
        });
        html += '</tr>';
    });

    html += '</tbody></table>';
    return html;
}

// Debounce function
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Loading spinner
function showLoading(container, show = true) {
    const spinner = container.querySelector(".spinner-border");
    if (show) {
        if (!spinner) {
            const div = document.createElement("div");
            div.className = "d-flex justify-content-center my-4";
            div.innerHTML = '<div class="spinner-border text-primary" role="status"><span class="visually-hidden">Loading...</span></div>';
            container.appendChild(div);
        }
    } else {
        spinner?.parentElement?.remove();
    }
}

// Initialize tooltips (Bootstrap)
function initTooltips() {
    const tooltipElements = document.querySelectorAll('[data-bs-toggle="tooltip"]');
    tooltipElements.forEach(el => {
        new bootstrap.Tooltip(el);
    });
}

// URL parameters
const urlParams = new URLSearchParams(window.location.search);

function getUrlParam(key) {
    return urlParams.get(key);
}

/**
 * Unified message display function
 * Supports error, success, warning, and info messages
 */
function showMessage(message, type = "info", duration = 3000) {
    
    // Remove any existing messages
    const existingMessages = document.querySelectorAll(".alert-notification");
    existingMessages.forEach(msg => msg.remove());
    
    // Create message element
    const alertDiv = document.createElement("div");
    alertDiv.className = `alert alert-notification alert-${type === "error" ? "danger" : type}`;
    alertDiv.setAttribute("role", "alert");
    alertDiv.textContent = message;
    
    // Add styling
    alertDiv.style.cssText = `
        position: fixed;
        top: 20px;
        right: 20px;
        z-index: 9999;
        max-width: 400px;
        padding: 12px 20px;
        border-radius: 4px;
        box-shadow: 0 2px 10px rgba(0,0,0,0.2);
        animation: slideIn 0.3s ease-in-out;
    `;
    
    // Add to document
    document.body.appendChild(alertDiv);
    
    // Auto-remove after duration (skip if duration is 0)
    if (duration > 0) {
        setTimeout(() => {
            alertDiv.style.animation = "slideOut 0.3s ease-in-out";
            setTimeout(() => alertDiv.remove(), 300);
        }, duration);
    }
}

// Add animation styles if not already present
if (!document.querySelector("style[data-animations]")) {
    const style = document.createElement("style");
    style.setAttribute("data-animations", "true");
    style.textContent = `
        @keyframes slideIn {
            from {
                transform: translateX(400px);
                opacity: 0;
            }
            to {
                transform: translateX(0);
                opacity: 1;
            }
        }
        
        @keyframes slideOut {
            from {
                transform: translateX(0);
                opacity: 1;
            }
            to {
                transform: translateX(400px);
                opacity: 0;
            }
        }
    `;
    document.head.appendChild(style);
}

// ==================== ATTENDANCE GRID & EXCEL EXPORT HELPERS ====================

/**
 * Generates a complete continuous array of date objects for the past N days.
 * Includes Present, Absent, Sunday, Holiday, Leave, and WFH statuses.
 */
function buildFullAttendanceGrid(attList = [], holidaysList = [], leaveList = [], wfhList = [], daysCount = 45, joinDate = null) {
  const result = [];
  const today = new Date();
  
  let joinDateStr = null;
  if (joinDate) {
    // try to format joinDate as YYYY-MM-DD
    if (typeof joinDate === 'string') {
      joinDateStr = joinDate.split(' ')[0].split('T')[0];
    } else if (joinDate instanceof Date) {
      joinDateStr = new Date(joinDate.getTime() - (joinDate.getTimezoneOffset() * 60000)).toISOString().split('T')[0];
    }
  }
  
  // Index attendance by date string (YYYY-MM-DD)
  const attMap = {};
  (attList || []).forEach(r => {
    if (r.date) attMap[r.date] = r;
  });

  // Index holidays by date string
  const holidayMap = {};
  (holidaysList || []).forEach(h => {
    if (h.holiday_date) holidayMap[h.holiday_date] = h.holiday_name || 'Company Holiday';
  });

  // Approved Leaves
  const approvedLeaves = (leaveList || []).filter(l => (l.status || '').toLowerCase() === 'approved');

  // Approved WFH
  const approvedWfhs = (wfhList || []).filter(w => (w.status || '').toLowerCase() === 'approved');

  for (let i = 0; i < daysCount; i++) {
    const d = new Date(today);
    d.setDate(today.getDate() - i);

    // Format local YYYY-MM-DD
    const dateStr = new Date(d.getTime() - (d.getTimezoneOffset() * 60000)).toISOString().split('T')[0];
    
    // Skip if date is before join date
    if (joinDateStr && dateStr < joinDateStr) {
      continue;
    }
    
    const dayOfWeek = d.getDay(); // 0 is Sunday

    if (attMap[dateStr]) {
      // User marked attendance
      const r = attMap[dateStr];
      result.push({
        date: dateStr,
        dayName: d.toLocaleDateString('en-US', { weekday: 'short' }),
        fullDateStr: d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }),
        check_in_time: r.check_in_time,
        check_out_time: r.check_out_time,
        duration_minutes: r.duration_minutes,
        check_in_address: r.check_in_address,
        check_out_address: r.check_out_address,
        image_path_checkin: r.image_path_checkin,
        image_path_checkout: r.image_path_checkout,
        s2_check_in_time: r.s2_check_in_time,
        s2_check_out_time: r.s2_check_out_time,
        s2_image_path_checkin: r.s2_image_path_checkin,
        s2_image_path_checkout: r.s2_image_path_checkout,
        s3_check_in_time: r.s3_check_in_time,
        s3_check_out_time: r.s3_check_out_time,
        s3_image_path_checkin: r.s3_image_path_checkin,
        s3_image_path_checkout: r.s3_image_path_checkout,
        s1_minutes: r.s1_minutes,
        s2_minutes: r.s2_minutes,
        s3_minutes: r.s3_minutes,
        status: r.check_out_time ? 'Completed' : 'Checked In',
        statusType: 'present'
      });
    } else {
      // No attendance record found for this date
      let status = 'Absent';
      let statusType = 'absent';

      if (dayOfWeek === 0) {
        status = 'Sunday';
        statusType = 'sunday';
      } else if (holidayMap[dateStr]) {
        status = `Holiday: ${holidayMap[dateStr]}`;
        statusType = 'holiday';
      } else {
        // Check if falls within approved leave
        const matchingLeave = approvedLeaves.find(l => dateStr >= l.start_date && dateStr <= l.end_date);
        if (matchingLeave) {
          status = `Leave (${matchingLeave.leave_type || 'Approved'})`;
          statusType = 'leave';
        } else {
          // Check if falls within approved WFH
          const matchingWfh = approvedWfhs.find(w => dateStr >= w.start_date && dateStr <= w.end_date);
          if (matchingWfh) {
            status = 'WFH (Approved)';
            statusType = 'wfh';
          }
        }
      }

      result.push({
        date: dateStr,
        dayName: d.toLocaleDateString('en-US', { weekday: 'short' }),
        fullDateStr: d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }),
        check_in_time: null,
        check_out_time: null,
        duration_minutes: null,
        check_in_address: null,
        check_out_address: null,
        image_path_checkin: null,
        image_path_checkout: null,
        status: status,
        statusType: statusType
      });
    }
  }

  return result;
}

/**
 * Downloads full attendance grid as CSV (Excel compatible)
 */
function downloadAttendanceAsCSV(filename, fullGrid) {
  const headers = ['Date', 'Day', 'Status', 'Check In Time', 'Check Out Time', 'Duration', 'Check In Location', 'Check Out Location'];
  const rows = [headers];

  fullGrid.forEach(r => {
    const checkIn = r.check_in_time ? formatTime(r.check_in_time) : '--';
    const checkOut = r.check_out_time ? formatTime(r.check_out_time) : '--';
    const duration = r.duration_minutes ? formatDuration(r.duration_minutes) : '--';
    const checkInLoc = r.check_in_address ? formatAddress(r.check_in_address) : '--';
    const checkOutLoc = r.check_out_address ? formatAddress(r.check_out_address) : '--';

    rows.push([
      `"${r.date}"`,
      `"${r.dayName}"`,
      `"${r.status}"`,
      `"${checkIn}"`,
      `"${checkOut}"`,
      `"${duration}"`,
      `"${checkInLoc.replace(/"/g, '""')}"`,
      `"${checkOutLoc.replace(/"/g, '""')}"`
    ]);
  });

  const csvContent = '\uFEFF' + rows.map(e => e.join(',')).join('\n');
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.setAttribute('href', url);
  link.setAttribute('download', filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

