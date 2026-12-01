// MELIORA Student Portal Frontend Logic

let currentStudent = null;
let currentEvents = [];
let festivalSettings = {};

document.addEventListener("DOMContentLoaded", async () => {
  setupTabs();
  setupLoginForm();
  loadLoginColleges();
  setupImagePreview();
  setupPaymentForm();
  setupGroupForm();
  await checkAuth();
});

async function loadLoginColleges() {
  const select = document.getElementById("login-college-id");
  if (!select) return;
  try {
    const data = await Meliora.get("/api/public/colleges");
    select.innerHTML = '<option value="">Select College</option>' +
      (data.colleges || []).map(c => `<option value="${c.id}">${c.name}</option>`).join("");
  } catch (err) {
    select.innerHTML = '<option value="">Failed to load colleges</option>';
  }
}

// Authentication Check
async function checkAuth() {
  const token = Meliora.getToken();
  if (!token) {
    showLoginView();
    return;
  }

  try {
    const data = await Meliora.get("/api/student/profile");
    currentStudent = data.student;
    showDashboardView();
    await loadInitialData();
  } catch (err) {
    Meliora.clearToken();
    showLoginView();
  }
}

function showLoginView() {
  document.getElementById("student-login-view").style.display = "block";
  document.getElementById("student-dashboard-view").style.display = "none";
  document.getElementById("student-nav-user").style.display = "none";
}

function showDashboardView() {
  document.getElementById("student-login-view").style.display = "none";
  document.getElementById("student-dashboard-view").style.display = "block";
  document.getElementById("student-nav-user").style.display = "flex";

  document.getElementById("nav-student-name").innerText = `${currentStudent.name} (${currentStudent.reg_no})`;
  document.getElementById("profile-name").innerText = currentStudent.name;
  document.getElementById("profile-reg-no").innerText = currentStudent.reg_no;
  document.getElementById("profile-college").innerText = `${currentStudent.college_name} (${currentStudent.college_code})`;
  document.getElementById("profile-gender").innerText = currentStudent.gender;
  document.getElementById("security-reg-no").innerText = currentStudent.reg_no;
}

// Login form
function setupLoginForm() {
  const form = document.getElementById("student-login-form");
  const errBox = document.getElementById("login-error");
  const btn = document.getElementById("login-submit-btn");

  form.onsubmit = async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    btn.disabled = true;
    btn.innerText = "Signing in...";

    const name = document.getElementById("login-name").value.trim();
    const collegeId = document.getElementById("login-college-id").value;
    const regNo = document.getElementById("login-reg-no").value.trim();

    try {
      const resp = await Meliora.post("/api/student/login", {
        name: name,
        college_id: parseInt(collegeId),
        reg_no: regNo
      });
      Meliora.setToken(resp.session_token);
      Meliora.setUser(resp.student);
      currentStudent = resp.student;
      showDashboardView();
      Meliora.toast(resp.message, "success");
      await loadInitialData();
    } catch (err) {
      errBox.innerText = err.message;
      errBox.style.display = "block";
      btn.disabled = false;
      btn.innerText = "Sign In to Dashboard →";
    }
  };

  document.getElementById("logout-btn").onclick = async () => {
    try {
      await Meliora.post("/api/student/logout", {});
    } catch (e) {}
    Meliora.clearToken();
    window.location.reload();
  };
}

// Navigation Tabs
function setupTabs() {
  const tabBtns = document.querySelectorAll(".tabs-header .tab-btn");
  tabBtns.forEach(btn => {
    btn.onclick = () => {
      const target = btn.getAttribute("data-tab");
      switchTab(target);
    };
  });
}

function switchTab(tabId) {
  document.querySelectorAll(".tabs-header .tab-btn").forEach(b => {
    b.classList.toggle("active", b.getAttribute("data-tab") === tabId);
  });
  document.querySelectorAll(".tab-content").forEach(c => {
    c.classList.toggle("active", c.id === tabId);
  });

  // Lazy load tab contents
  if (tabId === "tab-my-items" || tabId === "tab-view-qr") loadMyItems();
  if (tabId === "tab-my-results") loadMyResults();
  if (tabId === "tab-overall-results") loadOverallResults();
  if (tabId === "tab-leaderboard") loadLeaderboard();
  if (tabId === "tab-help") loadSupportContacts();
}

async function loadInitialData() {
  await loadEvents();
  await loadMyItems();
  await loadSupportContacts();
}

