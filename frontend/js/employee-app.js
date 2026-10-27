/* Employee Dashboard Application Logic */

let checkInMap = null;
let userMarker = null;
let cameraStream = null;
let capturedPhotoBase64 = null;
let userRequiresPhoto = true;
let checkoutCameraStream = null;
let capturedCheckoutPhotoBase64 = null;
let companyHolidays = {};

// ==================== UTILS (defined early so all functions can use it) ====================
function getStatusBadge(status) {
  status = (status || 'pending').toLowerCase();
  const map = { pending: 'warning', approved: 'success', rejected: 'danger', cancelled: 'secondary' };
  return `<span class="badge badge-${map[status] || 'secondary'}">${status.charAt(0).toUpperCase() + status.slice(1)}</span>`;
}

// -- Init --
document.addEventListener('DOMContentLoaded', () => {
  if (typeof requireAuth === 'function' && !requireAuth()) return;
  if (typeof requireEmployee === 'function' && !requireEmployee()) return;
  const user = getCurrentUser();
  if (user.role === 'admin') {
    window.location.replace('/admin.html');
    return;
  }
  document.getElementById('sidebarUserName').textContent = user.employeeName || user.username;
  document.getElementById('userAvatar').textContent = (user.employeeName || user.username || 'E')[0].toUpperCase();

  // Set role label dynamically from actual role stored in localStorage
  const roleLabel = document.getElementById('sidebarUserRole');
  if (roleLabel) roleLabel.textContent = (user.role || 'employee').toUpperCase();

  const portalLabel = document.getElementById('sidebarPortalLabel');
  if (portalLabel) portalLabel.textContent = 'Employee Portal';
  
  fetchHolidaysForDatePickers().then(() => {
    initHolidayDatePickers();
    loadHomeDashboard();
  });
  
  initBrowserNotificationSystem();
});

async function fetchHolidaysForDatePickers() {
  try {
    const res = await apiCall('/api/employee/holidays');
    if (res && res.success) {
      const responseData = res.data.data || res.data;
      const holidays = responseData.holidays || [];
      companyHolidays = {};
      holidays.forEach(h => { companyHolidays[h.holiday_date] = h.holiday_name || 'Company Holiday'; });
    }
  } catch(e) {}
}

function initHolidayDatePickers() {
  const commonConfig = {
    disableMobile: true,
    onDayCreate: function(dObj, dStr, fp, dayElem) {
      const localDate = new Date(dayElem.dateObj.getTime() - (dayElem.dateObj.getTimezoneOffset() * 60000)).toISOString().split('T')[0];
      const isSunday = dayElem.dateObj.getDay() === 0;
      const is4thSaturday = dayElem.dateObj.getDay() === 6 && dayElem.dateObj.getDate() >= 22 && dayElem.dateObj.getDate() <= 28;

      if (companyHolidays[localDate]) {
        dayElem.classList.add('holiday-date');
        dayElem.title = companyHolidays[localDate];
      } else if (isSunday || is4thSaturday) {
        dayElem.classList.add('sunday-date');
        dayElem.title = isSunday ? "Sunday" : "4th Saturday";
      }
    }
  };

  if (document.getElementById('leaveFrom')) flatpickr("#leaveFrom", { ...commonConfig, minDate: "today", onChange: function() { updateLeaveWarning(); } });
  if (document.getElementById('leaveTo')) flatpickr("#leaveTo", { ...commonConfig, minDate: "today", onChange: function() { updateLeaveWarning(); } });
  if (document.getElementById('wfhFrom')) flatpickr("#wfhFrom", { ...commonConfig, minDate: "today" });
  if (document.getElementById('wfhTo')) flatpickr("#wfhTo", { ...commonConfig, minDate: "today" });
}


// -- Section Navigation --
function showSection(section, btn) {
  document.querySelectorAll('.section-content').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('.sidebar-nav .nav-link').forEach(el => el.classList.remove('active'));
  document.getElementById('section-' + section).classList.add('active');
  if (btn) btn.classList.add('active');

  const titles = {home:'Dashboard',mark:'Mark Attendance',history:'My Attendance',leave:'Apply Leave',wfh:'Work From Home',requests:'My Requests',holidays:'Company Holidays'};
  document.getElementById('pageTitle').textContent = titles[section] || 'Dashboard';

  if (section === 'mark') { initCheckInMap(); loadAttendanceStatus(); }
  if (section === 'history') loadAttendanceHistory();
  if (section === 'leave') loadLeaveBalance();
  if (section === 'requests') loadMyRequests();
  if (section === 'holidays') loadEmployeeHolidays();

  // Auto-close sidebar on mobile after nav click
  closeSidebar();
}

// -- Toast --
function toast(msg, type) {
  const c = document.getElementById('toastContainer');
  const d = document.createElement('div');
  d.className = 'toast toast-' + (type || 'info');
  d.textContent = msg;
  c.appendChild(d);
  setTimeout(() => d.remove(), 4000);
}

function toggleSidebar() {
  const sidebar = document.getElementById('sidebar');
  const overlay = document.getElementById('sidebarOverlay');
  sidebar.classList.toggle('open');
  overlay.classList.toggle('active');
}

function closeSidebar() {
  document.getElementById('sidebar').classList.remove('open');
  document.getElementById('sidebarOverlay').classList.remove('active');
}
function handleLogout() { if (confirm('Are you sure you want to logout?')) logout(); }

// ==================== HOME DASHBOARD ====================
async function loadHomeDashboard() {
  const user = getCurrentUser();
  try {
    const res = await apiCall('/api/employee/attendance?user_id=' + user.userId);
    if (res && res.success) {
      const records = res.data || [];
      const today = new Date().toISOString().split('T')[0];
      const todayRecord = records.find(r => r.date === today);

      if (todayRecord) {
        // Determine status — for parttime, check_out_time = S1 checkout only.
        // Only mark 'Completed' when the last active session is checked out.
        const hasS2Active = todayRecord.s2_check_in_time && !todayRecord.s2_check_out_time;
        const hasS3Active = todayRecord.s3_check_in_time && !todayRecord.s3_check_out_time;
        const isFullyDone = todayRecord.check_out_time && !hasS2Active && !hasS3Active;
        if (isFullyDone) {
          document.getElementById('statTodayStatus').textContent = 'Completed';
        } else if (todayRecord.check_in_time) {
          document.getElementById('statTodayStatus').textContent = 'Checked In';
        }

        // Compute total duration from ALL completed sessions (not just duration_minutes)
        let totalDashMins = 0;
        const s1m = calculateDuration(todayRecord.check_in_time, todayRecord.check_out_time);
        const s2m = calculateDuration(todayRecord.s2_check_in_time, todayRecord.s2_check_out_time);
        const s3m = calculateDuration(todayRecord.s3_check_in_time, todayRecord.s3_check_out_time);
        if (s1m > 0) totalDashMins += s1m;
        if (s2m > 0) totalDashMins += s2m;
        if (s3m > 0) totalDashMins += s3m;

        // Fall back to server-computed duration_minutes if frontend calc gives 0
        if (totalDashMins <= 0 && todayRecord.duration_minutes) {
          totalDashMins = todayRecord.duration_minutes;
        }

        if (totalDashMins > 0) {
          document.getElementById('statWorkHours').textContent = formatDuration(totalDashMins);
        } else if (todayRecord.check_in_time) {
          document.getElementById('statWorkHours').textContent = 'In progress';
        }
      } else {
        document.getElementById('statTodayStatus').textContent = 'Not started';
        document.getElementById('statWorkHours').textContent = '0h 0m';
      }
    }

    // Count pending requests
    let pending = 0;
    const wfhRes = await apiCall('/api/employee/remote-requests');
    if (wfhRes && wfhRes.success) {
      const list = wfhRes.data.data || wfhRes.data || [];
      pending += list.filter(l => (l.status || '').toLowerCase() === 'pending').length;
    }
    
    const leaveRes = await apiCall('/api/employee/leave-requests');
    if (leaveRes && leaveRes.success) {
      const list = leaveRes.data.data || leaveRes.data || [];
      pending += list.filter(l => (l.status || '').toLowerCase() === 'pending').length;
    }
    document.getElementById('statPendingReqs').textContent = pending;
  } catch (err) {
  }
}

