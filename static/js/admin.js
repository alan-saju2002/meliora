// MELIORA College Portal Frontend Logic (Strictly scoped to assigned college for College Admin users)

let currentAdmin = null;
let adminEvents = [];
let collegeStudentsList = [];
let publishedResultsEvents = [];

document.addEventListener("DOMContentLoaded", async () => {
  setupAdminTabs();
  setupAdminLogin();
  await checkAdminAuth();
});

async function checkAdminAuth() {
  const token = Meliora.getToken();
  if (!token) {
    showAdminLogin();
    return;
  }

  try {
    const data = await Meliora.get("/api/admin/dashboard-stats");
    currentAdmin = data.admin || Meliora.getUser();
    Meliora.setUser(currentAdmin);
    showAdminDashboard();
    renderDashboardData(data);
    loadAdminEvents();
  } catch (err) {
    Meliora.clearToken();
    showAdminLogin();
  }
}

function showAdminLogin() {
  document.getElementById("admin-login-view").style.display = "block";
  document.getElementById("admin-dashboard-view").style.display = "none";
  document.getElementById("admin-nav-user").style.display = "none";
}

function showAdminDashboard() {
  document.getElementById("admin-login-view").style.display = "none";
  document.getElementById("admin-dashboard-view").style.display = "block";
  document.getElementById("admin-nav-user").style.display = "flex";

  const name = currentAdmin ? (currentAdmin.full_name || currentAdmin.username) : "Coordinator";
  const colLabel = currentAdmin && currentAdmin.college_name
    ? `${currentAdmin.college_name} (${currentAdmin.college_code})`
    : "All Colleges (Master View)";

  document.getElementById("nav-admin-name").innerText = currentAdmin && currentAdmin.college_code
    ? `🏫 ${currentAdmin.college_code} • ${name}`
    : `🏫 ${name}`;
  document.getElementById("college-banner-title").innerText = colLabel;
  document.getElementById("college-banner-coordinator").innerText = `Coordinator: ${name}`;
}

function setupAdminLogin() {
  const form = document.getElementById("admin-login-form");
  const errBox = document.getElementById("admin-login-err");
  const btn = document.getElementById("admin-login-btn");

  form.onsubmit = async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    btn.disabled = true;
    btn.innerText = "Authenticating...";

    const username = document.getElementById("admin-user").value.trim();
    const password = document.getElementById("admin-pass").value;

    try {
      const resp = await Meliora.post("/api/admin/login", { username, password });
      if (resp.user && resp.user.user_type === "volunteer") {
        throw new Error("Volunteer accounts must sign in at the Volunteer Desk (/volunteer).");
      }
      Meliora.setToken(resp.session_token);
      Meliora.setUser(resp.user);
      currentAdmin = resp.user;
      showAdminDashboard();
      Meliora.toast(resp.message, "success");
      loadAdminStats();
      loadAdminEvents();
    } catch (err) {
      errBox.innerText = err.message;
      errBox.style.display = "block";
      btn.disabled = false;
      btn.innerText = "Sign In to College Portal →";
    }
  };

  document.getElementById("admin-logout-btn").onclick = async () => {
    try { await Meliora.post("/api/admin/logout", {}); } catch (e) {}
    Meliora.clearToken();
    window.location.reload();
  };
}

function setupAdminTabs() {
  const btns = document.querySelectorAll(".tabs-header .tab-btn");
  btns.forEach(btn => {
    btn.onclick = () => {
      const target = btn.getAttribute("data-tab");
      btns.forEach(b => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-content").forEach(c => {
        c.classList.toggle("active", c.id === target);
      });

      if (target === "tab-adm-stats") loadAdminStats();
      if (target === "tab-adm-events") {
        MelioraRoster.closeEventRosterPage("adm-events-list-view", "event-college-roster-view");
        loadAdminEvents();
      }
      if (target === "tab-adm-participants") loadAdminParticipants();
      if (target === "tab-adm-results") loadAdminOverallResults();
      if (target === "tab-adm-leaderboards") loadAdminLeaderboard();
    };
  });
}

