// API Configuration
// ⚠️ IMPORTANT: Replace YOUR-APP-NAME with your actual Render backend URL after deployment
const API_BASE = window.location.hostname === "localhost"
    ? "http://localhost:5000"
    : "https://cgs-attendance-system-m6q6.onrender.com";


/**
 * Make API calls with proper error handling and retry logic
 */
async function apiCall(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  const method = options.method || "GET";
  
  
  const defaultOptions = {
    method,
    credentials: "include", // Include cookies for session auth
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json"
    }
  };

  const fetchOptions = { ...defaultOptions, ...options };
  
  // Retry logic for network failures
  const maxRetries = 3;
  let lastError;
  
  for (let attempt = 1; attempt <= maxRetries; attempt++) {
    try {
      
      const response = await fetch(url, fetchOptions);
      
      
      // Handle 502/503 (cold start)
      if ((response.status === 502 || response.status === 503) && attempt < maxRetries) {
        await new Promise(resolve => setTimeout(resolve, 2000));
        continue;
      }
      
      const data = await response.json();
      
      
      if (!response.ok && response.status === 401 && !url.includes('/login')) {
        localStorage.removeItem("userId");
        localStorage.removeItem("username");
        localStorage.removeItem("role");
        localStorage.removeItem("employeeName");
        window.location.href = "/";
        return null;
      }
      
      return { success: response.ok, status: response.status, data };
      
    } catch (error) {
      lastError = error;
      
      if (attempt < maxRetries) {
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
    }
  }
  
  // All retries failed
  
  if (lastError.message === "Failed to fetch") {
    return {
      success: false,
      error: "Backend unreachable. Check API URL or backend status.",
      details: lastError.message
    };
  }
  
  return {
    success: false,
    error: lastError.message,
    details: lastError
  };
}

/**
 * User Authentication
 */
async function login(username, password, role) {
  if (username) username = username.trim();
  
  const result = await apiCall("/login", {
    method: "POST",
    body: JSON.stringify({ username, password, role })
  });
  
  if (!result) {
    return { success: false, message: "Invalid username or password", error: "Invalid username or password" };
  }
  
  if (!result.success) {
    const errMsg = (result.data && result.data.message) || result.error || "Invalid username or password";
    return { success: false, message: errMsg, error: errMsg };
  }
  
  if (result.data && result.data.success) {
    // Store user data in localStorage (backend returns at top level of result.data)
    localStorage.setItem("userId", result.data.user_id || username);
    localStorage.setItem("username", result.data.username || username);
    localStorage.setItem("role", result.data.role || role);
    localStorage.setItem("employeeName", result.data.employee_name || "");
    // Return success WITH the user data so handleLogin can access it
    const returnValue = { success: true, data: result.data, message: "Login successful" };
    return returnValue;
  }
  
  const errMsg = (result.data && result.data.message) || "Invalid username or password";
  return { success: false, message: errMsg, error: errMsg };
}

/**
 * Logout
 */
async function logout() {
  localStorage.removeItem("userId");
  localStorage.removeItem("username");
  localStorage.removeItem("role");
  localStorage.removeItem("employeeName");
  window.location.href = "/";
}

/**
 * Check Authentication Status
 */
async function checkAuth() {
  const result = await apiCall("/dashboard");
  return result.success;
}

/**
 * Admin Routes
 */
async function getEmployees() {
  return apiCall("/api/admin/employees");
}

async function getAttendance() {
  return apiCall("/api/admin/attendance");
}

async function getSettings() {
  return apiCall("/api/admin/settings");
}

async function updateSettings(settingsData) {
  return apiCall("/api/admin/settings", {
    method: "PUT",
    body: JSON.stringify(settingsData)
  });
}

async function getSites() {
  return apiCall("/api/admin/sites");
}

async function createSite(siteData) {
  return apiCall("/api/admin/sites", {
    method: "POST",
    body: JSON.stringify(siteData)
  });
}

async function toggleSite(siteId) {
  return apiCall(`/api/admin/sites/${siteId}/toggle`, {
    method: "POST"
  });
}

async function getGeofenceRequests() {
  return apiCall("/api/admin/geofence-requests");
}

async function reviewGeofenceRequest(requestId, decision) {
  return apiCall(`/api/admin/geofence-requests/${requestId}`, {
    method: "POST",
    body: JSON.stringify({ decision })
  });
}

async function getVisitRequests() {
  return apiCall("/api/admin/visit-requests");
}

