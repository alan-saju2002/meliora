// MELIORA Volunteer Desk Frontend Logic (QR Pass Scanner + Manual Admission)

let currentVolunteer = null;
let volunteerEvents = [];
let html5QrCode = null;
let qrCameraRunning = false;
let lastScannedToken = "";
let lastScanTimestamp = 0;
let searchDebounceTimer = null;

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

document.addEventListener("DOMContentLoaded", async () => {
  setupVolunteerTabs();
  setupVolunteerLogin();
  setupQrTokenForm();
  await checkVolunteerAuth();
});

async function checkVolunteerAuth() {
  const token = Meliora.getToken();
  if (!token) {
    showVolunteerLogin();
    return;
  }

  try {
    const data = await Meliora.get("/api/volunteer/me");
    currentVolunteer = data.user;
    Meliora.setUser(currentVolunteer);
    showVolunteerDashboard();
    await Promise.all([loadVolunteerEvents(), loadAdmissionsHistory()]);
  } catch (err) {
    showVolunteerLogin();
  }
}

function showVolunteerLogin() {
  stopQrCamera();
  document.getElementById("volunteer-login-view").style.display = "block";
  document.getElementById("volunteer-dashboard-view").style.display = "none";
  document.getElementById("volunteer-nav-user").style.display = "none";
}

function showVolunteerDashboard() {
  document.getElementById("volunteer-login-view").style.display = "none";
  document.getElementById("volunteer-dashboard-view").style.display = "block";
  document.getElementById("volunteer-nav-user").style.display = "flex";

  const name = currentVolunteer ? (currentVolunteer.full_name || currentVolunteer.username) : "Volunteer";
  document.getElementById("nav-volunteer-name").innerText = `🎫 ${name}`;
}

function setupVolunteerLogin() {
  const form = document.getElementById("volunteer-login-form");
  const errBox = document.getElementById("volunteer-login-err");
  const btn = document.getElementById("volunteer-login-btn");

  form.onsubmit = async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    btn.disabled = true;
    btn.innerText = "Signing in...";

    const username = document.getElementById("volunteer-user").value.trim();
    const password = document.getElementById("volunteer-pass").value;

    try {
      const resp = await Meliora.post("/api/volunteer/login", { username, password });
      Meliora.setToken(resp.session_token);
      Meliora.setUser(resp.user);
      currentVolunteer = resp.user;
      showVolunteerDashboard();
      Meliora.toast(resp.message || "Signed in to Volunteer Desk.", "success");
      await Promise.all([loadVolunteerEvents(), loadAdmissionsHistory()]);
    } catch (err) {
      errBox.innerText = err.message;
      errBox.style.display = "block";
    } finally {
      btn.disabled = false;
      btn.innerText = "Sign In to Volunteer Desk →";
    }
  };

  document.getElementById("volunteer-logout-btn").onclick = async () => {
    stopQrCamera();
    try { await Meliora.post("/api/volunteer/logout", {}); } catch (e) {}
    Meliora.clearToken();
    currentVolunteer = null;
    showVolunteerLogin();
    Meliora.toast("Logged out.", "info");
  };
}

function setupVolunteerTabs() {
  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));
      btn.classList.add("active");
      const tabId = btn.getAttribute("data-tab");
      document.getElementById(tabId).classList.add("active");
      if (tabId !== "tab-vol-qr") {
        stopQrCamera();
      }
      if (tabId === "tab-vol-manual") {
        loadManualParticipants();
      } else if (tabId === "tab-vol-history") {
        loadAdmissionsHistory();
      }
    };
  });
}

async function loadVolunteerEvents() {
  try {
    const data = await Meliora.get("/api/volunteer/events");
    volunteerEvents = data.events || [];
    const select = document.getElementById("vol-stage-event-select");
    const prev = select.value;
    select.innerHTML = '<option value="">All Events (Accept Any Valid Event QR Pass)</option>' +
      volunteerEvents.map(ev => {
        const regTotal = (ev.ind_count || 0) + (ev.grp_count || 0);
        return `<option value="${ev.id}">[${escapeHtml(ev.event_code)}] ${escapeHtml(ev.name)} (${ev.admitted_count || 0}/${regTotal} admitted)</option>`;
      }).join("");
    if (prev) select.value = prev;
  } catch (err) {
    Meliora.toast("Failed to load events: " + err.message, "error");
  }
}