function renderDashboardData(data) {
  const stats = data.stats || {};
  document.getElementById("stat-total-students").innerText = stats.total_students || 0;
  document.getElementById("stat-ind-regs").innerText = stats.individual_registrations || 0;
  document.getElementById("stat-grp-regs").innerText = stats.group_registrations || 0;
  document.getElementById("stat-total-regs").innerText = stats.total_registrations || 0;

  const tbody = document.getElementById("college-registrations-body");
  const list = data.college_registrations || [];

  if (list.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; padding: 1.5rem; color: var(--slate-600);">No event registrations from your college yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = list.map(r => `
    <tr>
      <td><span class="badge badge-grade" style="font-family: monospace;">${r.registration_code || '-'}</span></td>
      <td><strong>${r.participant_name || '-'}</strong></td>
      <td><code>${r.participant_id || '-'}</code></td>
      <td><strong>${r.event_name}</strong> (${r.event_code})</td>
      <td><span class="badge ${r.item_type === 'Group' ? 'badge-1st' : 'badge-open'}">${r.item_type}</span></td>
      <td>${Meliora.formatDateTimeDDMMYYYY(r.created_at)}</td>
    </tr>
  `).join("");
}

// 1. Dashboard Stats & College Registrations
async function loadAdminStats() {
  try {
    const data = await Meliora.get("/api/admin/dashboard-stats");
    if (data.admin) {
      currentAdmin = data.admin;
      Meliora.setUser(currentAdmin);
      showAdminDashboard();
    }
    renderDashboardData(data);
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

// 2. Events List (College-scoped counts)
async function loadAdminEvents() {
  try {
    const data = await Meliora.get("/api/admin/events");
    adminEvents = data.events || [];
    const tbody = document.getElementById("admin-events-table-body");

    if (adminEvents.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center;">No events created yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = adminEvents.map(e => {
      const count = e.item_type === "individual" ? (e.ind_count || 0) : (e.grp_count || 0);
      const maxLimit = e.item_type === "individual" ? 3 : 1;
      const limitLabel = e.item_type === "individual" ? `${count} / ${maxLimit} students` : `${count} / ${maxLimit} team`;
      return `
      <tr onclick="viewEventRoster(${e.id})" style="cursor: pointer;">
        <td><span class="badge badge-grade">${e.event_code}</span></td>
        <td><strong>${e.name}</strong></td>
        <td>${e.fest_category.toUpperCase()}</td>
        <td>${e.item_type.toUpperCase()}</td>
        <td>${Meliora.formatDateDDMMYYYY(e.event_date)} at ${e.event_time}<br><small style="color: var(--slate-600);">📍 ${e.venue}</small></td>
        <td><span class="badge ${count > 0 ? 'badge-confirmed' : 'badge-pending'}">${limitLabel}</span></td>
        <td>
          <button type="button" onclick="event.stopPropagation(); viewEventRoster(${e.id})" class="btn btn-primary btn-sm">
            👥 View Students →
          </button>
        </td>
      </tr>
    `;
    }).join("");
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

// Open Next Page Event-wise Registered Students View (Strictly scoped to logged-in College)
async function viewEventRoster(eventId) {
  await MelioraRoster.openEventRosterPage({
    eventId,
    listViewId: "adm-events-list-view",
    rosterViewId: "event-college-roster-view",
    containerId: "adm-roster-page-container"
  });
}

// 3. College Students & Their Registered Events
async function loadAdminParticipants() {
  const tbody = document.getElementById("admin-participants-table-body");
  try {
    const data = await Meliora.get("/api/admin/students");
    collegeStudentsList = data.students || [];
    renderCollegeStudents(collegeStudentsList);
  } catch (e) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: red;">${e.message}</td></tr>`;
  }
}

