/**
 * Authentication Utilities
 */

// Check if user is logged in
function isLoggedIn() {
  return !!localStorage.getItem("userId");
}

// Get current user info
function getCurrentUser() {
  const rawRole = localStorage.getItem("role") || localStorage.getItem("cgs_role") || "";
  const role = rawRole ? rawRole.toString().toLowerCase().trim() : "";
  return {
    userId: localStorage.getItem("userId"),
    username: localStorage.getItem("username"),
    role: role,
    employeeName: localStorage.getItem("employeeName"),
    createdAt: localStorage.getItem("createdAt")
  };
}

// Redirect to login if not authenticated
function requireAuth() {
  if (!isLoggedIn()) {
    window.location.href = "/";
    return false;
  }
  return true;
}

// Redirect to login or employee dashboard if not admin
function requireAdmin() {
  const user = getCurrentUser();
  if (!user.userId) {
    window.location.href = "/";
    return false;
  }
  if (user.role !== "admin") {
    window.location.replace("/dashboard.html");
    return false;
  }
  return true;
}

// Redirect to admin portal if admin, or login if not authenticated
function requireEmployee() {
  const user = getCurrentUser();
  if (!user.userId) {
    window.location.href = "/";
    return false;
  }
  if (user.role === "admin") {
    // Admin belongs on admin.html, redirect immediately!
    window.location.replace("/admin.html");
    return false;
  }
  if (user.role !== "employee" && user.role !== "parttime") {
    window.location.href = "/";
    return false;
  }
  return true;
}

// Update user display in header/navbar
function updateUserDisplay() {
  const user = getCurrentUser();
  
  // Update username in header if element exists
  const userDisplay = document.querySelector("[data-user-name]");
  if (userDisplay && user.employeeName) {
    userDisplay.textContent = user.employeeName;
  }
  
  // Update role badge if element exists
  const roleDisplay = document.querySelector("[data-user-role]");
  if (roleDisplay && user.role) {
    roleDisplay.textContent = user.role.toUpperCase();
  }
  
}

// Show error message to user
function showError(message) {
  
  // Remove any existing error messages
  const existingError = document.querySelector(".alert-error");
  if (existingError) {
    existingError.remove();
  }
  
  // Create and show new error message
  const errorDiv = document.createElement("div");
  errorDiv.className = "alert alert-error";
  errorDiv.textContent = message;
  
  const container = document.querySelector(".container") || document.body;
  container.insertBefore(errorDiv, container.firstChild);
  
  // Auto-hide after 5 seconds
  setTimeout(() => {
    errorDiv.remove();
  }, 5000);
}

// Show success message to user
function showSuccess(message) {
  
  // Remove any existing success messages
  const existingSuccess = document.querySelector(".alert-success");
  if (existingSuccess) {
    existingSuccess.remove();
  }
  
  // Create and show new success message
  const successDiv = document.createElement("div");
  successDiv.className = "alert alert-success";
  successDiv.textContent = message;
  
  const container = document.querySelector(".container") || document.body;
  container.insertBefore(successDiv, container.firstChild);
  
  // Auto-hide after 3 seconds
  setTimeout(() => {
    successDiv.remove();
  }, 3000);
}