// ==================== MARK ATTENDANCE ====================
function initCheckInMap() {
  if (checkInMap) return;
  setTimeout(() => {
    checkInMap = L.map('checkInMap').setView([13.0827, 80.2707], 14);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap'
    }).addTo(checkInMap);

    // Try to get user location
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(pos => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        checkInMap.setView([lat, lon], 16);
        if (userMarker) checkInMap.removeLayer(userMarker);
        userMarker = L.marker([lat, lon]).addTo(checkInMap).bindPopup('You are here').openPopup();
        document.getElementById('locationDisplay').textContent = 'Location: ' + lat.toFixed(6) + ', ' + lon.toFixed(6);
      });
    }
  }, 100);
}

async function loadAttendanceStatus() {
  const user = getCurrentUser();
  const statusDiv = document.getElementById('attendanceStatus');
  try {
    // Check if user requires photo (all employees require photo)
    const sessionRes = await apiCall('/session');
    if (sessionRes && sessionRes.success && sessionRes.data && sessionRes.data.session) {
      userRequiresPhoto = sessionRes.data.session.requires_photo !== false;
    }

    const res = await apiCall('/api/employee/attendance?user_id=' + user.userId);
    const today = new Date().toISOString().split('T')[0];

    // Check if today is a company holiday & show reminder banner above check-in
    try {
      const holRes = await apiCall('/api/employee/holidays');
      if (holRes && holRes.success) {
        const respData = holRes.data.data || holRes.data;
        const holidays = respData.holidays || [];
        const todayHoliday = holidays.find(h => h.holiday_date === today);
        const reminderBanner = document.getElementById('todayHolidayReminder');
        if (todayHoliday && reminderBanner) {
          document.getElementById('todayHolidayNameText').textContent = todayHoliday.holiday_name || 'Company Holiday';
          reminderBanner.style.display = 'block';
        } else if (reminderBanner) {
          reminderBanner.style.display = 'none';
        }
      }
    } catch (e) {}

    // Check if employee has an approved leave today & show reminder banner
    let todayLeave = null;
    try {
      const leaveRes = await apiCall('/api/employee/leave-requests?user_id=' + user.userId);
      if (leaveRes && leaveRes.success) {
        const leaves = leaveRes.data.data || leaveRes.data || [];
        todayLeave = (Array.isArray(leaves) ? leaves : []).find(l => 
          (l.status || '').toLowerCase() === 'approved' && today >= l.start_date && today <= l.end_date
        );
        const leaveBanner = document.getElementById('todayLeaveReminder');
        if (todayLeave && leaveBanner) {
          const typeEl = document.getElementById('todayLeaveTypeText');
          if (typeEl) typeEl.textContent = todayLeave.leave_type || 'Approved Leave';
          leaveBanner.style.display = 'block';
        } else if (leaveBanner) {
          leaveBanner.style.display = 'none';
        }
      }
    } catch (e) {}

    if (res && res.success) {
      const records = res.data || [];
      const todayRecord = records.find(r => r.date === today);

      if (todayRecord || user.role === 'parttime') {
        let isCheckedIn = false;
        let isCompleted = false;
        let nextSessionText = '';

        if (user.role === 'parttime' && todayRecord) {
          if (todayRecord.check_in_time && !todayRecord.check_out_time) {
            isCheckedIn = true; nextSessionText = 'Session 1';
          } else if (todayRecord.check_in_time && todayRecord.check_out_time && !todayRecord.s2_check_in_time) {
            isCheckedIn = false; nextSessionText = 'Session 2';
          } else if (todayRecord.s2_check_in_time && !todayRecord.s2_check_out_time) {
            isCheckedIn = true; nextSessionText = 'Session 2';
          } else if (todayRecord.s2_check_in_time && todayRecord.s2_check_out_time && !todayRecord.s3_check_in_time) {
            isCheckedIn = false; nextSessionText = 'Session 3';
          } else if (todayRecord.s3_check_in_time && !todayRecord.s3_check_out_time) {
            isCheckedIn = true; nextSessionText = 'Session 3';
          } else if (todayRecord.s3_check_in_time && todayRecord.s3_check_out_time) {
            isCompleted = true;
          }
        } else if (todayRecord) {
          if (todayRecord.check_out_time) isCompleted = true;
          else if (todayRecord.check_in_time) isCheckedIn = true;
        }

        if (isCompleted) {
          statusDiv.innerHTML = '<p style="color:#00b894;font-weight:600">You have completed attendance for today.</p>';
          document.getElementById('btnCheckIn').style.display = 'none';
          document.getElementById('btnCheckOut').style.display = 'none';
          hideCameraUI(); hideCheckoutCameraUI();
        } else if (isCheckedIn) {
          statusDiv.innerHTML = '<p style="color:#0984e3;font-weight:600">Checked in. Ready to check out.' + (nextSessionText ? ` (${nextSessionText})` : '') + '</p>';
          document.getElementById('btnCheckIn').style.display = 'none';
          document.getElementById('btnCheckOut').style.display = '';
          document.getElementById('btnCheckOut').textContent = nextSessionText ? `Check Out (${nextSessionText})` : 'Check Out';
          hideCameraUI(); showCheckoutCameraUI();
        } else {
          if (todayLeave && !nextSessionText) {
            statusDiv.innerHTML = `<p style="color:#2980b9; font-weight:600;">🏖️ You are currently on approved leave today (${todayLeave.leave_type || 'Leave'}).</p>`;
          } else {
            statusDiv.innerHTML = '<p class="text-muted">Ready to check in.' + (nextSessionText ? ` (${nextSessionText})` : '') + '</p>';
          }
          document.getElementById('btnCheckIn').style.display = '';
          document.getElementById('btnCheckIn').textContent = nextSessionText ? `Check In (${nextSessionText})` : 'Check In';
          document.getElementById('btnCheckOut').style.display = 'none';
          showCameraUI(); hideCheckoutCameraUI();
        }
      } else {
        if (todayLeave) {
          statusDiv.innerHTML = `<p style="color:#2980b9; font-weight:600;">🏖️ You are currently on approved leave today (${todayLeave.leave_type || 'Leave'}).</p>`;
        } else {
          statusDiv.innerHTML = '<p class="text-muted">You have not checked in today. Click the button below to check in with your current location.</p>';
        }
        document.getElementById('btnCheckIn').style.display = '';
        document.getElementById('btnCheckIn').textContent = 'Check In';
        document.getElementById('btnCheckOut').style.display = 'none';
        showCameraUI(); hideCheckoutCameraUI();
      }
    }
  } catch (err) {
    statusDiv.innerHTML = '<p class="text-danger">Error loading status</p>';
  }
}