function filterCollegeStudents(query) {
  const q = (query || "").trim().toLowerCase();
  if (!q) {
    renderCollegeStudents(collegeStudentsList);
    return;
  }
  const filtered = collegeStudentsList.filter(s =>
    (s.name || "").toLowerCase().includes(q) ||
    (s.reg_no || "").toLowerCase().includes(q) ||
    (s.phone || "").toLowerCase().includes(q)
  );
  renderCollegeStudents(filtered);
}

function renderCollegeStudents(list) {
  const tbody = document.getElementById("admin-participants-table-body");
  if (!list || list.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 1.5rem; color: var(--slate-600);">No students registered from your college yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = list.map(s => {
    const indBadges = (s.individual_events || []).length > 0
      ? s.individual_events.map(ev => `<span class="badge badge-open" style="margin: 2px;">${ev.event_code}: ${ev.event_name}</span>`).join(" ")
      : `<span style="color: var(--slate-500); font-size: 0.8rem;">None</span>`;

    const grpBadges = (s.group_events || []).length > 0
      ? s.group_events.map(ev => `<span class="badge badge-1st" style="margin: 2px;">${ev.event_code}: ${ev.team_name}</span>`).join(" ")
      : `<span style="color: var(--slate-500); font-size: 0.8rem;">None</span>`;

    return `
      <tr>
        <td><span class="badge badge-grade" style="font-family: monospace;">${s.reg_no}</span></td>
        <td><strong>${s.name}</strong></td>
        <td>${s.gender}</td>
        <td>${s.phone}</td>
        <td style="max-width: 240px;">${indBadges}</td>
        <td style="max-width: 240px;">${grpBadges}</td>
        <td><span class="badge ${s.status === 'active' ? 'badge-confirmed' : 'badge-closed'}">${s.status}</span></td>
      </tr>
    `;
  }).join("");
}

// 4. Overall & Event-wise Results
async function loadAdminOverallResults() {
  const container = document.getElementById("admin-overall-results-container");
  const filterSel = document.getElementById("adm-result-event-filter");
  try {
    const data = await Meliora.get("/api/public/overall-results");
    publishedResultsEvents = data.events || [];

    if (filterSel) {
      const prevVal = filterSel.value;
      filterSel.innerHTML = '<option value="">All Events (Overall Table)</option>' +
        publishedResultsEvents.map(ev => `<option value="${ev.event_id}">${ev.event_name} (${ev.event_code})</option>`).join("");
      if (prevVal && publishedResultsEvents.some(ev => String(ev.event_id) === String(prevVal))) {
        filterSel.value = prevVal;
      }
    }

    renderAdminFilteredResults();
  } catch (e) {
    container.innerHTML = `<p style="color: red;">${e.message}</p>`;
  }
}