// Load Events
async function loadEvents() {
  try {
    const data = await Meliora.get("/api/student/events");
    currentEvents = data.events || [];
    festivalSettings = data.festival_settings || {};

    const closedBanner = document.getElementById("student-reg-closed-banner");
    if (closedBanner) {
      if (festivalSettings.registration_open === 0 || festivalSettings.registration_open === false) {
        closedBanner.innerText = `🔒 ${festivalSettings.registration_closed_message || "Registrations are currently closed by the festival administration."}`;
        closedBanner.style.display = "block";
      } else {
        closedBanner.style.display = "none";
      }
    }

    renderEventGrids();
    updateParticipationCounters();
  } catch (err) {
    Meliora.toast(`Failed to load events: ${err.message}`, "error");
  }
}

function renderEventGrids() {
  const litGrid = document.getElementById("literary-events-grid");
  const artsIndGrid = document.getElementById("arts-individual-grid");
  const artsGrpGrid = document.getElementById("arts-group-grid");

  const literaryEvents = currentEvents.filter(e => e.fest_category === "literary" && e.item_type === "individual");
  const artsIndEvents = currentEvents.filter(e => e.fest_category === "arts" && e.item_type === "individual");
  const artsGrpEvents = currentEvents.filter(e => e.fest_category === "arts" && e.item_type === "group");

  const litSub = document.getElementById("lit-tab-subtitle");
  if (litSub) {
    const d1 = Meliora.formatDateDDMMYYYY(festivalSettings.day1_date || (literaryEvents[0] && literaryEvents[0].event_date) || "");
    const v1 = festivalSettings.day1_venue || (literaryEvents[0] && literaryEvents[0].venue) || "";
    litSub.innerText = `${d1}${v1 ? ` • ${v1}` : ""} • Registration Fee: ₹30 per item`;
  }
  const artsIndSub = document.getElementById("arts-ind-tab-subtitle");
  if (artsIndSub) {
    const d2 = Meliora.formatDateDDMMYYYY(festivalSettings.day2_date || (artsIndEvents[0] && artsIndEvents[0].event_date) || "");
    const v2 = festivalSettings.day2_venue || (artsIndEvents[0] && artsIndEvents[0].venue) || "";
    artsIndSub.innerText = `${d2}${v2 ? ` • ${v2}` : ""} • Registration Fee: ₹30 per item`;
  }
  const artsGrpSub = document.getElementById("arts-grp-tab-subtitle");
  if (artsGrpSub) {
    const d2g = Meliora.formatDateDDMMYYYY(festivalSettings.day2_date || (artsGrpEvents[0] && artsGrpEvents[0].event_date) || "");
    const v2g = festivalSettings.day2_venue || (artsGrpEvents[0] && artsGrpEvents[0].venue) || "";
    artsGrpSub.innerText = `${d2g}${v2g ? ` • ${v2g}` : ""} • Registration Fee: ₹100 per team`;
  }

  litGrid.innerHTML = literaryEvents.map(e => renderEventCard(e)).join("");
  artsIndGrid.innerHTML = artsIndEvents.map(e => renderEventCard(e)).join("");
  artsGrpGrid.innerHTML = artsGrpEvents.map(e => renderEventCard(e, true)).join("");
}

function renderEventCard(ev, isGroup = false) {
  const isRegistered = ev.is_registered;
  const globalClosed = festivalSettings.registration_open === 0 || festivalSettings.registration_open === false;
  const isClosed = ev.registration_status !== "open" || globalClosed;
  const feeText = ev.fee > 0 ? `₹${ev.fee.toFixed(2)}` : "Free";

  let actionButton = "";
  if (isRegistered) {
    actionButton = `<span class="badge badge-confirmed" style="padding: 6px 14px; font-size: 0.82rem;">✓ Confirmed</span>`;
  } else if (isClosed) {
    actionButton = `<span class="badge badge-closed" style="padding: 6px 14px; font-size: 0.82rem;">Closed</span>`;
  } else if (isGroup) {
    actionButton = `<button onclick="openGroupModal(${ev.id})" class="btn btn-gold btn-sm">Register Team →</button>`;
  } else {
    actionButton = `<button onclick="openPaymentModal(${ev.id})" class="btn btn-primary btn-sm">Register Now (₹${ev.fee})</button>`;
  }

  return `
    <div class="event-card">
      <div>
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 6px;">
          <span class="badge ${ev.fest_category === 'literary' ? 'badge-grade' : 'badge-1st'}">${ev.event_code}</span>
          <span class="badge ${ev.registration_status === 'open' ? 'badge-open' : 'badge-closed'}">${ev.registration_status}</span>
        </div>
        <h4 style="font-size: 1.15rem; color: var(--navy-primary); margin-bottom: 6px;">${ev.name}</h4>
        <p style="font-size: 0.82rem; color: var(--slate-600); margin-bottom: 12px; line-height: 1.4;">
          ${ev.description || 'No description provided.'}
        </p>
        <div style="font-size: 0.8rem; color: var(--slate-700); margin-bottom: 4px;">
          📅 <strong>${Meliora.formatDateDDMMYYYY(ev.event_date)}</strong> at <strong>${ev.event_time}</strong>
        </div>
        <div style="font-size: 0.8rem; color: var(--slate-700); margin-bottom: 12px;">
          📍 Venue: <strong>${ev.venue}</strong>
        </div>
        ${isGroup ? `<div style="font-size: 0.8rem; color: var(--gold-dark); font-weight: 600; margin-bottom: 12px;">👥 Team Size: Max ${ev.max_team_size} members</div>` : ''}
      </div>
      <div style="display: flex; justify-content: space-between; align-items: center; border-top: 1px solid var(--slate-200); padding-top: 10px; margin-top: 8px;">
        <span style="font-weight: 800; font-size: 1.15rem; color: var(--navy-primary);">${feeText}</span>
        ${actionButton}
      </div>
    </div>
  `;
}