function onStageEventChange() {
  loadAdmissionsHistory();
  if (document.getElementById("tab-vol-manual").classList.contains("active")) {
    loadManualParticipants();
  }
}

function showAdmissionFeedback(ok, title, detailsHtml) {
  const box = document.getElementById("vol-admission-feedback");
  box.style.display = "block";
  box.className = ok ? "result-banner-success" : "result-banner-error";
  box.innerHTML = `
    <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 12px;">
      <div>
        <div style="font-size: 1.05rem; font-weight: 800; margin-bottom: 4px;">${title}</div>
        <div style="font-size: 0.9rem; line-height: 1.45;">${detailsHtml}</div>
      </div>
      <button type="button" onclick="document.getElementById('vol-admission-feedback').style.display='none'"
        class="btn btn-outline btn-sm" style="flex-shrink: 0;">Dismiss</button>
    </div>
  `;
}

function formatAdmissionSuccessHtml(adm) {
  const membersHtml = (adm.members && adm.members.length > 0)
    ? `<div style="margin-top: 6px;"><strong>Team Members:</strong> ${adm.members.map(m => `${escapeHtml(m.name)} (${escapeHtml(m.reg_no)})`).join(", ")}</div>`
    : "";
  return `
    <div><strong>Participant / Team:</strong> ${escapeHtml(adm.attendee)}</div>
    <div><strong>College:</strong> ${escapeHtml(adm.college)}</div>
    <div><strong>Event:</strong> [${escapeHtml(adm.event_code)}] ${escapeHtml(adm.event_name)} • <strong>Reg Code:</strong> ${escapeHtml(adm.registration_code)}</div>
    <div><strong>Admitted At:</strong> ${escapeHtml(adm.admitted_at)} by ${escapeHtml(adm.admitted_by)} (${adm.mode === "qr_scan" ? "QR Scan" : "Manual"})</div>
    ${membersHtml}
  `;
}

function setupQrTokenForm() {
  const form = document.getElementById("vol-qr-token-form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const tokenInput = document.getElementById("vol-qr-token-input");
    const token = tokenInput.value.trim();
    if (!token) return;
    const remarks = document.getElementById("vol-qr-remarks").value.trim();
    const ok = await submitQrAdmission(token, remarks);
    if (ok) {
      tokenInput.value = "";
      tokenInput.focus();
    }
  };
}

async function submitQrAdmission(token, remarks = "") {
  const stageEventId = document.getElementById("vol-stage-event-select").value;
  try {
    const payload = {
      qr_token: token,
      event_id: stageEventId ? parseInt(stageEventId, 10) : null,
      remarks: remarks || "QR scan admission at Volunteer Desk"
    };
    const resp = await Meliora.post("/api/volunteer/admit/scan-qr", payload);
    const adm = resp.admission;
    showAdmissionFeedback(true, "✅ ADMISSION CONFIRMED (QR PASS)", formatAdmissionSuccessHtml(adm));
    Meliora.toast(`Admitted: ${adm.attendee}`, "success");
    await Promise.all([loadVolunteerEvents(), loadAdmissionsHistory()]);
    return true;
  } catch (err) {
    showAdmissionFeedback(false, "❌ ADMISSION BLOCKED", escapeHtml(err.message));
    Meliora.toast(err.message, "error");
    return false;
  }
}