async function updateVisitRequest(requestId, action, notes = "") {
  return apiCall(`/api/admin/visit-requests/${requestId}`, {
    method: "POST",
    body: JSON.stringify({ action, admin_notes: notes })
  });
}

async function getRemoteRequests() {
  return apiCall("/api/admin/remote-requests");
}

async function updateRemoteRequest(requestId, action, notes = "") {
  return apiCall(`/api/admin/remote-requests/${requestId}`, {
    method: "POST",
    body: JSON.stringify({ action, review_notes: notes })
  });
}

async function getLeaveRequests() {
  return apiCall("/api/admin/leave-requests");
}

async function reviewLeaveRequest(leaveId, decision) {
  return apiCall(`/api/admin/leave-requests/${leaveId}`, {
    method: "POST",
    body: JSON.stringify({ decision })
  });
}

async function getHolidays(year) {
  return apiCall(`/api/admin/holidays?year=${year || new Date().getFullYear()}`);
}

async function createHoliday(holidayDate, holidayName) {
  return apiCall("/api/admin/holidays", {
    method: "POST",
    body: JSON.stringify({ holiday_date: holidayDate, holiday_name: holidayName })
  });
}

async function deleteHoliday(holidayId) {
  return apiCall(`/api/admin/holidays/${holidayId}`, {
    method: "DELETE"
  });
}

/**
 * Employee Routes
 */
async function getEmployeeVisitRequests() {
  return apiCall("/api/employee/visit-requests");
}

async function submitVisitRequest(siteId, visitDate, purpose) {
  return apiCall("/api/employee/visit-requests", {
    method: "POST",
    body: JSON.stringify({ site_id: siteId, visit_date: visitDate, purpose })
  });
}

async function getEmployeeRemoteRequests() {
  return apiCall("/api/employee/remote-requests");
}

async function submitRemoteRequest(startDate, endDate, address, lat, lon, reason) {
  return apiCall("/api/employee/remote-requests", {
    method: "POST",
    body: JSON.stringify({
      start_date: startDate,
      end_date: endDate,
      address,
      lat,
      lon,
      reason
    })
  });
}

/**
 * Attendance Routes
 */
async function checkIn(latitude, longitude, photoData = null) {
  return apiCall("/checkin", {
    method: "POST",
    body: JSON.stringify({
      latitude,
      longitude,
      photo_data: photoData
    })
  });
}

async function checkOut(latitude, longitude) {
  return apiCall("/checkout", {
    method: "POST",
    body: JSON.stringify({ latitude, longitude })
  });
}

/**
 * Additional Employee API Routes
 */
async function getAttendanceData(userId) {
  return apiCall(`/api/employee/attendance?user_id=${userId}`);
}

/**
 * API Namespace Objects (for cleaner code organization)
 */

async function getGeofenceAssignments() {
  return apiCall('/api/admin/geofence-assignments');
}

async function createGeofenceAssignment(userId, siteId, assignedDate, startTime, endTime) {
  return apiCall('/api/admin/geofence-assignments', {
    method: 'POST',
    body: JSON.stringify({ 
      user_id: userId, 
      site_id: siteId, 
      assigned_date: assignedDate,
      start_time: startTime, 
      end_time: endTime 
    })
  });
}

async function deleteGeofenceAssignment(assignmentId) {
  return apiCall('/api/admin/geofence-assignments/' + assignmentId, { method: 'DELETE' });
}

// Admin API methods
const AdminAPI = {
  getEmployees,
  getAttendance,
  getSettings,
  updateSettings,
  getSites,
  createSite,
  toggleSite,
  getGeofenceRequests,
  reviewGeofenceRequest,
  getVisitRequests,
  updateVisitRequest,
  getRemoteRequests,
  updateRemoteRequest,
  getLeaveRequests,
  reviewLeaveRequest,
  getHolidays,
  createHoliday,
  deleteHoliday,
  getGeofenceAssignments,
  createGeofenceAssignment,
  deleteGeofenceAssignment
};

// Employee API methods
const EmployeeAPI = {
  getAttendanceData,
  checkIn,
  checkOut,
  getEmployeeVisitRequests,
  submitVisitRequest,
  getEmployeeRemoteRequests,
  submitRemoteRequest
};

// Authentication API methods
const AuthAPI = {
  login,
  logout,
  checkAuth,
  async getSession() {
    return apiCall("/session");
  }
};