function renderAdminFilteredResults() {
  const container = document.getElementById("admin-overall-results-container");
  const filterSel = document.getElementById("adm-result-event-filter");
  const selectedId = filterSel ? filterSel.value : "";

  const events = selectedId
    ? publishedResultsEvents.filter(ev => String(ev.event_id) === String(selectedId))
    : publishedResultsEvents;

  if (events.length === 0) {
    container.innerHTML = `<p style="text-align: center; padding: 2rem; color: var(--slate-600);">No results published yet.</p>`;
    return;
  }

  const myCollegeId = currentAdmin && currentAdmin.college_id ? Number(currentAdmin.college_id) : null;
  const myCollegeCode = currentAdmin && currentAdmin.college_code ? currentAdmin.college_code : null;

  container.innerHTML = events.map(ev => `
    <div style="border: 1px solid var(--slate-200); border-radius: 8px; margin-bottom: 1.25rem; overflow: hidden; background: #fff;">
      <div style="background: var(--slate-100); padding: 10px 16px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
        <strong>${ev.event_name} (${ev.event_code}) • ${ev.fest_category ? ev.fest_category.toUpperCase() : ''}</strong>
        <div style="display: flex; gap: 8px; align-items: center;">
          <button type="button" onclick="Meliora.downloadPdf('/api/public/results/pdf?event_id=${ev.event_id}', 'meliora_${ev.event_code}_results.pdf')" class="btn btn-outline btn-sm">📄 Event PDF</button>
          <span class="badge badge-open">Published</span>
        </div>
      </div>
      <table class="data-table" style="margin: 0;">
        <thead><tr><th>Prize</th><th>Participant</th><th>College</th><th>Grade</th><th>Points</th></tr></thead>
        <tbody>
          ${ev.prizes.map(p => {
            const isMine = (myCollegeId && Number(p.college_id) === myCollegeId) || (myCollegeCode && p.college_code === myCollegeCode);
            return `
            <tr style="${isMine ? 'background: #fefce8;' : ''}">
              <td><span class="badge ${p.position === 'First' ? 'badge-1st' : p.position === 'Second' ? 'badge-2nd' : 'badge-3rd'}">${p.position}</span></td>
              <td><strong>${p.participant_name}</strong> (${p.participant_reg_no})</td>
              <td>${p.college_name} ${isMine ? '<span class="badge badge-gold">Your College</span>' : ''}</td>
              <td><span class="badge badge-grade">${p.grade}</span></td>
              <td><strong>${p.points} pts</strong></td>
            </tr>
          `;
          }).join("")}
        </tbody>
      </table>
    </div>
  `).join("");
}

function downloadAdminResultsPdf() {
  const filterSel = document.getElementById("adm-result-event-filter");
  const selectedId = filterSel ? filterSel.value : "";
  if (selectedId) {
    const ev = publishedResultsEvents.find(e => String(e.event_id) === String(selectedId));
    const code = ev ? ev.event_code : `E${selectedId}`;
    Meliora.downloadPdf(`/api/public/results/pdf?event_id=${selectedId}`, `meliora_${code}_results.pdf`);
  } else {
    Meliora.downloadPdf("/api/public/results/pdf", "meliora_overall_results.pdf");
  }
}

// 5. Leaderboards
let adminLbType = "college";
function switchAdminLb(type) {
  adminLbType = type;
  document.getElementById("adm-btn-lb-col").classList.toggle("active", type === "college");
  document.getElementById("adm-btn-lb-male").classList.toggle("active", type === "male");
  document.getElementById("adm-btn-lb-fem").classList.toggle("active", type === "female");
  loadAdminLeaderboard();
}

function downloadAdminLeaderboardPdf() {
  Meliora.downloadPdf(
    `/api/public/leaderboard/pdf?type=${encodeURIComponent(adminLbType)}`,
    `meliora_leaderboard_${adminLbType}.pdf`
  );
}