async function startQrCamera() {
  if (typeof Html5Qrcode === "undefined") {
    Meliora.toast("QR camera library could not load. Check internet connection or use token entry.", "error");
    return;
  }
  if (qrCameraRunning) return;

  const readerEl = document.getElementById("qr-reader");
  readerEl.innerHTML = "";

  try {
    html5QrCode = new Html5Qrcode("qr-reader");
    await html5QrCode.start(
      { facingMode: "environment" },
      { fps: 10, qrbox: { width: 240, height: 240 } },
      async (decodedText) => {
        const cleaned = (decodedText || "").trim();
        const now = Date.now();
        if (!cleaned) return;
        if (cleaned === lastScannedToken && now - lastScanTimestamp < 3000) {
          return;
        }
        lastScannedToken = cleaned;
        lastScanTimestamp = now;
        document.getElementById("vol-qr-token-input").value = cleaned;
        await submitQrAdmission(cleaned, document.getElementById("vol-qr-remarks").value.trim());
      },
      () => {}
    );
    qrCameraRunning = true;
    document.getElementById("btn-start-camera").style.display = "none";
    document.getElementById("btn-stop-camera").style.display = "inline-flex";
  } catch (err) {
    qrCameraRunning = false;
    readerEl.innerHTML = `
      <div style="padding: 1.5rem;">
        <div style="font-size: 1.5rem; margin-bottom: 6px;">⚠️</div>
        <div>Camera unavailable (${escapeHtml(err.message || err)}). You can upload a QR image or enter the token manually.</div>
      </div>
    `;
    Meliora.toast("Could not start camera: " + (err.message || err), "error");
  }
}

async function stopQrCamera() {
  if (html5QrCode && qrCameraRunning) {
    try {
      await html5QrCode.stop();
      html5QrCode.clear();
    } catch (e) {}
  }
  qrCameraRunning = false;
  const startBtn = document.getElementById("btn-start-camera");
  const stopBtn = document.getElementById("btn-stop-camera");
  if (startBtn) startBtn.style.display = "inline-flex";
  if (stopBtn) stopBtn.style.display = "none";
}

async function scanQrFromFile(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  if (typeof Html5Qrcode === "undefined") {
    Meliora.toast("QR scanner library not loaded.", "error");
    return;
  }
  await stopQrCamera();
  try {
    const fileScanner = new Html5Qrcode("qr-reader");
    const decodedText = await fileScanner.scanFile(file, true);
    fileScanner.clear();
    const cleaned = (decodedText || "").trim();
    document.getElementById("vol-qr-token-input").value = cleaned;
    await submitQrAdmission(cleaned, document.getElementById("vol-qr-remarks").value.trim());
  } catch (err) {
    Meliora.toast("No valid QR code found in that image.", "error");
  } finally {
    input.value = "";
  }
}

function debouncedLoadParticipants() {
  clearTimeout(searchDebounceTimer);
  searchDebounceTimer = setTimeout(() => loadManualParticipants(), 250);
}

async function loadManualParticipants() {
  const tbody = document.getElementById("vol-manual-table-body");
  const eventId = document.getElementById("vol-stage-event-select").value;
  const q = document.getElementById("vol-manual-search").value.trim();
  const status = document.getElementById("vol-manual-status-filter").value;

  if (!eventId && !q) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7" style="text-align: center; padding: 2rem; color: var(--slate-600);">
          Select an event above or type a Student ID (e.g. A101), Name, Team, or College to search.
        </td>
      </tr>
    `;
    return;
  }

  const params = new URLSearchParams();
  if (eventId) params.set("event_id", eventId);
  if (q) params.set("q", q);
  if (status) params.set("status", status);

  tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 1.5rem;">Loading participants...</td></tr>`;

  try {
    const data = await Meliora.get(`/api/volunteer/participants?${params.toString()}`);
    const list = data.participants || [];
    if (list.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 2rem; color: var(--slate-600);">No matching confirmed registrations found.</td></tr>`;
      return;
    }

    tbody.innerHTML = list.map(p => {
      const isAdmitted = Boolean(p.admission_id);
      const isPaid = p.payment_status === "confirmed";
      const membersLine = (p.members && p.members.length > 0)
        ? `<div style="font-size: 0.76rem; color: var(--slate-600); margin-top: 2px;">Members: ${p.members.map(m => `${escapeHtml(m.name)} (${escapeHtml(m.reg_no)})`).join(", ")}</div>`
        : "";
      return `
        <tr>
          <td>
            <strong>${escapeHtml(p.identifier)}</strong>
            <div style="font-size: 0.74rem; color: var(--slate-600);">${escapeHtml(p.registration_code)}</div>
          </td>
          <td>
            <strong>${escapeHtml(p.attendee_name)}</strong>
            <span class="badge ${p.registration_type === 'group' ? 'badge-1st' : 'badge-grade'}" style="margin-left: 4px;">
              ${p.registration_type === 'group' ? 'Group' : 'Single'}
            </span>
            ${membersLine}
          </td>
          <td>${escapeHtml(p.college_name)} <span style="font-size: 0.75rem; color: var(--slate-600);">(${escapeHtml(p.college_code)})</span></td>
          <td>
            <span class="badge badge-grade">${escapeHtml(p.event_code)}</span>
            <div style="font-size: 0.8rem; margin-top: 2px;">${escapeHtml(p.event_name)}</div>
          </td>
          <td>
            <span class="badge ${isPaid ? 'badge-open' : 'badge-closed'}">${escapeHtml((p.payment_status || 'unknown').toUpperCase())}</span>
          </td>
          <td>
            ${isAdmitted
              ? `<span class="badge badge-admitted">Admitted</span>
                 <div style="font-size: 0.73rem; color: var(--slate-600); margin-top: 2px;">
                   ${Meliora.formatDateTimeDDMMYYYY(p.admission_time)}<br>by ${escapeHtml(p.admitted_by_name || '')}
                 </div>`
              : `<span class="badge badge-pending">Pending</span>`}
          </td>
          <td>
            ${isAdmitted
              ? `<button type="button" class="btn btn-outline btn-sm" disabled style="opacity: 0.6;">Already Admitted</button>`
              : `<button type="button" onclick="admitManual('${p.registration_type}', ${p.registration_id}, ${p.event_id})" class="btn btn-primary btn-sm">✅ Admit</button>`}
          </td>
        </tr>
      `;
    }).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: red; text-align: center;">${escapeHtml(err.message)}</td></tr>`;
  }
}