// ==================== CAMERA FUNCTIONS ====================
let isCameraMirrored = true;

function showCameraUI() {
  const container = document.getElementById('cameraContainer');
  if (container) {
    container.style.display = 'block';
    startCamera();
  }
}

function hideCameraUI() {
  const container = document.getElementById('cameraContainer');
  if (container) container.style.display = 'none';
  stopCamera();
}

function toggleCameraMirror() {
  isCameraMirrored = !isCameraMirrored;
  const video = document.getElementById('cameraVideo');
  if (video) video.style.transform = isCameraMirrored ? 'scaleX(-1)' : 'none';
  toast(isCameraMirrored ? 'Camera preview mirrored' : 'Camera preview unmirrored', 'info');
}

async function startCamera() {
  try {
    const video = document.getElementById('cameraVideo');
    if (!video) return;
    
    cameraStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: 'user', width: { ideal: 480 }, height: { ideal: 480 } }
    });
    video.srcObject = cameraStream;
    video.style.display = 'block';
    video.style.transform = isCameraMirrored ? 'scaleX(-1)' : 'none';
    const flipBtn = document.getElementById('btnToggleCameraMirror');
    if (flipBtn) flipBtn.style.display = 'block';
    document.getElementById('photoPreview').style.display = 'none';
    document.getElementById('btnCapturePhoto').style.display = '';
    const btnFlip = document.getElementById('btnFlipPhoto');
    if (btnFlip) btnFlip.style.display = 'none';
    document.getElementById('btnRetakePhoto').style.display = 'none';
  } catch (err) {
    toast('Camera access denied. Please allow camera permission.', 'error');
    // Allow check-in without photo if camera fails
    userRequiresPhoto = false;
    hideCameraUI();
  }
}

function capturePhoto() {
  const video = document.getElementById('cameraVideo');
  const canvas = document.getElementById('cameraCanvas');
  if (!video || !canvas) return;
  
  canvas.width = 480;
  canvas.height = 480;
  const ctx = canvas.getContext('2d');
  
  // Center-crop the video frame to a square
  const vw = video.videoWidth;
  const vh = video.videoHeight;
  const size = Math.min(vw, vh);
  const sx = (vw - size) / 2;
  const sy = (vh - size) / 2;
  
  if (isCameraMirrored) {
    ctx.save();
    ctx.translate(480, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, sx, sy, size, size, 0, 0, 480, 480);
    ctx.restore();
  } else {
    ctx.drawImage(video, sx, sy, size, size, 0, 0, 480, 480);
  }
  
  // Convert to compressed JPEG base64
  capturedPhotoBase64 = canvas.toDataURL('image/jpeg', 0.6);
  
  // Show preview
  document.getElementById('capturedPhoto').src = capturedPhotoBase64;
  document.getElementById('photoPreview').style.display = 'block';
  document.getElementById('btnCapturePhoto').style.display = 'none';
  const btnFlip = document.getElementById('btnFlipPhoto');
  if (btnFlip) btnFlip.style.display = '';
  document.getElementById('btnRetakePhoto').style.display = '';
  document.getElementById('photoRequiredMsg').style.display = 'none';
  
  // Pause the video and hide flip view button
  video.style.display = 'none';
  const flipBtn = document.getElementById('btnToggleCameraMirror');
  if (flipBtn) flipBtn.style.display = 'none';
  
  toast('Photo captured! You can now check in.', 'success');
}

function flipCapturedPhoto() {
  if (!capturedPhotoBase64) return;
  const img = new Image();
  img.onload = function() {
    const canvas = document.getElementById('cameraCanvas');
    if (!canvas) return;
    canvas.width = 480;
    canvas.height = 480;
    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.translate(480, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(img, 0, 0, 480, 480);
    ctx.restore();
    capturedPhotoBase64 = canvas.toDataURL('image/jpeg', 0.6);
    document.getElementById('capturedPhoto').src = capturedPhotoBase64;
    toast('Photo flipped horizontally', 'info');
  };
  img.src = capturedPhotoBase64;
}

function retakePhoto() {
  capturedPhotoBase64 = null;
  document.getElementById('photoPreview').style.display = 'none';
  document.getElementById('btnCapturePhoto').style.display = '';
  const btnFlip = document.getElementById('btnFlipPhoto');
  if (btnFlip) btnFlip.style.display = 'none';
  document.getElementById('btnRetakePhoto').style.display = 'none';
  document.getElementById('photoRequiredMsg').style.display = '';
  
  const video = document.getElementById('cameraVideo');
  if (video) video.style.display = 'block';
  const flipBtn = document.getElementById('btnToggleCameraMirror');
  if (flipBtn) flipBtn.style.display = 'block';
  startCamera();
}

function stopCamera() {
  if (cameraStream) {
    cameraStream.getTracks().forEach(track => track.stop());
    cameraStream = null;
  }
  capturedPhotoBase64 = null;
  const btnFlip = document.getElementById('btnFlipPhoto');
  if (btnFlip) btnFlip.style.display = 'none';
  const flipBtn = document.getElementById('btnToggleCameraMirror');
  if (flipBtn) flipBtn.style.display = 'none';
}

// ==================== CHECKOUT CAMERA FUNCTIONS ====================
let isCheckoutCameraMirrored = true;

function showCheckoutCameraUI() {
  const container = document.getElementById('checkoutCameraContainer');
  if (container) {
    container.style.display = 'block';
    startCheckoutCamera();
  }
}

function hideCheckoutCameraUI() {
  const container = document.getElementById('checkoutCameraContainer');
  if (container) container.style.display = 'none';
  stopCheckoutCamera();
}

function toggleCheckoutCameraMirror() {
  isCheckoutCameraMirrored = !isCheckoutCameraMirrored;
  const video = document.getElementById('checkoutCameraVideo');
  if (video) video.style.transform = isCheckoutCameraMirrored ? 'scaleX(-1)' : 'none';
  toast(isCheckoutCameraMirrored ? 'Checkout camera preview mirrored' : 'Checkout camera preview unmirrored', 'info');
}

async function startCheckoutCamera() {
  try {
    const video = document.getElementById('checkoutCameraVideo');
    if (!video) return;
    
    checkoutCameraStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: 'user', width: { ideal: 480 }, height: { ideal: 480 } }
    });
    video.srcObject = checkoutCameraStream;
    video.style.display = 'block';
    video.style.transform = isCheckoutCameraMirrored ? 'scaleX(-1)' : 'none';
    const flipBtn = document.getElementById('btnToggleCheckoutCameraMirror');
    if (flipBtn) flipBtn.style.display = 'block';
    document.getElementById('checkoutPhotoPreview').style.display = 'none';
    document.getElementById('btnCheckoutCapturePhoto').style.display = '';
    const btnFlip = document.getElementById('btnCheckoutFlipPhoto');
    if (btnFlip) btnFlip.style.display = 'none';
    document.getElementById('btnCheckoutRetakePhoto').style.display = 'none';
  } catch (err) {
    toast('Camera access denied. Please allow camera permission.', 'error');
    hideCheckoutCameraUI();
  }
}