function updateParticipationCounters() {
  const litCount = currentEvents.filter(e => e.fest_category === "literary" && e.is_registered).length;
  const artsIndCount = currentEvents.filter(e => e.fest_category === "arts" && e.item_type === "individual" && e.is_registered).length;
  const artsGrpCount = currentEvents.filter(e => e.fest_category === "arts" && e.item_type === "group" && e.is_registered).length;

  document.getElementById("stat-literary-count").innerText = `${litCount} / 2`;
  document.getElementById("stat-arts-count").innerText = `${artsIndCount} / 2`;
  document.getElementById("stat-group-count").innerText = `${artsGrpCount} / 2`;
}

// Payment Screenshot Preview
function setupImagePreview() {
  const input = document.getElementById("payment_screenshot");
  const preview = document.getElementById("screenshot-preview-img");
  const container = document.getElementById("screenshot-preview-container");

  input.onchange = () => {
    const file = input.files[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (e) => {
        preview.src = e.target.result;
        container.style.display = "block";
      };
      reader.readAsDataURL(file);
    } else {
      container.style.display = "none";
    }
  };
}

// Open Payment Modal for Individual Registration
function openPaymentModal(eventId) {
  const ev = currentEvents.find(e => e.id === eventId);
  if (!ev) return;

  document.getElementById("modal-event-id").value = ev.id;
  document.getElementById("modal-event-name").innerText = `${ev.name} (${ev.event_code})`;
  document.getElementById("modal-event-fee").innerText = `₹${ev.fee.toFixed(2)}`;
  document.getElementById("modal-event-venue").innerText = `Venue: ${ev.venue} • Schedule: ${Meliora.formatDateDDMMYYYY(ev.event_date)} at ${ev.event_time}`;

  if (festivalSettings.official_qr_image) {
    document.getElementById("modal-payment-qr-img").src = festivalSettings.official_qr_image;
  }
  if (festivalSettings.upi_id) {
    document.getElementById("modal-upi-id").innerText = `UPI: ${festivalSettings.upi_id}`;
  }

  document.getElementById("payment_screenshot").value = "";
  document.getElementById("screenshot-preview-container").style.display = "none";
  document.getElementById("payment-modal").classList.add("active");
}

function closePaymentModal() {
  document.getElementById("payment-modal").classList.remove("active");
}

// Submit Individual Payment Proof
function setupPaymentForm() {
  const form = document.getElementById("individual-payment-form");
  const btn = document.getElementById("modal-submit-btn");

  form.onsubmit = async (e) => {
    e.preventDefault();
    const eventId = document.getElementById("modal-event-id").value;
    const fileInput = document.getElementById("payment_screenshot");

    if (!fileInput.files || fileInput.files.length === 0) {
      Meliora.toast("Please select your payment screenshot proof.", "error");
      return;
    }

    const formData = new FormData();
    formData.append("event_id", eventId);
    formData.append("payment_screenshot", fileInput.files[0]);

    btn.disabled = true;
    btn.innerText = "Submitting proof & confirming...";

    try {
      const resp = await Meliora.post("/api/student/register-individual", formData);
      closePaymentModal();
      Meliora.toast(resp.message, "success");
      await loadEvents();
      await loadMyItems();
      switchTab("tab-my-items");
    } catch (err) {
      Meliora.toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.innerText = "Submit Payment & Confirm Registration";
    }
  };
}