async function admitManual(registrationType, registrationId, eventId) {
  const remarks = document.getElementById("vol-manual-remarks").value.trim() || "Manual admission at Volunteer Desk";
  try {
    const resp = await Meliora.post("/api/volunteer/admit/manual", {
      registration_type: registrationType,
      registration_id: registrationId,
      event_id: eventId,
      remarks
    });
    const adm = resp.admission;
    showAdmissionFeedback(true, "✅ ADMISSION CONFIRMED (MANUAL)", formatAdmissionSuccessHtml(adm));
    Meliora.toast(`Manually admitted: ${adm.attendee}`, "success");
    await Promise.all([loadManualParticipants(), loadVolunteerEvents(), loadAdmissionsHistory()]);
  } catch (err) {
    showAdmissionFeedback(false, "❌ ADMISSION BLOCKED", escapeHtml(err.message));
    Meliora.toast(err.message, "error");
  }
}

async function loadAdmissionsHistory() {
  const tbody = document.getElementById("vol-history-table-body");
  const eventId = document.getElementById("vol-stage-event-select").value;
  const query = eventId ? `?event_id=${encodeURIComponent(eventId)}` : "";

  try {
    const data = await Meliora.get(`/api/volunteer/admissions/history${query}`);
    const counts = data.counts || {};
    document.getElementById("vol-stat-total").innerText = counts.total || 0;
    document.getElementById("vol-stat-qr").innerText = counts.qr_scan || 0;
    document.getElementById("vol-stat-manual").innerText = counts.manual || 0;

    const history = data.history || [];
    if (history.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 2rem; color: var(--slate-600);">No admissions recorded yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = history.map(h => `
      <tr>
        <td>${Meliora.formatDateTimeDDMMYYYY(h.admission_time)}</td>
        <td>
          <span class="badge ${h.admission_mode === 'qr_scan' ? 'badge-open' : 'badge-grade'}">
            ${h.admission_mode === 'qr_scan' ? '📷 QR Scan' : '📝 Manual'}
          </span>
        </td>
        <td><strong>${escapeHtml(h.attendee_identifier)}</strong></td>
        <td><strong>${escapeHtml(h.attendee_name)}</strong></td>
        <td>${escapeHtml(h.college_name)}</td>
        <td><span class="badge badge-grade">${escapeHtml(h.event_code)}</span> ${escapeHtml(h.event_name)}</td>
        <td>${escapeHtml(h.admitted_by_name || '')}</td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: red; text-align: center;">${escapeHtml(err.message)}</td></tr>`;
  }
}
