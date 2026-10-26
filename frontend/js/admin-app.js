/* Admin Dashboard Application Logic */

let attendanceMap = null;

let allEmployees = [];
let companyHolidays = {};

// -- Init --
document.addEventListener('DOMContentLoaded', () => {
  requireAuth();
  requireAdmin();
  const user = getCurrentUser();
  document.getElementById('sidebarUserName').textContent = user.employeeName || user.username;
  document.getElementById('userAvatar').textContent = (user.employeeName || 'A')[0].toUpperCase();
  
  // Initialize date pickers with holidays
  fetchHolidaysForDatePickers().then(() => {
    initHolidayDatePickers();
    loadOverview();
  });
});

async function fetchHolidaysForDatePickers() {
  try {
    const res = await apiCall('/api/admin/holidays');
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
      // Create local YYYY-MM-DD string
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

  // Initialize Admin Attendance Date picker
  if (document.getElementById('attendanceDate')) {
    flatpickr("#attendanceDate", {
      ...commonConfig,
      defaultDate: "today",
      onChange: function(selectedDates, dateStr, instance) {
        // Option to trigger update here, though there's a filter button in UI
      }
    });
  }
  
  if (document.getElementById('newHolidayDate')) {
    flatpickr("#newHolidayDate", {
      ...commonConfig,
      minDate: "today"
    });
  }
}


// -- Section Navigation --
function showSection(section, btn) {
  document.querySelectorAll('.section-content').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('.sidebar-nav .nav-link').forEach(el => el.classList.remove('active'));
  document.getElementById('section-' + section).classList.add('active');
  if (btn) btn.classList.add('active');

  const titles = {overview:'Dashboard',employees:'Employees',attendance:'Attendance',leaves:'Leave Requests',wfh:'WFH Requests',holidays:'Holidays', 'employee-wise': 'Employee-Wise Attendance', 'monthly-report': 'Monthly Report'};
  document.getElementById('pageTitle').textContent = titles[section] || 'Dashboard';

  if (section === 'employees' || section === 'employee-wise') loadEmployeesList();
  if (section === 'attendance') { loadAttendanceData(); initAttendanceMap(); }
  if (section === 'leaves') loadLeaveData();
  if (section === 'wfh') loadWfhData();

  if (section === 'holidays') loadHolidayData();
  if (section === 'monthly-report') { populateMonthSelector(); loadMonthlyReport(); }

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

// -- Modal helpers --
function openModal(id) { document.getElementById(id).classList.add('active'); }
function closeModal(id) { document.getElementById(id).classList.remove('active'); }
function openCreateEmployeeModal() { openModal('createEmployeeModal'); }
function openAddHolidayModal() { openModal('addHolidayModal'); }

// -- Toggle sidebar on mobile --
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

// -- Logout --
function handleLogout() { if (confirm('Are you sure you want to logout?')) logout(); }

// ==================== OVERVIEW ====================
async function loadOverview() {
  try {
    const today = new Date().toISOString().split('T')[0];
    const isSunday = new Date().getDay() === 0;

    let employees = [];
    const empRes = await apiCall('/api/admin/employees');
    if (empRes && empRes.success && empRes.data) {
      employees = empRes.data.data || empRes.data || [];
      allEmployees = employees;
      document.getElementById('statTotalEmployees').textContent = employees.length;
    }

    let records = [];
    let todayRecords = [];
    const attRes = await apiCall('/api/admin/attendance');
    if (attRes && attRes.success && attRes.data) {
      records = attRes.data.data || attRes.data || [];
      todayRecords = records.filter(r => r.date === today);
      document.getElementById('statTodayPresent').textContent = todayRecords.length;

      // Recent attendance table
      const recent = records.slice(0, 5);
      const tbody = document.getElementById('recentAttendanceBody');
      if (recent.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="table-empty">No records yet</td></tr>';
      } else {
        tbody.innerHTML = recent.map(r => {
          let tMins = 0;
          let s1 = calculateDuration(r.check_in_time, r.check_out_time);
          if (s1 > 0) tMins += s1;
          let s2 = calculateDuration(r.s2_check_in_time, r.s2_check_out_time);
          if (s2 > 0) tMins += s2;
          let s3 = calculateDuration(r.s3_check_in_time, r.s3_check_out_time);
          if (s3 > 0) tMins += s3;
          let durStr = tMins > 0 ? formatDuration(tMins) : '--';
          // Determine status: 'Complete' only when no session is still active
          const anySessionActive = (r.check_in_time && !r.check_out_time) ||
            (r.s2_check_in_time && !r.s2_check_out_time) ||
            (r.s3_check_in_time && !r.s3_check_out_time);
          const statusLabel = (!anySessionActive && r.check_out_time) ? 'Complete' : 'In Progress';
          const statusBadgeClass = (!anySessionActive && r.check_out_time) ? 'success' : 'pending';
          
          return `<tr>
          <td>${r.employee_name || 'Unknown'}</td>
          <td>${r.date || ''}</td>
          <td>${formatTime(r.check_in_time) || '--'}</td>
          <td><strong style="color:#333;">${durStr}</strong></td>
          <td><span class="badge badge-${statusBadgeClass}">${statusLabel}</span></td>
        </tr>`;
        }).join('');
      }
    }

    // Fetch company holidays to check if today is a holiday
    let isHoliday = false;
    try {
      const holRes = await apiCall('/api/admin/holidays');
      if (holRes && holRes.success) {
        const respData = holRes.data.data || holRes.data;
        const holidays = respData.holidays || [];
        if (holidays.some(h => h.holiday_date === today)) {
          isHoliday = true;
        }
      }
    } catch (e) {}

    // Leave requests
    let pendingCount = 0;
    let pendingLeaves = [];
    let allLeaves = [];

    const leaveRes = await apiCall('/api/admin/leave-requests');
    if (leaveRes && leaveRes.success) {
      let leaves = leaveRes.data.data || leaveRes.data || [];
      if (leaves.pending_requests) leaves = leaves.pending_requests;
      if (!Array.isArray(leaves)) leaves = [];
      allLeaves = leaves;
      pendingLeaves = leaves.filter(l => (l.status || '').toLowerCase() === 'pending');
      pendingCount += pendingLeaves.length;
      if (pendingLeaves.length > 0) {
        document.getElementById('leaveBadge').style.display = '';
        document.getElementById('leaveBadge').textContent = pendingLeaves.length;
      }
    }

    // Calculate Leave Today (Approved Leaves active today)
    const approvedLeavesToday = allLeaves.filter(l => 
      (l.status || '').toLowerCase() === 'approved' && today >= l.start_date && today <= l.end_date
    );
    const leaveUserIds = new Set(approvedLeavesToday.map(l => String(l.user_id)));
    const leaveTodayCount = leaveUserIds.size;
    const leaveStatEl = document.getElementById('statTodayLeave');
    if (leaveStatEl) leaveStatEl.textContent = leaveTodayCount;

    // Calculate Absent Today
    const presentUserIds = new Set(todayRecords.map(r => String(r.user_id)));
    let absentTodayCount = 0;
    let absentEmployees = [];
    if (!isSunday && !isHoliday && employees.length > 0) {
      absentEmployees = employees.filter(e => {
        const uid = String(e.user_id);
        return !presentUserIds.has(uid) && !leaveUserIds.has(uid);
      });
      absentTodayCount = absentEmployees.length;
    }
    const absentStatEl = document.getElementById('statTodayAbsent');
    if (absentStatEl) absentStatEl.textContent = absentTodayCount;

    // WFH requests
    let pendingWfh = [];
    const wfhRes = await apiCall('/api/admin/remote-requests');
    if (wfhRes && wfhRes.success) {
      let wfhs = wfhRes.data.data || wfhRes.data || [];
      if (wfhs.remote_requests) wfhs = wfhs.remote_requests;
      if (!Array.isArray(wfhs)) wfhs = [];
      pendingWfh = wfhs.filter(w => (w.status || '').toLowerCase() === 'pending');
      pendingCount += pendingWfh.length;
      if (pendingWfh.length > 0) {
        document.getElementById('wfhBadge').style.display = '';
        document.getElementById('wfhBadge').textContent = pendingWfh.length;
      }
    }

    document.getElementById('statPendingRequests').textContent = pendingCount;

    // Save overview state for stat popups
    window.overviewData = {
      employees,
      todayRecords,
      approvedLeavesToday,
      absentEmployees,
      pendingLeaves,
      pendingWfh,
      isSunday,
      isHoliday
    };

  } catch (err) {
    console.error('Error loading overview:', err);
  }
}

// ==================== STAT DETAILS POPUP ====================
function openStatDetailsModal(type) {
  const data = window.overviewData || {};
  const titleEl = document.getElementById('statDetailsModalTitle');
  const headEl = document.getElementById('statDetailsHead');
  const bodyEl = document.getElementById('statDetailsBody');

  if (!titleEl || !headEl || !bodyEl) return;

  if (type === 'total') {
    const list = data.employees || [];
    titleEl.textContent = `Total Employees (${list.length})`;
    headEl.innerHTML = `<tr><th>#</th><th>Employee Name</th><th>Email / Username</th><th>Role</th></tr>`;
    if (list.length === 0) {
      bodyEl.innerHTML = `<tr><td colspan="4" class="table-empty">No employees found</td></tr>`;
    } else {
      bodyEl.innerHTML = list.map((e, i) => `<tr>
        <td>${i + 1}</td>
        <td><strong>${e.full_name || e.name || e.username || 'Employee'}</strong></td>
        <td>${e.email || e.username || '--'}</td>
        <td><span class="badge badge-info">${e.role || 'Employee'}</span></td>
      </tr>`).join('');
    }
  } else if (type === 'present') {
    const list = data.todayRecords || [];
    titleEl.textContent = `Present Today (${list.length})`;
    headEl.innerHTML = `<tr><th>#</th><th>Employee Name</th><th>Check In</th><th>Check Out</th><th>Check In Location</th></tr>`;
    if (list.length === 0) {
      bodyEl.innerHTML = `<tr><td colspan="5" class="table-empty">No employees checked in today yet</td></tr>`;
    } else {
      bodyEl.innerHTML = list.map((r, i) => {
        let locText = formatAddress(r.check_in_address);
        if (locText === '--' && r.check_in_latitude && r.check_in_longitude) {
          locText = `<span class="geo-address-cell" data-lat="${r.check_in_latitude}" data-lon="${r.check_in_longitude}" data-multiline="false">--</span>`;
        }
        return `<tr>
        <td>${i + 1}</td>
        <td><strong>${r.employee_name || 'Employee'}</strong></td>
        <td><span class="badge badge-success">${formatTime(r.check_in_time) || '--'}</span></td>
        <td>${r.check_out_time ? formatTime(r.check_out_time) : '<span class="badge badge-pending">In Progress</span>'}</td>
        <td style="font-size:0.85rem;">${locText}</td>
      </tr>`;
      }).join('');
      autoResolveGeoAddresses();
    }
  } else if (type === 'leave') {
    const list = data.approvedLeavesToday || [];
    titleEl.textContent = `Leave Today (${list.length})`;
    headEl.innerHTML = `<tr><th>#</th><th>Employee Name</th><th>Leave Type</th><th>Duration</th><th>Reason</th></tr>`;
    if (list.length === 0) {
      bodyEl.innerHTML = `<tr><td colspan="5" class="table-empty">No employees on approved leave today</td></tr>`;
    } else {
      bodyEl.innerHTML = list.map((l, i) => `<tr>
        <td>${i + 1}</td>
        <td><strong>${l.employee_name || l.user_name || 'Employee'}</strong></td>
        <td><span class="badge badge-info">${l.leave_type || 'Leave'}</span></td>
        <td>${l.start_date} to ${l.end_date}</td>
        <td>${l.reason || '--'}</td>
      </tr>`).join('');
    }
  } else if (type === 'absent') {
    const list = data.absentEmployees || [];
    if (data.isSunday) {
      titleEl.textContent = `Absent Today (Sunday - Non-Working Day)`;
      headEl.innerHTML = `<tr><th>Notice</th></tr>`;
      bodyEl.innerHTML = `<tr><td style="text-align:center; padding:1.5rem; color:#8e44ad; font-weight:600;">Today is Sunday. Employees are not marked absent.</td></tr>`;
    } else if (data.isHoliday) {
      titleEl.textContent = `Absent Today (Company Holiday)`;
      headEl.innerHTML = `<tr><th>Notice</th></tr>`;
      bodyEl.innerHTML = `<tr><td style="text-align:center; padding:1.5rem; color:#27ae60; font-weight:600;">Today is a Company Holiday. Employees are not marked absent.</td></tr>`;
    } else {
      titleEl.textContent = `Absent Today (${list.length})`;
      headEl.innerHTML = `<tr><th>#</th><th>Employee Name</th><th>Username / Email</th><th>Status</th></tr>`;
      if (list.length === 0) {
        bodyEl.innerHTML = `<tr><td colspan="4" class="table-empty" style="color:#2ecc71; font-weight:600;">All employees are present or on approved leave today! 🎉</td></tr>`;
      } else {
        bodyEl.innerHTML = list.map((e, i) => `<tr>
          <td>${i + 1}</td>
          <td><strong>${e.full_name || e.name || e.username || 'Employee'}</strong></td>
          <td>${e.username || e.email || '--'}</td>
          <td><span class="badge badge-danger" style="background:#e74c3c; color:white;">Absent</span></td>
        </tr>`).join('');
      }
    }
  } else if (type === 'pending') {
    const pLeaves = data.pendingLeaves || [];
    const pWfhs = data.pendingWfh || [];
    const total = pLeaves.length + pWfhs.length;
    titleEl.textContent = `Pending Requests (${total})`;
    headEl.innerHTML = `<tr><th>#</th><th>Type</th><th>Employee Name</th><th>Dates</th><th>Reason</th></tr>`;
    if (total === 0) {
      bodyEl.innerHTML = `<tr><td colspan="5" class="table-empty">No pending requests</td></tr>`;
    } else {
      let html = '';
      let idx = 1;
      pLeaves.forEach(l => {
        html += `<tr>
          <td>${idx++}</td>
          <td><span class="badge badge-warning">Leave Request</span></td>
          <td><strong>${l.employee_name || 'Employee'}</strong></td>
          <td>${l.start_date} to ${l.end_date}</td>
          <td>${l.reason || '--'}</td>
        </tr>`;
      });
      pWfhs.forEach(w => {
        html += `<tr>
          <td>${idx++}</td>
          <td><span class="badge badge-info">WFH Request</span></td>
          <td><strong>${w.employee_name || 'Employee'}</strong></td>
          <td>${w.start_date} to ${w.end_date}</td>
          <td>${w.reason || '--'}</td>
        </tr>`;
      });
      bodyEl.innerHTML = html;
    }
  }

  openModal('statDetailsModal');
}

// ==================== EMPLOYEES ====================
async function loadEmployeesList() {
  const tbody = document.getElementById('employeesTableBody');
  const tbodyWise = document.getElementById('employeeWiseTableBody');
  tbody.innerHTML = '<tr><td colspan="5" class="table-empty">Loading...</td></tr>';
  if (tbodyWise) tbodyWise.innerHTML = '<tr><td colspan="4" class="table-empty">Loading...</td></tr>';
  try {
    const res = await apiCall('/api/admin/employees');
    if (res && res.success) {
      const employees = res.data.data || res.data || [];
      allEmployees = employees;
      renderEmployees(employees);
      if (tbodyWise) renderEmployeeWise(employees);
    } else {
      const errMsg = (res && res.data && res.data.message) || (res && res.message) || (res && res.error) || 'Failed to load employees';
      tbody.innerHTML = `<tr><td colspan="5" class="table-empty">${errMsg}</td></tr>`;
      if (tbodyWise) tbodyWise.innerHTML = `<tr><td colspan="4" class="table-empty">${errMsg}</td></tr>`;
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="5" class="table-empty">Failed to load</td></tr>';
    if (tbodyWise) tbodyWise.innerHTML = '<tr><td colspan="4" class="table-empty">Failed to load</td></tr>';
  }
}

function renderEmployees(list) {
  const tbody = document.getElementById('employeesTableBody');
  if (list.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" class="table-empty">No employees found</td></tr>';
    return;
  }
  tbody.innerHTML = list.map(emp => `<tr>
    <td><strong>${emp.employee_name || emp.username}</strong></td>
    <td>${emp.username}</td>
    <td>${emp.department || 'General'}</td>
    <td><span class="badge badge-${emp.role === 'admin' ? 'admin' : 'employee'}">${emp.role}</span></td>
    <td>
      <div class="btn-group">
        <button class="btn btn-sm btn-outline" onclick="openEditEmployee(${emp.user_id})">Edit</button>
        <button class="btn btn-sm btn-danger" onclick="removeEmployee(${emp.user_id}, '${emp.employee_name}')">Delete</button>
      </div>
    </td>
  </tr>`).join('');
}

function renderEmployeeWise(list) {
  const tbody = document.getElementById('employeeWiseTableBody');
  if (list.length === 0) {
    tbody.innerHTML = '<tr><td colspan="4" class="table-empty">No employees found</td></tr>';
    return;
  }
  tbody.innerHTML = list.map(emp => `<tr>
    <td><strong>${emp.employee_name || emp.username}</strong></td>
    <td>${emp.username}</td>
    <td>${emp.department || 'General'}</td>
    <td>
      <button class="btn btn-sm btn-info" onclick="openEmployeeProfile(${emp.user_id}, '${emp.employee_name || emp.username}')">View Details</button>
    </td>
  </tr>`).join('');
}

function filterEmployees(query) {
  const q = query.toLowerCase();
  const filtered = allEmployees.filter(e =>
    (e.employee_name || '').toLowerCase().includes(q) ||
    (e.username || '').toLowerCase().includes(q) ||
    (e.department || '').toLowerCase().includes(q)
  );
  renderEmployees(filtered);
}

function filterEmployeeWise(query) {
  const q = query.toLowerCase();
  const filtered = allEmployees.filter(e =>
    (e.employee_name || '').toLowerCase().includes(q) ||
    (e.username || '').toLowerCase().includes(q) ||
    (e.department || '').toLowerCase().includes(q)
  );
  renderEmployeeWise(filtered);
}

window.currentProfileFullGrid = [];
window.currentProfileEmployeeName = '';

async function openEmployeeProfile(userId, employeeName) {
  window.currentProfileEmployeeName = employeeName;
  document.getElementById('profileModalTitle').textContent = `Profile: ${employeeName}`;
  document.getElementById('employeeProfileModal').classList.add('active');
  
  // Reset tables
  document.getElementById('profileAttendanceBody').innerHTML = '<tr><td colspan="7" class="table-empty">Loading 45-day history...</td></tr>';
  document.getElementById('profileLeaveBody').innerHTML = '<tr><td colspan="3" class="table-empty">Loading...</td></tr>';
  document.getElementById('profileWfhBody').innerHTML = '<tr><td colspan="2" class="table-empty">Loading...</td></tr>';

  try {
    const [attRes, holRes, leaveRes, wfhRes] = await Promise.all([
      apiCall(`/api/employee/attendance?user_id=${userId}`),
      apiCall(`/api/admin/holidays`),
      apiCall(`/api/employee/leave-requests?user_id=${userId}`),
      apiCall(`/api/employee/remote-requests?user_id=${userId}`)
    ]);

    // Parse attendance
    const attList = (attRes && !attRes.success && Array.isArray(attRes)) ? attRes : (attRes && attRes.data ? attRes.data : []);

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

    // Find employee join date from allEmployees array
    let joinDate = null;
    const emp = allEmployees.find(e => String(e.user_id) === String(userId));
    if (emp && emp.created_at) {
      joinDate = emp.created_at;
    }

    // Build 45-day continuous grid
    const fullGrid = buildFullAttendanceGrid(attList, holidaysList, leaveList, wfhList, 45, joinDate);
    window.currentProfileFullGrid = fullGrid;

    // Render 45-day attendance table
    const attBody = document.getElementById('profileAttendanceBody');
    if (fullGrid.length === 0) {
      attBody.innerHTML = '<tr><td colspan="7" class="table-empty">No records</td></tr>';
    } else {
      attBody.innerHTML = fullGrid.map(r => {
        let checkinPhotoHtml = r.image_path_checkin ? `<span style="cursor:pointer; font-size:1.1rem; margin-right:4px;" title="View Check-In Photo (S1)" onclick="viewPhotoModal('${r.image_path_checkin}', 'Check-In Photo (S1) — ${employeeName}', 'Date: ${r.date} | Time: ${formatTime(r.check_in_time) || ''}')">📥📷</span>` : '';
        if (r.s2_image_path_checkin) checkinPhotoHtml += `<span style="cursor:pointer; font-size:1.1rem; margin-right:4px;" title="View Check-In Photo (S2)" onclick="viewPhotoModal('${r.s2_image_path_checkin}', 'Check-In Photo (S2) — ${employeeName}', 'Date: ${r.date} | Time: ${formatTime(r.s2_check_in_time) || ''}')">📥📷2</span>`;
        if (r.s3_image_path_checkin) checkinPhotoHtml += `<span style="cursor:pointer; font-size:1.1rem; margin-right:4px;" title="View Check-In Photo (S3)" onclick="viewPhotoModal('${r.s3_image_path_checkin}', 'Check-In Photo (S3) — ${employeeName}', 'Date: ${r.date} | Time: ${formatTime(r.s3_check_in_time) || ''}')">📥📷3</span>`;
        
        let checkoutPhotoHtml = r.image_path_checkout ? `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-Out Photo (S1)" onclick="viewPhotoModal('${r.image_path_checkout}', 'Check-Out Photo (S1) — ${employeeName}', 'Date: ${r.date} | Time: ${formatTime(r.check_out_time) || ''}')">📤📷</span>` : '';
        if (r.s2_image_path_checkout) checkoutPhotoHtml += `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-Out Photo (S2)" onclick="viewPhotoModal('${r.s2_image_path_checkout}', 'Check-Out Photo (S2) — ${employeeName}', 'Date: ${r.date} | Time: ${formatTime(r.s2_check_out_time) || ''}')">📤📷2</span>`;
        if (r.s3_image_path_checkout) checkoutPhotoHtml += `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-Out Photo (S3)" onclick="viewPhotoModal('${r.s3_image_path_checkout}', 'Check-Out Photo (S3) — ${employeeName}', 'Date: ${r.date} | Time: ${formatTime(r.s3_check_out_time) || ''}')">📤📷3</span>`;
        
        const isParttime = (currentProfileData && (currentProfileData.role === 'parttime' || currentProfileData.role === 'student')) || !!r.s2_check_in_time || !!r.s3_check_in_time;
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

        // Badge styling for non-present status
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
          <td style="font-size:0.75rem; line-height:1.4;">${checkinLocMultiline}</td>
          <td style="font-size:0.75rem; line-height:1.4;">${outAddressMultiline}</td>
          <td><div style="display:flex; gap:4px; align-items:center; justify-content:center;">${checkinPhotoHtml}${checkoutPhotoHtml}</div></td>
        </tr>`;
      }).join('');
      autoResolveGeoAddresses();
    }

    // Render Leaves
    const leaveBody = document.getElementById('profileLeaveBody');
    if (leaveList.length === 0) leaveBody.innerHTML = '<tr><td colspan="3" class="table-empty">No records</td></tr>';
    else {
      leaveBody.innerHTML = leaveList.map(r => `<tr>
        <td><span class="badge badge-info">${r.leave_type || 'Leave'}</span></td>
        <td style="font-size:0.8rem">${r.start_date} to ${r.end_date}</td>
        <td><span class="badge badge-${(r.status||'').toLowerCase()}">${r.status}</span></td>
      </tr>`).join('');
    }

    // Render WFH
    const wfhBody = document.getElementById('profileWfhBody');
    if (wfhList.length === 0) wfhBody.innerHTML = '<tr><td colspan="2" class="table-empty">No records</td></tr>';
    else {
      wfhBody.innerHTML = wfhList.map(r => `<tr>
        <td style="font-size:0.8rem">${r.start_date} to ${r.end_date}</td>
        <td><span class="badge badge-${(r.status||'').toLowerCase()}">${r.status}</span></td>
      </tr>`).join('');
    }

  } catch (e) {
    console.error('Error loading employee profile history:', e);
    document.getElementById('profileAttendanceBody').innerHTML = '<tr><td colspan="7" class="table-empty">Error loading data</td></tr>';
  }
}

function downloadCurrentProfileExcel() {
  if (!window.currentProfileFullGrid || window.currentProfileFullGrid.length === 0) {
    toast('No attendance data available to download', 'warning');
    return;
  }
  const empName = window.currentProfileEmployeeName || 'Employee';
  const cleanName = empName.replace(/[^a-zA-Z0-9_-]/g, '_');
  const filename = `Attendance_${cleanName}_Last45Days.csv`;
  downloadAttendanceAsCSV(filename, window.currentProfileFullGrid);
  toast(`Downloaded 45-Day Attendance Excel for ${empName}`, 'success');
}

async function createEmployee() {
  const name = document.getElementById('newEmpName').value.trim();
  const username = document.getElementById('newEmpUsername').value.trim();
  const password = document.getElementById('newEmpPassword').value;
  const dept = document.getElementById('newEmpDept').value.trim() || 'General';
  const email = document.getElementById('newEmpEmail').value.trim();
  const phone = document.getElementById('newEmpPhone').value.trim();
  const role = document.getElementById('newEmpRole').value;
  const workFrom = document.getElementById('newEmpWorkFrom').value || '09:00';
  const workTo = document.getElementById('newEmpWorkTo').value || '18:00';

  if (!name || !username || !password) { toast('Please fill all required fields', 'error'); return; }

  const res = await apiCall('/api/admin/employees', {
    method: 'POST',
    body: JSON.stringify({ 
      employee_name: name, username, password, department: dept, email, phone, role,
      work_from_time: workFrom, work_to_time: workTo
    })
  });

  if (res && res.success) {
    toast('Employee created successfully', 'success');
    closeModal('createEmployeeModal');
    document.getElementById('newEmpName').value = '';
    document.getElementById('newEmpUsername').value = '';
    document.getElementById('newEmpPassword').value = '';
    loadEmployeesList();
    loadOverview();
  } else {
    toast((res && res.data && res.data.message) || 'Failed to create employee', 'error');
  }
}

async function openEditEmployee(userId) {
  const res = await apiCall('/api/admin/employees/' + userId);
  if (res && res.success) {
    const emp = res.data.data || res.data;
    document.getElementById('editEmpId').value = userId;
    document.getElementById('editEmpName').value = emp.employee_name || '';
    document.getElementById('editEmpDept').value = emp.department || 'General';
    document.getElementById('editEmpEmail').value = emp.email || '';
    document.getElementById('editEmpPhone').value = emp.phone || '';
    document.getElementById('editEmpPassword').value = '';
    document.getElementById('editEmpWorkFrom').value = emp.work_from_time ? String(emp.work_from_time).substring(0, 5) : '09:00';
    document.getElementById('editEmpWorkTo').value = emp.work_to_time ? String(emp.work_to_time).substring(0, 5) : '18:00';
    openModal('editEmployeeModal');
  }
}

async function updateEmployee() {
  const userId = document.getElementById('editEmpId').value;
  const data = {
    employee_name: document.getElementById('editEmpName').value.trim(),
    department: document.getElementById('editEmpDept').value.trim(),
    email: document.getElementById('editEmpEmail').value.trim(),
    phone: document.getElementById('editEmpPhone').value.trim(),
    work_from_time: document.getElementById('editEmpWorkFrom').value || '09:00',
    work_to_time: document.getElementById('editEmpWorkTo').value || '18:00'
  };
  const pw = document.getElementById('editEmpPassword').value;
  if (pw) data.password = pw;

  const res = await apiCall('/api/admin/employees/' + userId, { method: 'PUT', body: JSON.stringify(data) });
  if (res && res.success) {
    toast('Employee updated', 'success');
    closeModal('editEmployeeModal');
    loadEmployeesList();
  } else {
    toast('Failed to update employee', 'error');
  }
}

async function removeEmployee(userId, name) {
  if (!confirm('Are you sure you want to delete ' + name + '?')) return;
  const res = await apiCall('/api/admin/employees/' + userId, { method: 'DELETE' });
  if (res && res.success) {
    toast('Employee deleted', 'success');
    loadEmployeesList();
    loadOverview();
  } else {
    toast('Failed to delete employee', 'error');
  }
}

// ==================== ATTENDANCE ====================
function initAttendanceMap() {
  if (attendanceMap) return;
  setTimeout(() => {
    attendanceMap = L.map('attendanceMap').setView([13.0827, 80.2707], 12);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap'
    }).addTo(attendanceMap);
  }, 100);
}

let currentFilteredAttendance = [];

async function loadAttendanceData() {
  const tbody = document.getElementById('attendanceTableBody');
  tbody.innerHTML = '<tr><td colspan="8" class="table-empty">Loading...</td></tr>';
  try {
    const res = await apiCall('/api/admin/attendance');
    if (res && res.success) {
      const records = res.data.data || res.data || [];
      const dateFilter = document.getElementById('attendanceDate').value;
      const filtered = dateFilter ? records.filter(r => r.date === dateFilter) : [];
      currentFilteredAttendance = filtered;

      if (filtered.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" class="table-empty">No records found</td></tr>';
      } else {
        tbody.innerHTML = filtered.map((r, index) => {
          let checkinLocMultiline = formatAddressMultiline(r.check_in_address);
          if (checkinLocMultiline === '--' && r.check_in_latitude && r.check_in_longitude) {
            checkinLocMultiline = `<span class="geo-address-cell" data-lat="${r.check_in_latitude}" data-lon="${r.check_in_longitude}" data-multiline="true">--</span>`;
          }

          let outAddressMultiline = formatAddressMultiline(r.check_out_address);
          if (outAddressMultiline === '--' && r.check_out_latitude && r.check_out_longitude) {
            outAddressMultiline = `<span class="geo-address-cell" data-lat="${r.check_out_latitude}" data-lon="${r.check_out_longitude}" data-multiline="true">--</span>`;
          }

          const isParttime = r.role === 'parttime' || r.role === 'student' || !!r.s2_check_in_time || !!r.s3_check_in_time;
          let checkinTimeDisplay = '';
          if (r.check_in_time) checkinTimeDisplay += (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 1: </span>' : '') + formatTime(r.check_in_time);
          if (r.s2_check_in_time) checkinTimeDisplay += '<br>' + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 2: </span>' : '') + formatTime(r.s2_check_in_time);
          if (r.s3_check_in_time) checkinTimeDisplay += '<br>' + (isParttime ? '<span style="font-size:0.75rem;color:#888;">Session 3: </span>' : '') + formatTime(r.s3_check_in_time);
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

          return `<tr>
          <td>${r.employee_name || 'Unknown'}</td>
          <td>${r.date || ''}</td>
          <td>${checkinTimeDisplay}</td>
          <td>${checkoutTimeDisplay}</td>
          <td>${durationDisplay}</td>
          <td style="font-size:0.75rem; line-height:1.4;">${checkinLocMultiline}</td>
          <td style="font-size:0.75rem; line-height:1.4;">${outAddressMultiline}</td>
          <td style="position:relative;" class="action-cell">
            <div style="display:inline-flex; align-items:center; gap:4px;">
              <button class="btn btn-sm btn-outline" onclick="toggleAttendanceMenu(${index})" style="padding:2px 8px; font-weight:bold;">⋮</button>
              ${r.image_path_checkin ? `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-In Photo (S1)" onclick="viewPhotoModal('${r.image_path_checkin}', 'Check-In Photo (S1)', 'Date: ${r.date}')">📥📷</span>` : ''}
              ${r.s2_image_path_checkin ? `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-In Photo (S2)" onclick="viewPhotoModal('${r.s2_image_path_checkin}', 'Check-In Photo (S2)', 'Date: ${r.date}')">📥📷2</span>` : ''}
              ${r.s3_image_path_checkin ? `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-In Photo (S3)" onclick="viewPhotoModal('${r.s3_image_path_checkin}', 'Check-In Photo (S3)', 'Date: ${r.date}')">📥📷3</span>` : ''}
              ${r.image_path_checkout ? `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-Out Photo (S1)" onclick="viewPhotoModal('${r.image_path_checkout}', 'Check-Out Photo (S1)', 'Date: ${r.date}')">📤📷</span>` : ''}
              ${r.s2_image_path_checkout ? `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-Out Photo (S2)" onclick="viewPhotoModal('${r.s2_image_path_checkout}', 'Check-Out Photo (S2)', 'Date: ${r.date}')">📤📷2</span>` : ''}
              ${r.s3_image_path_checkout ? `<span style="cursor:pointer; font-size:1.1rem;" title="View Check-Out Photo (S3)" onclick="viewPhotoModal('${r.s3_image_path_checkout}', 'Check-Out Photo (S3)', 'Date: ${r.date}')">📤📷3</span>` : ''}
            </div>
            <div id="attMenu_${index}" style="display:none; position:absolute; right:10px; top:100%; background:white; border:1px solid #ddd; box-shadow:0 4px 6px rgba(0,0,0,0.1); border-radius:4px; z-index:1000; padding:5px; min-width:160px; text-align:left;">
              <a href="#" onclick="showEmployeeOnMap(${index}); return false;" style="display:block; padding:8px 10px; color:#333; text-decoration:none; font-size:0.85rem; border-radius:3px;">📍 Show on Map</a>
            </div>
          </td>
        </tr>`;
        }).join('');
        autoResolveGeoAddresses();
      }

      // Clear map initially - only show on map when user clicks the 3-dot action
      if (attendanceMap) {
        attendanceMap.eachLayer(l => { if (l instanceof L.Marker) attendanceMap.removeLayer(l); });
      }
    } else {
      tbody.innerHTML = `<tr><td colspan="9" class="table-empty">${res.error || res.message || 'Failed to load attendance'}</td></tr>`;
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="8" class="table-empty">Failed to load</td></tr>';
  }
}

function toggleAttendanceMenu(index) {
  document.querySelectorAll('[id^="attMenu_"]').forEach(el => {
    if (el.id !== 'attMenu_' + index) el.style.display = 'none';
  });
  const menu = document.getElementById('attMenu_' + index);
  if (menu) {
    menu.style.display = menu.style.display === 'none' ? 'block' : 'none';
  }
}

document.addEventListener('click', (e) => {
  if (!e.target.closest('.action-cell')) {
    document.querySelectorAll('[id^="attMenu_"]').forEach(el => el.style.display = 'none');
  }
});

function showEmployeeOnMap(index) {
  toggleAttendanceMenu(index);
  const r = currentFilteredAttendance[index];
  if (!r || !attendanceMap) return;
  
  attendanceMap.eachLayer(l => { if (l instanceof L.Marker) attendanceMap.removeLayer(l); });
  
  let plotted = false;
  
  if (r.check_in_latitude && r.check_in_longitude) {
    const color = 'green';
    const icon = L.divIcon({ className: '', html: `<div style="width:12px;height:12px;background:${color};border-radius:50%;border:2px solid white;box-shadow:0 1px 4px rgba(0,0,0,0.3)"></div>` });
    L.marker([r.check_in_latitude, r.check_in_longitude], { icon })
      .bindPopup(`<strong>${r.employee_name} (Check-in)</strong><br>${r.date}<br>${formatTime(r.check_in_time) || ''}`)
      .addTo(attendanceMap)
      .openPopup();
    attendanceMap.setView([r.check_in_latitude, r.check_in_longitude], 15);
    plotted = true;
  }
  
  if (r.check_out_latitude && r.check_out_longitude) {
    const outIcon = L.divIcon({ className: '', html: `<div style="width:12px;height:12px;background:orange;border-radius:50%;border:2px solid white;box-shadow:0 1px 4px rgba(0,0,0,0.3)"></div>` });
    const m = L.marker([r.check_out_latitude, r.check_out_longitude], { icon: outIcon })
      .bindPopup(`<strong>${r.employee_name} (Check-out)</strong><br>${r.date}<br>${r.check_out_time || ''}`)
      .addTo(attendanceMap);
    
    if (!plotted) {
      m.openPopup();
      attendanceMap.setView([r.check_out_latitude, r.check_out_longitude], 15);
      plotted = true;
    }
  }
  
  if (!plotted) {
    showToast('No location data available for this record.', 'warning');
  } else {
    document.getElementById('attendanceMap').scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
}

// ==================== PHOTO VIEWER ====================
function viewPhotoModal(url, title, info) {
  document.getElementById('photoViewerImage').src = url;
  document.getElementById('photoViewerTitle').textContent = title;
  document.getElementById('photoViewerInfo').textContent = info;
  openModal('photoViewerModal');
}

function viewCheckinPhoto(index) {
  // Close any open menus
  document.querySelectorAll('[id^="attMenu_"]').forEach(el => el.style.display = 'none');
  
  const r = currentFilteredAttendance[index];
  if (!r || !r.image_path_checkin) {
    showToast('No photo available for this record.', 'warning');
    return;
  }
  
  viewPhotoModal(r.image_path_checkin, `Check-In Photo — ${r.employee_name || 'Employee'}`, `Date: ${r.date || ''} | Time: ${formatTime(r.check_in_time) || ''}`);
}

function viewCheckoutPhoto(index) {
  // Close any open menus
  document.querySelectorAll('[id^="attMenu_"]').forEach(el => el.style.display = 'none');
  
  const r = currentFilteredAttendance[index];
  if (!r || !r.image_path_checkout) {
    showToast('No check-out photo available for this record.', 'warning');
    return;
  }
  
  viewPhotoModal(r.image_path_checkout, `Check-Out Photo — ${r.employee_name || 'Employee'}`, `Date: ${r.date || ''} | Time: ${formatTime(r.check_out_time) || ''}`);
}

// ==================== LEAVE REQUESTS ====================
let allLeaves = [];
async function loadLeaveData() {
  const tbody = document.getElementById('leaveTableBody');
  tbody.innerHTML = '<tr><td colspan="7" class="table-empty">Loading...</td></tr>';
  try {
    const res = await apiCall('/api/admin/leave-requests');
    if (res && res.success) {
      let data = res.data;
      if (data && data.data) data = data.data; // unwrap one level if needed
      if (data && data.pending_requests) {
        allLeaves = data.pending_requests;
      } else if (Array.isArray(data)) {
        allLeaves = data;
      } else {
        allLeaves = [];
      }
      renderLeaves(allLeaves);
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="7" class="table-empty">Failed to load</td></tr>';
  }
}

function renderLeaves(list) {
  const tbody = document.getElementById('leaveTableBody');
  if (list.length === 0) {
    tbody.innerHTML = '<tr><td colspan="7" class="table-empty">No leave requests</td></tr>';
    return;
  }
  tbody.innerHTML = list.map(l => {
    let durationTag = '';
    if (l.leave_duration === 'half_day') {
        durationTag = `<br><span style="font-size:0.75rem; color:#888;">Half Day (${l.half_day_session === 'morning' ? 'Morning' : 'Afternoon'})</span>`;
    }
    return `<tr>
    <td>${l.employee_name || 'Unknown'}</td>
    <td><span class="badge badge-info">${l.leave_type || 'Leave'}</span>${durationTag}</td>
    <td>${l.start_date || ''}</td>
    <td>${l.end_date || ''}</td>
    <td style="max-width:200px;font-size:0.85rem">${l.reason || '--'}</td>
    <td><span class="badge badge-${l.status}">${l.status}</span></td>
    <td>${(l.status || '').toLowerCase() === 'pending' ? `
      <div class="btn-group">
        <button class="btn btn-sm btn-success" onclick="reviewLeave(${l.leave_request_id || l.leave_id}, 'approved')">Approve</button>
        <button class="btn btn-sm btn-danger" onclick="reviewLeave(${l.leave_request_id || l.leave_id}, 'rejected')">Reject</button>
      </div>` : '--'}
    </td>
  </tr>`;
  }).join('');
}

function filterLeaves(status) {
  if (status === 'all') renderLeaves(allLeaves);
  else renderLeaves(allLeaves.filter(l => (l.status || '').toLowerCase() === status.toLowerCase()));
}

async function reviewLeave(id, decision) {
  const res = await apiCall('/api/admin/leave-requests/' + id, {
    method: 'POST', body: JSON.stringify({ decision })
  });
  if (res && res.success) {
    toast('Leave ' + decision, 'success');
    loadLeaveData();
    loadOverview();
  } else {
    toast('Failed to update leave request', 'error');
  }
}

// ==================== WFH REQUESTS ====================
async function loadWfhData() {
  const tbody = document.getElementById('wfhTableBody');
  tbody.innerHTML = '<tr><td colspan="6" class="table-empty">Loading...</td></tr>';
  try {
    const res = await apiCall('/api/admin/remote-requests');
    if (res && res.success) {
      const list = res.data.data || res.data || [];
      if (list.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="table-empty">No WFH requests</td></tr>';
      } else {
        tbody.innerHTML = list.map(w => `<tr>
          <td>${w.employee_name || 'Unknown'}</td>
          <td>${w.start_date || ''}</td>
          <td>${w.end_date || ''}</td>
          <td style="max-width:200px;font-size:0.85rem">${w.reason || '--'}</td>
          <td><span class="badge badge-${w.status}">${w.status}</span></td>
          <td>${(w.status || '').toLowerCase() === 'pending' ? `
            <div class="btn-group">
              <button class="btn btn-sm btn-success" onclick="reviewWfh(${w.request_id}, 'approved')">Approve</button>
              <button class="btn btn-sm btn-danger" onclick="reviewWfh(${w.request_id}, 'rejected')">Reject</button>
            </div>` : '--'}
          </td>
        </tr>`).join('');
      }
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="6" class="table-empty">Failed to load</td></tr>';
  }
}

async function reviewWfh(id, action) {
  const res = await apiCall('/api/admin/remote-requests/' + id, {
    method: 'POST', body: JSON.stringify({ action })
  });
  if (res && res.success) {
    toast('WFH request ' + action, 'success');
    loadWfhData();
    loadOverview();
  } else {
    toast('Failed to update WFH request', 'error');
  }
}



// ==================== SITE CREATION MAP ====================
let siteCreationMap, siteMarker, siteCircle;

function initSiteMap() {
  if (siteCreationMap) return;
  setTimeout(() => {
    siteCreationMap = L.map('siteCreationMap').setView([13.0827, 80.2707], 12);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap'
    }).addTo(siteCreationMap);
    
    // Initial marker
    siteMarker = L.marker([13.0827, 80.2707], { draggable: true }).addTo(siteCreationMap);
    siteMarker.on('dragend', function(e) {
      const latlng = siteMarker.getLatLng();
      document.getElementById('newSiteLat').value = latlng.lat.toFixed(6);
      document.getElementById('newSiteLon').value = latlng.lng.toFixed(6);
      updateSiteCreationRadius();
    });
    
    siteCreationMap.on('click', function(e) {
      siteMarker.setLatLng(e.latlng);
      document.getElementById('newSiteLat').value = e.latlng.lat.toFixed(6);
      document.getElementById('newSiteLon').value = e.latlng.lng.toFixed(6);
      updateSiteCreationRadius();
    });
    
    document.getElementById('newSiteLat').value = "13.082700";
    document.getElementById('newSiteLon').value = "80.270700";
    updateSiteCreationRadius();
  }, 100);
}

function updateSiteCreationRadius() {
  const radius = parseFloat(document.getElementById('newSiteRadius').value) || 200;
  const lat = parseFloat(document.getElementById('newSiteLat').value);
  const lon = parseFloat(document.getElementById('newSiteLon').value);
  
  if (!lat || !lon || !siteCreationMap) return;
  
  if (siteCircle) siteCreationMap.removeLayer(siteCircle);
  siteCircle = L.circle([lat, lon], {
    radius: radius,
    color: 'green',
    fillColor: '#28a745',
    fillOpacity: 0.3
  }).addTo(siteCreationMap);
}

async function searchCityForSite() {
  const query = document.getElementById('citySearchInput').value;
  if (!query) { toast('Please enter a city or location', 'error'); return; }
  
  try {
    const res = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(query)}`);
    const data = await res.json();
    if (data && data.length > 0) {
      const lat = parseFloat(data[0].lat);
      const lon = parseFloat(data[0].lon);
      siteCreationMap.setView([lat, lon], 13);
      siteMarker.setLatLng([lat, lon]);
      document.getElementById('newSiteLat').value = lat.toFixed(6);
      document.getElementById('newSiteLon').value = lon.toFixed(6);
      updateSiteCreationRadius();
      toast('Location found! You can drag the pin to refine.', 'success');
    } else {
      toast('Location not found', 'error');
    }
  } catch (err) {
    toast('Error searching location', 'error');
  }
}






// ==================== HOLIDAYS ====================

async function loadHolidayData() {
  const tbody = document.getElementById('holidaysTableBody');
  tbody.innerHTML = '<tr><td colspan="3" class="table-empty">Loading...</td></tr>';
  
  try {
    const res = await apiCall('/api/admin/holidays');
    if (res && res.success) {
      const responseData = res.data.data || res.data;
      const holidays = responseData.holidays || [];
      if (holidays.length === 0) {
        tbody.innerHTML = '<tr><td colspan="3" class="table-empty">No holidays found</td></tr>';
      } else {
        tbody.innerHTML = holidays.map(h => `<tr>
          <td>${h.holiday_name}</td>
          <td>${h.holiday_date}</td>
          <td>
            <button class="btn btn-sm btn-outline" style="color:var(--danger); border-color:var(--danger);" onclick="deleteHoliday(${h.holiday_id}, '${h.holiday_name}')">Delete</button>
          </td>
        </tr>`).join('');
      }
    } else {
      tbody.innerHTML = '<tr><td colspan="3" class="table-empty">Failed to load</td></tr>';
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="3" class="table-empty">Error loading holidays</td></tr>';
  }
}

async function createHolidayEntry() {
  const name = document.getElementById('newHolidayName').value.trim();
  const date = document.getElementById('newHolidayDate').value;
  
  if (!name || !date) {
    toast('Please enter holiday name and date', 'warning');
    return;
  }
  
  try {
    const res = await apiCall('/api/admin/holidays', {
      method: 'POST',
      body: JSON.stringify({ holiday_name: name, holiday_date: date })
    });
    if (res && res.success) {
      toast('Holiday added successfully', 'success');
      closeModal('addHolidayModal');
      document.getElementById('newHolidayName').value = '';
      document.getElementById('newHolidayDate').value = '';
      
      // Update global holidays array and flatpickr instances
      fetchHolidaysForDatePickers().then(() => {
        initHolidayDatePickers();
        loadHolidayData();
      });
    } else {
      toast(res?.message || 'Failed to add holiday', 'error');
    }
  } catch (err) {
    toast('Error adding holiday', 'error');
  }
}

async function deleteHoliday(id, name) {
  if (!confirm(`Are you sure you want to delete the holiday "${name}"?`)) return;
  
  try {
    const res = await apiCall('/api/admin/holidays/' + id, { method: 'DELETE' });
    if (res && res.success) {
      toast('Holiday deleted', 'success');
      
      // Update global holidays array and flatpickr instances
      fetchHolidaysForDatePickers().then(() => {
        initHolidayDatePickers();
        loadHolidayData();
      });
    } else {
      toast(res?.message || 'Failed to delete', 'error');
    }
  } catch (err) {
    toast('Error deleting holiday', 'error');
  }
}

// ==================== MONTHLY REPORT ====================

function populateMonthSelector() {
  const select = document.getElementById('monthlyReportMonthSelect');
  if (!select || select.options.length > 0) return; // Already populated

  const today = new Date();
  const months = [];
  // Generate last 2 months + current month (total 3 options)
  for (let i = 2; i >= 0; i--) {
    const d = new Date(today.getFullYear(), today.getMonth() - i, 1);
    const val = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
    const label = d.toLocaleString('default', { month: 'short' }) + ' ' + d.getFullYear();
    months.push({ val, label });
  }

  select.innerHTML = months.map((m, idx) => 
    `<option value="${m.val}" ${idx === months.length - 1 ? 'selected' : ''}>${m.label}</option>`
  ).join('');
}

async function loadMonthlyReport() {
  const select = document.getElementById('monthlyReportMonthSelect');
  const tbody = document.getElementById('monthlyReportTableBody');
  const summaryDiv = document.getElementById('monthlyReportSummary');
  if (!select || !tbody) return;

  const month = select.value;
  if (!month) return;

  tbody.innerHTML = '<tr><td colspan="5" class="table-empty">Loading...</td></tr>';
  if (summaryDiv) summaryDiv.textContent = '';

  try {
    const res = await apiCall('/api/admin/monthly-report?month=' + month);
    if (res && res.success) {
      const data = res.data.data || res.data;
      const report = data.report || [];
      window.currentMonthlyReport = report;
      window.currentMonthlyReportMonth = month;
      const workingDays = data.working_days || 0;
      window.currentMonthlyWorkingDays = workingDays;

      if (summaryDiv) {
        summaryDiv.textContent = `Scheduled company working days in this period: ${workingDays}`;
      }

      if (report.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="table-empty">No data available for this month</td></tr>';
        return;
      }

      tbody.innerHTML = report.map(r => `<tr>
        <td>
          <a href="#" onclick="openMonthlyReportDetails('${r.user_id}'); return false;" style="color:var(--primary-color); font-weight:600; text-decoration:none;">
            ${r.employee_name}
          </a>
        </td>
        <td>${r.department || 'General'}</td>
        <td><span class="badge" style="background:#e8f4fd; color:#1f3a5f; font-weight:600;">${r.working_days || workingDays}</span></td>
        <td><span class="badge badge-success">${r.total_present}</span></td>
        <td><span class="badge badge-warning">${r.approved_leave}</span></td>
        <td><span class="badge badge-danger">${r.absent}</span></td>
      </tr>`).join('');
    } else {
      const errMsg = (res && res.data && res.data.message) || 'Failed to load report';
      tbody.innerHTML = `<tr><td colspan="6" class="table-empty">${errMsg}</td></tr>`;
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="6" class="table-empty">Error loading report</td></tr>';
  }
}

async function downloadAllEmployeesDailyAttendanceXLSX() {
  const monthSelect = document.getElementById('monthlyReportMonthSelect');
  const month = (monthSelect && monthSelect.value) ? monthSelect.value : (window.currentMonthlyReportMonth || new Date().toISOString().slice(0, 7));

  const btn = document.getElementById('btnDownloadDailyAttendanceXLSX');
  const originalText = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span>⏳</span> Generating XLSX...';
  }

  toast(`Generating Daily Attendance XLSX for ${month}...`, 'info');

  try {
    const userId = localStorage.getItem('userId') || '';
    const role = localStorage.getItem('role') || '';
    const endpoint = `/api/admin/monthly-daily-attendance/export?month=${encodeURIComponent(month)}&auth_user_id=${encodeURIComponent(userId)}&auth_user_role=${encodeURIComponent(role)}`;
    const url = (typeof API_BASE !== 'undefined' ? API_BASE : '') + endpoint;

    const res = await fetch(url, {
      method: 'GET',
      credentials: 'include',
      headers: {
        'X-User-Id': userId,
        'X-User-Role': role
      }
    });

    if (!res.ok) {
      let errMsg = `Server returned status ${res.status}`;
      try {
        const errJson = await res.json();
        if (errJson && errJson.message) errMsg = errJson.message;
      } catch (_) {}
      throw new Error(errMsg);
    }

    const blob = await res.blob();
    const downloadUrl = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = `CGS_Daily_Attendance_All_Employees_${month}.xlsx`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(downloadUrl);

    toast(`Successfully downloaded Daily Attendance XLSX for ${month}!`, 'success');
  } catch (err) {
    console.error('Error downloading daily attendance XLSX:', err);
    toast(`Failed to download XLSX: ${err.message}`, 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = originalText;
    }
  }
}

function downloadMonthlyReportExcel() {
  const report = window.currentMonthlyReport;
  const month = window.currentMonthlyReportMonth;
  if (!report || report.length === 0) {
    toast('No monthly report data available to download', 'warning');
    return;
  }

  const workingDays = window.currentMonthlyWorkingDays || 0;

  const rows = [
    [`"Scheduled company working days in this period: ${workingDays}"`],
    [], // Empty row for spacing
    ['Employee Name', 'Department', 'Working Days', 'Total Present', 'Approved Leave', 'Absent']
  ];

  report.forEach(r => {
    rows.push([
      `"${r.employee_name || ''}"`,
      `"${r.department || 'General'}"`,
      `"${r.working_days || workingDays}"`,
      `"${r.total_present || 0}"`,
      `"${r.approved_leave || 0}"`,
      `"${r.absent || 0}"`
    ]);
  });

  const csvContent = '\uFEFF' + rows.map(e => e.join(',')).join('\n');
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.setAttribute('href', url);
  link.setAttribute('download', `Monthly_Attendance_Report_${month}.csv`);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);

  toast(`Downloaded Monthly Report for ${month}`, 'success');
}

function openMonthlyReportDetails(userId) {
  const report = window.currentMonthlyReport || [];
  const empData = report.find(r => String(r.user_id) === String(userId));
  
  if (!empData) return;

  document.getElementById('monthlyReportDetailsTitle').textContent = `${empData.employee_name} - ${window.currentMonthlyReportMonth}`;
  
  // Absent Days
  const absentCount = empData.absent_dates ? empData.absent_dates.length : 0;
  document.getElementById('mrAbsentCount').textContent = absentCount;
  const absentContainer = document.getElementById('mrAbsentDates');
  if (absentCount === 0) {
    absentContainer.innerHTML = '<span style="color:#718096; font-style:italic;">No absent days in this period.</span>';
  } else {
    absentContainer.innerHTML = `<div style="display:flex; flex-wrap:wrap; gap:8px;">
      ${empData.absent_dates.map(d => `<span class="badge" style="background:#fff; border:1px solid #fc8181; color:#c53030;">${d}</span>`).join('')}
    </div>`;
  }

  // Leave Days
  const leaveCount = empData.leave_dates ? empData.leave_dates.length : 0;
  document.getElementById('mrLeaveCount').textContent = leaveCount;
  const leaveContainer = document.getElementById('mrLeaveDates');
  if (leaveCount === 0) {
    leaveContainer.innerHTML = '<span style="color:#718096; font-style:italic;">No leave days in this period.</span>';
  } else {
    leaveContainer.innerHTML = `<div style="display:flex; flex-wrap:wrap; gap:8px;">
      ${empData.leave_dates.map(d => `<span class="badge" style="background:#fff; border:1px solid #fbd38d; color:#dd6b20;">${d}</span>`).join('')}
    </div>`;
  }

  document.getElementById('monthlyReportDetailsModal').classList.add('active');
}