// Group Modal
function openGroupModal(eventId) {
  const ev = currentEvents.find(e => e.id === eventId);
  if (!ev) return;

  document.getElementById("group-modal-event-id").value = ev.id;
  document.getElementById("group-modal-event-name").innerText = `${ev.name} (${ev.event_code})`;
  document.getElementById("group-modal-size-limit").innerText = `Allowed Size: 2 to ${ev.max_team_size} members`;
  document.getElementById("group-modal-fee").innerText = `₹${ev.fee.toFixed(2)}`;
  document.getElementById("group-leader-disp").value = `${currentStudent.name} (${currentStudent.reg_no}) [Leader]`;

  document.getElementById("group-team-name").value = "";
  document.getElementById("group_payment_screenshot").value = "";
  document.getElementById("group-validation-feedback").innerHTML = "";

  // Reset member inputs with 1 initial member input
  const membersList = document.getElementById("group-members-list");
  membersList.innerHTML = "";
  addGroupMemberInput();

  document.getElementById("group-modal").classList.add("active");
}

function closeGroupModal() {
  document.getElementById("group-modal").classList.remove("active");
}

function addGroupMemberInput(val = "") {
  const membersList = document.getElementById("group-members-list");
  const count = membersList.querySelectorAll(".member-row").length + 2; // +1 leader, +1 member

  const row = document.createElement("div");
  row.className = "member-row";
  row.style.display = "flex";
  row.style.gap = "8px";
  row.innerHTML = `
    <input type="text" class="form-input member-reg-input" placeholder="e.g. A102" value="${val}" style="text-transform: uppercase; font-weight: 600;" required>
    <button type="button" onclick="this.parentElement.remove()" class="btn btn-outline btn-sm" style="color: var(--crimson-primary);">&times;</button>
  `;
  membersList.appendChild(row);
}

async function verifyGroupMembers() {
  const eventId = document.getElementById("group-modal-event-id").value;
  const teamName = document.getElementById("group-team-name").value.trim() || "Team";
  const inputs = document.querySelectorAll(".member-reg-input");
  const members = Array.from(inputs).map(i => i.value.trim().toUpperCase()).filter(v => v);

  const fb = document.getElementById("group-validation-feedback");
  fb.innerHTML = `<span style="color: var(--slate-600);">Validating team membership against database...</span>`;

  try {
    const data = await Meliora.post("/api/student/validate-members", {
      event_id: parseInt(eventId),
      team_name: teamName,
      members: members
    });

    const rows = data.validated_members.map(m => `
      <li><strong>${m.name}</strong> (${m.reg_no}) - ${m.gender} ${m.is_leader ? '<em>[Leader]</em>' : ''}</li>
    `).join("");

    fb.innerHTML = `
      <div style="background: var(--success-bg); color: var(--success-text); padding: 8px 12px; border-radius: 6px; border: 1px solid #10b981;">
        <strong>✓ All ${data.validated_members.length} team members verified:</strong>
        <ul style="margin: 4px 0 0 16px; font-size: 0.8rem;">${rows}</ul>
      </div>
    `;
  } catch (err) {
    fb.innerHTML = `
      <div style="background: var(--danger-bg); color: var(--danger-text); padding: 8px 12px; border-radius: 6px; border: 1px solid #ef4444;">
        ⚠️ ${err.message}
      </div>
    `;
  }
}

function setupGroupForm() {
  const form = document.getElementById("group-registration-form");
  const btn = document.getElementById("group-modal-submit-btn");

  form.onsubmit = async (e) => {
    e.preventDefault();
    const eventId = document.getElementById("group-modal-event-id").value;
    const teamName = document.getElementById("group-team-name").value.trim();
    const fileInput = document.getElementById("group_payment_screenshot");

    const inputs = document.querySelectorAll(".member-reg-input");
    const members = Array.from(inputs).map(i => i.value.trim().toUpperCase()).filter(v => v);

    if (members.length === 0) {
      Meliora.toast("Please add at least one member to the team.", "error");
      return;
    }

    if (!fileInput.files || fileInput.files.length === 0) {
      Meliora.toast("Payment screenshot proof is required.", "error");
      return;
    }

    const formData = new FormData();
    formData.append("event_id", eventId);
    formData.append("team_name", teamName);
    formData.append("members", JSON.stringify(members));
    formData.append("payment_screenshot", fileInput.files[0]);

    btn.disabled = true;
    btn.innerText = "Registering team...";

    try {
      const resp = await Meliora.post("/api/student/register-group", formData);
      closeGroupModal();
      Meliora.toast(resp.message, "success");
      await loadEvents();
      await loadMyItems();
      switchTab("tab-my-items");
    } catch (err) {
      Meliora.toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.innerText = "Submit Team & Confirm Registration";
    }
  };
}

