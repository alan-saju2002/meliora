// MELIORA Master Portal Frontend Logic

let currentMaster = null;
let allEventsList = [];
let allCollegesList = [];
let allContactsList = [];
let allAdminsList = [];
let activeResultAllocations = [];

document.addEventListener("DOMContentLoaded", async () => {
  setupMasterTabs();
  setupMasterLogin();
  setupCollegeForm();
  setupEventForm();
  setupAdminForm();
  setupScoringForm();
  setupPaymentConfigForm();
  setupSupportContactForm();
  setupGalleryUploadForm();
  setupMasterUpdateForm();
  setupFestivalSettingsForm();
  await checkMasterAuth();
});

async function checkMasterAuth() {
  const token = Meliora.getToken();
  if (!token) {
    showMasterLogin();
    return;
  }

  try {
    const data = await Meliora.get("/api/master/dashboard");
    currentMaster = Meliora.getUser();
    showMasterDashboard();
    loadMasterDashboard();
  } catch (err) {
    Meliora.clearToken();
    showMasterLogin();
  }
}

function showMasterLogin() {
  document.getElementById("master-login-view").style.display = "block";
  document.getElementById("master-dashboard-view").style.display = "none";
  document.getElementById("master-nav-user").style.display = "none";
}

function showMasterDashboard() {
  document.getElementById("master-login-view").style.display = "none";
  document.getElementById("master-dashboard-view").style.display = "block";
  document.getElementById("master-nav-user").style.display = "flex";
}

function setupMasterLogin() {
  const form = document.getElementById("master-login-form");
  const errBox = document.getElementById("master-login-err");
  const btn = document.getElementById("master-login-btn");

  form.onsubmit = async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    btn.disabled = true;
    btn.innerText = "Authenticating Master Authority...";

    const username = document.getElementById("master-user").value.trim();
    const password = document.getElementById("master-pass").value;

    try {
      const resp = await Meliora.post("/api/admin/login", { username, password });
      if (resp.user.user_type !== "master") {
        throw new Error("Master privileges required. This account is an Admin account, not a Master account.");
      }

      Meliora.setToken(resp.session_token);
      Meliora.setUser(resp.user);
      currentMaster = resp.user;
      showMasterDashboard();
      Meliora.toast("Welcome to Master Control!", "success");
      loadMasterDashboard();
    } catch (err) {
      errBox.innerText = err.message;
      errBox.style.display = "block";
      btn.disabled = false;
      btn.innerText = "Access Master Control";
    }
  };

  document.getElementById("master-logout-btn").onclick = async () => {
    try { await Meliora.post("/api/admin/logout", {}); } catch (e) { }
    Meliora.clearToken();
    window.location.reload();
  };
}

function setupMasterTabs() {
  const btns = document.querySelectorAll(".tabs-header .tab-btn");
  btns.forEach(btn => {
    btn.onclick = () => {
      const target = btn.getAttribute("data-tab");
      switchMasterTab(target);
    };
  });
}

function switchMasterTab(tabId) {
  document.querySelectorAll(".tabs-header .tab-btn").forEach(b => {
    b.classList.toggle("active", b.getAttribute("data-tab") === tabId);
  });
  document.querySelectorAll(".tab-content").forEach(c => {
    c.classList.toggle("active", c.id === tabId);
  });

  if (tabId === "tab-mst-dash") loadMasterDashboard();
  if (tabId === "tab-mst-colleges") loadMasterColleges();
  if (tabId === "tab-mst-students") { loadMasterCollegesFilter(); switchStudentSubTab('all'); }
  if (tabId === "tab-mst-groups") { loadMasterGroupFilters(); switchGroupSubTab('all'); }
  if (tabId === "tab-mst-events") {
    MelioraRoster.closeEventRosterPage("mst-events-list-view", "mst-event-roster-view");
    loadMasterEvents();
  }
  if (tabId === "tab-mst-event-sheets") loadEventSheetsTab();
  if (tabId === "tab-mst-registrations") {
    MelioraRoster.closeEventRosterPage("mst-regs-list-view", "mst-regs-roster-view");
    loadMasterRegistrations();
  }
  if (tabId === "tab-mst-payments") { switchPaymentSubTab('manage-qr'); }
  if (tabId === "tab-mst-results") {
    populateResultEventsDropdown();
    loadMasterGenderResults();
  }
  if (tabId === "tab-mst-scoring") loadScoringConfig();
  if (tabId === "tab-mst-admins") loadMasterAdmins();
  if (tabId === "tab-mst-settings") loadPaymentConfig();
  if (tabId === "tab-mst-contacts") loadMasterContacts();
  if (tabId === "tab-mst-gallery") loadMasterGallery();
  if (tabId === "tab-mst-updates") loadMasterLiveUpdates();
  if (tabId === "tab-mst-fest") loadFestivalSettings();
  if (tabId === "tab-mst-leaderboard") loadMasterLeaderboard();
  if (tabId === "tab-mst-audit") loadMasterAuditLogs();
}

function updateRegistrationStatusUI(isOpen) {
  const dashBadge = document.getElementById("mst-dash-reg-badge");
  const dashDesc = document.getElementById("mst-dash-reg-desc");
  const dashBtn = document.getElementById("mst-dash-reg-toggle-btn");
  const festBadge = document.getElementById("fest-reg-status-badge");
  const festBtn = document.getElementById("btn-fest-quick-toggle");
  const festSel = document.getElementById("fest-reg-open-select");

  if (dashBadge) {
    dashBadge.className = `badge ${isOpen ? "badge-open" : "badge-closed"}`;
    dashBadge.innerText = isOpen ? "OPEN" : "CLOSED";
  }
  if (dashDesc) {
    dashDesc.innerText = isOpen
      ? "Students can register and enroll in open events."
      : "All new student registrations and event enrollments are currently blocked.";
  }
  if (dashBtn) {
    dashBtn.innerText = isOpen ? "🔒 Close Registration" : "🔓 Reopen Registration";
    dashBtn.style.color = isOpen ? "var(--crimson-primary)" : "#059669";
    dashBtn.style.borderColor = isOpen ? "var(--crimson-primary)" : "#059669";
  }
  if (festBadge) {
    festBadge.className = `badge ${isOpen ? "badge-open" : "badge-closed"}`;
    festBadge.innerText = isOpen ? "OPEN" : "CLOSED";
  }
  if (festBtn) {
    festBtn.innerText = isOpen ? "🔒 Close Registration Now" : "🔓 Reopen Registration Now";
    festBtn.style.color = isOpen ? "var(--crimson-primary)" : "#059669";
    festBtn.style.borderColor = isOpen ? "var(--crimson-primary)" : "#059669";
  }
  if (festSel) {
    festSel.value = isOpen ? "1" : "0";
  }
}