function captureCheckoutPhoto() {
  const video = document.getElementById('checkoutCameraVideo');
  const canvas = document.getElementById('checkoutCameraCanvas');
  if (!video || !canvas) return;
  
  canvas.width = 480;
  canvas.height = 480;
  const ctx = canvas.getContext('2d');
  
  // Center-crop the video frame to a square
  const vw = video.videoWidth;
  const vh = video.videoHeight;
  const size = Math.min(vw, vh);
  const sx = (vw - size) / 2;
  const sy = (vh - size) / 2;
  
  if (isCheckoutCameraMirrored) {
    ctx.save();
    ctx.translate(480, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, sx, sy, size, size, 0, 0, 480, 480);
    ctx.restore();
  } else {
    ctx.drawImage(video, sx, sy, size, size, 0, 0, 480, 480);
  }
  
  capturedCheckoutPhotoBase64 = canvas.toDataURL('image/jpeg', 0.7);
  
  // Show preview
  document.getElementById('checkoutCapturedPhoto').src = capturedCheckoutPhotoBase64;
  document.getElementById('checkoutPhotoPreview').style.display = '';
  document.getElementById('btnCheckoutCapturePhoto').style.display = 'none';
  const btnFlip = document.getElementById('btnCheckoutFlipPhoto');
  if (btnFlip) btnFlip.style.display = '';
  document.getElementById('btnCheckoutRetakePhoto').style.display = '';
  document.getElementById('checkoutPhotoRequiredMsg').style.display = 'none';
  
  // Hide video and flip button
  video.style.display = 'none';
  const flipBtn = document.getElementById('btnToggleCheckoutCameraMirror');
  if (flipBtn) flipBtn.style.display = 'none';
  
  toast('Photo captured! You can now check out.', 'success');
}

