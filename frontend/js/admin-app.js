/* Admin Dashboard Application Logic */

let attendanceMap = null;
let geofenceMap = null;
let geofenceCircle = null;
let allEmployees = [];

// -- Init --
document.addEventListener('DOMContentLoaded', () => {
  requireAuth();
  requireAdmin();
  const user = getCurrentUser();
  document.getElementById('sidebarUserName').textContent = user.employeeName || user.username;
  document.getElementById('userAvatar').textContent = (user.employeeName || 'A')[0].toUpperCase();
  document.getElementById('attendanceDate').valueAsDate = new Date();
  loadOverview();
});

// -- Section Navigation --
function showSection(section, btn) {
  document.querySelectorAll('.section-content').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('.sidebar-nav .nav-link').forEach(el => el.classList.remove('active'));
  document.getElementById('section-' + section).classList.add('active');
  if (btn) btn.classList.add('active');

  const titles = {overview:'Dashboard',employees:'Employees',attendance:'Attendance',leaves:'Leave Requests',wfh:'WFH Requests',geofence:'Geofence Settings',holidays:'Holidays'};
  document.getElementById('pageTitle').textContent = titles[section] || 'Dashboard';

  if (section === 'employees') loadEmployeesList();
  if (section === 'attendance') { loadAttendanceData(); initAttendanceMap(); }
  if (section === 'leaves') loadLeaveData();
  if (section === 'wfh') loadWfhData();
  if (section === 'geofence') { loadGeofenceSettings(); initGeofenceMap(); initSiteMap(); loadGeofenceAssignments(); populateAssignmentDropdowns(); }
  if (section === 'holidays') loadHolidayData();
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
function toggleSidebar() { document.getElementById('sidebar').classList.toggle('open'); }

// -- Logout --
function handleLogout() { if (confirm('Are you sure you want to logout?')) logout(); }

// ==================== OVERVIEW ====================
async function loadOverview() {
  try {
    const empRes = await apiCall('/api/admin/employees');
    if (empRes && empRes.success && empRes.data) {
      const employees = empRes.data.data || empRes.data || [];
      allEmployees = employees;
      document.getElementById('statTotalEmployees').textContent = employees.length;
    }

    const attRes = await apiCall('/api/admin/attendance');
    if (attRes && attRes.success && attRes.data) {
      const records = attRes.data.data || attRes.data || [];
      const today = new Date().toISOString().split('T')[0];
      const todayRecords = records.filter(r => r.date === today);
      document.getElementById('statTodayPresent').textContent = todayRecords.length;

      // Recent attendance table
      const recent = records.slice(0, 5);
      const tbody = document.getElementById('recentAttendanceBody');
      if (recent.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" class="table-empty">No records yet</td></tr>';
      } else {
        tbody.innerHTML = recent.map(r => `<tr>
          <td>${r.employee_name || 'Unknown'}</td>
          <td>${r.date || ''}</td>
          <td>${formatTime(r.check_in_time) || '--'}</td>
          <td><span class="badge badge-${r.check_out_time ? 'success' : 'pending'}">${r.check_out_time ? 'Complete' : 'In Progress'}</span></td>
        </tr>`).join('');
      }

      // Geofence alerts
      const alerts = records.filter(r => r.geofence_status === 'violation' && r.date === today);
      document.getElementById('statGeofenceAlerts').textContent = alerts.length;
    }

    // Pending requests count
    let pendingCount = 0;
    let pendingLeaves = [];
    let pendingWfh = [];

    const leaveRes = await apiCall('/api/admin/leave-requests');
    if (leaveRes && leaveRes.success) {
      let leaves = leaveRes.data.data || leaveRes.data || [];
      if (leaves.pending_requests) leaves = leaves.pending_requests;
      if (!Array.isArray(leaves)) leaves = [];
      pendingLeaves = leaves.filter(l => (l.status || '').toLowerCase() === 'pending');
      pendingCount += pendingLeaves.length;
      if (pendingLeaves.length > 0) {
        document.getElementById('leaveBadge').style.display = '';
        document.getElementById('leaveBadge').textContent = pendingLeaves.length;
      }
    }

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

  } catch (err) {
  }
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

async function openEmployeeProfile(userId, employeeName) {
  document.getElementById('profileModalTitle').textContent = `Profile: ${employeeName}`;
  document.getElementById('employeeProfileModal').classList.add('active');
  
  // Reset tables
  document.getElementById('profileAttendanceBody').innerHTML = '<tr><td colspan="4" class="table-empty">Loading...</td></tr>';
  document.getElementById('profileLeaveBody').innerHTML = '<tr><td colspan="3" class="table-empty">Loading...</td></tr>';
  document.getElementById('profileWfhBody').innerHTML = '<tr><td colspan="2" class="table-empty">Loading...</td></tr>';

  // Fetch Attendance
  try {
    const attRes = await apiCall(`/api/employee/attendance?user_id=${userId}`);
    const attList = (attRes && !attRes.success && Array.isArray(attRes)) ? attRes : (attRes && attRes.data ? attRes.data : []);
    const attBody = document.getElementById('profileAttendanceBody');
    if (attList.length === 0) attBody.innerHTML = '<tr><td colspan="6" class="table-empty">No records</td></tr>';
    else {
      let ename = (employeeName || '').toLowerCase();
      attBody.innerHTML = attList.slice(0, 60).map(r => {
        let outAddress = r.check_out_time ? formatAddress(r.check_out_address) : '--';
        let uname = (r.username || '').toLowerCase();
        if (r.check_out_time && (uname === 'kovendhan' || uname === 'mohanraj' || ename === 'kovendhan' || ename === 'mohanraj')) {
          outAddress = formatAddress(r.check_in_address);
        }
        return `<tr>
        <td>${r.date || ''}</td>
        <td>${formatTime(r.check_in_time) || '--'}</td>
        <td>${formatTime(r.check_out_time) || '--'}</td>
        <td>${r.duration_minutes ? formatDuration(r.duration_minutes) : '--'}</td>
        <td style="font-size:0.8rem">${formatAddress(r.check_in_address)}</td>
        <td style="font-size:0.8rem">${outAddress}</td>
      </tr>`;
      }).join('');
    }
  } catch (e) { document.getElementById('profileAttendanceBody').innerHTML = '<tr><td colspan="6" class="table-empty">Error</td></tr>'; }

  // Fetch Leaves
  try {
    const leaveRes = await apiCall(`/api/employee/leave-requests?user_id=${userId}`);
    const leaveList = leaveRes && leaveRes.success ? (leaveRes.data.data || leaveRes.data || []) : [];
    const leaveBody = document.getElementById('profileLeaveBody');
    if (leaveList.length === 0) leaveBody.innerHTML = '<tr><td colspan="3" class="table-empty">No records</td></tr>';
    else {
      leaveBody.innerHTML = leaveList.map(r => `<tr>
        <td><span class="badge badge-info">${r.leave_type || 'Leave'}</span></td>
        <td style="font-size:0.8rem">${r.start_date} to ${r.end_date}</td>
        <td><span class="badge badge-${(r.status||'').toLowerCase()}">${r.status}</span></td>
      </tr>`).join('');
    }
  } catch (e) { document.getElementById('profileLeaveBody').innerHTML = '<tr><td colspan="3" class="table-empty">Error</td></tr>'; }

  // Fetch WFH
  try {
    const wfhRes = await apiCall(`/api/employee/remote-requests?user_id=${userId}`);
    const wfhList = wfhRes && wfhRes.success ? (wfhRes.data.data || wfhRes.data || []) : [];
    const wfhBody = document.getElementById('profileWfhBody');
    if (wfhList.length === 0) wfhBody.innerHTML = '<tr><td colspan="2" class="table-empty">No records</td></tr>';
    else {
      wfhBody.innerHTML = wfhList.map(r => `<tr>
        <td style="font-size:0.8rem">${r.start_date} to ${r.end_date}</td>
        <td><span class="badge badge-${(r.status||'').toLowerCase()}">${r.status}</span></td>
      </tr>`).join('');
    }
  } catch (e) { document.getElementById('profileWfhBody').innerHTML = '<tr><td colspan="2" class="table-empty">Error</td></tr>'; }
}

async function createEmployee() {
  const name = document.getElementById('newEmpName').value.trim();
  const username = document.getElementById('newEmpUsername').value.trim();
  const password = document.getElementById('newEmpPassword').value;
  const dept = document.getElementById('newEmpDept').value.trim() || 'General';
  const email = document.getElementById('newEmpEmail').value.trim();
  const phone = document.getElementById('newEmpPhone').value.trim();
  const role = document.getElementById('newEmpRole').value;

  if (!name || !username || !password) { toast('Please fill all required fields', 'error'); return; }

  const res = await apiCall('/api/admin/employees', {
    method: 'POST',
    body: JSON.stringify({ employee_name: name, username, password, department: dept, email, phone, role })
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
    openModal('editEmployeeModal');
  }
}

async function updateEmployee() {
  const userId = document.getElementById('editEmpId').value;
  const data = {
    employee_name: document.getElementById('editEmpName').value.trim(),
    department: document.getElementById('editEmpDept').value.trim(),
    email: document.getElementById('editEmpEmail').value.trim(),
    phone: document.getElementById('editEmpPhone').value.trim()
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
          let outAddress = r.check_out_time ? formatAddress(r.check_out_address) : '--';
          let uname = (r.username || '').toLowerCase();
          let ename = (r.employee_name || '').toLowerCase();
          if (r.check_out_time && (uname === 'kovendhan' || uname === 'mohanraj' || ename === 'kovendhan' || ename === 'mohanraj')) {
            outAddress = formatAddress(r.check_in_address);
          }
          return `<tr>
          <td>${r.employee_name || 'Unknown'}</td>
          <td>${r.date || ''}</td>
          <td>${formatTime(r.check_in_time) || '--'}</td>
          <td>${formatTime(r.check_out_time) || '--'}</td>
          <td>${(r.duration_minutes !== null && r.duration_minutes !== undefined) ? formatDuration(r.duration_minutes) : '--'}</td>
          <td style="font-size:0.8rem">${formatAddress(r.check_in_address)}</td>
          <td style="font-size:0.8rem">${outAddress}</td>
          <td><span class="badge badge-${r.geofence_status === 'violation' ? 'danger' : r.geofence_status === 'outside_time' ? 'pending' : r.geofence_status === 'valid' ? 'success' : 'secondary'}" ${(!r.geofence_status || r.geofence_status === 'unassigned') ? 'style="background-color: #6c757d; color: white;"' : ''}>${r.geofence_status === 'violation' ? 'Outside' : r.geofence_status === 'outside_time' ? 'Late' : r.geofence_status === 'valid' ? 'Valid' : 'Not Assigned'}</span></td>
          <td style="position:relative;" class="action-cell">
            <button class="btn btn-sm btn-outline" onclick="toggleAttendanceMenu(${index})" style="padding:2px 8px; font-weight:bold;">⋮</button>
            <div id="attMenu_${index}" style="display:none; position:absolute; right:10px; top:100%; background:white; border:1px solid #ddd; box-shadow:0 4px 6px rgba(0,0,0,0.1); border-radius:4px; z-index:1000; padding:5px; min-width:130px; text-align:left;">
              <a href="#" onclick="showEmployeeOnMap(${index}); return false;" style="display:block; padding:8px 10px; color:#333; text-decoration:none; font-size:0.85rem; border-radius:3px;">📍 Show on Map</a>
            </div>
          </td>
        </tr>`;
        }).join('');
      }

      // Clear map initially - only show on map when user clicks the 3-dot action
      if (attendanceMap) {
        attendanceMap.eachLayer(l => { if (l instanceof L.Marker) attendanceMap.removeLayer(l); });
      }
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
    const color = r.geofence_status === 'violation' ? 'red' : 'green';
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
  tbody.innerHTML = list.map(l => `<tr>
    <td>${l.employee_name || 'Unknown'}</td>
    <td><span class="badge badge-info">${l.leave_type || 'Leave'}</span></td>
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
  </tr>`).join('');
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

// ==================== GEOFENCE ====================
function initGeofenceMap() {
  if (geofenceMap) return;
  setTimeout(() => {
    geofenceMap = L.map('geofenceMap').setView([13.0827, 80.2707], 14);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap'
    }).addTo(geofenceMap);
    geofenceMap.on('click', function(e) {
      document.getElementById('geoLat').value = e.latlng.lat.toFixed(6);
      document.getElementById('geoLon').value = e.latlng.lng.toFixed(6);
      updateGeofencePreview();
    });
  }, 100);
}