// 1. Overview Dashboard
async function loadMasterDashboard() {
  try {
    const data = await Meliora.get("/api/master/dashboard");
    const s = data.stats || {};

    document.getElementById("mst-stat-colleges").innerText = s.colleges_count || 0;
    document.getElementById("mst-stat-students").innerText = s.students_count || 0;
    document.getElementById("mst-stat-regs").innerText = s.total_registrations || 0;
    document.getElementById("mst-stat-revenue").innerText = `₹${(s.total_revenue || 0).toLocaleString()}`;
    updateRegistrationStatusUI(s.registration_open !== false);
    updateStorageStatusUI(data.storage || {});

    const list = document.getElementById("mst-recent-audits-list");
    const audits = data.recent_audits || [];
    if (audits.length === 0) {
      list.innerHTML = `<span style="color: var(--slate-600);">No audit logs recorded yet.</span>`;
    } else {
      list.innerHTML = audits.slice(0, 6).map(a => `
        <div style="background: var(--slate-50); padding: 8px 12px; border-radius: 6px; border-left: 3px solid var(--navy-secondary);">
          <div style="display: flex; justify-content: space-between;">
            <strong style="color: var(--navy-primary);">${a.action}</strong>
            <small style="color: var(--slate-600);">${Meliora.formatDateTimeDDMMYYYY(a.created_at)}</small>
          </div>
          <div style="color: var(--slate-700); font-size: 0.8rem; margin-top: 2px;">${a.details}</div>
          <div style="font-size: 0.72rem; color: var(--slate-600);">By: <strong>${a.user_name}</strong> (${a.user_type})</div>
        </div>
      `).join("");
    }
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function updateStorageStatusUI(storage) {
  const banner = document.getElementById("mst-storage-banner");
  const badge = document.getElementById("mst-storage-badge");
  const desc = document.getElementById("mst-storage-desc");
  if (!banner || !badge || !desc) return;

  if (storage.persistent) {
    banner.style.borderLeftColor = "#10b981";
    badge.className = "badge badge-open";
    badge.innerText = "PERSISTENT VOLUME";
    desc.innerText = `Database is stored safely on volume: ${storage.db_path || "/data/meliora.db"}`;
  } else {
    banner.style.borderLeftColor = "#ef4444";
    badge.className = "badge badge-closed";
    badge.innerText = "EPHEMERAL / LOCAL";
    desc.innerText = `DB path: ${storage.db_path || "meliora.db"} — attach a Railway Volume at /data (DATA_DIR=/data) so redeploys don't reset data.`;
  }
}

async function restoreDatabaseBackup(inputEl) {
  const file = inputEl && inputEl.files && inputEl.files[0];
  if (!file) return;

  Meliora.confirm(
    "Restore Database Backup?",
    `Replace current database data with '${escapeMasterHtml(file.name)}'? Download a current backup first if needed.`,
    async () => {
      const formData = new FormData();
      formData.append("database", file);
      try {
        const resp = await Meliora.post("/api/master/database/restore", formData);
        Meliora.toast(resp.message || "Database restored!", "success");
        loadMasterDashboard();
      } catch (err) {
        Meliora.toast(err.message, "error");
      } finally {
        inputEl.value = "";
      }
    },
    true,
    "Restore Backup"
  );
  inputEl.value = "";
}

// 2. Colleges
async function loadMasterColleges() {
  const tbody = document.getElementById("mst-colleges-table-body");
  try {
    const data = await Meliora.get("/api/master/colleges");
    allCollegesList = data.colleges || [];
    tbody.innerHTML = allCollegesList.map(c => `
      <tr>
        <td><span class="badge badge-grade">${c.code}</span></td>
        <td><strong>${c.name}</strong></td>
        <td>${c.city}</td>
        <td>${c.contact_phone || '-'}<br><small style="color: var(--slate-600);">${c.contact_email || ''}</small></td>
        <td><strong>${c.active_students_count}</strong> students</td>
        <td>
          <div style="display: flex; gap: 6px; flex-wrap: wrap;">
            <button onclick="openEditCollegeModal(${c.id})" class="btn btn-primary btn-sm">
              ✏️ Edit
            </button>
            <button onclick="confirmDeleteCollege(${c.id})" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);">
              🗑️ Delete
            </button>
          </div>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" style="color: red;">${err.message}</td></tr>`;
  }
}

function openCreateCollegeModal() {
  document.getElementById("form-create-college").reset();
  document.getElementById("col-edit-id").value = "";
  document.getElementById("modal-college-title").innerText = "Add Participating College";
  document.getElementById("btn-save-college").innerText = "Create College";
  document.getElementById("modal-create-college").classList.add("active");
}

function openEditCollegeModal(id) {
  const c = allCollegesList.find(item => item.id === id);
  if (!c) return;
  document.getElementById("col-edit-id").value = c.id;
  document.getElementById("new-col-code").value = c.code || "";
  document.getElementById("new-col-name").value = c.name || "";
  document.getElementById("new-col-city").value = c.city || "";
  document.getElementById("new-col-email").value = c.contact_email || "";
  document.getElementById("new-col-phone").value = c.contact_phone || "";
  document.getElementById("modal-college-title").innerText = `Edit College (${c.code})`;
  document.getElementById("btn-save-college").innerText = "Save Changes";
  document.getElementById("modal-create-college").classList.add("active");
}

function setupCollegeForm() {
  const form = document.getElementById("form-create-college");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const editId = document.getElementById("col-edit-id").value;
    const payload = {
      code: document.getElementById("new-col-code").value.trim().toUpperCase(),
      name: document.getElementById("new-col-name").value.trim(),
      city: document.getElementById("new-col-city").value.trim(),
      contact_email: document.getElementById("new-col-email").value.trim(),
      contact_phone: document.getElementById("new-col-phone").value.trim()
    };

    try {
      if (editId) {
        const resp = await Meliora.put(`/api/master/colleges/${editId}`, payload);
        Meliora.toast(resp.message || "College updated successfully!", "success");
      } else {
        await Meliora.post("/api/master/colleges", payload);
        Meliora.toast("College created successfully!", "success");
      }
      document.getElementById("modal-create-college").classList.remove("active");
      form.reset();
      document.getElementById("col-edit-id").value = "";
      loadMasterColleges();
    } catch (err) {
      Meliora.toast(err.message, "error");
    }
  };
}

function confirmDeleteCollege(id) {
  const c = allCollegesList.find(item => item.id === id);
  const name = c ? c.name : `ID ${id}`;
  Meliora.confirm(
    "Delete College",
    `Are you sure you want to delete college '${name}'? This action cannot be undone. Colleges with registered students cannot be deleted.`,
    async () => {
      try {
        await Meliora.delete(`/api/master/colleges/${id}`);
        Meliora.toast(`College '${name}' deleted.`, "success");
        loadMasterColleges();
      } catch (err) {
        Meliora.toast(err.message, "error");
      }
    },
    true,
    "Delete College"
  );
}

// 3. Students
async function loadMasterCollegesFilter() {
  const sel = document.getElementById("mst-student-college-filter");
  try {
    const data = await Meliora.get("/api/public/colleges");
    sel.innerHTML = '<option value="">All Colleges</option>' +
      (data.colleges || []).map(c => `<option value="${c.id}">${c.name}</option>`).join("");
  } catch (e) { }
}

// 3. STUDENT MANAGEMENT SUB-TABS & OPERATIONS
let activeEditingStudent = null;

function switchStudentSubTab(tab) {
  document.querySelectorAll(".std-subview").forEach(el => el.style.display = "none");
  document.querySelectorAll(".subnav-btn[id^='btn-sub-std-']").forEach(b => b.classList.remove("active"));

  const targetView = document.getElementById(`subview-std-${tab}`);
  const targetBtn = document.getElementById(`btn-sub-std-${tab}`);
  if (targetView) targetView.style.display = "block";
  if (targetBtn) targetBtn.classList.add("active");

  if (tab === "all") loadMasterStudents();
  if (tab === "history") loadAllStudentEditHistory();
  if (tab === "edit") loadMasterCollegesForStudentEdit();
}

async function loadMasterCollegesForStudentEdit() {
  const sel = document.getElementById("edt-student-college");
  if (!sel) return;
  try {
    const data = await Meliora.get("/api/public/colleges");
    sel.innerHTML = '<option value="">-- Select College --</option>' +
      (data.colleges || []).map(c => `<option value="${c.id}">${c.name} (${c.code}) - ${c.city}</option>`).join("");
  } catch (e) { }
}

async function loadMasterStudents() {
  const search = document.getElementById("mst-student-search-input").value.trim();
  const collegeId = document.getElementById("mst-student-college-filter").value;
  const tbody = document.getElementById("mst-students-table-body");

  let url = `/api/master/students?search=${encodeURIComponent(search)}`;
  if (collegeId) url += `&college_id=${collegeId}`;

  try {
    const data = await Meliora.get(url);
    const list = data.students || [];

    if (list.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 2rem; color: var(--slate-600);">No students found matching query.</td></tr>`;
      return;
    }

    tbody.innerHTML = list.map(s => `
      <tr>
        <td><span class="badge badge-1st" style="font-family: monospace;">${s.reg_no}</span></td>
        <td><strong>${s.name}</strong></td>
        <td>${s.college_name} (${s.college_code})</td>
        <td>${s.gender}</td>
        <td>${s.phone}<br><small style="color: var(--slate-600);">${s.email || '-'}</small></td>
        <td>
          <strong>${s.ind_count + s.grp_count}</strong> items
          ${s.group_team_codes ? `<div style="font-size: 0.72rem; color: var(--navy-primary); font-family: monospace;">Teams: ${s.group_team_codes}</div>` : ''}
        </td>
        <td>
          <button onclick="openEditStudentById(${s.id})" class="btn btn-primary btn-sm" style="margin-right: 4px;">
            ✏️ Edit Details
          </button>
          <button onclick="confirmDeleteStudent(${s.id}, '${s.reg_no}', '${s.name}')" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);">
            🗑️ Delete
          </button>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: red;">${err.message}</td></tr>`;
  }
}

function openEditStudentById(studentId) {
  switchStudentSubTab("edit");
  loadStudentForEditing(studentId);
}

async function loadStudentForEditing(targetId) {
  let studentId = targetId;
  const errorBox = document.getElementById("edt-error-alert");
  const successBox = document.getElementById("edt-success-alert");
  const warningBox = document.getElementById("edt-warning-alert");
  if (errorBox) errorBox.style.display = "none";
  if (successBox) successBox.style.display = "none";
  if (warningBox) warningBox.style.display = "none";

  if (!studentId) {
    const lookupInput = document.getElementById("edt-lookup-reg-no").value.trim();
    if (!lookupInput) {
      Meliora.toast("Please enter a Registration Number (e.g. A101) to fetch.", "error");
      return;
    }
    // Search by query to obtain ID
    try {
      const searchResp = await Meliora.get(`/api/master/students/search?q=${encodeURIComponent(lookupInput)}`);
      const students = searchResp.students || [];
      if (students.length === 0) {
        Meliora.toast(`No student found with query '${lookupInput}'.`, "error");
        return;
      }
      studentId = students[0].id;
    } catch (e) {
      Meliora.toast(e.message, "error");
      return;
    }
  }

  await loadMasterCollegesForStudentEdit();

  try {
    const data = await Meliora.get(`/api/master/students/${studentId}/details`);
    const student = data.student;
    activeEditingStudent = student;

    document.getElementById("edt-student-id").value = student.id;
    document.getElementById("edt-disp-reg-no").innerText = student.reg_no;
    document.getElementById("edt-disp-status").innerText = student.status.toUpperCase();
    document.getElementById("edt-student-name").value = student.name;
    document.getElementById("edt-student-phone").value = student.phone;
    document.getElementById("edt-student-gender").value = student.gender;
    document.getElementById("edt-student-college").value = student.college_id;
    document.getElementById("edt-student-email").value = student.email || "";

    // Populate enrolled events table
    const evBody = document.getElementById("edt-student-events-body");
    const indRegs = data.individual_registrations || [];
    const grpRegs = data.group_registrations || [];
    const allRegs = [...indRegs, ...grpRegs];

    if (allRegs.length === 0) {
      evBody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--slate-600);">No event registrations found for this student.</td></tr>`;
    } else {
      evBody.innerHTML = [
        ...indRegs.map(ir => `
          <tr>
            <td><span class="badge badge-grade">${ir.fest_category.toUpperCase()}</span></td>
            <td><strong>${ir.event_name}</strong> (${ir.event_code})</td>
            <td>Individual</td>
            <td>₹${ir.fee}</td>
            <td>${ir.venue} (${Meliora.formatDateDDMMYYYY(ir.event_date)})</td>
            <td><span class="badge ${ir.status === 'confirmed' ? 'badge-confirmed' : 'badge-reversed'}">${ir.status}</span></td>
          </tr>
        `),
        ...grpRegs.map(gr => `
          <tr>
            <td><span class="badge badge-grade">${gr.fest_category.toUpperCase()}</span></td>
            <td>
              <strong>${gr.event_name}</strong> - Team '${gr.team_name}' (<span class="badge badge-1st" style="font-family: monospace;">${gr.registration_code}</span>)
              ${gr.team_members ? `<div style="font-size: 0.74rem; color: var(--slate-600);">Members: ${gr.team_members.map(m => `${escapeMasterHtml(m.name)} (${escapeMasterHtml(m.reg_no)})`).join(", ")}</div>` : ''}
            </td>
            <td>Group (${gr.role})</td>
            <td>₹${gr.fee}</td>
            <td>${gr.venue} (${Meliora.formatDateDDMMYYYY(gr.event_date)})</td>
            <td><span class="badge ${gr.status === 'confirmed' ? 'badge-confirmed' : 'badge-reversed'}">${gr.status}</span></td>
          </tr>
        `)
      ].join("");
    }

    // Populate student specific edit history
    const histBody = document.getElementById("edt-student-history-body");
    const history = data.edit_history || [];
    if (history.length === 0) {
      histBody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--slate-600);">No administrative field changes recorded for this student yet.</td></tr>`;
    } else {
      histBody.innerHTML = history.map(h => `
        <tr>
          <td><small>${Meliora.formatDateTimeDDMMYYYY(h.modified_at)}</small></td>
          <td><strong>${h.field_changed}</strong></td>
          <td style="color: var(--crimson-primary); text-decoration: line-through;">${h.previous_value}</td>
          <td style="color: var(--success-text); font-weight: 700;">${h.updated_value}</td>
          <td><span class="badge badge-grade">${h.modified_by}</span></td>
        </tr>
      `).join("");
    }

    document.getElementById("edt-student-editor-section").style.display = "block";
    Meliora.toast(`Loaded student details for ${student.reg_no}`, "success");
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function promptConfirmStudentEdit() {
  if (!activeEditingStudent) {
    Meliora.toast("No student currently loaded.", "error");
    return;
  }

  const newName = document.getElementById("edt-student-name").value.trim();
  const newPhone = document.getElementById("edt-student-phone").value.trim();
  const newGender = document.getElementById("edt-student-gender").value;
  const newCollegeId = parseInt(document.getElementById("edt-student-college").value);
  const newCollegeText = document.getElementById("edt-student-college").options[document.getElementById("edt-student-college").selectedIndex].text;
  const newEmail = document.getElementById("edt-student-email").value.trim().toLowerCase();

  const diffs = [];
  if (activeEditingStudent.name !== newName) {
    diffs.push({ field: "Full Name", old: activeEditingStudent.name, next: newName });
  }
  if (activeEditingStudent.phone !== newPhone) {
    diffs.push({ field: "Phone Number", old: activeEditingStudent.phone, next: newPhone });
  }
  if (activeEditingStudent.gender !== newGender) {
    diffs.push({ field: "Gender", old: activeEditingStudent.gender, next: newGender });
  }
  if (activeEditingStudent.college_id !== newCollegeId) {
    diffs.push({ field: "College", old: activeEditingStudent.college_name, next: newCollegeText });
  }
  if ((activeEditingStudent.email || "").toLowerCase() !== newEmail) {
    diffs.push({ field: "Email Address", old: activeEditingStudent.email || "-", next: newEmail || "-" });
  }

  if (diffs.length === 0) {
    Meliora.toast("No changes detected to save.", "info");
    return;
  }

  document.getElementById("confirm-edt-reg-no").innerText = activeEditingStudent.reg_no;
  const diffBox = document.getElementById("confirm-edt-diff-container");
  diffBox.innerHTML = diffs.map(d => `
    <div class="field-change-item">
      <strong>${d.field}:</strong>
      <div>
        <span class="diff-old">${d.old}</span> ➔ <span class="diff-new">${d.next}</span>
      </div>
    </div>
  `).join("");

  const colNotice = document.getElementById("confirm-edt-college-notice");
  colNotice.style.display = (activeEditingStudent.college_id !== newCollegeId) ? "block" : "none";

  document.getElementById("modal-confirm-student-edit").classList.add("active");
}

async function proceedSaveStudentEdit() {
  document.getElementById("modal-confirm-student-edit").classList.remove("active");
  const saveBtn = document.getElementById("btn-save-student-edit");
  saveBtn.disabled = true;
  saveBtn.innerText = "Saving Modifications...";

  const studentId = activeEditingStudent.id;
  const payload = {
    name: document.getElementById("edt-student-name").value.trim(),
    phone: document.getElementById("edt-student-phone").value.trim(),
    gender: document.getElementById("edt-student-gender").value,
    college_id: parseInt(document.getElementById("edt-student-college").value),
    email: document.getElementById("edt-student-email").value.trim().toLowerCase(),
    reg_no: activeEditingStudent.reg_no // Protected: must match or error
  };

  const errAlert = document.getElementById("edt-error-alert");
  const successAlert = document.getElementById("edt-success-alert");
  const warnAlert = document.getElementById("edt-warning-alert");
  if (errAlert) errAlert.style.display = "none";
  if (successAlert) successAlert.style.display = "none";
  if (warnAlert) warnAlert.style.display = "none";

  try {
    const resp = await Meliora.put(`/api/master/students/${studentId}/edit`, payload);

    saveBtn.disabled = false;
    saveBtn.innerText = "💾 Save Changes";

    // Show success notification matching prompt requirements
    if (successAlert) {
      successAlert.innerText = `✓ ${resp.message}`;
      successAlert.style.display = "block";
    }

    if (resp.college_warnings && resp.college_warnings.length > 0) {
      if (warnAlert) {
        warnAlert.innerHTML = `<strong>⚠️ College Quota Alerts:</strong><br>` + resp.college_warnings.map(w => `• ${w}`).join("<br>");
        warnAlert.style.display = "block";
      }
    }

    Meliora.toast(resp.message, "success");
    // Reload student details to refresh edit history and registered events
    await loadStudentForEditing(studentId);
  } catch (err) {
    saveBtn.disabled = false;
    saveBtn.innerText = "💾 Save Changes";
    if (errAlert) {
      errAlert.innerText = `Error: ${err.message}`;
      errAlert.style.display = "block";
    }
    Meliora.toast(err.message, "error");
  }
}

function cancelStudentEdit() {
  if (activeEditingStudent) {
    loadStudentForEditing(activeEditingStudent.id);
  }
}

// Advanced Search Form
async function executeAdvancedStudentSearch() {
  const regNo = document.getElementById("srch-reg-no").value.trim();
  const name = document.getElementById("srch-name").value.trim();
  const college = document.getElementById("srch-college").value.trim();
  const phone = document.getElementById("srch-phone").value.trim();
  const email = document.getElementById("srch-email").value.trim();

  let params = new URLSearchParams();
  if (regNo) params.set("reg_no", regNo);
  if (name) params.set("name", name);
  if (college) params.set("college", college);
  if (phone) params.set("phone", phone);
  if (email) params.set("email", email);

  const container = document.getElementById("srch-results-container");
  const tbody = document.getElementById("srch-results-tbody");
  const countSpan = document.getElementById("srch-results-count");

  try {
    const data = await Meliora.get(`/api/master/students/search?${params.toString()}`);
    const results = data.students || [];

    countSpan.innerText = results.length;
    container.style.display = "block";

    if (results.length === 0) {
      tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; color: var(--slate-600); padding: 1.5rem;">No matching student registrations found.</td></tr>`;
      return;
    }

    tbody.innerHTML = results.map(s => `
      <tr>
        <td><span class="badge badge-1st" style="font-family: monospace;">${s.reg_no}</span></td>
        <td><strong>${s.name}</strong></td>
        <td>${s.college_name} (${s.college_code})</td>
        <td>${s.gender}</td>
        <td>${s.phone}</td>
        <td>${s.email || '-'}</td>
        <td>
          <strong>${s.ind_count + s.grp_count}</strong> items
          ${s.group_team_codes ? `<div style="font-size: 0.72rem; color: var(--navy-primary); font-family: monospace;">Teams: ${s.group_team_codes}</div>` : ''}
        </td>
        <td>
          <button onclick="openEditStudentById(${s.id})" class="btn btn-primary btn-sm">
            ✏️ Edit Details
          </button>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function clearAdvancedStudentSearch() {
  document.getElementById("srch-reg-no").value = "";
  document.getElementById("srch-name").value = "";
  document.getElementById("srch-college").value = "";
  document.getElementById("srch-phone").value = "";
  document.getElementById("srch-email").value = "";
  document.getElementById("srch-results-container").style.display = "none";
}

// Global Student Edit History
async function loadAllStudentEditHistory() {
  const tbody = document.getElementById("mst-global-edit-history-body");
  if (!tbody) return;

  try {
    const data = await Meliora.get("/api/master/students/edit-history");
    const history = data.history || [];

    if (history.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: var(--slate-600); padding: 2rem;">No student details modifications recorded yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = history.map(h => `
      <tr>
        <td><small>${Meliora.formatDateTimeDDMMYYYY(h.modified_at)}</small></td>
        <td><span class="badge badge-1st" style="font-family: monospace;">${h.reg_no}</span></td>
        <td><strong>${h.current_student_name || '-'}</strong></td>
        <td><strong>${h.field_changed}</strong></td>
        <td style="color: var(--crimson-primary); text-decoration: line-through;">${h.previous_value}</td>
        <td style="color: var(--success-text); font-weight: 700;">${h.updated_value}</td>
        <td><span class="badge badge-grade">${h.modified_by}</span></td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: red;">${err.message}</td></tr>`;
  }
}

function confirmDeleteStudent(id, regNo, name) {
  Meliora.confirm(
    "Delete Student Registration",
    `Are you sure you want to delete student ${name} (${regNo})? Note: The registration number ${regNo} will NEVER be reused, preserving sequence integrity.`,
    async () => {
      try {
        await Meliora.delete(`/api/master/students/${id}`);
        Meliora.toast(`Student ${regNo} deleted.`, "success");
        loadMasterStudents();
        loadMasterDashboard();
      } catch (err) {
        Meliora.toast(err.message, "error");
      }
    },
    true,
    "Delete Student"
  );
}

// 4. Events
async function loadMasterEvents() {
  const tbody = document.getElementById("mst-events-table-body");
  try {
    const data = await Meliora.get("/api/admin/events");
    allEventsList = data.events || [];

    tbody.innerHTML = allEventsList.map(ev => {
      const regCount = ev.item_type === 'individual' ? (ev.ind_count || 0) : (ev.grp_count || 0);
      return `
      <tr>
        <td><span class="badge badge-grade">${ev.event_code}</span></td>
        <td>
          <strong style="cursor: pointer; color: var(--navy-primary); text-decoration: underline;" onclick="openMasterEventRoster(${ev.id}, 'events')">${ev.name}</strong>
          <div style="font-size: 0.75rem; color: var(--slate-600);">${regCount} registered</div>
        </td>
        <td>${ev.fest_category.toUpperCase()}</td>
        <td>${ev.item_type.toUpperCase()} ${ev.item_type === 'group' ? `(Max ${ev.max_team_size})` : ''}</td>
        <td>${Meliora.formatDateDDMMYYYY(ev.event_date)} at ${ev.event_time}<br><small style="color: var(--slate-600);">📍 ${ev.venue}</small></td>
        <td>₹${ev.fee}</td>
        <td><span class="badge ${ev.registration_status === 'open' ? 'badge-open' : 'badge-closed'}">${ev.registration_status}</span></td>
        <td>
          <div style="display: flex; gap: 6px; flex-wrap: wrap;">
            <button onclick="openMasterEventRoster(${ev.id}, 'events')" class="btn btn-gold btn-sm">
              👥 Students
            </button>
            <button onclick="openEditEventModal(${ev.id})" class="btn btn-primary btn-sm">
              ✏️ Edit
            </button>
            <button onclick="toggleEventRegistration(${ev.id})" class="btn btn-outline btn-sm" style="color: ${ev.registration_status === 'open' ? 'var(--crimson-primary)' : '#059669'};">
              ${ev.registration_status === 'open' ? '🔒 Close' : '🔓 Open'}
            </button>
            <button onclick="confirmDeleteEvent(${ev.id})" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);">
              🗑️ Delete
            </button>
          </div>
        </td>
      </tr>
    `;
    }).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="8" style="color: red;">${err.message}</td></tr>`;
  }
}

async function loadMasterRegistrations() {
  const tbody = document.getElementById("mst-registrations-table-body");
  if (!tbody) return;
  try {
    const data = await Meliora.get("/api/admin/events");
    const events = data.events || [];
    if (events.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 2rem;">No events found.</td></tr>`;
      return;
    }
    tbody.innerHTML = events.map(ev => {
      const regCount = ev.item_type === 'individual' ? (ev.ind_count || 0) : (ev.grp_count || 0);
      return `
      <tr onclick="openMasterEventRoster(${ev.id}, 'registrations')" style="cursor: pointer;">
        <td><span class="badge badge-grade">${ev.event_code}</span></td>
        <td><strong>${ev.name}</strong></td>
        <td>${ev.fest_category.toUpperCase()}</td>
        <td>${ev.item_type.toUpperCase()}</td>
        <td>${Meliora.formatDateDDMMYYYY(ev.event_date)} at ${ev.event_time}<br><small style="color: var(--slate-600);">📍 ${ev.venue}</small></td>
        <td><strong>${regCount}</strong> registered</td>
        <td>
          <button type="button" onclick="event.stopPropagation(); openMasterEventRoster(${ev.id}, 'registrations')" class="btn btn-primary btn-sm">
            👥 View Students →
          </button>
        </td>
      </tr>
    `;
    }).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: red;">${err.message}</td></tr>`;
  }
}

async function openMasterEventRoster(eventId, sourceTab = "events") {
  const isRegs = sourceTab === "registrations";
  await MelioraRoster.openEventRosterPage({
    eventId,
    listViewId: isRegs ? "mst-regs-list-view" : "mst-events-list-view",
    rosterViewId: isRegs ? "mst-regs-roster-view" : "mst-event-roster-view",
    containerId: isRegs ? "mst-regs-roster-container" : "mst-roster-page-container"
  });
}

function openCreateEventModal() {
  document.getElementById("form-create-event").reset();
  document.getElementById("ev-edit-id").value = "";
  document.getElementById("ev-status").value = "open";
  document.getElementById("ev-date").value = "2026-11-20";
  document.getElementById("ev-time").value = "10:00 AM";
  document.getElementById("ev-fee").value = "100.0";
  document.getElementById("ev-team-size").value = "1";
  document.getElementById("modal-event-title").innerText = "Create Festival Event";
  document.getElementById("btn-save-event").innerText = "Save Event";
  document.getElementById("modal-create-event").classList.add("active");
}

function openEditEventModal(id) {
  const ev = allEventsList.find(item => item.id === id);
  if (!ev) return;
  document.getElementById("ev-edit-id").value = ev.id;
  document.getElementById("ev-code").value = ev.event_code || "";
  document.getElementById("ev-name").value = ev.name || "";
  document.getElementById("ev-cat").value = ev.fest_category || "literary";
  document.getElementById("ev-type").value = ev.item_type || "individual";
  document.getElementById("ev-status").value = ev.registration_status || "open";
  document.getElementById("ev-date").value = ev.event_date || "";
  document.getElementById("ev-time").value = ev.event_time || "";
  document.getElementById("ev-venue").value = ev.venue || "";
  document.getElementById("ev-fee").value = ev.fee != null ? ev.fee : 0;
  document.getElementById("ev-team-size").value = ev.max_team_size || 1;
  document.getElementById("ev-desc").value = ev.description || "";
  document.getElementById("ev-rules").value = ev.rules || "";
  document.getElementById("ev-instructions").value = ev.instructions || "";
  document.getElementById("modal-event-title").innerText = `Edit Event (${ev.event_code})`;
  document.getElementById("btn-save-event").innerText = "Update Event";
  document.getElementById("modal-create-event").classList.add("active");
}

function setupEventForm() {
  const form = document.getElementById("form-create-event");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const editId = document.getElementById("ev-edit-id").value;
    const payload = {
      event_code: document.getElementById("ev-code").value.trim().toUpperCase(),
      name: document.getElementById("ev-name").value.trim(),
      fest_category: document.getElementById("ev-cat").value,
      item_type: document.getElementById("ev-type").value,
      registration_status: document.getElementById("ev-status").value,
      event_date: document.getElementById("ev-date").value,
      event_time: document.getElementById("ev-time").value.trim(),
      venue: document.getElementById("ev-venue").value.trim(),
      fee: parseFloat(document.getElementById("ev-fee").value || 0),
      max_team_size: parseInt(document.getElementById("ev-team-size").value || 1),
      description: document.getElementById("ev-desc").value.trim(),
      rules: document.getElementById("ev-rules").value.trim(),
      instructions: document.getElementById("ev-instructions").value.trim()
    };

    try {
      if (editId) {
        const resp = await Meliora.put(`/api/master/events/${editId}`, payload);
        Meliora.toast(resp.message || "Event updated successfully!", "success");
      } else {
        await Meliora.post("/api/master/events", payload);
        Meliora.toast("Event created successfully!", "success");
      }
      document.getElementById("modal-create-event").classList.remove("active");
      form.reset();
      document.getElementById("ev-edit-id").value = "";
      loadMasterEvents();
    } catch (err) {
      Meliora.toast(err.message, "error");
    }
  };
}

async function toggleEventRegistration(id) {
  const ev = allEventsList.find(item => item.id === id);
  if (!ev) return;
  const nextStatus = ev.registration_status === "open" ? "closed" : "open";
  try {
    const resp = await Meliora.put(`/api/master/events/${id}/status`, { registration_status: nextStatus });
    Meliora.toast(resp.message, "info");
    loadMasterEvents();
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

async function bulkSetEventsRegistration(status) {
  const label = status === "closed" ? "CLOSE" : "OPEN";
  Meliora.confirm(
    `${label} All Event Registrations`,
    `Are you sure you want to set ALL events to ${label}?`,
    async () => {
      try {
        const resp = await Meliora.post("/api/master/events/bulk-status", { registration_status: status });
        Meliora.toast(resp.message, "success");
        loadMasterEvents();
      } catch (err) {
        Meliora.toast(err.message, "error");
      }
    },
    status === "closed",
    `${label} All`
  );
}

function confirmDeleteEvent(id) {
  const ev = allEventsList.find(item => item.id === id);
  const name = ev ? ev.name : `ID ${id}`;
  Meliora.confirm(
    "Delete Event",
    `Are you sure you want to delete event '${name}'? Events with active confirmed registrations cannot be deleted.`,
    async () => {
      try {
        await Meliora.delete(`/api/master/events/${id}`);
        Meliora.toast(`Event '${name}' deleted.`, "success");
        loadMasterEvents();
      } catch (err) {
        Meliora.toast(err.message, "error");
      }
    },
    true,
    "Delete Event"
  );
}

// 5. PAYMENT MANAGEMENT (QR CODES, HISTORY & SUBMISSIONS)
function switchPaymentSubTab(tab) {
  document.querySelectorAll(".pay-subview").forEach(el => el.style.display = "none");
  document.querySelectorAll(".subnav-btn[id^='btn-sub-pay-']").forEach(b => b.classList.remove("active"));

  const targetView = document.getElementById(`subview-pay-${tab}`);
  const targetBtn = document.getElementById(`btn-sub-pay-${tab}`);
  if (targetView) targetView.style.display = "block";
  if (targetBtn) targetBtn.classList.add("active");

  if (tab === "manage-qr") loadActivePaymentQR();
  if (tab === "qr-history") loadPaymentQRHistory();
  if (tab === "submissions") loadMasterPayments();
  if (tab === "settings") loadPaymentConfig();
}

async function loadActivePaymentQR() {
  try {
    const data = await Meliora.get("/api/master/payment-qr/active");
    const qr = data.active_qr || {};

    const img = document.getElementById("active-qr-preview-img");
    if (img && qr.image_path) {
      img.src = qr.image_path;
    }
    const badge = document.getElementById("active-qr-badge-version");
    if (badge) badge.innerText = qr.version_number || "v1.0";

    const upi = document.getElementById("active-qr-disp-upi");
    if (upi) upi.innerText = qr.upi_id || "meliora.artsfest@csmbank";

    const uploadDate = document.getElementById("active-qr-disp-upload-date");
    if (uploadDate) uploadDate.innerText = qr.upload_date || "-";

    const actDate = document.getElementById("active-qr-disp-act-date");
    if (actDate) actDate.innerText = qr.activation_date || "-";

    const uploader = document.getElementById("active-qr-disp-uploader");
    if (uploader) uploader.innerText = qr.uploaded_by || "System Master";

    const notes = document.getElementById("active-qr-disp-notes");
    if (notes) notes.innerText = qr.notes || "Official festival payment QR";
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

async function loadPaymentQRHistory() {
  const tbody = document.getElementById("mst-payment-qr-history-body");
  if (!tbody) return;

  try {
    const data = await Meliora.get("/api/master/payment-qr/history");
    const history = data.history || [];

    if (history.length === 0) {
      tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; color: var(--slate-600); padding: 2rem;">No payment QR history recorded.</td></tr>`;
      return;
    }

    tbody.innerHTML = history.map(r => `
      <tr>
        <td><span class="badge ${r.is_active ? 'badge-1st' : 'badge-grade'}" style="font-family: monospace;">${r.version_number}</span></td>
        <td>
          <img src="${r.image_path}" alt="QR" style="max-width: 50px; max-height: 50px; border-radius: 4px; border: 1px solid #cbd5e1; cursor: pointer;" onclick="openScreenshotModal('${r.image_path}', 'Payment QR ${r.version_number}')">
        </td>
        <td><strong>${r.upi_id || '-'}</strong></td>
        <td>${r.uploaded_by}</td>
        <td><small>${r.upload_date}</small></td>
        <td><small>${r.activation_date || '-'}</small></td>
        <td>
          <span class="badge ${r.is_active ? 'badge-confirmed' : 'badge-pending'}">
            ${r.is_active ? 'Active' : 'Inactive'}
          </span>
        </td>
        <td><small style="color: var(--slate-600);">${r.notes || '-'}</small></td>
        <td>
          ${!r.is_active ? `
            <button onclick="confirmReactivateQR(${r.id}, '${r.version_number}')" class="btn btn-gold btn-sm">
              ⚡ Re-activate
            </button>
          ` : `
            <span style="font-size: 0.8rem; font-weight: 700; color: #10b981;">✓ Current</span>
          `}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="9" style="color: red;">${err.message}</td></tr>`;
  }
}

let selectedQRFile = null;

function openUploadPaymentQRModal() {
  selectedQRFile = null;
  const fileInput = document.getElementById("qr-upload-file-input");
  if (fileInput) fileInput.value = "";

  const previewBox = document.getElementById("qr-live-preview-box");
  if (previewBox) previewBox.style.display = "none";

  // Fetch active QR details to suggest next version and default UPI
  Meliora.get("/api/master/payment-qr/active").then(data => {
    const qr = data.active_qr || {};
    const curVer = qr.version_number || "v1.0";
    let nextVer = "v1.1";
    try {
      const numPart = curVer.replace(/^v/i, "");
      const [maj, min] = numPart.split(".");
      nextVer = `v${maj}.${parseInt(min || 0) + 1}`;
    } catch (e) { }

    document.getElementById("qr-upload-version").value = nextVer;
    document.getElementById("qr-upload-upi").value = qr.upi_id || "meliora.artsfest@csmbank";
    document.getElementById("qr-upload-notes").value = `Activated on ${Meliora.formatDateDDMMYYYY(new Date().toISOString())}`;
  }).catch(() => {
    document.getElementById("qr-upload-version").value = "v1.1";
    document.getElementById("qr-upload-upi").value = "meliora.artsfest@csmbank";
  });

  document.getElementById("modal-upload-payment-qr").classList.add("active");
}

function closeUploadPaymentQRModal() {
  document.getElementById("modal-upload-payment-qr").classList.remove("active");
  selectedQRFile = null;
}

function handleQRFileSelect(event) {
  const file = event.target.files[0];
  if (!file) return;

  const validTypes = ["image/png", "image/jpeg", "image/jpg", "image/webp"];
  if (!validTypes.includes(file.type)) {
    Meliora.toast("Invalid image format! Please choose PNG, JPG, or WEBP.", "error");
    event.target.value = "";
    return;
  }

  if (file.size > 5 * 1024 * 1024) {
    Meliora.toast("File exceeds 5 MB limit. Please select a smaller image file.", "error");
    event.target.value = "";
    return;
  }

  selectedQRFile = file;
  const reader = new FileReader();
  reader.onload = function (e) {
    const previewImg = document.getElementById("qr-upload-preview-img");
    const previewMeta = document.getElementById("qr-upload-preview-meta");
    const previewBox = document.getElementById("qr-live-preview-box");

    previewImg.src = e.target.result;
    previewMeta.innerText = `${file.name} (${(file.size / 1024).toFixed(1)} KB, ${file.type})`;
    previewBox.style.display = "block";
  };
  reader.readAsDataURL(file);
}

async function submitActivatePaymentQR() {
  if (!selectedQRFile) {
    Meliora.toast("Please select a QR code image to upload.", "error");
    return;
  }

  const ver = document.getElementById("qr-upload-version").value.trim();
  const upi = document.getElementById("qr-upload-upi").value.trim();
  const notes = document.getElementById("qr-upload-notes").value.trim();

  if (!ver || !upi) {
    Meliora.toast("Version tag and UPI ID are required.", "error");
    return;
  }

  const submitBtn = document.getElementById("btn-submit-activate-qr");
  submitBtn.disabled = true;
  submitBtn.innerText = "Uploading & Activating QR...";

  try {
    // 1. Upload the image file
    const formData = new FormData();
    formData.append("qr_image", selectedQRFile);
    formData.append("upi_id", upi);
    formData.append("notes", notes);

    const uploadResp = await Meliora.postMultipart("/api/master/payment-qr/upload", formData);
    const prev = uploadResp.preview;

    // 2. Activate the newly uploaded QR
    const activatePayload = {
      temp_filename: prev.temp_filename,
      version_number: ver,
      upi_id: upi,
      notes: notes
    };
    const actResp = await Meliora.post("/api/master/payment-qr/activate", activatePayload);

    submitBtn.disabled = false;
    submitBtn.innerText = "🚀 Activate New QR";
    closeUploadPaymentQRModal();

    Meliora.toast(actResp.message, "success");
    await loadActivePaymentQR();
    await loadPaymentQRHistory();
  } catch (err) {
    submitBtn.disabled = false;
    submitBtn.innerText = "🚀 Activate New QR";
    Meliora.toast(err.message, "error");
  }
}

function confirmReactivateQR(qrId, versionNumber) {
  Meliora.confirm(
    "Re-activate Payment QR Code",
    `Are you sure you want to reactivate QR version '${versionNumber}' as the official festival payment QR? All future student payment pages will immediately display this QR.`,
    async () => {
      try {
        const resp = await Meliora.post("/api/master/payment-qr/activate", { qr_id: qrId });
        Meliora.toast(resp.message, "success");
        await loadActivePaymentQR();
        await loadPaymentQRHistory();
      } catch (err) {
        Meliora.toast(err.message, "error");
      }
    },
    false,
    "Re-activate QR"
  );
}

// 5. Payment Screenshot Proofs & Reversals
async function loadMasterPayments() {
  const tbody = document.getElementById("mst-payments-table-body");
  if (!tbody) return;

  try {
    const data = await Meliora.get("/api/master/payments");
    const list = data.payments || [];

    if (list.length === 0) {
      tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; padding: 2rem;">No payment submissions recorded.</td></tr>`;
      return;
    }

    tbody.innerHTML = list.map(p => `
      <tr>
        <td><code>${p.payment_code}</code></td>
        <td>
          <strong>${p.participant_name}</strong>
          <div style="font-size: 0.75rem; color: var(--slate-600); font-family: monospace;">
            ${p.reg_no}${p.member_reg_nos ? ` • Members: ${p.member_reg_nos}` : ''}
          </div>
        </td>
        <td>${p.college_name || '-'}</td>
        <td>${p.event_name} (${p.event_code})</td>
        <td style="font-weight: 700;">₹${p.amount}</td>
        <td><span class="badge badge-grade" style="font-family: monospace;">${p.qr_version || 'v1.0'}</span></td>
        <td>
          <img src="${p.screenshot_path}" alt="Proof" class="screenshot-thumb" onclick="openScreenshotModal('${p.screenshot_path}', '${p.payment_code} - ${p.participant_name}')">
        </td>
        <td>
          <span class="badge ${p.payment_status === 'confirmed' ? 'badge-confirmed' : 'badge-reversed'}">
            ${p.payment_status}
          </span>
          ${p.reversal_reason ? `<div style="font-size: 0.72rem; color: var(--crimson-primary); margin-top: 2px;">Reason: ${p.reversal_reason}</div>` : ''}
        </td>
        <td>
          ${p.payment_status === 'confirmed' ? `
            <button onclick="promptReversePayment(${p.id}, '${p.payment_code}', '${p.participant_name}')" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);">
              ↩️ Reverse Registration
            </button>
          ` : `
            <span style="font-size: 0.8rem; color: var(--slate-600);">Reversed</span>
          `}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="9" style="color: red;">${err.message}</td></tr>`;
  }
}

function openScreenshotModal(src, title) {
  document.getElementById("shot-modal-title").innerText = title;
  document.getElementById("shot-modal-img").src = src;
  document.getElementById("modal-view-screenshot").classList.add("active");
}

function promptReversePayment(id, code, name) {
  const reason = prompt(`Enter reason for reversing payment ${code} (${name}):\n(e.g. Transaction reference invalid / Image unreadable)`);
  if (!reason || !reason.trim()) return;

  Meliora.confirm(
    "Confirm Reversal",
    `Are you sure you want to reverse payment ${code}? This will immediately revoke the participant's event registration, invalidate their QR admission pass, and record an audit log entry.`,
    async () => {
      try {
        await Meliora.post(`/api/master/payments/${id}/reverse`, { reversal_reason: reason.trim() });
        Meliora.toast(`Payment ${code} and registration reversed.`, "success");
        loadMasterPayments();
        loadMasterGroups();
        loadMasterDashboard();
      } catch (err) {
        Meliora.toast(err.message, "error");
      }
    },
    true,
    "Reverse Registration"
  );
}

// 6. Result Publishing Engine
async function populateResultEventsDropdown() {
  const sel = document.getElementById("mst-result-event-select");
  try {
    const data = await Meliora.get("/api/public/events");
    allEventsList = data.events || [];
    sel.innerHTML = '<option value="">-- Choose Competition Event --</option>' +
      allEventsList.map(e => `<option value="${e.id}">${e.name} (${e.event_code}) - ${e.fest_category.toUpperCase()}</option>`).join("");
  } catch (e) { }
}

async function loadEventResultsEditor() {
  const eventId = document.getElementById("mst-result-event-select").value;
  const view = document.getElementById("mst-results-editor-view");

  if (!eventId) {
    view.style.display = "none";
    return;
  }

  try {
    const data = await Meliora.get(`/api/master/events/${eventId}/results-editor`);
    const ev = data.event;
    activeResultAllocations = data.entries || [];

    document.getElementById("editor-event-name").innerText = `${ev.name} (${ev.event_code})`;
    document.getElementById("editor-event-meta").innerText = `${ev.fest_category.toUpperCase()} • ${ev.item_type.toUpperCase()} • ${activeResultAllocations.length} Registered`;

    const pill = document.getElementById("editor-status-pill");
    const unpubBtn = document.getElementById("btn-unpublish-result");
    if (data.is_published) {
      pill.innerHTML = `<span class="badge badge-open" style="font-size: 0.85rem; padding: 4px 12px;">✓ Published to Public Standings</span>`;
      unpubBtn.style.display = "inline-block";
    } else {
      pill.innerHTML = `<span class="badge badge-upcoming" style="font-size: 0.85rem; padding: 4px 12px;">Draft (Not Visible on Leaderboard)</span>`;
      unpubBtn.style.display = "none";
    }

    const tbody = document.getElementById("mst-result-allocations-body");
    if (activeResultAllocations.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; padding: 2rem;">No confirmed participants for this event yet.</td></tr>`;
    } else {
      tbody.innerHTML = activeResultAllocations.map((a, idx) => `
        <tr>
          <td><strong>${a.college_name}</strong> (${a.college_code})</td>
          <td>
            <strong>${escapeMasterHtml(a.participant_name)}</strong>${a.gender ? ` <span class="badge badge-pending" style="font-size: 0.7rem; margin-left: 4px;">${escapeMasterHtml(a.gender)}</span>` : ''}
            ${a.members ? `<div style="font-size: 0.75rem; color: var(--slate-600);">${a.members.map(m => `${escapeMasterHtml(m.name)} (<code>${escapeMasterHtml(m.reg_no)}</code>)`).join(", ")}</div>` : ''}
          </td>
          <td><code>${a.reg_no}</code></td>
          <td>
            <select class="form-select alloc-grade" data-idx="${idx}">
              <option value="None" ${a.grade === 'None' ? 'selected' : ''}>None</option>
              <option value="A" ${a.grade === 'A' ? 'selected' : ''}>Grade A</option>
              <option value="B" ${a.grade === 'B' ? 'selected' : ''}>Grade B</option>
              <option value="C" ${a.grade === 'C' ? 'selected' : ''}>Grade C</option>
              <option value="D" ${a.grade === 'D' ? 'selected' : ''}>Grade D</option>
            </select>
          </td>
          <td>
            <select class="form-select alloc-position" data-idx="${idx}">
              <option value="None" ${a.position === 'None' ? 'selected' : ''}>No Prize</option>
              <option value="First" ${a.position === 'First' ? 'selected' : ''}>🥇 First Prize</option>
              <option value="Second" ${a.position === 'Second' ? 'selected' : ''}>🥈 Second Prize</option>
              <option value="Third" ${a.position === 'Third' ? 'selected' : ''}>🥉 Third Prize</option>
            </select>
          </td>
          <td style="text-align: right; font-weight: 700;">
            ${a.points || 0} pts
          </td>
        </tr>
      `).join("");
    }

    view.style.display = "block";
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

async function saveResults(action) {
  const eventId = document.getElementById("mst-result-event-select").value;
  if (!eventId) return;

  if (action === "unpublish") {
    try {
      await Meliora.post(`/api/master/events/${eventId}/save-results`, { action: "unpublish" });
      Meliora.toast("Results unpublished back to draft.", "info");
      loadEventResultsEditor();
      loadMasterGenderResults();
    } catch (e) { Meliora.toast(e.message, "error"); }
    return;
  }

  // Collect allocations from DOM
  const gradeSelects = document.querySelectorAll(".alloc-grade");
  const posSelects = document.querySelectorAll(".alloc-position");

  const prizesChosen = { "First": 0, "Second": 0, "Third": 0 };
  const allocations = [];

  for (let i = 0; i < gradeSelects.length; i++) {
    const idx = parseInt(gradeSelects[i].getAttribute("data-idx"));
    const grade = gradeSelects[i].value;
    const pos = posSelects[i].value;

    if (pos !== "None") {
      prizesChosen[pos] = (prizesChosen[pos] || 0) + 1;
      if (prizesChosen[pos] > 1) {
        Meliora.toast(`DUPLICATE PRIZE: Only one participant/team can receive ${pos} Prize!`, "error");
        return;
      }
    }

    const orig = activeResultAllocations[idx];
    allocations.push({
      registration_id: orig.registration_id,
      student_id: orig.student_id,
      college_id: orig.college_id,
      grade: grade,
      position: pos
    });
  }

  try {
    const resp = await Meliora.post(`/api/master/events/${eventId}/save-results`, {
      action: action,
      allocations: allocations
    });
    Meliora.toast(resp.message, "success");
    loadEventResultsEditor();
    loadMasterGenderResults();
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

// 7. Scoring Configuration
async function loadScoringConfig() {
  try {
    const data = await Meliora.get("/api/master/scoring");
    const cfg = data.config || {};

    document.getElementById("pts-first").value = cfg.first_prize_points;
    document.getElementById("pts-second").value = cfg.second_prize_points;
    document.getElementById("pts-third").value = cfg.third_prize_points;
    document.getElementById("pts-group-first").value = cfg.group_first_prize_points ?? cfg.first_prize_points;
    document.getElementById("pts-group-second").value = cfg.group_second_prize_points ?? cfg.second_prize_points;
    document.getElementById("pts-group-third").value = cfg.group_third_prize_points ?? cfg.third_prize_points;
    document.getElementById("pts-grade-a").value = cfg.grade_a_points;
    document.getElementById("pts-grade-b").value = cfg.grade_b_points;
    document.getElementById("pts-grade-c").value = cfg.grade_c_points;
    document.getElementById("pts-grade-d").value = cfg.grade_d_points;
    document.getElementById("pts-cumulative").checked = Boolean(cfg.cumulative_grade_points);
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function setupScoringForm() {
  const form = document.getElementById("scoring-config-form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const payload = {
      first_prize_points: parseFloat(document.getElementById("pts-first").value),
      second_prize_points: parseFloat(document.getElementById("pts-second").value),
      third_prize_points: parseFloat(document.getElementById("pts-third").value),
      group_first_prize_points: parseFloat(document.getElementById("pts-group-first").value),
      group_second_prize_points: parseFloat(document.getElementById("pts-group-second").value),
      group_third_prize_points: parseFloat(document.getElementById("pts-group-third").value),
      grade_a_points: parseFloat(document.getElementById("pts-grade-a").value),
      grade_b_points: parseFloat(document.getElementById("pts-grade-b").value),
      grade_c_points: parseFloat(document.getElementById("pts-grade-c").value),
      grade_d_points: parseFloat(document.getElementById("pts-grade-d").value),
      cumulative_grade_points: document.getElementById("pts-cumulative").checked
    };

    try {
      const resp = await Meliora.post("/api/master/scoring", payload);
      Meliora.toast(resp.message, "success");
      loadMasterLeaderboard();
    } catch (err) {
      Meliora.toast(err.message, "error");
    }
  };
}

// 8. College Portal Admin Accounts
async function loadMasterAdmins() {
  const tbody = document.getElementById("mst-admins-table-body");
  try {
    const data = await Meliora.get("/api/master/admins");
    allAdminsList = data.admins || [];
    tbody.innerHTML = allAdminsList.map(a => `
      <tr>
        <td><strong>${a.username}</strong></td>
        <td>${a.full_name}</td>
        <td>
          ${a.college_name
        ? `<span class="badge badge-grade">${a.college_name} (${a.college_code})</span>`
        : `<span class="badge badge-closed">Not Assigned</span>`}
        </td>
        <td><span class="badge ${a.is_active ? 'badge-open' : 'badge-closed'}">${a.is_active ? 'Active' : 'Disabled'}</span></td>
        <td>${Meliora.formatDateTimeDDMMYYYY(a.created_at)}</td>
        <td>
          <div style="display: flex; gap: 6px; flex-wrap: wrap;">
            <button onclick="openEditAdminModal(${a.id})" class="btn btn-primary btn-sm">✏️ Edit</button>
            <button onclick="toggleAdminStatus(${a.id})" class="btn btn-outline btn-sm">
              ${a.is_active ? 'Deactivate' : 'Activate'}
            </button>
          </div>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" style="color: red;">${err.message}</td></tr>`;
  }
}

async function populateAdminCollegeDropdown(selectedId = "") {
  const select = document.getElementById("adm-college-id");
  if (!select) return;
  try {
    const data = await Meliora.get("/api/public/colleges");
    const list = data.colleges || [];
    select.innerHTML = '<option value="">-- Select College --</option>' +
      list.map(c => `<option value="${c.id}">${c.name} (${c.code})</option>`).join("");
    if (selectedId) select.value = String(selectedId);
  } catch (err) {
    Meliora.toast("Failed to load colleges: " + err.message, "error");
  }
}

async function openCreateAdminModal() {
  document.getElementById("form-create-admin").reset();
  document.getElementById("adm-edit-id").value = "";
  document.getElementById("adm-new-user").disabled = false;
  document.getElementById("adm-new-pass").required = true;
  document.getElementById("adm-pass-label").innerText = "Password *";
  document.getElementById("modal-admin-title").innerText = "Create College Portal User";
  document.getElementById("btn-save-admin").innerText = "Create User";
  await populateAdminCollegeDropdown("");
  document.getElementById("modal-create-admin").classList.add("active");
}

async function openEditAdminModal(id) {
  const a = allAdminsList.find(item => item.id === id);
  if (!a) return;
  document.getElementById("adm-edit-id").value = a.id;
  document.getElementById("adm-new-user").value = a.username;
  document.getElementById("adm-new-user").disabled = false;
  document.getElementById("adm-new-name").value = a.full_name || "";
  document.getElementById("adm-new-pass").value = "";
  document.getElementById("adm-new-pass").required = false;
  document.getElementById("adm-pass-label").innerText = "New Password (leave blank to keep current)";
  document.getElementById("modal-admin-title").innerText = `Edit College Portal User (${a.username})`;
  document.getElementById("btn-save-admin").innerText = "Save Changes";
  await populateAdminCollegeDropdown(a.college_id || "");
  document.getElementById("modal-create-admin").classList.add("active");
}

function setupAdminForm() {
  const form = document.getElementById("form-create-admin");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const editId = document.getElementById("adm-edit-id").value;
    const collegeId = document.getElementById("adm-college-id").value;
    if (!collegeId) {
      Meliora.toast("Please assign a college to this user.", "error");
      return;
    }
    const payload = {
      username: document.getElementById("adm-new-user").value.trim().toLowerCase(),
      full_name: document.getElementById("adm-new-name").value.trim(),
      college_id: parseInt(collegeId, 10),
      password: document.getElementById("adm-new-pass").value
    };

    try {
      if (editId) {
        const resp = await Meliora.put(`/api/master/admins/${editId}`, payload);
        Meliora.toast(resp.message || "College Portal user updated.", "success");
      } else {
        await Meliora.post("/api/master/admins", payload);
        Meliora.toast("College Portal user created.", "success");
      }
      document.getElementById("modal-create-admin").classList.remove("active");
      form.reset();
      document.getElementById("adm-edit-id").value = "";
      loadMasterAdmins();
    } catch (err) {
      Meliora.toast(err.message, "error");
    }
  };
}

async function toggleAdminStatus(id) {
  try {
    const resp = await Meliora.put(`/api/master/admins/${id}/toggle`, {});
    Meliora.toast(resp.message, "info");
    loadMasterAdmins();
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

// 9. Payment Gateway Configuration
async function loadPaymentConfig() {
  try {
    const data = await Meliora.get("/api/master/payment-config");
    const s = data.settings || {};
    document.getElementById("cfg-upi-id").value = s.upi_id || "";
    document.getElementById("cfg-account-name").value = s.account_name || "";
    document.getElementById("cfg-bank-name").value = s.bank_name || "";
    document.getElementById("cfg-account-no").value = s.account_number || "";
    document.getElementById("cfg-ifsc").value = s.ifsc_code || "";
    document.getElementById("cfg-qr-path").value = s.official_qr_image || "/static/images/default_qr.svg";
    document.getElementById("cfg-instructions").value = s.payment_instructions || "";
  } catch (e) { }
}

function setupPaymentConfigForm() {
  const form = document.getElementById("payment-config-form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const payload = {
      upi_id: document.getElementById("cfg-upi-id").value.trim(),
      account_name: document.getElementById("cfg-account-name").value.trim(),
      bank_name: document.getElementById("cfg-bank-name").value.trim(),
      account_number: document.getElementById("cfg-account-no").value.trim(),
      ifsc_code: document.getElementById("cfg-ifsc").value.trim(),
      official_qr_image: document.getElementById("cfg-qr-path").value.trim(),
      payment_instructions: document.getElementById("cfg-instructions").value.trim()
    };

    try {
      await Meliora.post("/api/master/payment-config", payload);
      Meliora.toast("Payment configuration updated.", "success");
    } catch (err) {
      Meliora.toast(err.message, "error");
    }
  };
}

// 10. Support Contacts
async function loadMasterContacts() {
  const tbody = document.getElementById("mst-contacts-table-body");
  try {
    const data = await Meliora.get("/api/master/support-contacts");
    allContactsList = data.contacts || [];
    tbody.innerHTML = allContactsList.map(c => `
      <tr>
        <td><strong>${c.name}</strong></td>
        <td>${c.role}</td>
        <td>${c.phone}</td>
        <td>${c.email || '-'}</td>
        <td>${c.available_hours || '-'}</td>
        <td>
          <div style="display: flex; gap: 6px;">
            <button onclick="openEditSupportModal(${c.id})" class="btn btn-primary btn-sm">✏️ Edit</button>
            <button onclick="deleteSupportContact(${c.id})" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);">🗑️</button>
          </div>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" style="color: red;">${err.message}</td></tr>`;
  }
}

function openCreateSupportModal() {
  document.getElementById("form-support-contact").reset();
  document.getElementById("sup-edit-id").value = "";
  document.getElementById("sup-order").value = "1";
  document.getElementById("modal-support-title").innerText = "Add Support Contact";
  document.getElementById("btn-save-support").innerText = "Add Contact";
  document.getElementById("modal-support-contact").classList.add("active");
}

function openEditSupportModal(id) {
  const c = allContactsList.find(item => item.id === id);
  if (!c) return;
  document.getElementById("sup-edit-id").value = c.id;
  document.getElementById("sup-name").value = c.name || "";
  document.getElementById("sup-role").value = c.role || "";
  document.getElementById("sup-phone").value = c.phone || "";
  document.getElementById("sup-email").value = c.email || "";
  document.getElementById("sup-hours").value = c.available_hours || "";
  document.getElementById("sup-order").value = c.display_order || 1;
  document.getElementById("modal-support-title").innerText = "Edit Support Contact";
  document.getElementById("btn-save-support").innerText = "Save Changes";
  document.getElementById("modal-support-contact").classList.add("active");
}

function setupSupportContactForm() {
  const form = document.getElementById("form-support-contact");
  if (!form) return;
  form.onsubmit = async (e) => {
    e.preventDefault();
    const editId = document.getElementById("sup-edit-id").value;
    const payload = {
      name: document.getElementById("sup-name").value.trim(),
      role: document.getElementById("sup-role").value.trim(),
      phone: document.getElementById("sup-phone").value.trim(),
      email: document.getElementById("sup-email").value.trim(),
      available_hours: document.getElementById("sup-hours").value.trim(),
      display_order: parseInt(document.getElementById("sup-order").value || 1)
    };

    try {
      if (editId) {
        const resp = await Meliora.put(`/api/master/support-contacts/${editId}`, payload);
        Meliora.toast(resp.message || "Support contact updated.", "success");
      } else {
        await Meliora.post("/api/master/support-contacts", payload);
        Meliora.toast("Support contact created.", "success");
      }
      document.getElementById("modal-support-contact").classList.remove("active");
      form.reset();
      document.getElementById("sup-edit-id").value = "";
      loadMasterContacts();
    } catch (err) {
      Meliora.toast(err.message, "error");
    }
  };
}

async function deleteSupportContact(id) {
  try {
    await Meliora.delete(`/api/master/support-contacts/${id}`);
    Meliora.toast("Support contact removed.", "info");
    loadMasterContacts();
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

// 10B. Festival Details, Dates, Locations & Global Registration Control
async function loadFestivalSettings() {
  try {
    const data = await Meliora.get("/api/master/festival-settings");
    const s = data.settings || {};
    document.getElementById("fest-cfg-name").value = s.festival_name || "MELIORA 2K27";
    document.getElementById("fest-cfg-subtitle").value = s.festival_subtitle || "";
    document.getElementById("fest-cfg-day1-date").value = Meliora.formatDateDDMMYYYY(s.day1_date || "");
    document.getElementById("fest-cfg-day1-venue").value = s.day1_venue || "";
    document.getElementById("fest-cfg-day2-date").value = Meliora.formatDateDDMMYYYY(s.day2_date || "");
    document.getElementById("fest-cfg-day2-venue").value = s.day2_venue || "";
    document.getElementById("fest-reg-closed-msg").value = s.registration_closed_message || "";
    const waInput = document.getElementById("fest-cfg-whatsapp-link");
    if (waInput) waInput.value = s.whatsapp_group_link || "";
    updateRegistrationStatusUI(s.registration_open !== false);
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

async function saveFestivalSettings() {
  const payload = {
    festival_name: document.getElementById("fest-cfg-name").value.trim(),
    festival_subtitle: document.getElementById("fest-cfg-subtitle").value.trim(),
    day1_date: Meliora.formatDateDDMMYYYY(document.getElementById("fest-cfg-day1-date").value.trim()),
    day1_venue: document.getElementById("fest-cfg-day1-venue").value.trim(),
    day2_date: Meliora.formatDateDDMMYYYY(document.getElementById("fest-cfg-day2-date").value.trim()),
    day2_venue: document.getElementById("fest-cfg-day2-venue").value.trim(),
    registration_open: document.getElementById("fest-reg-open-select").value === "1",
    registration_closed_message: document.getElementById("fest-reg-closed-msg").value.trim(),
    whatsapp_group_link: (document.getElementById("fest-cfg-whatsapp-link")?.value || "").trim()
  };

  try {
    const resp = await Meliora.put("/api/master/festival-settings", payload);
    Meliora.toast(resp.message || "Festival settings saved.", "success");
    updateRegistrationStatusUI(payload.registration_open);
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function setupFestivalSettingsForm() {
  const form = document.getElementById("fest-settings-form");
  if (!form) return;
  form.onsubmit = async (e) => {
    e.preventDefault();
    await saveFestivalSettings();
  };
}

async function toggleGlobalRegistration() {
  try {
    const resp = await Meliora.post("/api/master/registration/toggle", {});
    updateRegistrationStatusUI(resp.registration_open);
    Meliora.toast(resp.message, resp.registration_open ? "success" : "info");
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

// 11. Audit Logs
async function loadMasterAuditLogs() {
  const search = document.getElementById("mst-audit-search").value.trim();
  const tbody = document.getElementById("mst-audit-table-body");

  try {
    const data = await Meliora.get(`/api/master/audit-logs?search=${encodeURIComponent(search)}`);
    const logs = data.logs || [];

    if (logs.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; padding: 2rem;">No audit records found.</td></tr>`;
      return;
    }

    tbody.innerHTML = logs.map(l => `
      <tr>
        <td><small>${Meliora.formatDateTimeDDMMYYYY(l.created_at)}</small></td>
        <td><span class="badge ${l.user_type === 'master' ? 'badge-1st' : l.user_type === 'admin' ? 'badge-open' : 'badge-grade'}">${l.user_type}</span></td>
        <td><strong>${l.user_name || '-'}</strong></td>
        <td><code>${l.action}</code></td>
        <td>${l.target_entity} ${l.target_id ? `(${l.target_id})` : ''}</td>
        <td style="font-size: 0.8rem; max-width: 320px; word-break: break-word;">${l.details}</td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" style="color: red;">${err.message}</td></tr>`;
  }
}

// 12. Festival Leaderboard & Gender-Wise Individual Results
function escapeMasterHtml(str) {
  return String(str == null ? "" : str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderGenderResultsRows(list, emptyMsg) {
  if (!list || list.length === 0) {
    return `<tr><td colspan="12" style="text-align: center; padding: 2rem; color: var(--slate-600);">${escapeMasterHtml(emptyMsg)}</td></tr>`;
  }

  return list.map(s => {
    const breakdown = (s.prizes_breakdown || []).map(p => {
      const tags = [];
      if (p.position && p.position !== "None") tags.push(p.position);
      if (p.grade && p.grade !== "None") tags.push(`Grade ${p.grade}`);
      const detail = tags.length ? ` (${tags.join(", ")})` : "";
      return `<div style="font-size: 0.78rem; line-height: 1.35;">• <strong>${escapeMasterHtml(p.event_name)}</strong>${escapeMasterHtml(detail)} — ${p.points} pts</div>`;
    }).join("");

    return `
      <tr>
        <td class="pt-col-rank"><span class="badge ${s.rank === 1 ? 'badge-1st' : s.rank === 2 ? 'badge-2nd' : s.rank === 3 ? 'badge-3rd' : 'badge-pending'}">#${s.rank}</span></td>
        <td><strong>${escapeMasterHtml(s.name)}</strong></td>
        <td><code>${escapeMasterHtml(s.reg_no)}</code></td>
        <td class="pt-col-college">${escapeMasterHtml(s.college_name)} (${escapeMasterHtml(s.college_code)})</td>
        <td class="pt-col-college">${breakdown || '<span style="color: var(--slate-500); font-size: 0.8rem;">No prizes/grades yet</span>'}</td>
        <td class="pt-cell-single">${s.first_prizes || 0}</td>
        <td class="pt-cell-single">${s.second_prizes || 0}</td>
        <td class="pt-cell-single pt-cell-single-last">${s.third_prizes || 0}</td>
        <td class="pt-cell-grade pt-cell-grade-a">${s.grade_a_count || 0}</td>
        <td class="pt-cell-grade pt-cell-grade-b">${s.grade_b_count || 0}</td>
        <td class="pt-cell-grade pt-cell-grade-c pt-cell-grades-last">${s.grade_c_count || 0}</td>
        <td class="pt-cell-total">${s.total_points || 0}</td>
      </tr>
    `;
  }).join("");
}

async function loadMasterGenderResults() {
  const maleBody = document.getElementById("mst-male-results-body");
  const femaleBody = document.getElementById("mst-female-results-body");
  if (!maleBody && !femaleBody) return;

  try {
    const [maleData, femaleData] = await Promise.all([
      Meliora.get("/api/public/leaderboard/male"),
      Meliora.get("/api/public/leaderboard/female")
    ]);
    const hasResult = s => (s.prizes_breakdown && s.prizes_breakdown.length > 0) || (s.total_points || 0) > 0;
    if (maleBody) {
      const maleList = (maleData.leaderboard || []).filter(hasResult);
      maleBody.innerHTML = renderGenderResultsRows(maleList, "No published Male results yet.");
    }
    if (femaleBody) {
      const femaleList = (femaleData.leaderboard || []).filter(hasResult);
      femaleBody.innerHTML = renderGenderResultsRows(femaleList, "No published Female results yet.");
    }
  } catch (err) {
    const errRow = `<tr><td colspan="12" style="color: red; text-align: center;">Failed to load results: ${escapeMasterHtml(err.message)}</td></tr>`;
    if (maleBody) maleBody.innerHTML = errRow;
    if (femaleBody) femaleBody.innerHTML = errRow;
  }
}

let masterLbType = "college";
function switchMasterLb(type) {
  masterLbType = type;
  const colBtn = document.getElementById("mst-btn-lb-col");
  const maleBtn = document.getElementById("mst-btn-lb-male");
  const femBtn = document.getElementById("mst-btn-lb-fem");
  if (colBtn) colBtn.classList.toggle("active", type === "college");
  if (maleBtn) maleBtn.classList.toggle("active", type === "male");
  if (femBtn) femBtn.classList.toggle("active", type === "female");
  loadMasterLeaderboard();
}

function downloadMasterEventResultsPdf() {
  const sel = document.getElementById("mst-result-event-select");
  const eventId = sel ? sel.value : "";
  if (!eventId) {
    Meliora.toast("Please select an event first.", "info");
    return;
  }
  MelioraPdfCustomizer.open({
    reportType: "results",
    title: "Event Results PDF",
    basePdfUrl: `/api/master/events/${eventId}/results/pdf`,
    defaultFilename: `meliora_event_${eventId}_results.pdf`,
    defaultPerPage: "",
    params: { event_id: eventId, include_drafts: "1" },
  });
}

async function loadMasterLeaderboard() {
  const collegeWrap = document.getElementById("mst-lb-college-wrap");
  const genderWrap = document.getElementById("mst-lb-gender-wrap");
  const tbody = document.getElementById("mst-leaderboard-table-body");
  const genderBody = document.getElementById("mst-leaderboard-gender-body");

  if (masterLbType !== "college") {
    if (collegeWrap) collegeWrap.style.display = "none";
    if (genderWrap) genderWrap.style.display = "block";
    if (!genderBody) return;
    try {
      const endpoint = masterLbType === "male" ? "/api/public/leaderboard/male" : "/api/public/leaderboard/female";
      const data = await Meliora.get(endpoint);
      const label = masterLbType === "male" ? "Male" : "Female";
      genderBody.innerHTML = renderGenderResultsRows(data.leaderboard || [], `No ${label} participants/results found.`);
    } catch (err) {
      genderBody.innerHTML = `<tr><td colspan="12" style="color: red; text-align: center;">Failed to load leaderboard: ${escapeMasterHtml(err.message)}</td></tr>`;
    }
    return;
  }

  if (collegeWrap) collegeWrap.style.display = "block";
  if (genderWrap) genderWrap.style.display = "none";
  if (!tbody) return;

  try {
    const data = await Meliora.get("/api/public/leaderboard/colleges");
    const list = data.leaderboard || [];

    if (list.length === 0) {
      tbody.innerHTML = `<tr><td colspan="12" style="text-align: center; padding: 2rem; color: var(--slate-600);">No results published yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = list.map(c => `
      <tr>
        <td class="pt-col-rank"><span class="badge ${c.rank === 1 ? 'badge-1st' : c.rank === 2 ? 'badge-2nd' : c.rank === 3 ? 'badge-3rd' : 'badge-pending'}">#${c.rank}</span></td>
        <td class="pt-col-college"><strong>${c.college_name}</strong> (${c.college_code})</td>
        <td class="pt-cell-single">${c.single_first || 0}</td>
        <td class="pt-cell-single">${c.single_second || 0}</td>
        <td class="pt-cell-single pt-cell-single-last">${c.single_third || 0}</td>
        <td class="pt-cell-group">${c.group_first || 0}</td>
        <td class="pt-cell-group">${c.group_second || 0}</td>
        <td class="pt-cell-group pt-cell-group-last">${c.group_third || 0}</td>
        <td class="pt-cell-grade pt-cell-grade-a">${c.grade_a_count || 0}</td>
        <td class="pt-cell-grade pt-cell-grade-b">${c.grade_b_count || 0}</td>
        <td class="pt-cell-grade pt-cell-grade-c pt-cell-grades-last">${c.grade_c_count || 0}</td>
        <td class="pt-cell-total">${c.total_points || 0}</td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="12" style="color: red; text-align: center;">Failed to load leaderboard: ${err.message}</td></tr>`;
  }
}

function _readMasterRowsPerSheet(inputId, fallback = 8) {
  let perPage = parseInt(document.getElementById(inputId)?.value || String(fallback), 10);
  if (isNaN(perPage) || perPage < 1) perPage = 1;
  if (perPage > 30) perPage = 30;
  return perPage;
}

// 11. PRINTABLE SHEET PDF & GROUP MANAGEMENT
function downloadMasterStudentSheetsPdf() {
  const collegeSel = document.getElementById("mst-student-college-filter");
  const searchInput = document.getElementById("mst-student-search-input");
  const collegeId = collegeSel ? collegeSel.value : "";
  const search = searchInput ? searchInput.value.trim() : "";
  const perPage = _readMasterRowsPerSheet("mst-student-rows-per-sheet", 8);

  const params = new URLSearchParams();
  if (collegeId) params.set("college_id", collegeId);
  if (search) params.set("search", search);

  const qStr = params.toString();
  const basePdfUrl = `/api/master/students/college-sheets/pdf${qStr ? `?${qStr}` : ""}`;
  const filename = collegeId ? `meliora_college_${collegeId}_student_sheets.pdf` : "meliora_all_colleges_student_sheets.pdf";

  MelioraPdfCustomizer.open({
    reportType: "college_sheets",
    title: "Student Registration Sheets PDF",
    basePdfUrl,
    defaultFilename: filename,
    defaultPerPage: perPage,
    params: { college_id: collegeId, search },
  });
}

function switchGroupSubTab(tab) {
  document.querySelectorAll(".grp-subview").forEach(el => el.style.display = "none");
  document.querySelectorAll(".subnav-btn[id^='btn-sub-grp-']").forEach(b => b.classList.remove("active"));

  const targetView = document.getElementById(`subview-grp-${tab}`);
  const targetBtn = document.getElementById(`btn-sub-grp-${tab}`);
  if (targetView) targetView.style.display = "block";
  if (targetBtn) targetBtn.classList.add("active");

  if (tab === "all") loadMasterGroups();
}

async function loadMasterGroupFilters() {
  const colSel = document.getElementById("mst-group-college-filter");
  const evSel = document.getElementById("mst-group-event-filter");
  if (colSel) {
    try {
      const cData = await Meliora.get("/api/public/colleges");
      const prevCol = colSel.value;
      colSel.innerHTML = '<option value="">All Colleges</option>' +
        (cData.colleges || []).map(c => `<option value="${c.id}">${escapeMasterHtml(c.name)} (${escapeMasterHtml(c.code)})</option>`).join("");
      if (prevCol) colSel.value = prevCol;
    } catch (e) { }
  }
  if (evSel) {
    try {
      const eData = await Meliora.get("/api/admin/events");
      const prevEv = evSel.value;
      const grpEvents = (eData.events || []).filter(ev => ev.item_type === "group");
      evSel.innerHTML = '<option value="">All Group Events</option>' +
        grpEvents.map(ev => `<option value="${ev.id}">${escapeMasterHtml(ev.name)} (${escapeMasterHtml(ev.event_code)})</option>`).join("");
      if (prevEv) evSel.value = prevEv;
    } catch (e) { }
  }
}

function renderMasterGroupRow(g, includeReverseAction = true) {
  const membersHtml = (g.members || []).map(m =>
    `<div><strong>${escapeMasterHtml(m.name)}</strong> (<code>${escapeMasterHtml(m.reg_no)}</code>) <small style="color: var(--slate-600);">${escapeMasterHtml(m.role.toUpperCase())}</small></div>`
  ).join("") || "-";
  const isConfirmed = g.status === "confirmed";
  return `
    <tr>
      <td><span class="badge badge-1st" style="font-family: monospace; font-size: 0.9rem;">${escapeMasterHtml(g.registration_code)}</span></td>
      <td><strong>${escapeMasterHtml(g.event_name)}</strong><div style="font-size: 0.75rem; color: var(--slate-600);">${escapeMasterHtml(g.event_code)}</div></td>
      <td><strong>${escapeMasterHtml(g.team_name)}</strong><div style="font-size: 0.75rem; color: var(--slate-600);">Leader: ${escapeMasterHtml(g.leader_name)} (${escapeMasterHtml(g.leader_reg_no)})</div></td>
      <td>${escapeMasterHtml(g.college_name)} (${escapeMasterHtml(g.college_code)})</td>
      <td style="font-size: 0.8rem; line-height: 1.45;">${membersHtml}</td>
      <td>
        <span class="badge ${isConfirmed ? 'badge-confirmed' : 'badge-reversed'}">${escapeMasterHtml(g.status)}</span>
        ${g.admission_time ? `<div style="margin-top: 3px;"><span class="badge badge-admitted">Admitted</span></div>` : ''}
      </td>
      <td>
        <div style="display: flex; gap: 6px; flex-wrap: wrap;">
          <button type="button" onclick="openMasterGroupModal(${g.id})" class="btn btn-primary btn-sm">👁️ View / Edit</button>
          ${includeReverseAction && isConfirmed && g.payment_record_id ? `
            <button type="button" onclick="promptReversePayment(${g.payment_record_id}, '${escapeMasterHtml(g.payment_code || g.registration_code)}', '${escapeMasterHtml(g.team_name)}')" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);">↩️ Reverse</button>
          ` : ''}
        </div>
      </td>
    </tr>
  `;
}

async function loadMasterGroups() {
  const tbody = document.getElementById("mst-groups-table-body");
  if (!tbody) return;

  const search = (document.getElementById("mst-group-search-input")?.value || "").trim();
  const collegeId = document.getElementById("mst-group-college-filter")?.value || "";
  const eventId = document.getElementById("mst-group-event-filter")?.value || "";
  const statusVal = document.getElementById("mst-group-status-filter")?.value || "confirmed";

  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (collegeId) params.set("college_id", collegeId);
  if (eventId) params.set("event_id", eventId);
  params.set("status", statusVal);

  try {
    const data = await Meliora.get(`/api/master/groups?${params.toString()}`);
    const list = data.groups || [];
    if (list.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 2rem; color: var(--slate-600);">No group teams found matching filter.</td></tr>`;
      return;
    }
    tbody.innerHTML = list.map(g => renderMasterGroupRow(g, true)).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: red;">${escapeMasterHtml(err.message)}</td></tr>`;
  }
}

function downloadMasterGroupSheetsPdf() {
  const collegeId = document.getElementById("mst-group-college-filter")?.value || "";
  const eventId = document.getElementById("mst-group-event-filter")?.value || "";
  const search = (document.getElementById("mst-group-search-input")?.value || "").trim();
  const perPage = _readMasterRowsPerSheet("mst-group-rows-per-sheet", 8);

  const params = new URLSearchParams();
  if (collegeId) params.set("college_id", collegeId);
  if (eventId) params.set("event_id", eventId);
  if (search) params.set("search", search);

  const qStr = params.toString();
  const basePdfUrl = `/api/master/groups/sheets/pdf${qStr ? `?${qStr}` : ""}`;
  const filename = collegeId ? `meliora_college_${collegeId}_group_sheets.pdf` : "meliora_group_team_sheets.pdf";

  MelioraPdfCustomizer.open({
    reportType: "group_sheets",
    title: "Group Team Registration Sheets PDF",
    basePdfUrl,
    defaultFilename: filename,
    defaultPerPage: perPage,
    params: { college_id: collegeId, event_id: eventId, search },
  });
}

async function executeAdvancedGroupSearch() {
  const params = new URLSearchParams();
  const code = document.getElementById("srch-grp-code").value.trim();
  const name = document.getElementById("srch-grp-name").value.trim();
  const memberReg = document.getElementById("srch-grp-member-reg").value.trim();
  const college = document.getElementById("srch-grp-college").value.trim();
  const eventName = document.getElementById("srch-grp-event").value.trim();

  if (code) params.set("team_code", code);
  if (name) params.set("team_name", name);
  if (memberReg) params.set("member_reg_no", memberReg);
  if (college) params.set("college", college);
  if (eventName) params.set("event", eventName);

  const container = document.getElementById("mst-group-search-results-container");
  const tbody = document.getElementById("mst-group-search-results-body");
  const countSpan = document.getElementById("grp-srch-count");

  try {
    const data = await Meliora.get(`/api/master/groups/search?${params.toString()}`);
    const list = data.groups || [];
    countSpan.innerText = list.length;
    container.style.display = "block";
    if (list.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: var(--slate-600); padding: 1.5rem;">No matching group teams found.</td></tr>`;
      return;
    }
    tbody.innerHTML = list.map(g => renderMasterGroupRow(g, false)).join("");
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function clearAdvancedGroupSearch() {
  document.getElementById("srch-grp-code").value = "";
  document.getElementById("srch-grp-name").value = "";
  document.getElementById("srch-grp-member-reg").value = "";
  document.getElementById("srch-grp-college").value = "";
  document.getElementById("srch-grp-event").value = "";
  document.getElementById("mst-group-search-results-container").style.display = "none";
}

async function openMasterGroupModal(groupId) {
  try {
    const data = await Meliora.get(`/api/master/groups/${groupId}/details`);
    const g = data.group;
    document.getElementById("mst-grp-modal-title").innerText = `Group Team — ${g.registration_code} (${g.team_name})`;
    document.getElementById("mst-grp-edit-id").value = g.id;
    document.getElementById("mst-grp-edit-name").value = g.team_name;

    const membersRows = (g.members || []).map(m => `
      <tr>
        <td><span class="badge ${m.role === 'leader' ? 'badge-1st' : 'badge-grade'}">${escapeMasterHtml(m.role.toUpperCase())}</span></td>
        <td><code>${escapeMasterHtml(m.reg_no)}</code></td>
        <td><strong>${escapeMasterHtml(m.name)}</strong></td>
        <td>${escapeMasterHtml(m.gender)}</td>
        <td>${escapeMasterHtml(m.phone || '-')}</td>
      </tr>
    `).join("");

    document.getElementById("mst-grp-modal-body").innerHTML = `
      <table class="data-table" style="margin-bottom: 1rem;">
        <tr><th style="width: 34%;">Permanent Team No</th><td><span class="badge badge-1st" style="font-family: monospace; font-size: 1rem;">${escapeMasterHtml(g.registration_code)}</span></td></tr>
        <tr><th>Event Name</th><td><strong>${escapeMasterHtml(g.event_name)}</strong> (${escapeMasterHtml(g.event_code)})</td></tr>
        <tr><th>College</th><td><strong>${escapeMasterHtml(g.college_name)}</strong> (${escapeMasterHtml(g.college_code)}) • ${escapeMasterHtml(g.college_city)}</td></tr>
        <tr><th>Payment</th><td><code>${escapeMasterHtml(g.payment_code || '-')}</code> • <span class="badge ${g.payment_status === 'confirmed' ? 'badge-confirmed' : 'badge-reversed'}">${escapeMasterHtml(g.payment_status || g.status)}</span></td></tr>
        <tr><th>Admission</th><td>${g.admission_time ? `Admitted on ${Meliora.formatDateTimeDDMMYYYY(g.admission_time)}` : 'Pending'}</td></tr>
      </table>
      <h4 style="margin: 0.75rem 0 0.5rem; color: var(--navy-primary);">Team Members (${(g.members || []).length})</h4>
      <div class="table-responsive">
        <table class="data-table">
          <thead><tr><th>Role</th><th>Reg No</th><th>Student Name</th><th>Gender</th><th>Phone</th></tr></thead>
          <tbody>${membersRows}</tbody>
        </table>
      </div>
      ${g.screenshot_path ? `
        <div style="margin-top: 0.75rem; text-align: center; background: var(--slate-50); padding: 0.6rem; border-radius: 8px; border: 1px solid var(--slate-200);">
          <img src="${escapeMasterHtml(g.screenshot_path)}" alt="Payment Proof" style="max-width: 100%; max-height: 180px; border-radius: 6px;">
        </div>
      ` : ''}
    `;

    document.getElementById("modal-group-details").classList.add("active");
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

async function saveMasterGroupRename() {
  const groupId = document.getElementById("mst-grp-edit-id").value;
  const teamName = document.getElementById("mst-grp-edit-name").value.trim();
  if (!groupId || teamName.length < 2) return;
  try {
    const resp = await Meliora.put(`/api/master/groups/${groupId}/edit`, { team_name: teamName });
    Meliora.toast(resp.message || "Team updated.", "success");
    document.getElementById("modal-group-details").classList.remove("active");
    loadMasterGroups();
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function confirmResetAllRegistrations() {
  Meliora.confirm(
    "Delete All Students, Group Items & Reset Results",
    "This will permanently delete ALL registered students, ALL individual and group registrations, ALL payment proofs, and ALL published/draft results. The college & student point tables will return to 0, and registration numbers will reset so the next student starts at A101 and the next group team starts at G01.",
    async () => {
      try {
        const resp = await Meliora.post("/api/master/reset-all-registrations", {});
        Meliora.toast(resp.message || "All registrations and results reset successfully.", "success");
        loadMasterDashboard();
        loadMasterStudents();
        loadMasterGroups();
        loadMasterPayments();
        loadMasterLeaderboard();
        loadMasterEvents();
      } catch (err) {
        Meliora.toast(err.message, "error");
      }
    },
    true,
    "Delete All & Reset"
  );
}

// 12. EVENT SHEETS (CUSTOMIZABLE JUDGE SHEETS - LIVE PREVIEW & CUSTOM LAYOUT)
let _esColWidthsDirty = false;
let _esPreviewTimer = null;

async function loadEventSheetsTab() {
  const sel = document.getElementById("mst-es-event-select");
  if (!sel) return;
  try {
    const data = await Meliora.get("/api/admin/events");
    allEventsList = data.events || [];
    const prev = sel.value;
    sel.innerHTML = '<option value="">-- Choose Event --</option>' +
      allEventsList.map(ev =>
        `<option value="${ev.id}">${escapeMasterHtml(ev.name)} (${escapeMasterHtml(ev.event_code)}) - ${escapeMasterHtml(ev.fest_category.toUpperCase())} (${escapeMasterHtml(ev.item_type.toUpperCase())})</option>`
      ).join("");
    if (prev) sel.value = prev;
  } catch (err) {
    Meliora.toast(err.message || "Failed to load events.", "error");
  }
  updateEventSheetPreview();
}

function onEventSheetConfigChange(resetWidths = false) {
  if (resetWidths) {
    _esColWidthsDirty = false;
    const gridEl = document.getElementById("mst-es-col-widths-grid");
    if (gridEl) gridEl.innerHTML = "";
  }
  updateEventSheetPreview();
}

function scheduleEventSheetPreview(resetWidths = false) {
  if (resetWidths) {
    _esColWidthsDirty = false;
    const gridEl = document.getElementById("mst-es-col-widths-grid");
    if (gridEl) gridEl.innerHTML = "";
  }
  clearTimeout(_esPreviewTimer);
  _esPreviewTimer = setTimeout(() => updateEventSheetPreview(), 220);
}

function resetEventSheetLayout() {
  const orientEl = document.getElementById("mst-es-orientation");
  const perPageEl = document.getElementById("mst-es-per-page");
  const rowH = document.getElementById("mst-es-row-height");
  if (orientEl) orientEl.value = "portrait";
  if (perPageEl) perPageEl.value = "10";
  if (rowH) rowH.value = "";
  onEventSheetConfigChange(true);
}

function _readEventSheetParams() {
  let cols = parseInt(document.getElementById("mst-es-cols")?.value || "3", 10);
  if (isNaN(cols) || cols < 1) cols = 1;
  if (cols > 12) cols = 12;

  const labels = (document.getElementById("mst-es-labels")?.value || "").trim();
  const orientation = document.getElementById("mst-es-orientation")?.value || "portrait";

  let perPage = parseInt(document.getElementById("mst-es-per-page")?.value || "10", 10);
  if (isNaN(perPage) || perPage < 1) perPage = 10;
  if (perPage > 50) perPage = 50;

  const rhRaw = (document.getElementById("mst-es-row-height")?.value || "").trim();
  let rowHeight = "";
  if (rhRaw) {
    const rhVal = parseFloat(rhRaw);
    if (!isNaN(rhVal) && rhVal >= 4) {
      rowHeight = String(Math.min(80, rhVal));
    }
  }

  let colWidths = "";
  const widthInputs = Array.from(document.querySelectorAll("#mst-es-col-widths-grid input[data-col-idx]"));
  if (widthInputs.length === cols + 3 && _esColWidthsDirty) {
    colWidths = widthInputs.map(inp => {
      const v = parseFloat(inp.value);
      return isNaN(v) || v < 4 ? "10" : String(v);
    }).join(",");
  }

  return { cols, labels, orientation, perPage, rowHeight, colWidths };
}

async function updateEventSheetPreview() {
  const previewBox = document.getElementById("mst-es-live-preview-container");
  const gridEl = document.getElementById("mst-es-col-widths-grid");
  const sumEl = document.getElementById("mst-es-col-width-sum");
  const sel = document.getElementById("mst-es-event-select");
  if (!previewBox) return;

  const cfg = _readEventSheetParams();
  const rawLabels = cfg.labels.split(",").map(s => s.trim());
  const defaultPrefix = cfg.cols > 7 ? "C" : "Col ";
  const customHeaders = [];
  for (let i = 0; i < cfg.cols; i++) {
    customHeaders.push(rawLabels[i] ? rawLabels[i] : `${defaultPrefix}${i + 1}`);
  }

  const eventId = sel ? sel.value : "";
  const ev = allEventsList.find(e => String(e.id) === String(eventId));

  if (!eventId) {
    const isLandscape = cfg.orientation === "landscape";
    const usableMm = isLandscape ? 273.0 : 186.0;
    const slW = isLandscape ? 12.0 : 10.0;
    const regW = isLandscape ? 34.0 : 28.0;
    const totalW = isLandscape ? 28.0 : 24.0;
    const critW = parseFloat(((usableMm - slW - regW - totalW) / cfg.cols).toFixed(1));
    const defaultWidths = [slW, regW, ...Array(cfg.cols).fill(critW), totalW];
    const headers = ["Sl", "Register No", ...customHeaders, "Total"];

    let activeWidths = defaultWidths;
    if (cfg.colWidths) {
      const parts = cfg.colWidths.split(",").map(x => parseFloat(x) || 10);
      const sum = parts.reduce((a, b) => a + b, 0) || usableMm;
      activeWidths = parts.map(v => parseFloat(((v / sum) * usableMm).toFixed(1)));
    }
    if (gridEl && sumEl && typeof MelioraPdfCustomizer !== "undefined") {
      // Update header labels if column names changed while keeping values
      const existingInputs = gridEl.querySelectorAll("input[data-col-idx]");
      if (existingInputs.length === headers.length) {
        const spans = gridEl.querySelectorAll("label span");
        headers.forEach((h, i) => { if (spans[i]) { spans[i].textContent = h; spans[i].title = h; } });
      }
      MelioraPdfCustomizer._renderColWidthInputs(
        headers,
        activeWidths,
        usableMm,
        gridEl,
        sumEl,
        "scheduleEventSheetPreview(false);",
        "_esColWidthsDirty = true;"
      );
    }

    const effRh = cfg.rowHeight ? parseFloat(cfg.rowHeight) : 8.2;
    const sampleRows = [];
    for (let r = 1; r <= Math.min(cfg.perPage, 5); r++) {
      sampleRows.push([String(r), `A10${r}`, ...Array(cfg.cols + 1).fill("")]);
    }
    if (typeof MelioraPdfCustomizer !== "undefined") {
      MelioraPdfCustomizer.renderPreviewSheetsInto(previewBox, {
        doc_title: "Event Sheet Sample Preview (Select an Event Above for Registered Numbers)",
        orientation: cfg.orientation,
        usable_width_mm: usableMm,
        rows_per_page: cfg.perPage,
        row_height_mm: effRh,
        headers,
        col_widths_mm: activeWidths,
        sections: [{
          title: "Event Sheet Sample — Select an Event Above",
          meta_lines: [`Showing sample layout (${cfg.perPage} rows/sheet) • Select an event to load all registered numbers`],
          rows: sampleRows,
          show_judge_signature: true,
        }],
      });
    }
    return;
  }

  try {
    const q = new URLSearchParams();
    q.set("type", "event_sheet");
    q.set("event_id", String(eventId));
    q.set("cols", String(cfg.cols));
    if (cfg.labels) q.set("labels", cfg.labels);
    q.set("orientation", cfg.orientation);
    q.set("per_page", String(cfg.perPage));
    if (cfg.rowHeight) q.set("row_height", cfg.rowHeight);
    if (cfg.colWidths) q.set("col_widths", cfg.colWidths);

    const data = await Meliora.get(`/api/master/pdf-preview?${q.toString()}`);
    if (gridEl && sumEl && typeof MelioraPdfCustomizer !== "undefined") {
      const existingInputs = gridEl.querySelectorAll("input[data-col-idx]");
      if (existingInputs.length === (data.headers || []).length) {
        const spans = gridEl.querySelectorAll("label span");
        (data.headers || []).forEach((h, i) => { if (spans[i]) { spans[i].textContent = h; spans[i].title = h; } });
      }
      MelioraPdfCustomizer._renderColWidthInputs(
        data.headers || [],
        data.col_widths_mm || [],
        data.usable_width_mm,
        gridEl,
        sumEl,
        "scheduleEventSheetPreview(false);",
        "_esColWidthsDirty = true;"
      );
      MelioraPdfCustomizer.renderPreviewSheetsInto(previewBox, data);
    }
  } catch (err) {
    previewBox.innerHTML = `<div style="color: var(--crimson-primary); padding: 1rem;">Preview error: ${escapeMasterHtml(err.message)}</div>`;
  }
}

function downloadMasterEventSheetPdf() {
  const sel = document.getElementById("mst-es-event-select");
  const eventId = sel ? sel.value : "";
  if (!eventId) {
    Meliora.toast("Please select an event first.", "info");
    return;
  }

  const cfg = _readEventSheetParams();
  const params = new URLSearchParams();
  params.set("cols", String(cfg.cols));
  if (cfg.labels) params.set("labels", cfg.labels);
  params.set("orientation", cfg.orientation);
  params.set("per_page", String(cfg.perPage));
  if (cfg.rowHeight) params.set("row_height", cfg.rowHeight);
  if (cfg.colWidths) params.set("col_widths", cfg.colWidths);

  const ev = allEventsList.find(e => String(e.id) === String(eventId));
  const code = ev ? ev.event_code : eventId;
  Meliora.downloadPdf(`/api/master/events/${eventId}/sheet/pdf?${params.toString()}`, `meliora_event_sheet_${code}.pdf`);
}

// --- HOME PAGE PHOTO GALLERY MANAGEMENT ---
function setupGalleryUploadForm() {
  const form = document.getElementById("form-mst-gallery-upload");
  const fileInput = document.getElementById("mst-gallery-files");
  const previewWrap = document.getElementById("mst-gallery-selected-preview");
  const statusEl = document.getElementById("mst-gallery-upload-status");
  const submitBtn = document.getElementById("btn-mst-gallery-upload");
  if (!form || !fileInput) return;

  fileInput.onchange = () => {
    const files = Array.from(fileInput.files || []);
    if (!previewWrap) return;
    if (files.length === 0) {
      previewWrap.style.display = "none";
      previewWrap.innerHTML = "";
      return;
    }
    previewWrap.style.display = "flex";
    previewWrap.style.flexWrap = "wrap";
    previewWrap.style.gap = "10px";
    previewWrap.innerHTML = "";
    files.forEach(file => {
      const box = document.createElement("div");
      box.style.cssText = "width: 96px; text-align: center;";
      const img = document.createElement("img");
      img.style.cssText = "width: 96px; height: 68px; object-fit: cover; border-radius: 6px; border: 1px solid var(--slate-300); display: block;";
      img.src = URL.createObjectURL(file);
      img.onload = () => URL.revokeObjectURL(img.src);
      const label = document.createElement("div");
      label.style.cssText = "font-size: 0.72rem; color: var(--slate-600); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin-top: 3px;";
      label.textContent = file.name;
      box.appendChild(img);
      box.appendChild(label);
      previewWrap.appendChild(box);
    });
  };

  form.onsubmit = async (e) => {
    e.preventDefault();
    const files = Array.from(fileInput.files || []);
    if (files.length === 0) {
      Meliora.toast("Please choose at least one image file.", "error");
      return;
    }
    const captionInput = document.getElementById("mst-gallery-caption");
    const caption = captionInput ? captionInput.value.trim() : "";

    submitBtn.disabled = true;
    let uploaded = 0;
    const errors = [];
    try {
      for (let i = 0; i < files.length; i++) {
        const f = files[i];
        if (statusEl) statusEl.textContent = `Uploading ${i + 1} of ${files.length}: ${f.name}...`;
        const fd = new FormData();
        fd.append("photo", f);
        if (caption) fd.append("caption", caption);
        try {
          await Meliora.postMultipart("/api/master/gallery", fd);
          uploaded++;
        } catch (err) {
          errors.push(`${f.name}: ${err.message}`);
        }
      }

      if (uploaded > 0) {
        Meliora.toast(
          uploaded === 1 ? "Photo added to home page gallery." : `${uploaded} photos added to home page gallery.`,
          "success"
        );
      }
      if (errors.length > 0) {
        Meliora.toast(`Some uploads failed: ${errors.join(" | ")}`, "error", 6500);
      }
      form.reset();
      if (previewWrap) {
        previewWrap.style.display = "none";
        previewWrap.innerHTML = "";
      }
      await loadMasterGallery();
    } finally {
      submitBtn.disabled = false;
      if (statusEl) statusEl.textContent = "";
    }
  };
}

async function loadMasterGallery() {
  const grid = document.getElementById("mst-gallery-grid");
  const badge = document.getElementById("mst-gallery-count-badge");
  if (!grid) return;

  try {
    const data = await Meliora.get("/api/master/gallery");
    const photos = data.photos || [];
    if (badge) badge.innerText = String(photos.length);

    if (photos.length === 0) {
      grid.innerHTML = `
        <div style="grid-column: 1 / -1; text-align: center; padding: 2rem; color: var(--slate-600); background: var(--slate-50); border: 1px dashed var(--slate-300); border-radius: 10px;">
          No photos uploaded yet. Add photos above to show the scrolling gallery above the Point Table on the home page.
        </div>
      `;
      return;
    }

    grid.innerHTML = photos.map(p => {
      const safeSrc = escapeMasterHtml(p.image_path);
      const safeCap = escapeMasterHtml(p.caption || "");
      const safeBy = escapeMasterHtml(p.uploaded_by || "Master");
      const safeDate = escapeMasterHtml(Meliora.formatDateTimeDDMMYYYY(p.created_at || ""));
      return `
        <div class="master-gallery-item">
          <div class="master-gallery-thumb-wrap">
            <img src="${safeSrc}" alt="${safeCap || 'Gallery photo'}" loading="lazy">
          </div>
          <div class="master-gallery-meta">
            <div>
              <div style="font-size: 0.86rem; font-weight: 700; color: var(--navy-primary); word-break: break-word;">
                ${safeCap || '<span style="color: var(--slate-500); font-weight: 500;">No caption</span>'}
              </div>
              <div style="font-size: 0.72rem; color: var(--slate-600); margin-top: 3px;">
                ${safeDate}${safeBy ? ` • ${safeBy}` : ""}
              </div>
            </div>
            <div style="display: flex; justify-content: flex-end; margin-top: 4px;">
              <button type="button" class="btn btn-danger btn-sm" onclick="deleteMasterGalleryPhoto(${Number(p.id)})">
                🗑️ Delete
              </button>
            </div>
          </div>
        </div>
      `;
    }).join("");
  } catch (err) {
    grid.innerHTML = `<div style="grid-column: 1 / -1; color: var(--crimson-primary); padding: 1rem;">Failed to load gallery: ${escapeMasterHtml(err.message)}</div>`;
  }
}

function deleteMasterGalleryPhoto(photoId) {
  Meliora.confirm(
    "Delete Gallery Photo",
    "Remove this photo from the home page scrolling gallery? This permanently deletes the image file.",
    async () => {
      try {
        await Meliora.delete(`/api/master/gallery/${photoId}`);
        Meliora.toast("Photo deleted from gallery.", "success");
        loadMasterGallery();
      } catch (err) {
        Meliora.toast(`Delete failed: ${err.message}`, "error");
      }
    },
    true,
    "Delete Photo"
  );
}

// =========================================================================
// 13. LIVE RUNNING UPDATE BOARD (HOME PAGE TICKER)
// =========================================================================
let allLiveUpdatesList = [];

function setupMasterUpdateForm() {
  const form = document.getElementById("mst-update-form");
  const msgInput = document.getElementById("mst-update-message");
  const counter = document.getElementById("mst-update-char-count");
  if (msgInput && counter) {
    msgInput.addEventListener("input", () => {
      counter.textContent = `(${msgInput.value.length} / 500)`;
    });
  }
  if (!form) return;
  form.onsubmit = async (e) => {
    e.preventDefault();
    const editId = (document.getElementById("mst-update-edit-id")?.value || "").trim();
    const message = (document.getElementById("mst-update-message")?.value || "").trim();
    const tag = (document.getElementById("mst-update-tag")?.value || "UPDATE").trim().toUpperCase();
    const orderVal = parseInt(document.getElementById("mst-update-order")?.value || "0", 10);
    const display_order = Number.isNaN(orderVal) ? 0 : orderVal;
    const is_active = !!document.getElementById("mst-update-active")?.checked;

    if (!message) {
      Meliora.toast("Please enter an update message.", "error");
      return;
    }

    const submitBtn = document.getElementById("btn-mst-update-submit");
    if (submitBtn) submitBtn.disabled = true;
    try {
      const payload = { message, tag, display_order, is_active };
      if (editId) {
        const resp = await Meliora.put(`/api/master/live-updates/${editId}`, payload);
        Meliora.toast(resp.message || "Live update saved.", "success");
      } else {
        const resp = await Meliora.post("/api/master/live-updates", payload);
        Meliora.toast(resp.message || "Live update added.", "success");
      }
      resetMasterUpdateForm();
      await loadMasterLiveUpdates();
    } catch (err) {
      Meliora.toast(err.message, "error");
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  };
}

function resetMasterUpdateForm() {
  const form = document.getElementById("mst-update-form");
  if (form) form.reset();
  const editEl = document.getElementById("mst-update-edit-id");
  const titleEl = document.getElementById("mst-update-form-title");
  const submitBtn = document.getElementById("btn-mst-update-submit");
  const cancelBtn = document.getElementById("btn-mst-update-cancel");
  const activeEl = document.getElementById("mst-update-active");
  const orderEl = document.getElementById("mst-update-order");
  const counter = document.getElementById("mst-update-char-count");
  if (editEl) editEl.value = "";
  if (titleEl) titleEl.textContent = "📢 Add Running Update Message";
  if (submitBtn) submitBtn.textContent = "➕ Add Update to Board";
  if (cancelBtn) cancelBtn.style.display = "none";
  if (activeEl) activeEl.checked = true;
  if (orderEl) orderEl.value = "0";
  if (counter) counter.textContent = "(0 / 500)";
}

function startEditLiveUpdate(updateId) {
  const item = allLiveUpdatesList.find(u => Number(u.id) === Number(updateId));
  if (!item) return;
  document.getElementById("mst-update-edit-id").value = String(item.id);
  document.getElementById("mst-update-message").value = item.message || "";
  document.getElementById("mst-update-tag").value = (item.tag || "UPDATE").toUpperCase();
  document.getElementById("mst-update-order").value = String(item.display_order ?? 0);
  document.getElementById("mst-update-active").checked = item.is_active !== false;
  document.getElementById("mst-update-form-title").textContent = "✏️ Edit Running Update Message";
  document.getElementById("btn-mst-update-submit").textContent = "💾 Update Message";
  document.getElementById("btn-mst-update-cancel").style.display = "inline-flex";
  const counter = document.getElementById("mst-update-char-count");
  if (counter) counter.textContent = `(${(item.message || "").length} / 500)`;
  document.getElementById("mst-update-form")?.scrollIntoView({ behavior: "smooth", block: "center" });
}

function renderMasterUpdatesPreview(updates) {
  const container = document.getElementById("mst-updates-preview-container");
  if (!container) return;
  const active = updates.filter(u => u.is_active !== false);
  if (!active.length) {
    container.innerHTML = `<div style="color: var(--slate-500); font-size: 0.88rem; padding: 0.5rem 0;">No active updates right now — the bar stays hidden on the home page until at least one update is active.</div>`;
    return;
  }
  let loopList = active.slice();
  while (loopList.length < 4) loopList = loopList.concat(active);
  const itemsHtml = loopList.map(u => {
    const tag = String(u.tag || "UPDATE").toUpperCase();
    const tagClass = `tag-${tag.toLowerCase().replace(/[^a-z]/g, "")}`;
    return `
      <span class="update-ticker-item">
        <span class="update-ticker-tag ${tagClass}">${escapeMasterHtml(tag)}</span>
        <span>${escapeMasterHtml(u.message || "")}</span>
      </span>
      <span class="update-ticker-sep" aria-hidden="true">◆</span>
    `;
  }).join("");
  const totalChars = loopList.reduce((sum, u) => sum + String(u.message || "").length + String(u.tag || "").length + 6, 0);
  const durationSec = Math.max(18, Math.min(90, Math.round(totalChars * 0.22)));
  container.innerHTML = `
    <div class="update-ticker-bar" aria-label="Home page live updates preview">
      <div class="update-ticker-badge">
        <span class="update-ticker-dot" aria-hidden="true"></span>
        <span>Live Updates</span>
      </div>
      <div class="update-ticker-viewport">
        <div class="update-ticker-track" style="animation-duration: ${durationSec}s;">
          <div class="update-ticker-group">${itemsHtml}</div>
          <div class="update-ticker-group" aria-hidden="true">${itemsHtml}</div>
        </div>
      </div>
    </div>
  `;
}

function getMasterUpdateTagBadgeStyle(tag) {
  const t = String(tag || "UPDATE").toUpperCase();
  if (t === "IMPORTANT") return "background: #fee2e2; color: #991b1b; border: 1px solid #fca5a5;";
  if (t === "RESULT") return "background: #d1fae5; color: #065f46; border: 1px solid #6ee7b7;";
  if (t === "SCHEDULE") return "background: #e0f2fe; color: #075985; border: 1px solid #7dd3fc;";
  if (t === "INFO") return "background: #e2e8f0; color: #334155; border: 1px solid #cbd5e1;";
  return "background: #fef3c7; color: #92400e; border: 1px solid #fcd34d;";
}

async function loadMasterLiveUpdates() {
  const tbody = document.getElementById("mst-updates-table-body");
  const badge = document.getElementById("mst-updates-count-badge");
  if (!tbody) return;
  try {
    const data = await Meliora.get("/api/master/live-updates");
    allLiveUpdatesList = data.updates || [];
    if (badge) badge.textContent = String(allLiveUpdatesList.length);
    renderMasterUpdatesPreview(allLiveUpdatesList);

    if (!allLiveUpdatesList.length) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; padding: 1.5rem; color: var(--slate-600);">No update messages yet. Add one above to show the live ticker on the home page.</td></tr>`;
      return;
    }

    tbody.innerHTML = allLiveUpdatesList.map(u => {
      const active = u.is_active !== false;
      const tag = String(u.tag || "UPDATE").toUpperCase();
      const safeTag = escapeMasterHtml(tag);
      const safeMsg = escapeMasterHtml(u.message || "");
      const safeTime = escapeMasterHtml(Meliora.formatDateTimeDDMMYYYY(u.updated_at || u.created_at || ""));
      return `
        <tr>
          <td>
            <span class="badge ${active ? "badge-open" : "badge-closed"}">${active ? "LIVE" : "HIDDEN"}</span>
          </td>
          <td>
            <span style="display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.72rem; font-weight: 800; ${getMasterUpdateTagBadgeStyle(tag)}">${safeTag}</span>
          </td>
          <td style="max-width: 420px; word-break: break-word; font-weight: 600; color: var(--navy-primary);">${safeMsg}</td>
          <td>${Number(u.display_order ?? 0)}</td>
          <td style="font-size: 0.8rem; color: var(--slate-600); white-space: nowrap;">${safeTime}</td>
          <td>
            <div style="display: flex; gap: 6px; flex-wrap: nowrap;">
              <button type="button" class="btn btn-primary btn-sm" onclick="startEditLiveUpdate(${Number(u.id)})">✏️ Edit</button>
              <button type="button" class="btn btn-outline btn-sm" onclick="toggleLiveUpdateActive(${Number(u.id)}, ${active ? "false" : "true"})">
                ${active ? "🙈 Hide" : "👁 Show"}
              </button>
              <button type="button" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);" onclick="deleteLiveUpdate(${Number(u.id)})">🗑️</button>
            </div>
          </td>
        </tr>
      `;
    }).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" style="color: var(--crimson-primary); padding: 1rem;">Failed to load live updates: ${escapeMasterHtml(err.message)}</td></tr>`;
  }
}

async function toggleLiveUpdateActive(updateId, nextActive) {
  try {
    const resp = await Meliora.put(`/api/master/live-updates/${updateId}`, { is_active: !!nextActive });
    Meliora.toast(nextActive ? "Update is now LIVE on the home page." : "Update hidden from home page.", "success");
    await loadMasterLiveUpdates();
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

function deleteLiveUpdate(updateId) {
  Meliora.confirm(
    "Delete Live Update",
    "Remove this message permanently from the running update board?",
    async () => {
      try {
        await Meliora.delete(`/api/master/live-updates/${updateId}`);
        Meliora.toast("Live update deleted.", "success");
        const editId = (document.getElementById("mst-update-edit-id")?.value || "").trim();
        if (editId && Number(editId) === Number(updateId)) resetMasterUpdateForm();
        await loadMasterLiveUpdates();
      } catch (err) {
        Meliora.toast(`Delete failed: ${err.message}`, "error");
      }
    },
    true,
    "Delete Update"
  );
}