// Load My Items
async function loadMyItems() {
  try {
    const data = await Meliora.get("/api/student/my-items");
    renderMyIndividualItems(data.individual_items || []);
    renderMyGroupItems(data.group_items || []);
    renderPassesQrCards(data.individual_items || [], data.group_items || []);
  } catch (err) {
    Meliora.toast(`Failed to load registered items: ${err.message}`, "error");
  }
}

function renderMyIndividualItems(items) {
  const tbody = document.getElementById("my-individual-items-body");
  if (items.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; padding: 1.5rem; color: var(--slate-600);">No individual events registered yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = items.map(item => `
    <tr>
      <td>
        <strong style="color: var(--navy-primary);">${item.event_name}</strong>
        <div style="font-size: 0.75rem; color: var(--slate-600);">${item.event_code} • ${item.registration_code}</div>
      </td>
      <td>${Meliora.formatDateDDMMYYYY(item.event_date)} at ${item.event_time}<br><small style="color: var(--slate-600);">📍 ${item.venue}</small></td>
      <td>₹${item.fee}</td>
      <td>
        <span class="badge ${item.payment_status === 'confirmed' ? 'badge-confirmed' : 'badge-reversed'}">
          ${item.payment_status}
        </span>
      </td>
      <td>
        ${item.admission_time 
          ? `<span class="badge badge-admitted">Admitted (${Meliora.formatDateTimeDDMMYYYY(item.admission_time)})</span>` 
          : `<span class="badge badge-open">Pass Ready</span>`
        }
      </td>
      <td>
        <button onclick="viewQrPass('${escapeHtml(item.registration_code || '')}', '${escapeHtml(item.event_name)}', '${escapeHtml(item.venue)}', '${Meliora.formatDateDDMMYYYY(item.event_date)} ${item.event_time}', '${escapeHtml(currentStudent.name)} (${escapeHtml(currentStudent.reg_no)})')" class="btn btn-outline btn-sm">
          🎫 View Pass
        </button>
      </td>
    </tr>
  `).join("");
}

function renderMyGroupItems(items) {
  const tbody = document.getElementById("my-group-items-body");
  if (items.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 1.5rem; color: var(--slate-600);">No group events registered yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = items.map(item => {
    const membersStr = (item.team_members || []).map(m => `${m.name} (${m.reg_no})`).join(", ");
    return `
      <tr>
        <td>
          <strong style="color: var(--navy-primary);">${item.team_name}</strong>
          <div style="font-size: 0.75rem; color: var(--slate-600);">${item.event_name} (${item.event_code})</div>
        </td>
        <td>
          <span class="badge ${item.member_role === 'leader' ? 'badge-1st' : 'badge-grade'}">
            ${item.member_role.toUpperCase()}
          </span>
        </td>
        <td style="font-size: 0.8rem; max-width: 250px; word-break: break-word;">${membersStr}</td>
        <td>${Meliora.formatDateDDMMYYYY(item.event_date)}<br><small style="color: var(--slate-600);">📍 ${item.venue}</small></td>
        <td>
          <span class="badge ${item.payment_status === 'confirmed' ? 'badge-confirmed' : 'badge-reversed'}">
            ${item.payment_status}
          </span>
        </td>
        <td>
          ${item.admission_time 
            ? `<span class="badge badge-admitted">Admitted</span>` 
            : `<span class="badge badge-open">Pass Ready</span>`
          }
        </td>
        <td>
          <button onclick="viewQrPass('${escapeHtml(item.registration_code || '')}', '${escapeHtml(item.event_name)}', '${escapeHtml(item.venue)}', '${Meliora.formatDateDDMMYYYY(item.event_date)} ${item.event_time}', 'Team: ${escapeHtml(item.team_name)} (${escapeHtml(currentStudent.reg_no)})')" class="btn btn-outline btn-sm">
            🎫 View Pass
          </button>
        </td>
      </tr>
    `;
  }).join("");
}

function escapeXml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

// Pass cards (View My Passes tab — Register Number instead of QR code)
function renderPassesQrCards(indItems, grpItems) {
  const container = document.getElementById("passes-qr-cards-container");
  const regNo = currentStudent ? currentStudent.reg_no : "";
  const all = [
    ...indItems.map(i => ({ ...i, title: i.event_name, subtitle: `${currentStudent.name} (${regNo})`, type: "Individual" })),
    ...grpItems.map(g => ({ ...g, title: `${g.event_name} (Team ${g.team_name})`, subtitle: `Team Pass • Role: ${g.member_role}`, type: "Group" }))
  ];

  if (all.length === 0) {
    container.innerHTML = `<div style="grid-column: 1 / -1; padding: 2rem; color: var(--slate-600);">No registered passes found. Register for events to generate your admission passes.</div>`;
    return;
  }

  container.innerHTML = all.map(p => `
    <div class="card" style="text-align: center; margin-bottom: 0;">
      <span class="badge ${p.type === 'Individual' ? 'badge-grade' : 'badge-1st'}">${p.type} Event</span>
      <h4 style="font-size: 1.15rem; color: var(--navy-primary); margin: 6px 0 4px;">${escapeXml(p.title)}</h4>
      <div style="font-size: 0.8rem; color: var(--slate-600); margin-bottom: 12px;">${escapeXml(p.subtitle)}</div>
      <div style="background: #f8fafc; padding: 18px 28px; border-radius: 12px; border: 2px dashed #cbd5e1; display: inline-block; margin-bottom: 10px; min-width: 210px;">
        <div style="font-size: 0.72rem; font-weight: 800; color: var(--slate-600); text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 4px;">
          Register Number
        </div>
        <div style="font-size: 2.5rem; font-weight: 900; color: var(--gold-dark); letter-spacing: 3px; font-family: monospace; line-height: 1.1;">
          ${escapeXml(regNo)}
        </div>
        <div style="font-size: 0.75rem; font-weight: 700; color: var(--navy-primary); margin-top: 8px;">
          Event Reg: ${escapeXml(p.registration_code || "-")}
        </div>
      </div>
      <div style="font-size: 0.8rem; color: var(--slate-700);">📍 ${escapeXml(p.venue)} • 📅 ${Meliora.formatDateDDMMYYYY(p.event_date)}</div>
    </div>
  `).join("");
}

// View Pass Modal (Register Number instead of QR code)
function viewQrPass(regCode, eventName, venue, schedule, participant) {
  const regNo = currentStudent ? currentStudent.reg_no : "";
  document.getElementById("qr-modal-sub").innerText = eventName;
  document.getElementById("qr-modal-token").innerText = `Event Reg: ${regCode || "-"}`;
  document.getElementById("qr-modal-participant").innerText = participant;
  document.getElementById("qr-modal-event").innerText = eventName;
  document.getElementById("qr-modal-schedule").innerText = schedule;
  document.getElementById("qr-modal-venue").innerText = venue;

  const holder = document.getElementById("qr-svg-holder");
  holder.innerHTML = `
    <div style="padding: 16px 12px;">
      <div style="font-size: 0.75rem; font-weight: 800; color: var(--slate-600); text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 6px;">
        Register Number
      </div>
      <div style="font-size: 3.2rem; font-weight: 900; color: var(--gold-dark); letter-spacing: 3px; font-family: monospace; line-height: 1.1;">
        ${escapeXml(regNo)}
      </div>
    </div>
  `;

  document.getElementById("qr-download-btn").onclick = () => {
    const svg = `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="480" height="340" viewBox="0 0 480 340">
  <rect width="480" height="340" rx="16" fill="#ffffff" stroke="#d4af37" stroke-width="3"/>
  <rect x="0" y="0" width="480" height="58" rx="16" fill="#0b1935"/>
  <rect x="0" y="38" width="480" height="20" fill="#0b1935"/>
  <text x="240" y="28" text-anchor="middle" fill="#facc15" font-family="Georgia, serif" font-size="16" font-weight="bold" letter-spacing="2">MELIORA 2K27</text>
  <text x="240" y="47" text-anchor="middle" fill="#e2e8f0" font-family="Arial, sans-serif" font-size="11" letter-spacing="1.5">OFFICIAL ADMISSION PASS</text>
  <rect x="40" y="76" width="400" height="106" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2" stroke-dasharray="6,4"/>
  <text x="240" y="100" text-anchor="middle" fill="#475569" font-family="Arial, sans-serif" font-size="11" font-weight="bold" letter-spacing="2">REGISTER NUMBER</text>
  <text x="240" y="148" text-anchor="middle" fill="#a16207" font-family="monospace" font-size="44" font-weight="bold" letter-spacing="4">${escapeXml(regNo)}</text>
  <text x="240" y="170" text-anchor="middle" fill="#0b1935" font-family="Arial, sans-serif" font-size="12" font-weight="bold">Event Reg: ${escapeXml(regCode || "-")}</text>
  <text x="40" y="212" fill="#334155" font-family="Arial, sans-serif" font-size="13"><tspan font-weight="bold" fill="#0b1935">Participant:</tspan> ${escapeXml(participant)}</text>
  <text x="40" y="238" fill="#334155" font-family="Arial, sans-serif" font-size="13"><tspan font-weight="bold" fill="#0b1935">Event:</tspan> ${escapeXml(eventName)}</text>
  <text x="40" y="264" fill="#334155" font-family="Arial, sans-serif" font-size="13"><tspan font-weight="bold" fill="#0b1935">Schedule:</tspan> ${escapeXml(schedule)}</text>
  <text x="40" y="290" fill="#334155" font-family="Arial, sans-serif" font-size="13"><tspan font-weight="bold" fill="#0b1935">Venue:</tspan> ${escapeXml(venue)}</text>
  <text x="240" y="322" text-anchor="middle" fill="#64748b" font-family="Arial, sans-serif" font-size="10">Show your Register Number at the entry gate and stage desk.</text>
</svg>`;
    const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `MELIORA_${regNo}_${regCode || "PASS"}.svg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  document.getElementById("qr-detail-modal").classList.add("active");
}

function closeQrModal() {
  document.getElementById("qr-detail-modal").classList.remove("active");
}

// Load My Results
async function loadMyResults() {
  try {
    const data = await Meliora.get("/api/student/my-results");
    document.getElementById("my-total-score-pill").innerText = `Total Points: ${data.total_points || 0}`;

    const tbody = document.getElementById("my-results-body");
    const all = [
      ...(data.individual_results || []).map(r => ({ ...r, label: r.event_name, kind: "Individual" })),
      ...(data.group_results || []).map(g => ({ ...g, label: `${g.event_name} (${g.team_name})`, kind: "Group" }))
    ];

    if (all.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; padding: 2rem; color: var(--slate-600);">No results published for your events yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = all.map(r => `
      <tr>
        <td><strong>${r.label}</strong></td>
        <td><span class="badge ${r.kind === 'Individual' ? 'badge-grade' : 'badge-1st'}">${r.kind}</span></td>
        <td><span class="badge badge-grade">${r.grade}</span></td>
        <td>
          <span class="badge ${r.position === 'First' ? 'badge-1st' : r.position === 'Second' ? 'badge-2nd' : r.position === 'Third' ? 'badge-3rd' : 'badge-pending'}">
            ${r.position}
          </span>
        </td>
        <td style="font-weight: 800; color: var(--navy-primary);">${r.points} pts</td>
        <td>${r.published_at ? Meliora.formatDateDDMMYYYY(r.published_at) : 'Published'}</td>
      </tr>
    `).join("");
  } catch (err) {
    Meliora.toast(err.message, "error");
  }
}

// Overall Results
async function loadOverallResults() {
  const container = document.getElementById("overall-results-container");
  try {
    const data = await Meliora.get("/api/public/overall-results");
    const events = data.events || [];

    if (events.length === 0) {
      container.innerHTML = `<p style="text-align: center; padding: 2rem; color: var(--slate-600);">No results have been officially published by the secretariat yet.</p>`;
      return;
    }

    container.innerHTML = events.map(ev => `
      <div style="border: 1px solid var(--slate-200); border-radius: 8px; margin-bottom: 1.25rem; overflow: hidden;">
        <div style="background: var(--slate-100); padding: 10px 16px; display: flex; justify-content: space-between; align-items: center;">
          <div>
            <strong style="color: var(--navy-primary); font-size: 1rem;">${ev.event_name}</strong>
            <span style="font-size: 0.78rem; color: var(--slate-600); margin-left: 8px;">${ev.event_code} • ${ev.fest_category.toUpperCase()}</span>
          </div>
          <span class="badge badge-open">Results Published</span>
        </div>
        <div class="table-responsive">
          <table class="data-table" style="margin: 0;">
            <thead>
              <tr>
                <th>Prize / Position</th>
                <th>Participant / Team</th>
                <th>College</th>
                <th>Grade</th>
                <th style="text-align: right;">Points</th>
              </tr>
            </thead>
            <tbody>
              ${ev.prizes.map(p => `
                <tr>
                  <td>
                    <span class="badge ${p.position === 'First' ? 'badge-1st' : p.position === 'Second' ? 'badge-2nd' : p.position === 'Third' ? 'badge-3rd' : 'badge-pending'}">
                      ${p.position}
                    </span>
                  </td>
                  <td><strong>${p.participant_name}</strong> <small style="color: var(--slate-600);">(${p.participant_reg_no})</small></td>
                  <td>${p.college_name}</td>
                  <td><span class="badge badge-grade">${p.grade}</span></td>
                  <td style="text-align: right; font-weight: 800;">${p.points} pts</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `).join("");
  } catch (err) {
    container.innerHTML = `<p style="color: red;">Failed to load results: ${err.message}</p>`;
  }
}

// Leaderboard
let activeLeaderboardTab = "college";
function switchLeaderboardView(type) {
  activeLeaderboardTab = type;
  document.getElementById("btn-lb-college").classList.toggle("active", type === "college");
  document.getElementById("btn-lb-male").classList.toggle("active", type === "male");
  document.getElementById("btn-lb-female").classList.toggle("active", type === "female");

  document.getElementById("lb-view-college").style.display = type === "college" ? "block" : "none";
  document.getElementById("lb-view-male").style.display = type === "male" ? "block" : "none";
  document.getElementById("lb-view-female").style.display = type === "female" ? "block" : "none";

  loadLeaderboard();
}

function downloadStudentLeaderboardPdf() {
  Meliora.downloadPdf(
    `/api/public/leaderboard/pdf?type=${encodeURIComponent(activeLeaderboardTab)}`,
    `meliora_leaderboard_${activeLeaderboardTab}.pdf`
  );
}

async function loadLeaderboard() {
  if (activeLeaderboardTab === "college") {
    const tbody = document.getElementById("lb-college-body");
    try {
      const data = await Meliora.get("/api/public/leaderboard/colleges");
      tbody.innerHTML = (data.leaderboard || []).map(c => `
        <tr>
          <td class="pt-col-rank"><span class="badge ${c.rank === 1 ? 'badge-1st' : c.rank === 2 ? 'badge-2nd' : c.rank === 3 ? 'badge-3rd' : 'badge-pending'}">#${c.rank}</span></td>
          <td class="pt-col-college"><strong>${c.college_name}</strong><br><small style="color: var(--slate-600);">${c.college_city}</small></td>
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
      `).join("");
    } catch (e) { tbody.innerHTML = `<tr><td colspan="12" style="color: red;">${e.message}</td></tr>`; }
  } else {
    const isMale = activeLeaderboardTab === "male";
    const tbody = document.getElementById(isMale ? "lb-male-body" : "lb-female-body");
    const endpoint = isMale ? "/api/public/leaderboard/male" : "/api/public/leaderboard/female";

    try {
      const data = await Meliora.get(endpoint);
      tbody.innerHTML = (data.leaderboard || []).map(s => {
        const prizesStr = (s.prizes_breakdown || []).map(p => `${p.position} (${p.event_name})`).join("; ") || "Participated";
        return `
          <tr>
            <td><span class="badge ${s.rank === 1 ? 'badge-1st' : s.rank === 2 ? 'badge-2nd' : s.rank === 3 ? 'badge-3rd' : 'badge-pending'}">#${s.rank}</span></td>
            <td><strong>${s.name}</strong></td>
            <td><code>${s.reg_no}</code></td>
            <td>${s.college_name}</td>
            <td style="font-size: 0.8rem; max-width: 260px;">${prizesStr}</td>
            <td style="text-align: right; font-weight: 900; color: var(--navy-primary);">${s.total_points} pts</td>
          </tr>
        `;
      }).join("");
    } catch (e) { tbody.innerHTML = `<tr><td colspan="6" style="color: red;">${e.message}</td></tr>`; }
  }
}

// Support Contacts
async function loadSupportContacts() {
  const container = document.getElementById("student-support-contacts");
  try {
    const data = await Meliora.get("/api/public/support-contacts");
    container.innerHTML = (data.contacts || []).map(c => `
      <div style="background: var(--slate-50); border: 1px solid var(--slate-200); border-radius: 8px; padding: 1rem;">
        <div style="font-weight: 700; color: var(--navy-primary);">${c.name}</div>
        <div style="font-size: 0.8rem; color: var(--gold-dark); font-weight: 600; margin-bottom: 6px;">${c.role}</div>
        <div style="font-size: 0.85rem; color: var(--slate-700);">📱 ${c.phone}</div>
        ${c.email ? `<div style="font-size: 0.85rem; color: var(--slate-700);">✉️ ${c.email}</div>` : ''}
        ${c.available_hours ? `<div style="font-size: 0.75rem; color: var(--slate-600); margin-top: 4px;">🕒 ${c.available_hours}</div>` : ''}
      </div>
    `).join("");
  } catch (e) {}
}

function escapeHtml(text) {
  if (!text) return "";
  return text.replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