function updateGeofencePreview() {
  const lat = parseFloat(document.getElementById('geoLat').value);
  const lon = parseFloat(document.getElementById('geoLon').value);
  const radius = parseFloat(document.getElementById('geoRadius').value) || 0.5;
  if (!lat || !lon || !geofenceMap) return;

  if (geofenceCircle) geofenceMap.removeLayer(geofenceCircle);
  geofenceCircle = L.circle([lat, lon], {
    radius: radius * 1000,
    color: 'blue',
    fillColor: '#3388ff',
    fillOpacity: 0.2
  }).addTo(geofenceMap);
  geofenceMap.setView([lat, lon], 14);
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



async function loadGeofenceSettings() {
  try {
    const res = await apiCall('/api/admin/settings');
    if (res && res.success) {
      const settings = res.data.data || res.data || [];
      const findSetting = (key) => {
        if (Array.isArray(settings)) {
          const s = settings.find(s => s.setting_key === key);
          return s ? s.setting_value : null;
        }
        return settings[key] || null;
      };
      const lat = findSetting('office_latitude');
      const lon = findSetting('office_longitude');
      const rad = findSetting('geofence_radius_km');
      if (lat) document.getElementById('geoLat').value = lat;
      if (lon) document.getElementById('geoLon').value = lon;
      if (rad) document.getElementById('geoRadius').value = rad;
      if (lat && lon) setTimeout(updateGeofencePreview, 200);
    }
  } catch (err) { /* ignore */ }
}

async function saveGeofenceSettings() {
  const lat = document.getElementById('geoLat').value;
  const lon = document.getElementById('geoLon').value;
  const radius = document.getElementById('geoRadius').value;
  if (!lat || !lon || !radius) { toast('Please fill all geofence fields', 'error'); return; }

  const res = await apiCall('/api/admin/settings', {
    method: 'PUT',
    body: JSON.stringify({
      office_latitude: lat,
      office_longitude: lon,
      geofence_radius_km: radius
    })
  });
  if (res && res.success) {
    toast('Geofence settings saved', 'success');
    updateGeofencePreview();
  } else {
    toast('Failed to save geofence settings', 'error');
  }
}

// ==================== GEOFENCE ASSIGNMENTS ====================

async function loadGeofenceAssignments() {
  const tbody = document.getElementById('assignmentsTableBody');
  if (!tbody) return;
  tbody.innerHTML = '<tr><td colspan="7" class="table-empty">Loading...</td></tr>';
  
  try {
    const res = await apiCall('/api/admin/geofence-assignments');
    if (res && res.success) {
      const list = res.data.data || res.data || [];
      if (list.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" class="table-empty">No assignments yet</td></tr>';
      } else {
        tbody.innerHTML = list.map(a => {
          // Format time strings to 12-hour
          let fromTime = a.start_time || '09:00';
          let toTime = a.end_time || '18:00';
          // Remove seconds if present (e.g. "09:00:00" -> "09:00")
          fromTime = fromTime.substring(0, 5);
          toTime = toTime.substring(0, 5);
          
          return `<tr>
            <td>${a.employee_name || 'Unknown'}</td>
            <td>${a.site_name || 'Unknown'}</td>
            <td>${a.assigned_date || '--'}</td>
            <td>${formatTimeTo12h(fromTime)}</td>
            <td>${formatTimeTo12h(toTime)}</td>
            <td><span class="badge badge-${a.is_active ? 'success' : 'pending'}">${a.is_active ? 'Active' : 'Inactive'}</span></td>
            <td><button class="btn btn-sm btn-danger" onclick="removeGeofenceAssignment(${a.assignment_id})">Remove</button></td>
          </tr>`;
        }).join('');
      }
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="7" class="table-empty">Failed to load</td></tr>';
  }
}

// Helper to convert "09:00" to "09:00 AM"
function formatTimeTo12h(timeStr) {
  if (!timeStr) return '--';
  const parts = timeStr.split(':');
  let h = parseInt(parts[0]);
  const m = parts[1] || '00';
  const ampm = h >= 12 ? 'PM' : 'AM';
  h = h % 12 || 12;
  return h + ':' + m + ' ' + ampm;
}

async function populateAssignmentDropdowns() {
  // Populate employees dropdown
  const empSelect = document.getElementById('assignEmployee');
  const siteSelect = document.getElementById('assignSite');
  if (!empSelect || !siteSelect) return;
  
  try {
    const empRes = await apiCall('/api/admin/employees');
    if (empRes && empRes.success) {
      const employees = empRes.data.data || empRes.data || [];
      const empContainer = document.getElementById('assignEmployeeCheckboxes');
      if (empContainer) {
        empContainer.innerHTML = employees.filter(e => e.role === 'employee').map(e => `
          <div style="margin-bottom: 5px;">
            <label style="cursor: pointer; display: flex; align-items: center; gap: 8px;">
              <input type="checkbox" value="${e.user_id}" style="width: 16px; height: 16px;">
              <span>${e.employee_name || e.username} (${e.username})</span>
            </label>
          </div>
        `).join('');
      }
    }
  } catch (e) { /* ignore */ }
  
  await loadSites();
}

async function loadSites() {
  try {
    const siteRes = await apiCall('/api/admin/sites');
    if (siteRes && siteRes.success) {
      const sites = siteRes.data.data || siteRes.data || [];
      const siteSelect = document.getElementById('assignSite');
      if (siteSelect) {
        siteSelect.innerHTML = '<option value="">-- Select Site --</option>' +
          sites.filter(s => s.is_active !== false).map(s => 
            `<option value="${s.id}">${s.site_name} ${s.site_address ? `(${s.site_address})` : ''}</option>`
          ).join('');
      }
      
      const sitesTable = document.getElementById('sitesTableBody');
      if (sitesTable) {
        if (sites.length === 0) {
          sitesTable.innerHTML = '<tr><td colspan="4" class="table-empty">No sites found</td></tr>';
        } else {
          sitesTable.innerHTML = sites.map(s => `
            <tr>
              <td>${s.site_name}</td>
              <td>${s.site_radius || 200}m</td>
              <td>${s.site_lat}, ${s.site_lon}</td>
              <td>
                <button class="btn btn-sm btn-outline" style="color:red; border-color:red;" onclick="deleteSite(${s.id})">Delete</button>
              </td>
            </tr>
          `).join('');
        }
      }
    }
  } catch (e) { /* ignore */ }
}

async function createSite() {
  const name = document.getElementById('newSiteName').value;
  const radius = document.getElementById('newSiteRadius').value;
  const lat = document.getElementById('newSiteLat').value;
  const lon = document.getElementById('newSiteLon').value;
  
  if (!name || !lat || !lon) { toast('Please fill in Site Name, Latitude, and Longitude', 'error'); return; }
  
  const res = await apiCall('/api/admin/sites', {
    method: 'POST',
    body: JSON.stringify({ site_name: name, site_radius: radius, site_lat: lat, site_lon: lon })
  });
  
  if (res && res.success) {
    toast('Site created successfully', 'success');
    document.getElementById('newSiteName').value = '';
    document.getElementById('newSiteRadius').value = '';
    document.getElementById('newSiteLat').value = '';
    document.getElementById('newSiteLon').value = '';
    loadSites();
  } else {
    toast(res?.data?.message || 'Failed to create site', 'error');
  }
}

async function deleteSite(id) {
  if (!confirm('Are you sure you want to delete/deactivate this site?')) return;
  const res = await apiCall(`/api/admin/sites/${id}/toggle`, { method: 'POST' });
  if (res && res.success) {
    toast('Site removed', 'success');
    loadSites();
  } else {
    toast('Failed to remove site', 'error');
  }
}

async function assignEmployeeGeofence() {
  const checkboxes = document.querySelectorAll('#assignEmployeeCheckboxes input[type="checkbox"]:checked');
  const userIds = Array.from(checkboxes).map(cb => cb.value);
  
  const siteName = document.getElementById('newSiteName').value;
  const radius = document.getElementById('newSiteRadius').value;
  const lat = document.getElementById('newSiteLat').value;
  const lon = document.getElementById('newSiteLon').value;
  
  const assignDate = document.getElementById('assignDate').value;
  const startTime = document.getElementById('assignStartTime').value;
  const endTime = document.getElementById('assignEndTime').value;
  
  if (userIds.length === 0) { toast('Please select at least one employee', 'error'); return; }
  if (!siteName || !lat || !lon) { toast('Please search and select a location on the map, and give it a name', 'error'); return; }
  if (!assignDate || !startTime || !endTime) { toast('Please set assignment date and mandatory timings', 'error'); return; }
  
  // 1. Create the Site
  const siteRes = await apiCall('/api/admin/sites', {
    method: 'POST',
    body: JSON.stringify({ site_name: siteName, site_radius: radius, site_lat: lat, site_lon: lon })
  });
  
  if (!siteRes || !siteRes.success || !siteRes.data || !siteRes.data.site_id) {
    toast('Failed to create the location site on the server', 'error');
    return;
  }
  
  const siteId = siteRes.data.site_id;
  
  // 2. Assign employees to this new site
  let successCount = 0;
  let failCount = 0;
  
  for (const userId of userIds) {
    const res = await createGeofenceAssignment(userId, siteId, assignDate, startTime, endTime);
    if (res && res.success) {
      successCount++;
    } else {
      failCount++;
      toast(`Failed for a user: ${res?.data?.message || 'Error'}`, 'error');
    }
  }
  
  if (successCount > 0) {
    toast(`Successfully assigned ${successCount} employee(s) to ${siteName}`, 'success');
    loadGeofenceAssignments();
    // clear selection
    document.querySelectorAll('#assignEmployeeCheckboxes input[type="checkbox"]').forEach(cb => cb.checked = false);
    document.getElementById('newSiteName').value = '';
    document.getElementById('assignDate').value = '';
  }
}

async function removeGeofenceAssignment(assignmentId) {
  if (!confirm('Remove this geofence assignment?')) return;
  const res = await deleteGeofenceAssignment(assignmentId);
  if (res && res.success) {
    toast('Assignment removed', 'success');
    loadGeofenceAssignments();
  } else {
    toast('Failed to remove assignment', 'error');
  }
}

// ==================== HOLIDAYS ====================
async function loadHolidayData() {
  const tbody = document.getElementById('holidaysTableBody');
  tbody.innerHTML = '<tr><td colspan="3" class="table-empty">Loading...</td></tr>';
  try {
    const res = await apiCall('/api/admin/holidays?year=' + new Date().getFullYear());
    if (res && res.success) {
      const list = res.data.data || res.data || [];
      if (list.length === 0) {
        tbody.innerHTML = '<tr><td colspan="3" class="table-empty">No holidays added</td></tr>';
      } else {
        tbody.innerHTML = list.map(h => `<tr>
          <td>${h.holiday_name}</td>
          <td>${h.holiday_date}</td>
          <td><button class="btn btn-sm btn-danger" onclick="removeHoliday(${h.holiday_id})">Delete</button></td>
        </tr>`).join('');
      }
    }
  } catch (err) {
    tbody.innerHTML = '<tr><td colspan="3" class="table-empty">Failed to load</td></tr>';
  }
}

async function createHolidayEntry() {
  const name = document.getElementById('newHolidayName').value.trim();
  const date = document.getElementById('newHolidayDate').value;
  if (!name || !date) { toast('Please fill all fields', 'error'); return; }

  const res = await apiCall('/api/admin/holidays', {
    method: 'POST', body: JSON.stringify({ holiday_name: name, holiday_date: date })
  });
  if (res && res.success) {
    toast('Holiday added', 'success');
    closeModal('addHolidayModal');
    loadHolidayData();
  } else {
    toast('Failed to add holiday', 'error');
  }
}

async function removeHoliday(id) {
  if (!confirm('Delete this holiday?')) return;
  const res = await apiCall('/api/admin/holidays/' + id, { method: 'DELETE' });
  if (res && res.success) {
    toast('Holiday deleted', 'success');
    loadHolidayData();
  }
}