async function loadAdminLeaderboard() {
  const tbody = document.getElementById("admin-leaderboard-body");
  const endpoint = adminLbType === "college"
    ? "/api/public/leaderboard/colleges"
    : adminLbType === "male"
      ? "/api/public/leaderboard/male"
      : "/api/public/leaderboard/female";

  const myCollegeId = currentAdmin && currentAdmin.college_id ? Number(currentAdmin.college_id) : null;
  const myCollegeCode = currentAdmin && currentAdmin.college_code ? currentAdmin.college_code : null;

  try {
    const data = await Meliora.get(endpoint);
    const list = data.leaderboard || [];

    if (adminLbType === "college") {
      tbody.innerHTML = `
        <thead>
          <tr>
            <th rowspan="2" class="pt-col-rank" style="vertical-align: middle;">Rank</th>
            <th rowspan="2" class="pt-col-college" style="vertical-align: middle;">College</th>
            <th colspan="3" class="pt-head-single" style="text-align: center;">Single Items</th>
            <th colspan="3" class="pt-head-group" style="text-align: center;">Group Items</th>
            <th colspan="3" class="pt-head-grades" style="text-align: center;">Grades</th>
            <th rowspan="2" class="pt-head-total" style="text-align: right; vertical-align: middle;">Total</th>
          </tr>
          <tr>
            <th class="pt-subhead-single" style="text-align: center; font-size: 0.78rem;">1st Prize</th>
            <th class="pt-subhead-single" style="text-align: center; font-size: 0.78rem;">2nd Prize</th>
            <th class="pt-subhead-single pt-subhead-single-last" style="text-align: center; font-size: 0.78rem;">3rd Prize</th>
            <th class="pt-subhead-group" style="text-align: center; font-size: 0.78rem;">1st Prize</th>
            <th class="pt-subhead-group" style="text-align: center; font-size: 0.78rem;">2nd Prize</th>
            <th class="pt-subhead-group pt-subhead-group-last" style="text-align: center; font-size: 0.78rem;">3rd Prize</th>
            <th class="pt-subhead-grades" style="text-align: center; font-size: 0.78rem;">Grade A</th>
            <th class="pt-subhead-grades" style="text-align: center; font-size: 0.78rem;">Grade B</th>
            <th class="pt-subhead-grades pt-subhead-grades-last" style="text-align: center; font-size: 0.78rem;">Grade C</th>
          </tr>
        </thead>
        ${list.map(c => {
          const isMine = (myCollegeId && (Number(c.college_id) === myCollegeId || Number(c.id) === myCollegeId)) || (myCollegeCode && c.college_code === myCollegeCode);
          return `
          <tr style="${isMine ? 'background: #fefce8;' : ''}">
            <td class="pt-col-rank"><span class="badge ${c.rank === 1 ? 'badge-1st' : c.rank === 2 ? 'badge-2nd' : c.rank === 3 ? 'badge-3rd' : 'badge-pending'}">#${c.rank}</span></td>
            <td class="pt-col-college"><strong>${c.college_name}</strong> (${c.college_code}) ${isMine ? '<span class="badge badge-gold">Your College</span>' : ''}</td>
            <td class="pt-cell-single">${c.single_first || 0}</td>
            <td class="pt-cell-single">${c.single_second || 0}</td>
            <td class="pt-cell-single pt-cell-single-last">${c.single_third || 0}</td>
            <td class="pt-cell-group">${c.group_first || 0}</td>
            <td class="pt-cell-group">${c.group_second || 0}</td>
            <td class="pt-cell-group pt-cell-group-last">${c.group_third || 0}</td>
            <td class="pt-cell-grade pt-cell-grade-a">${c.grade_a_count || 0}</td>
            <td class="pt-cell-grade pt-cell-grade-b">${c.grade_b_count || 0}</td>
            <td class="pt-cell-grade pt-cell-grade-c pt-cell-grades-last">${c.grade_c_count || 0}</td>
            <td class="pt-cell-total">${c.total_points} pts</td>
          </tr>
        `;
        }).join("")}
      `;
    } else {
      tbody.innerHTML = `
        <thead>
          <tr>
            <th>Rank</th>
            <th>Student</th>
            <th>Reg No</th>
            <th>College</th>
            <th style="text-align: right;">Points</th>
          </tr>
        </thead>
        ${list.map(s => `
          <tr>
            <td><span class="badge ${s.rank === 1 ? 'badge-1st' : s.rank === 2 ? 'badge-2nd' : s.rank === 3 ? 'badge-3rd' : 'badge-pending'}">#${s.rank}</span></td>
            <td><strong>${s.name}</strong></td>
            <td><code>${s.reg_no}</code></td>
            <td>${s.college_name}</td>
            <td style="text-align: right; font-weight: 900; color: var(--navy-primary);">${s.total_points} pts</td>
          </tr>
        `).join("")}
      `;
    }
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="5" style="color: red;">${err.message}</td></tr>`;
  }
}