function flipCheckoutPhoto() {
  if (!capturedCheckoutPhotoBase64) return;
  const img = new Image();
  img.onload = function() {
    const canvas = document.getElementById('checkoutCameraCanvas');
    if (!canvas) return;
    canvas.width = 480;
    canvas.height = 480;
    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.translate(480, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(img, 0, 0, 480, 480);
    ctx.restore();
    capturedCheckoutPhotoBase64 = canvas.toDataURL('image/jpeg', 0.7);
    document.getElementById('checkoutCapturedPhoto').src = capturedCheckoutPhotoBase64;
    toast('Photo flipped horizontally', 'info');
  };
  img.src = capturedCheckoutPhotoBase64;
}

function retakeCheckoutPhoto() {
  capturedCheckoutPhotoBase64 = null;
  document.getElementById('checkoutPhotoPreview').style.display = 'none';
  document.getElementById('btnCheckoutCapturePhoto').style.display = '';
  const btnFlip = document.getElementById('btnCheckoutFlipPhoto');
  if (btnFlip) btnFlip.style.display = 'none';
  document.getElementById('btnCheckoutRetakePhoto').style.display = 'none';
  document.getElementById('checkoutPhotoRequiredMsg').style.display = '';
  
  const video = document.getElementById('checkoutCameraVideo');
  if (video) video.style.display = 'block';
  const flipBtn = document.getElementById('btnToggleCheckoutCameraMirror');
  if (flipBtn) flipBtn.style.display = 'block';
  startCheckoutCamera();
}

function stopCheckoutCamera() {
  if (checkoutCameraStream) {
    checkoutCameraStream.getTracks().forEach(track => track.stop());
    checkoutCameraStream = null;
  }
  capturedCheckoutPhotoBase64 = null;
  const btnFlip = document.getElementById('btnCheckoutFlipPhoto');
  if (btnFlip) btnFlip.style.display = 'none';
  const flipBtn = document.getElementById('btnToggleCheckoutCameraMirror');
  if (flipBtn) flipBtn.style.display = 'none';
}

async function performCheckIn() {
  const btn = document.getElementById('btnCheckIn');
  
  // Check if photo is required but not captured
  if (userRequiresPhoto && !capturedPhotoBase64) {
    toast('Please capture a photo before checking in', 'error');
    return;
  }
  
  btn.disabled = true;
  btn.textContent = 'Getting location...';

  try {
    const location = await getLocation();
    btn.textContent = 'Resolving location...';
    const clientAddress = await reverseGeocodeCoords(location.latitude, location.longitude);

    btn.textContent = userRequiresPhoto ? 'Uploading photo & checking in...' : 'Checking in...';

    const payload = {
      latitude: location.latitude,
      longitude: location.longitude,
      address: clientAddress || undefined
    };
    
    // Include photo if captured
    if (capturedPhotoBase64) {
      payload.image = capturedPhotoBase64;
    }

    const res = await apiCall('/checkin', {
      method: 'POST',
      body: JSON.stringify(payload)
    });

    const isCheckinSuccess = res && res.success && res.data && (res.data.status === 'success' || res.data.success === true);

    if (isCheckinSuccess) {
      toast(res.data.message || 'Checked in successfully!', 'success');
      stopCamera();
      hideCameraUI();
      loadAttendanceStatus();
      loadHomeDashboard();

      if (checkInMap) {
        if (userMarker) checkInMap.removeLayer(userMarker);
        userMarker = L.marker([location.latitude, location.longitude]).addTo(checkInMap)
          .bindPopup('Checked in here').openPopup();
        checkInMap.setView([location.latitude, location.longitude], 16);
      }
    } else {
      toast((res && res.data && res.data.message) || 'Check-in failed', 'error');
    }
  } catch (err) {
    toast('Error: ' + err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Check In';
  }
}

async function performCheckOut() {
  const btn = document.getElementById('btnCheckOut');
  
  // Check if photo is captured
  if (!capturedCheckoutPhotoBase64) {
    toast('Please capture a photo before checking out', 'error');
    return;
  }
  
  btn.disabled = true;
  btn.textContent = 'Getting location...';

  try {
    const location = await getLocation();
    btn.textContent = 'Resolving location...';
    const clientAddress = await reverseGeocodeCoords(location.latitude, location.longitude);

    btn.textContent = 'Uploading photo & checking out...';

    const res = await apiCall('/checkout', {
      method: 'POST',
      body: JSON.stringify({
        latitude: location.latitude,
        longitude: location.longitude,
        image: capturedCheckoutPhotoBase64,
        address: clientAddress || undefined
      })
    });

    const isCheckoutSuccess = res && res.success && res.data && (res.data.status === 'success' || res.data.success === true);

    if (isCheckoutSuccess) {
      toast(res.data.message || 'Checked out successfully!', 'success');
      stopCheckoutCamera();
      hideCheckoutCameraUI();
      loadAttendanceStatus();
      loadHomeDashboard();
    } else {
      toast((res && res.data && res.data.message) || 'Check-out failed', 'error');
    }
  } catch (err) {
    toast('Error: ' + err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Check Out';
  }
}

window.myFullAttendanceGrid = [];

async function loadAttendanceHistory() {
  const user = getCurrentUser();
  const tbody = document.getElementById('historyTableBody');
  tbody.innerHTML = '<tr><td colspan="7" class="table-empty">Loading 45-day history...</td></tr>';

  try {
    const [attRes, holRes, leaveRes, wfhRes] = await Promise.all([
      apiCall(`/api/employee/attendance?user_id=${user.userId}`),
      apiCall(`/api/employee/holidays`),
      apiCall(`/api/employee/leave-requests?user_id=${user.userId}`),
      apiCall(`/api/employee/remote-requests?user_id=${user.userId}`)
    ]);

    // Parse attendance
    const records = (attRes && attRes.success && Array.isArray(attRes.data)) ? attRes.data : ((attRes && Array.isArray(attRes)) ? attRes : []);
    window.currentAttendanceRecords = records;

    // Parse holidays
    let holidaysList = [];
    if (holRes && holRes.success) {
      const respData = holRes.data.data || holRes.data;
      holidaysList = respData.holidays || [];
    }

    // Parse leaves
    let leaveList = [];
    if (leaveRes && leaveRes.success) {
      leaveList = leaveRes.data.data || leaveRes.data || [];
    }

    // Parse WFH
    let wfhList = [];
    if (wfhRes && wfhRes.success) {
      wfhList = wfhRes.data.data || wfhRes.data || [];
    }

    // Build 45-day continuous grid
    const fullGrid = buildFullAttendanceGrid(records, holidaysList, leaveList, wfhList, 45, user.createdAt);
    window.myFullAttendanceGrid = fullGrid;

    if (fullGrid.length === 0) {
      tbody.innerHTML = '<tr><td colspan="7" class="table-empty">No attendance records</td></tr>';
    } else {
      tbody.innerHTML = fullGrid.map(r => {
        let checkinPhotoHtml = r.image_path_checkin ? `<button class="btn btn-sm btn-outline" style="padding:4px 8px; font-size:0.8rem; margin-right:4px;" onclick="viewPhotoModal('${r.image_path_checkin}', 'Check-In Photo (S1)', 'Date: ${r.date}')" title="View Check-In Photo (S1)">📥📷</button>` : '';
        if (r.s2_image_path_checkin) checkinPhotoHtml += `<button class="btn btn-sm btn-outline" style="padding:4px 8px; font-size:0.8rem; margin-right:4px;" onclick="viewPhotoModal('${r.s2_image_path_checkin}', 'Check-In Photo (S2)', 'Date: ${r.date}')" title="View Check-In Photo (S2)">📥📷2</button>`;
        if (r.s3_image_path_checkin) checkinPhotoHtml += `<button class="btn btn-sm btn-outline" style="padding:4px 8px; font-size:0.8rem; margin-right:4px;" onclick="viewPhotoModal('${r.s3_image_path_checkin}', 'Check-In Photo (S3)', 'Date: ${r.date}')" title="View Check-In Photo (S3)">📥📷3</button>`;
        
        let checkoutPhotoHtml = r.image_path_checkout ? `<button class="btn btn-sm btn-outline" style="padding:4px 8px; font-size:0.8rem; margin-right:4px;" onclick="viewPhotoModal('${r.image_path_checkout}', 'Check-Out Photo (S1)', 'Date: ${r.date}')" title="View Check-Out Photo (S1)">📤📷</button>` : '';
        if (r.s2_image_path_checkout) checkoutPhotoHtml += `<button class="btn btn-sm btn-outline" style="padding:4px 8px; font-size:0.8rem; margin-right:4px;" onclick="viewPhotoModal('${r.s2_image_path_checkout}', 'Check-Out Photo (S2)', 'Date: ${r.date}')" title="View Check-Out Photo (S2)">📤📷2</button>`;
        if (r.s3_image_path_checkout) checkoutPhotoHtml += `<button class="btn btn-sm btn-outline" style="padding:4px 8px; font-size:0.8rem; margin-right:4px;" onclick="viewPhotoModal('${r.s3_image_path_checkout}', 'Check-Out Photo (S3)', 'Date: ${r.date}')" title="View Check-Out Photo (S3)">📤📷3</button>`;
        
        let photoIcons = (checkinPhotoHtml || checkoutPhotoHtml) ? `${checkinPhotoHtml}${checkoutPhotoHtml}` : '--';

        const isParttime = user.role === 'parttime' || user.role === 'student' || !!r.s2_check_in_time || !!r.s3_check_in_time;
        let checkinTimeDisplay = '';
        if (r.check_in_time) checkinTimeDisplay += (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 1: </span>' : '') + formatTime(r.check_in_time);
        if (r.s2_check_in_time) checkinTimeDisplay += '<br>' + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 2: </span>' : '') + formatTime(r.s2_check_in_time);
        if (r.s3_check_in_time) checkinTimeDisplay += '<br>' + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 3: </span>' : '') + formatTime(r.s3_check_in_time);
        if (!checkinTimeDisplay && r.statusType === 'present') checkinTimeDisplay = '<span class="badge badge-success">Checked In</span>';
        if (!checkinTimeDisplay) checkinTimeDisplay = '--';
        
        let checkoutTimeDisplay = '';
        if (r.check_out_time) checkoutTimeDisplay += (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 1: </span>' : '') + formatTime(r.check_out_time);
        if (r.s2_check_out_time) checkoutTimeDisplay += '<br>' + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 2: </span>' : '') + formatTime(r.s2_check_out_time);
        if (r.s3_check_out_time) checkoutTimeDisplay += '<br>' + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 3: </span>' : '') + formatTime(r.s3_check_out_time);
        if (!checkoutTimeDisplay) checkoutTimeDisplay = '--';
        
        let durHtml = '';
        let totalMins = 0;
        
        let s1Mins = (r.s1_minutes !== undefined && r.s1_minutes > 0) ? r.s1_minutes : calculateDuration(r.check_in_time, r.check_out_time);
        if (s1Mins <= 0 && r.duration_minutes && !r.s2_check_in_time) s1Mins = r.duration_minutes;
        if (s1Mins > 0) {
            durHtml += (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 1: </span>' : '') + formatDuration(s1Mins);
            totalMins += s1Mins;
        }
        
        let s2Mins = (r.s2_minutes !== undefined && r.s2_minutes > 0) ? r.s2_minutes : calculateDuration(r.s2_check_in_time, r.s2_check_out_time);
        if (s2Mins > 0) {
            durHtml += (durHtml ? '<br>' : '') + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 2: </span>' : '') + formatDuration(s2Mins);
            totalMins += s2Mins;
        }
        
        let s3Mins = (r.s3_minutes !== undefined && r.s3_minutes > 0) ? r.s3_minutes : calculateDuration(r.s3_check_in_time, r.s3_check_out_time);
        if (s3Mins > 0) {
            durHtml += (durHtml ? '<br>' : '') + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 3: </span>' : '') + formatDuration(s3Mins);
            totalMins += s3Mins;
        }
        
        let durationDisplay = '';
        if (durHtml) {
            if (isParttime && (s2Mins > 0 || s3Mins > 0)) {
                durationDisplay = durHtml + `<br><strong style="font-size:0.75rem;color:#333;margin-top:2px;display:inline-block;">Total: ${formatDuration(totalMins)}</strong>`;
            } else {
                durationDisplay = durHtml;
            }
        } else {
            durationDisplay = (r.duration_minutes !== null && r.duration_minutes !== undefined) ? formatDuration(r.duration_minutes) : '--';
        }

        let checkinLocMultiline = formatAddressMultiline(r.check_in_address);
        if (checkinLocMultiline === '--' && r.check_in_latitude && r.check_in_longitude) {
          checkinLocMultiline = `<span class="geo-address-cell" data-lat="${r.check_in_latitude}" data-lon="${r.check_in_longitude}" data-multiline="true">--</span>`;
        }

        let outAddressMultiline = formatAddressMultiline(r.check_out_address);
        if (outAddressMultiline === '--' && r.check_out_latitude && r.check_out_longitude) {
          outAddressMultiline = `<span class="geo-address-cell" data-lat="${r.check_out_latitude}" data-lon="${r.check_out_longitude}" data-multiline="true">--</span>`;
        }

        let statusBadge = '';
        if (r.statusType === 'present') {
          statusBadge = '';
        } else if (r.statusType === 'sunday') {
          statusBadge = `<span class="badge badge-secondary" style="background:#8e44ad; color:white; font-size:0.8rem; padding:4px 8px;">Sunday</span>`;
        } else if (r.statusType === 'holiday') {
          statusBadge = `<span class="badge badge-success" style="background:#27ae60; color:white; font-size:0.8rem; padding:4px 8px;">${r.status}</span>`;
        } else if (r.statusType === 'leave') {
          statusBadge = `<span class="badge badge-info" style="background:#2980b9; color:white; font-size:0.8rem; padding:4px 8px;">${r.status}</span>`;
        } else if (r.statusType === 'wfh') {
          statusBadge = `<span class="badge badge-warning" style="background:#16a085; color:white; font-size:0.8rem; padding:4px 8px;">${r.status}</span>`;
        } else { // absent
          statusBadge = `<span class="badge badge-danger" style="background:#e74c3c; color:white; font-size:0.8rem; padding:4px 8px;">Absent</span>`;
        }

        if (r.statusType !== 'present') {
          return `<tr style="background:${r.statusType === 'absent' ? '#fff5f5' : (r.statusType === 'sunday' ? '#f9f6fc' : (r.statusType === 'holiday' ? '#e8f8f5' : '#f0f4f8'))}">
            <td><strong>${r.date}</strong> <span style="font-size:0.75rem; color:#888;">(${r.dayName})</span></td>
            <td colspan="5" style="text-align:left; padding-left:15px;">${statusBadge}</td>
            <td>--</td>
          </tr>`;
        }

        return `<tr>
          <td><strong>${r.date}</strong> <span style="font-size:0.75rem; color:#888;">(${r.dayName})</span></td>
          <td>${checkinTimeDisplay}</td>
          <td>${checkoutTimeDisplay}</td>
          <td>${durationDisplay}</td>
          <td style="font-size:0.8rem; line-height:1.4;">${checkinLocMultiline}</td>
          <td style="font-size:0.8rem; line-height:1.4;">${outAddressMultiline}</td>
          <td>${photoIcons}</td>
        </tr>`;
      }).join('');

      autoResolveGeoAddresses();
    }
  } catch (err) {
    console.error('Error loading history:', err);
    tbody.innerHTML = '<tr><td colspan="7" class="table-empty">Failed to load attendance history</td></tr>';
  }
}

function downloadMyAttendanceExcel() {
  if (!window.myFullAttendanceGrid || window.myFullAttendanceGrid.length === 0) {
    toast('No attendance data available to download', 'warning');
    return;
  }
  const user = getCurrentUser();
  const empName = user.employeeName || user.username || 'Employee';
  const cleanName = empName.replace(/[^a-zA-Z0-9_-]/g, '_');
  const filename = `My_Attendance_${cleanName}_Last45Days.csv`;
  downloadAttendanceAsCSV(filename, window.myFullAttendanceGrid);
  toast(`Downloaded 45-Day Attendance Excel`, 'success');
}

// ==================== PHOTO VIEWER ====================
function viewPhotoModal(url, title, info) {
  document.getElementById('photoViewerImage').src = url;
  document.getElementById('photoViewerTitle').textContent = title;
  document.getElementById('photoViewerInfo').textContent = info;
  openModal('photoViewerModal');
}

function viewCheckinPhoto(index) {
  const records = window.currentAttendanceRecords || [];
  const r = records[index];
  if (!r || !r.image_path_checkin) {
    showToast('No photo available for this record.', 'warning');
    return;
  }
  viewPhotoModal(r.image_path_checkin, `Check-In Photo`, `Date: ${r.date || ''} | Time: ${formatTime(r.check_in_time) || ''}`);
}

function viewCheckoutPhoto(index) {
  const records = window.currentAttendanceRecords || [];
  const r = records[index];
  if (!r || !r.image_path_checkout) {
    showToast('No checkout photo available for this record.', 'warning');
    return;
  }
  viewPhotoModal(r.image_path_checkout, `Check-Out Photo`, `Date: ${r.date || ''} | Time: ${formatTime(r.check_out_time) || ''}`);
}

// ==================== LEAVE BALANCE ====================
let cachedLeaveBalance = null;

async function loadLeaveBalance() {
  try {
    const res = await apiCall('/api/employee/leave-balance');
    if (res && res.success) {
      const b = res.data.data || res.data;
      cachedLeaveBalance = b;
      const yearEl = document.getElementById('leaveBalanceYear');
      const accruedEl = document.getElementById('leaveBalanceAccrued');
      const takenEl = document.getElementById('leaveBalanceTaken');
      const availableEl = document.getElementById('leaveBalanceAvailable');
      if (yearEl) yearEl.textContent = b.year || new Date().getFullYear();
      if (accruedEl) accruedEl.textContent = b.accrued;
      if (takenEl) takenEl.textContent = b.taken;
      if (availableEl) availableEl.textContent = b.available;

      // Update the color of the balance card based on availability
      const summaryEl = document.getElementById('leaveBalanceSummary');
      if (summaryEl) {
        if (b.available <= 0) {
          summaryEl.style.background = 'linear-gradient(135deg, #ffebee, #fce4ec)';
          summaryEl.style.borderLeftColor = '#e53935';
        } else if (b.available <= 2) {
          summaryEl.style.background = 'linear-gradient(135deg, #fff3e0, #fff8e1)';
          summaryEl.style.borderLeftColor = '#fb8c00';
        } else {
          summaryEl.style.background = 'linear-gradient(135deg, #e8f5e9, #f1f8e9)';
          summaryEl.style.borderLeftColor = '#43a047';
        }
      }
    }
  } catch (e) {
    // Silently fail
  }
  // Also update warning if dates are already filled
  updateLeaveWarning();
}

// Handle Half Day / Full Day radio change
function onLeaveDurationChange() {
  const isHalf = document.getElementById('leaveDurationHalf').checked;
  const halfGroup = document.getElementById('halfDaySessionGroup');
  const fullLabel = document.getElementById('leaveDurationFullLabel');
  const halfLabel = document.getElementById('leaveDurationHalfLabel');

  if (halfGroup) halfGroup.style.display = isHalf ? 'block' : 'none';

  // Highlight selected label
  if (fullLabel) {
    fullLabel.style.borderColor = isHalf ? '#e0e0e0' : '#1a73e8';
    fullLabel.style.background  = isHalf ? '#fff' : '#e8f0fe';
    fullLabel.style.color       = isHalf ? '' : '#1a73e8';
  }
  if (halfLabel) {
    halfLabel.style.borderColor = isHalf ? '#1a73e8' : '#e0e0e0';
    halfLabel.style.background  = isHalf ? '#e8f0fe' : '#fff';
    halfLabel.style.color       = isHalf ? '#1a73e8' : '';
  }

  updateLeaveWarning();
}

function updateLeaveWarning() {
  const banner = document.getElementById('leaveWarningBanner');
  if (!banner) return;

  const fromVal = document.getElementById('leaveFrom').value;
  const toVal = document.getElementById('leaveTo').value;

  if (!fromVal || !toVal || !cachedLeaveBalance) {
    banner.style.display = 'none';
    return;
  }

  const startDate = new Date(fromVal);
  const endDate = new Date(toVal);
  if (isNaN(startDate.getTime()) || isNaN(endDate.getTime()) || endDate < startDate) {
    banner.style.display = 'none';
    return;
  }

  const isHalf = document.getElementById('leaveDurationHalf') && document.getElementById('leaveDurationHalf').checked;
  const fullDays = Math.floor((endDate - startDate) / (1000 * 60 * 60 * 24)) + 1;
  const daysRequested = isHalf ? 0.5 : fullDays;
  const daysLabel = isHalf ? '0.5 (Half Day)' : `${fullDays} day(s)`;

  const available = cachedLeaveBalance.available;
  const accrued = cachedLeaveBalance.accrued;
  const taken = cachedLeaveBalance.taken;

  banner.style.display = 'block';

  if (available <= 0) {
    banner.style.background = '#ffebee';
    banner.style.borderLeft = '4px solid #e53935';
    banner.style.color = '#c62828';
    banner.innerHTML = `⚠️ You have <strong>0 leaves</strong> available. Applying for <strong>${daysLabel}</strong> may result in <strong>salary deduction</strong>.`;
  } else if (daysRequested > available) {
    const extra = (daysRequested - available).toFixed(1);
    banner.style.background = '#fff3e0';
    banner.style.borderLeft = '4px solid #fb8c00';
    banner.style.color = '#e65100';
    banner.innerHTML = `⚠️ You have <strong>${accrued} leaves</strong> for this year, taken <strong>${taken}</strong>. Available: <strong>${available}</strong>. You're applying for <strong>${daysLabel}</strong> — <strong>${extra} extra day(s)</strong> may result in salary deduction.`;
  } else {
    const remaining = (available - daysRequested).toFixed(1).replace(/\.0$/, '');
    banner.style.background = '#e8f5e9';
    banner.style.borderLeft = '4px solid #43a047';
    banner.style.color = '#2e7d32';
    banner.innerHTML = `✅ You have <strong>${accrued} leaves</strong> for this year, taken <strong>${taken}</strong>. After this request: <strong>${remaining} leave(s)</strong> remaining.`;
  }
}

// ==================== LEAVE REQUEST ====================
async function submitLeaveRequest() {
  const leaveType = document.getElementById('leaveType').value;
  const startDate = document.getElementById('leaveFrom').value;
  const endDate = document.getElementById('leaveTo').value;
  const reason = document.getElementById('leaveReason').value.trim();

  if (!startDate || !endDate) { toast('Please select dates', 'error'); return; }

  const isHalf = document.getElementById('leaveDurationHalf') && document.getElementById('leaveDurationHalf').checked;
  const leaveDuration = isHalf ? 'half_day' : 'full_day';
  const halfDaySession = isHalf && document.getElementById('halfDaySession')
    ? document.getElementById('halfDaySession').value
    : null;

  const payload = {
    leave_type: leaveType,
    start_date: startDate,
    end_date: endDate,
    reason: reason || 'Leave request',
    leave_duration: leaveDuration
  };
  if (halfDaySession) payload.half_day_session = halfDaySession;

  const res = await apiCall('/request_leave', {
    method: 'POST',
    body: JSON.stringify(payload)
  });

  if (res && res.success) {
    const msg = (res.data && res.data.message) || 'Leave request submitted!';
    toast(msg, 'success');
    document.getElementById('leaveFrom').value = '';
    document.getElementById('leaveTo').value = '';
    document.getElementById('leaveReason').value = '';
    // Reset duration back to full day
    if (document.getElementById('leaveDurationFull')) {
      document.getElementById('leaveDurationFull').checked = true;
      onLeaveDurationChange();
    }
    // Hide warning banner and refresh balance
    const banner = document.getElementById('leaveWarningBanner');
    if (banner) banner.style.display = 'none';
    loadLeaveBalance();
  } else {
    toast((res && res.data && res.data.message) || 'Failed to submit leave request', 'error');
  }
}

// ==================== WFH REQUEST ====================
async function submitWfhRequest() {
  const startDate = document.getElementById('wfhFrom').value;
  const endDate = document.getElementById('wfhTo').value;
  const reason = document.getElementById('wfhReason').value.trim();

  if (!startDate || !endDate || !reason) { toast('Please fill all fields', 'error'); return; }

  const res = await apiCall('/api/employee/remote-requests', {
    method: 'POST',
    body: JSON.stringify({
      start_date: startDate,
      end_date: endDate,
      reason: reason
    })
  });

  if (res && res.success) {
    toast('WFH request submitted!', 'success');
    document.getElementById('wfhFrom').value = '';
    document.getElementById('wfhTo').value = '';
    document.getElementById('wfhReason').value = '';
  } else {
    toast((res && res.data && res.data.message) || 'Failed to submit WFH request', 'error');
  }
}

// ==================== MY REQUESTS ====================
async function loadMyRequests() {
  // Load leave requests
  const leaveBody = document.getElementById('myLeaveTableBody');
  leaveBody.innerHTML = '<tr><td colspan="5" class="table-empty">Loading...</td></tr>';

  try {
    const res = await apiCall('/api/employee/leave-requests');
    if (res && res.success) {
      const leaves = res.data.data || res.data || [];
      if (Array.isArray(leaves) && leaves.length > 0) {
        leaveBody.innerHTML = leaves.map(l => {
          let durationTag = '';
          if (l.leave_duration === 'half_day') {
              durationTag = `<br><span style="font-size:0.75rem; color:#888;">Half Day (${l.half_day_session === 'morning' ? 'Morning' : 'Afternoon'})</span>`;
          }
          return `<tr>
          <td><span class="badge badge-info">${l.leave_type || 'Leave'}</span>${durationTag}</td>
          <td>${l.start_date || ''}</td>
          <td>${l.end_date || ''}</td>
          <td style="font-size:0.85rem">${l.reason || '--'}</td>
          <td>${getStatusBadge(l.status)}</td>
        </tr>`;
        }).join('');
      } else {
        leaveBody.innerHTML = '<tr><td colspan="5" class="table-empty">No leave requests</td></tr>';
      }
    } else {
      leaveBody.innerHTML = '<tr><td colspan="5" class="table-empty">No leave requests</td></tr>';
    }
  } catch (err) {
    console.error('Leave requests error:', err);
    leaveBody.innerHTML = '<tr><td colspan="5" class="table-empty">No leave requests</td></tr>';
  }

  // Load WFH requests
  const wfhBody = document.getElementById('myWfhTableBody');
  wfhBody.innerHTML = '<tr><td colspan="4" class="table-empty">Loading...</td></tr>';

  try {
    const res = await apiCall('/api/employee/remote-requests');
    if (res && res.success) {
      const wfhs = res.data.data || res.data || [];
      if (Array.isArray(wfhs) && wfhs.length > 0) {
        wfhBody.innerHTML = wfhs.map(w => `<tr>
          <td>${w.start_date || ''}</td>
          <td>${w.end_date || ''}</td>
          <td style="font-size:0.85rem">${w.reason || '--'}</td>
          <td>${getStatusBadge(w.status)}</td>
        </tr>`).join('');
      } else {
        wfhBody.innerHTML = '<tr><td colspan="4" class="table-empty">No WFH requests</td></tr>';
      }
    } else {
      wfhBody.innerHTML = '<tr><td colspan="4" class="table-empty">No WFH requests</td></tr>';
    }
  } catch (err) {
    console.error('WFH requests error:', err);
    wfhBody.innerHTML = '<tr><td colspan="4" class="table-empty">No WFH requests</td></tr>';
  }
}

// ==================== BROWSER NOTIFICATION REMINDERS ====================
let notificationCheckTimer = null;
let userWorkFromTime = '09:00';
let userWorkToTime = '18:00';

async function initBrowserNotificationSystem() {
  // Request notification permission if not yet granted/denied
  if ('Notification' in window) {
    if (Notification.permission !== 'granted' && Notification.permission !== 'denied') {
      try {
        Notification.requestPermission();
      } catch (e) {}
    }
  }

  // Fetch session data to get user's assigned work_from_time and work_to_time
  try {
    const sessionRes = await apiCall('/session');
    if (sessionRes && sessionRes.success && sessionRes.session) {
      if (sessionRes.session.work_from_time) userWorkFromTime = sessionRes.session.work_from_time;
      if (sessionRes.session.work_to_time) userWorkToTime = sessionRes.session.work_to_time;
    }
  } catch (e) {}

  // Check every 30 seconds
  if (notificationCheckTimer) clearInterval(notificationCheckTimer);
  notificationCheckTimer = setInterval(checkAttendanceNotificationReminders, 30000);
  checkAttendanceNotificationReminders();
}

async function checkAttendanceNotificationReminders() {
  const user = getCurrentUser();
  if (!user || !user.userId) return;

  const now = new Date();
  const hours = String(now.getHours()).padStart(2, '0');
  const minutes = String(now.getMinutes()).padStart(2, '0');
  const currentTimeStr = `${hours}:${minutes}`;
  const todayStr = now.toISOString().split('T')[0];

  const lastCheckInNoticeKey = `notified_checkin_${user.userId}_${todayStr}`;
  const lastCheckOutNoticeKey = `notified_checkout_${user.userId}_${todayStr}`;

  try {
    const res = await apiCall('/api/employee/attendance?user_id=' + user.userId);
    if (!res || !res.success) return;

    const records = res.data || [];
    const todayRecord = records.find(r => r.date === todayStr);

    const hasCheckedIn = todayRecord && todayRecord.check_in_time;
    const hasCheckedOut = todayRecord && todayRecord.check_out_time;

    // Reminder 1: Check In Reminder when time reaches userWorkFromTime and user hasn't checked in
    if (currentTimeStr >= userWorkFromTime && !hasCheckedIn && !localStorage.getItem(lastCheckInNoticeKey)) {
      triggerBrowserNotification(
        '⏰ Attendance Check-In Reminder',
        `It is ${currentTimeStr}! Please mark your check-in attendance now.`
      );
      localStorage.setItem(lastCheckInNoticeKey, 'true');
    }

    // Reminder 2: Check Out Reminder when time reaches userWorkToTime and user hasn't checked out yet
    if (currentTimeStr >= userWorkToTime && hasCheckedIn && !hasCheckedOut && !localStorage.getItem(lastCheckOutNoticeKey)) {
      triggerBrowserNotification(
        '🏁 Attendance Check-Out Reminder',
        `It is ${currentTimeStr}! Your work day ends at ${userWorkToTime}. Please mark your check-out attendance.`
      );
      localStorage.setItem(lastCheckOutNoticeKey, 'true');
    }
  } catch (e) {
    // Silent catch
  }
}

function triggerBrowserNotification(title, body) {
  // Show in-app toast
  toast(body, 'info');

  // Trigger OS/Browser push notification if granted
  if ('Notification' in window && Notification.permission === 'granted') {
    try {
      new Notification(title, {
        body: body,
        icon: '/favicon.ico',
        tag: 'attendance-reminder'
      });
    } catch (e) {}
  }
}

// ==================== HOLIDAYS ====================
async function loadEmployeeHolidays() {
  const tbody = document.getElementById('employeeHolidaysTableBody');
  tbody.innerHTML = '<tr><td colspan="2" class="table-empty">Loading holidays...</td></tr>';
  try {
    const res = await apiCall('/api/employee/holidays');
    if (res && res.success) {
      const responseData = res.data.data || res.data;
      const holidays = responseData.holidays || [];
      if (holidays.length === 0) {
        tbody.innerHTML = '<tr><td colspan="2" class="table-empty">No holidays found</td></tr>';
      } else {
        tbody.innerHTML = holidays.map(h => `<tr>
          <td>${h.holiday_date}</td>
          <td>${h.holiday_name}</td>
        </tr>`).join('');
      }
    } else {
      tbody.innerHTML = '<tr><td colspan="2" class="table-empty">Failed to load holidays</td></tr>';
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="2" class="table-empty">Error loading holidays</td></tr>';
  }
}

