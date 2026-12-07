// Shared Event-Wise College Roster & Registered Student Details View (Admin & Master)

const MelioraRoster = {
  _state: {},

  _esc(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },

  async openEventRosterPage({ eventId, listViewId, rosterViewId, containerId }) {
    const listView = document.getElementById(listViewId);
    const rosterView = document.getElementById(rosterViewId);
    const container = document.getElementById(containerId);
    if (!rosterView || !container) return;

    if (listView) listView.style.display = "none";
    rosterView.style.display = "block";
    container.innerHTML = `<div style="text-align: center; padding: 2.5rem; color: var(--slate-600);">Loading event registrations by college...</div>`;
    window.scrollTo({ top: 0, behavior: "smooth" });

    try {
      const data = await Meliora.get(`/api/admin/events/${eventId}/participants`);
      this._state[containerId] = {
        eventId,
        listViewId,
        rosterViewId,
        containerId,
        data,
        showAllColleges: false,
        searchQuery: "",
        itemsMap: {}
      };
      this._renderRosterPage(containerId);
    } catch (err) {
      container.innerHTML = `
        <div class="card">
          <button type="button" onclick="MelioraRoster.closeEventRosterPage('${listViewId}', '${rosterViewId}')" class="btn btn-outline btn-sm" style="margin-bottom: 1rem;">
            ← Back to Events
          </button>
          <div style="color: var(--crimson-primary); font-weight: 600;">Failed to load registrations: ${this._esc(err.message)}</div>
        </div>
      `;
      Meliora.toast(err.message, "error");
    }
  },

  closeEventRosterPage(listViewId, rosterViewId) {
    const listView = document.getElementById(listViewId);
    const rosterView = document.getElementById(rosterViewId);
    if (rosterView) rosterView.style.display = "none";
    if (listView) listView.style.display = "block";
    window.scrollTo({ top: 0, behavior: "smooth" });
  },

  toggleShowAllColleges(containerId, checked) {
    const st = this._state[containerId];
    if (!st) return;
    st.showAllColleges = Boolean(checked);
    this._renderCollegeBlocks(containerId);
  },

  updateSearch(containerId, query) {
    const st = this._state[containerId];
    if (!st) return;
    st.searchQuery = (query || "").trim().toLowerCase();
    this._renderCollegeBlocks(containerId);
  },

  _renderRosterPage(containerId) {
    const st = this._state[containerId];
    const container = document.getElementById(containerId);
    if (!st || !container) return;

    const { data, eventId, listViewId, rosterViewId } = st;
    const ev = data.event;
    const isInd = ev.item_type === "individual";
    const maxPerCol = data.max_per_college || (isInd ? 3 : 1);
    const regColCount = (data.colleges_grouped || []).length;

    const isSingleCollege = (data.all_colleges || []).length === 1;
    const singleCol = isSingleCollege ? data.all_colleges[0] : null;
    const colBadge = isSingleCollege
      ? `<span class="badge badge-grade">🏫 ${this._esc(singleCol.college_name)} (${this._esc(singleCol.college_code)})</span>`
      : `<span class="badge badge-grade">Participating Colleges: ${regColCount}</span>`;
    const toggleHtml = isSingleCollege
      ? ""
      : `<label style="display: inline-flex; align-items: center; gap: 8px; font-size: 0.85rem; font-weight: 600; color: var(--slate-700); cursor: pointer;">
           <input type="checkbox" ${st.showAllColleges ? "checked" : ""}
             onchange="MelioraRoster.toggleShowAllColleges('${this._esc(containerId)}', this.checked)">
           Show all colleges (including 0 / ${maxPerCol} registered)
         </label>`;

    container.innerHTML = `
      <div class="card">
        <div style="display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 12px; border-bottom: 1px solid var(--slate-200); padding-bottom: 1rem; margin-bottom: 1.25rem;">
          <div>
            <button type="button" onclick="MelioraRoster.closeEventRosterPage('${this._esc(listViewId)}', '${this._esc(rosterViewId)}')" class="btn btn-outline btn-sm" style="margin-bottom: 0.75rem;">
              ← Back to Events
            </button>
            <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
              <span class="badge ${ev.fest_category === 'literary' ? 'badge-grade' : 'badge-1st'}">${this._esc(ev.event_code)}</span>
              <h3 style="margin: 0; color: var(--navy-primary); font-size: 1.35rem;">${this._esc(ev.name)}</h3>
              <span class="badge ${ev.registration_status === 'open' ? 'badge-open' : 'badge-closed'}">${this._esc(ev.registration_status)}</span>
            </div>
            <div style="font-size: 0.85rem; color: var(--slate-600); margin-top: 6px;">
              ${this._esc(ev.fest_category.toUpperCase())} • ${this._esc(ev.item_type.toUpperCase())} •
              📅 ${this._esc(Meliora.formatDateDDMMYYYY(ev.event_date))} at ${this._esc(ev.event_time)} • 📍 ${this._esc(ev.venue)}
            </div>
            <div style="display: flex; gap: 10px; flex-wrap: wrap; margin-top: 8px;">
              <span class="badge badge-confirmed">Total Confirmed: ${data.total_participants} ${isInd ? "Students" : "Teams"}</span>
              ${colBadge}
              <span class="badge badge-pending">Max Limit: ${maxPerCol} ${isInd ? "Students" : "Team"} per College</span>
            </div>
          </div>

          <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
            <a href="/api/admin/events/${eventId}/export?token=${encodeURIComponent(Meliora.getToken())}" target="_blank" class="btn btn-outline btn-sm">
              📥 Download CSV
            </a>
            ${containerId.startsWith("mst") ? `
              <label style="display: inline-flex; align-items: center; gap: 5px; font-size: 0.8rem; font-weight: 600; color: var(--slate-700);">
                Rows/Sheet:
                <input type="number" id="${this._esc(containerId)}-rows-per-sheet" class="form-input" value="8" min="1" max="50"
                  placeholder="All" style="width: 66px; padding: 0.3rem 0.45rem;">
              </label>
            ` : ""}
            <button type="button" onclick="MelioraRoster.downloadParticipantsPdf('${this._esc(containerId)}', ${eventId}, '${this._esc(ev.event_code)}')" class="btn btn-gold btn-sm">
              📄 Download PDF
            </button>
          </div>
        </div>

        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 1.25rem;">
          <input type="text" class="form-input" placeholder="${isSingleCollege ? 'Search by student name, Reg No, or Reg Code...' : 'Search by college, student name, or Reg No...'}" style="max-width: 360px;"
            oninput="MelioraRoster.updateSearch('${this._esc(containerId)}', this.value)">
          ${toggleHtml}
        </div>

        <div id="${this._esc(containerId)}-blocks"></div>
      </div>
    `;

    this._renderCollegeBlocks(containerId);
  },

  downloadParticipantsPdf(containerId, eventId, eventCode) {
    const inp = document.getElementById(`${containerId}-rows-per-sheet`);
    let defaultPerPage = "";
    if (inp && inp.value.trim() !== "") {
      let n = parseInt(inp.value.trim(), 10);
      if (!isNaN(n) && n >= 1) {
        if (n > 50) n = 50;
        defaultPerPage = String(n);
      }
    }
    const basePdfUrl = `/api/admin/events/${eventId}/participants/pdf`;
    const filename = `Meliora_${eventCode}_Registered_Students.pdf`;

    if (typeof MelioraPdfCustomizer !== "undefined" && containerId.startsWith("mst")) {
      MelioraPdfCustomizer.open({
        reportType: "participants",
        title: `Event Participants PDF — ${eventCode}`,
        basePdfUrl,
        defaultFilename: filename,
        defaultPerPage,
        params: { event_id: eventId },
      });
      return;
    }

    const url = defaultPerPage ? `${basePdfUrl}?per_page=${defaultPerPage}` : basePdfUrl;
    Meliora.downloadPdf(url, filename);
  },

  _renderCollegeBlocks(containerId) {
    const st = this._state[containerId];
    const blocksEl = document.getElementById(`${containerId}-blocks`);
    if (!st || !blocksEl) return;

    const { data, showAllColleges, searchQuery } = st;
    const ev = data.event;
    const isInd = ev.item_type === "individual";
    const maxPerCol = data.max_per_college || (isInd ? 3 : 1);

    const isSingleCollege = (data.all_colleges || []).length === 1;
    const sourceList = (showAllColleges || isSingleCollege)
      ? (data.all_colleges || data.colleges_grouped || [])
      : (data.colleges_grouped || []);

    const filtered = sourceList.filter(col => {
      if (!searchQuery) return true;
      if (
        (col.college_name || "").toLowerCase().includes(searchQuery) ||
        (col.college_code || "").toLowerCase().includes(searchQuery) ||
        (col.college_city || "").toLowerCase().includes(searchQuery)
      ) {
        return true;
      }
      return (col.items || []).some(item => {
        if (isInd) {
          return (
            (item.student_name || "").toLowerCase().includes(searchQuery) ||
            (item.reg_no || "").toLowerCase().includes(searchQuery) ||
            (item.registration_code || "").toLowerCase().includes(searchQuery)
          );
        }
        return (
          (item.registration_code || "").toLowerCase().includes(searchQuery) ||
          (item.team_name || "").toLowerCase().includes(searchQuery) ||
          (item.leader_name || "").toLowerCase().includes(searchQuery) ||
          (item.leader_reg_no || "").toLowerCase().includes(searchQuery) ||
          (item.members || []).some(m =>
            (m.name || "").toLowerCase().includes(searchQuery) ||
            (m.reg_no || "").toLowerCase().includes(searchQuery)
          )
        );
      });
    });

    if (filtered.length === 0) {
      blocksEl.innerHTML = `
        <div style="text-align: center; padding: 2.25rem; color: var(--slate-600); background: var(--slate-50); border-radius: 8px; border: 1px dashed var(--slate-300);">
          ${showAllColleges ? "No colleges match your search." : "No confirmed registrations from any college for this event yet."}
        </div>
      `;
      return;
    }

    st.itemsMap = {};
    blocksEl.innerHTML = filtered.map(col => {
      const items = col.items || [];
      const count = items.length;
      const quotaClass = count >= maxPerCol ? "badge-1st" : count > 0 ? "badge-open" : "badge-pending";

      if (isInd) {
        const slotRows = [];
        for (let slotIdx = 0; slotIdx < maxPerCol; slotIdx++) {
          const item = items[slotIdx];
          if (item) {
            const key = `c_${col.college_id}_s_${slotIdx}`;
            st.itemsMap[key] = { item, college: col, event: ev };
            slotRows.push(`
              <tr>
                <td><span class="badge badge-grade">Slot ${slotIdx + 1}</span></td>
                <td>
                  <strong>${this._esc(item.student_name)}</strong>
                  <div style="font-size: 0.78rem; color: var(--slate-600);">Reg No: <code>${this._esc(item.reg_no)}</code></div>
                </td>
                <td>${this._esc(item.gender)} • ${this._esc(item.phone)}</td>
                <td><code>${this._esc(item.registration_code)}</code></td>
                <td><span class="badge badge-confirmed">${this._esc(item.payment_status || "confirmed")}</span></td>
                <td>
                  ${item.admission_time
                ? `<span class="badge badge-admitted">Admitted</span>`
                : `<span class="badge badge-pending">Pending</span>`}
                </td>
                <td>
                  <button type="button" onclick="MelioraRoster.openDetailsModal('${this._esc(containerId)}', '${key}')" class="btn btn-primary btn-sm">
                    👁️ View Details
                  </button>
                </td>
              </tr>
            `);
          } else {
            slotRows.push(`
              <tr style="background: #fafafa;">
                <td><span class="badge badge-pending">Slot ${slotIdx + 1}</span></td>
                <td colspan="6" style="color: var(--slate-500); font-size: 0.84rem; font-style: italic;">
                  Available — No student registered in Slot ${slotIdx + 1}
                </td>
              </tr>
            `);
          }
        }
        // In case legacy/override data has > maxPerCol items, still show them
        for (let extraIdx = maxPerCol; extraIdx < items.length; extraIdx++) {
          const item = items[extraIdx];
          const key = `c_${col.college_id}_s_${extraIdx}`;
          st.itemsMap[key] = { item, college: col, event: ev };
          slotRows.push(`
            <tr>
              <td><span class="badge badge-grade">Slot ${extraIdx + 1}</span></td>
              <td><strong>${this._esc(item.student_name)}</strong><div style="font-size: 0.78rem; color: var(--slate-600);">Reg No: <code>${this._esc(item.reg_no)}</code></div></td>
              <td>${this._esc(item.gender)} • ${this._esc(item.phone)}</td>
              <td><code>${this._esc(item.registration_code)}</code></td>
              <td><span class="badge badge-confirmed">${this._esc(item.payment_status || "confirmed")}</span></td>
              <td>${item.admission_time ? `<span class="badge badge-admitted">Admitted</span>` : `<span class="badge badge-pending">Pending</span>`}</td>
              <td><button type="button" onclick="MelioraRoster.openDetailsModal('${this._esc(containerId)}', '${key}')" class="btn btn-primary btn-sm">👁️ View Details</button></td>
            </tr>
          `);
        }

        return `
          <div style="background: var(--slate-50); border: 1px solid var(--slate-200); border-radius: 10px; margin-bottom: 1.25rem; overflow: hidden;">
            <div style="background: var(--slate-200); padding: 10px 16px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
              <strong>🏛️ ${this._esc(col.college_name)} (${this._esc(col.college_code)}) — ${this._esc(col.college_city)}</strong>
              <span class="badge ${quotaClass}">${count} / ${maxPerCol} Students Registered</span>
            </div>
            <div class="table-responsive">
              <table class="data-table" style="margin: 0; background: #fff;">
                <thead>
                  <tr>
                    <th style="width: 85px;">Slot</th>
                    <th>Student Name &amp; Reg No</th>
                    <th>Gender &amp; Phone</th>
                    <th>Registration Code</th>
                    <th>Payment</th>
                    <th>Admission</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>${slotRows.join("")}</tbody>
              </table>
            </div>
          </div>
        `;
      }

      // Group event
      return `
        <div style="background: var(--slate-50); border: 1px solid var(--slate-200); border-radius: 10px; margin-bottom: 1.25rem; overflow: hidden;">
          <div style="background: var(--slate-200); padding: 10px 16px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
            <strong>🏛️ ${this._esc(col.college_name)} (${this._esc(col.college_code)}) — ${this._esc(col.college_city)}</strong>
            <span class="badge ${quotaClass}">${count} / ${maxPerCol} Team Registered</span>
          </div>
          <div class="table-responsive">
            <table class="data-table" style="margin: 0; background: #fff;">
              <thead>
                <tr>
                  <th>Team No</th>
                  <th>Team &amp; Leader</th>
                  <th>Registered Team Members (Reg No)</th>
                  <th>Payment</th>
                  <th>Admission</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                ${items.length === 0
          ? `<tr><td colspan="6" style="color: var(--slate-500); font-style: italic; text-align: center; padding: 1rem;">No team registered from this college yet.</td></tr>`
          : items.map((item, idx) => {
            const key = `c_${col.college_id}_g_${idx}`;
            st.itemsMap[key] = { item, college: col, event: ev };
            return `
                        <tr>
                          <td><span class="badge badge-1st" style="font-family: monospace;">${this._esc(item.registration_code)}</span></td>
                          <td>
                            <strong>${this._esc(item.team_name)}</strong>
                            <div style="font-size: 0.78rem; color: var(--slate-600);">
                              Leader: ${this._esc(item.leader_name)} (${this._esc(item.leader_reg_no)}) • ${this._esc(item.leader_phone || "-")}
                            </div>
                          </td>
                          <td>
                            <div style="font-size: 0.82rem; line-height: 1.5;">
                              ${(item.members || []).map(m =>
              `<div><strong>${this._esc(m.name)}</strong> (<code>${this._esc(m.reg_no)}</code>) • ${this._esc(m.role.toUpperCase())} • ${this._esc(m.phone || "-")}</div>`
            ).join("")}
                            </div>
                          </td>
                          <td><span class="badge badge-confirmed">${this._esc(item.payment_status || "confirmed")}</span></td>
                          <td>
                            ${item.admission_time
                ? `<span class="badge badge-admitted">Admitted</span>`
                : `<span class="badge badge-pending">Pending</span>`}
                          </td>
                          <td>
                            <button type="button" onclick="MelioraRoster.openDetailsModal('${this._esc(containerId)}', '${key}')" class="btn btn-primary btn-sm">
                              👁️ View Details
                            </button>
                          </td>
                        </tr>
                      `;
          }).join("")}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }).join("");
  },

  _ensureDetailsModal() {
    let modal = document.getElementById("meliora-roster-detail-modal");
    if (modal) return modal;

    modal = document.createElement("div");
    modal.id = "meliora-roster-detail-modal";
    modal.className = "modal-overlay";
    modal.innerHTML = `
      <div class="modal-container" style="max-width: 620px;">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem; border-bottom: 1px solid var(--slate-200); padding-bottom: 0.75rem;">
          <h3 class="card-title" id="roster-detail-title" style="margin: 0;">Registered Student Details</h3>
          <button type="button" onclick="document.getElementById('meliora-roster-detail-modal').classList.remove('active')"
            style="border: none; background: none; font-size: 22px; cursor: pointer; line-height: 1;">&times;</button>
        </div>
        <div id="roster-detail-body"></div>
        <div style="display: flex; justify-content: flex-end; margin-top: 1.25rem;">
          <button type="button" onclick="document.getElementById('meliora-roster-detail-modal').classList.remove('active')" class="btn btn-outline btn-sm">Close</button>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
    return modal;
  },

  openDetailsModal(containerId, key) {
    const st = this._state[containerId];
    if (!st || !st.itemsMap[key]) return;
    const { item, college, event } = st.itemsMap[key];
    const isInd = event.item_type === "individual";

    const modal = this._ensureDetailsModal();
    document.getElementById("roster-detail-title").innerText = isInd
      ? `Student Details — ${item.student_name} (${item.reg_no})`
      : `Team Details — ${item.team_name}`;

    const admText = item.admission_time
      ? `Admitted on ${Meliora.formatDateTimeDDMMYYYY(item.admission_time)}${item.admitted_by_name ? ` by ${item.admitted_by_name}` : ""}`
      : "Not Admitted Yet";

    let membersHtml = "";
    if (!isInd && item.members && item.members.length > 0) {
      membersHtml = `
        <h4 style="margin: 1rem 0 0.5rem; color: var(--navy-primary); font-size: 0.95rem;">Team Members (${item.members.length})</h4>
        <div class="table-responsive">
          <table class="data-table" style="margin: 0;">
            <thead><tr><th>Role</th><th>Name</th><th>Reg No</th><th>Gender</th><th>Phone</th></tr></thead>
            <tbody>
              ${item.members.map(m => `
                <tr>
                  <td><span class="badge ${m.role === 'leader' ? 'badge-1st' : 'badge-grade'}">${this._esc(m.role.toUpperCase())}</span></td>
                  <td><strong>${this._esc(m.name)}</strong></td>
                  <td><code>${this._esc(m.reg_no)}</code></td>
                  <td>${this._esc(m.gender)}</td>
                  <td>${this._esc(m.phone || "-")}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `;
    }

    const proofHtml = item.screenshot_path
      ? `
        <div style="margin-top: 1rem; text-align: center; background: var(--slate-50); padding: 0.75rem; border-radius: 8px; border: 1px solid var(--slate-200);">
          <div style="font-size: 0.78rem; font-weight: 700; color: var(--slate-600); margin-bottom: 6px;">Submitted Payment Screenshot</div>
          <img src="${this._esc(item.screenshot_path)}" alt="Payment Proof" style="max-width: 100%; max-height: 240px; border-radius: 6px; border: 1px solid var(--slate-300);">
        </div>
      `
      : "";

    document.getElementById("roster-detail-body").innerHTML = `
      <table class="data-table" style="margin: 0;">
        <tr><th style="width: 36%;">Event</th><td><strong>${this._esc(event.name)}</strong> (${this._esc(event.event_code)})</td></tr>
        <tr><th>College</th><td><strong>${this._esc(college.college_name)}</strong> (${this._esc(college.college_code)}) • ${this._esc(college.college_city)}</td></tr>
        ${isInd ? `
          <tr><th>Student Name</th><td><strong>${this._esc(item.student_name)}</strong></td></tr>
          <tr><th>Registration No</th><td><code>${this._esc(item.reg_no)}</code></td></tr>
          <tr><th>Gender</th><td>${this._esc(item.gender)}</td></tr>
          <tr><th>Phone</th><td>${this._esc(item.phone)}</td></tr>
        ` : `
          <tr><th>Team Name</th><td><strong>${this._esc(item.team_name)}</strong></td></tr>
          <tr><th>Team Leader</th><td>${this._esc(item.leader_name)} (<code>${this._esc(item.leader_reg_no)}</code>) • ${this._esc(item.leader_phone || "-")}</td></tr>
        `}
        <tr><th>${isInd ? "Event Reg Code" : "Permanent Team No"}</th><td><code>${this._esc(item.registration_code)}</code></td></tr>
        <tr><th>QR Pass Token</th><td><code>${this._esc(item.qr_token || "-")}</code></td></tr>
        <tr><th>Payment Status</th><td><span class="badge badge-confirmed">${this._esc(item.payment_status || "confirmed")}</span></td></tr>
        <tr><th>Admission Status</th><td>${this._esc(admText)}</td></tr>
      </table>
      ${membersHtml}
      ${proofHtml}
    `;

    modal.classList.add("active");
  }
};
