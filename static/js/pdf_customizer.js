/**
 * Unified PDF Layout Customizer & Live Sheet Table Previewer for Meliora Master Portal.
 * Supports Orientation (Vertical/Portrait default vs Horizontal/Landscape), Rows per Sheet,
 * Row Height (mm), and Individual Column Widths (mm), rendering all paginated preview sheets live.
 */
const MelioraPdfCustomizer = {
  _state: null,
  _debounceTimer: null,

  esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  },

  buildUrlWithParams(baseUrl, extraParams = {}) {
    const u = new URL(baseUrl, window.location.origin);
    Object.entries(extraParams).forEach(([k, v]) => {
      if (v !== null && v !== undefined && String(v).trim() !== "") {
        u.searchParams.set(k, String(v));
      } else {
        u.searchParams.delete(k);
      }
    });
    return u.pathname + u.search;
  },

  _ensureModal() {
    let overlay = document.getElementById("meliora-pdf-customizer-modal");
    if (overlay) return overlay;

    overlay = document.createElement("div");
    overlay.id = "meliora-pdf-customizer-modal";
    overlay.className = "modal-overlay";
    overlay.innerHTML = `
      <div class="modal-container" style="max-width: 1180px; width: 96vw; max-height: 92vh; display: flex; flex-direction: column; overflow: hidden; padding: 1.25rem 1.5rem;">
        <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; padding-bottom: 0.75rem; border-bottom: 1px solid var(--slate-200);">
          <div>
            <h3 id="mpdf-modal-title" style="margin: 0; color: var(--navy-primary); font-size: 1.15rem;">PDF Layout Customizer &amp; Live Table Preview</h3>
            <div id="mpdf-modal-subtitle" style="font-size: 0.8rem; color: var(--slate-600); margin-top: 2px;">
              Customize orientation, rows per sheet, row height, and column widths — table updates live below.
            </div>
          </div>
          <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
            <button type="button" onclick="MelioraPdfCustomizer.resetDefaults()" class="btn btn-outline btn-sm">↺ Reset Defaults</button>
            <button type="button" onclick="MelioraPdfCustomizer.download()" class="btn btn-gold btn-sm">📥 Download Customized PDF</button>
            <button type="button" onclick="MelioraPdfCustomizer.close()" class="btn btn-outline btn-sm">✕ Close</button>
          </div>
        </div>

        <div style="overflow-y: auto; padding-top: 1rem; flex: 1;">
          <!-- Core Layout Controls -->
          <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; background: var(--slate-50); border: 1px solid var(--slate-200); border-radius: 10px; padding: 0.9rem 1rem; margin-bottom: 0.9rem;">
            <div>
              <label class="form-label" for="mpdf-orientation" style="font-size: 0.78rem; margin-bottom: 4px;">Page Orientation</label>
              <select id="mpdf-orientation" class="form-select" onchange="MelioraPdfCustomizer.onOrientationChange()">
                <option value="portrait">Vertical (Portrait)</option>
                <option value="landscape">Horizontal (Landscape)</option>
              </select>
            </div>
            <div>
              <label class="form-label" for="mpdf-per-page" style="font-size: 0.78rem; margin-bottom: 4px;">Rows per Sheet (1–100)</label>
              <input type="number" id="mpdf-per-page" class="form-input" min="1" max="100" placeholder="Auto / All"
                oninput="MelioraPdfCustomizer.schedulePreview()">
            </div>
            <div>
              <label class="form-label" for="mpdf-row-height" style="font-size: 0.78rem; margin-bottom: 4px;">Row Height (mm, 4–80)</label>
              <input type="number" id="mpdf-row-height" class="form-input" min="4" max="80" step="0.5" placeholder="Auto"
                oninput="MelioraPdfCustomizer.schedulePreview()">
            </div>
            <div style="display: flex; flex-direction: column; justify-content: flex-end;">
              <div id="mpdf-page-metrics" style="font-size: 0.78rem; color: var(--slate-600); line-height: 1.4;">
                Paper: A4 Vertical
              </div>
            </div>
          </div>

          <!-- Per-Column Width Controls -->
          <div style="background: #ffffff; border: 1px solid var(--slate-200); border-radius: 10px; padding: 0.8rem 1rem; margin-bottom: 1rem;">
            <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 0.55rem;">
              <strong style="font-size: 0.82rem; color: var(--navy-primary);">📏 Column Widths (mm — auto-scaled proportionally to page width)</strong>
              <span id="mpdf-col-width-sum" style="font-size: 0.76rem; color: var(--slate-600);"></span>
            </div>
            <div id="mpdf-col-widths-grid" style="display: flex; gap: 8px; flex-wrap: wrap; align-items: flex-end;"></div>
          </div>

          <!-- Live Paginated Sheet Preview -->
          <div id="mpdf-preview-container" style="background: #eef2f7; border: 1px solid var(--slate-200); border-radius: 10px; padding: 1rem; min-height: 220px;">
            <div style="text-align: center; padding: 2rem; color: var(--slate-500);">Loading live table preview...</div>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);
    return overlay;
  },

  open(opts) {
    this._ensureModal();
    this._state = {
      reportType: opts.reportType,
      title: opts.title || "Customize PDF Layout",
      basePdfUrl: opts.basePdfUrl,
      defaultFilename: opts.defaultFilename || "meliora_report.pdf",
      defaultPerPage: opts.defaultPerPage != null ? String(opts.defaultPerPage) : "",
      params: Object.assign({}, opts.params || {}),
      colWidthsDirty: false,
      lastPreview: null,
    };

    document.getElementById("mpdf-modal-title").innerText = `📄 ${this._state.title}`;
    document.getElementById("mpdf-orientation").value = "portrait";
    document.getElementById("mpdf-per-page").value = this._state.defaultPerPage;
    document.getElementById("mpdf-row-height").value = "";
    document.getElementById("mpdf-col-widths-grid").innerHTML = "";
    document.getElementById("mpdf-preview-container").innerHTML =
      `<div style="text-align: center; padding: 2rem; color: var(--slate-500);">Loading live table preview...</div>`;

    document.getElementById("meliora-pdf-customizer-modal").classList.add("active");
    this.refreshPreview();
  },

  close() {
    const overlay = document.getElementById("meliora-pdf-customizer-modal");
    if (overlay) overlay.classList.remove("active");
  },

  onOrientationChange() {
    if (!this._state) return;
    // Reset unedited column widths so new orientation defaults fill nicely
    if (!this._state.colWidthsDirty) {
      document.getElementById("mpdf-col-widths-grid").innerHTML = "";
    }
    this.refreshPreview();
  },

  resetDefaults() {
    if (!this._state) return;
    document.getElementById("mpdf-orientation").value = "portrait";
    document.getElementById("mpdf-per-page").value = this._state.defaultPerPage;
    document.getElementById("mpdf-row-height").value = "";
    this._state.colWidthsDirty = false;
    document.getElementById("mpdf-col-widths-grid").innerHTML = "";
    this.refreshPreview();
  },

  schedulePreview() {
    clearTimeout(this._debounceTimer);
    this._debounceTimer = setTimeout(() => this.refreshPreview(), 220);
  },

  _readLayoutQueryParams() {
    const orientation = document.getElementById("mpdf-orientation")?.value || "portrait";
    const perPageRaw = (document.getElementById("mpdf-per-page")?.value || "").trim();
    const rowHeightRaw = (document.getElementById("mpdf-row-height")?.value || "").trim();

    const widthInputs = Array.from(document.querySelectorAll("#mpdf-col-widths-grid input[data-col-idx]"));
    let colWidthsStr = "";
    if (widthInputs.length > 0 && this._state?.colWidthsDirty) {
      colWidthsStr = widthInputs.map(inp => {
        const v = parseFloat(inp.value);
        return isNaN(v) || v < 4 ? "10" : String(v);
      }).join(",");
    }

    const out = { orientation };
    if (perPageRaw) {
      let n = parseInt(perPageRaw, 10);
      if (!isNaN(n) && n >= 1) out.per_page = String(Math.min(100, n));
    }
    if (rowHeightRaw) {
      let rh = parseFloat(rowHeightRaw);
      if (!isNaN(rh) && rh >= 4) out.row_height = String(Math.min(80, rh));
    }
    if (colWidthsStr) out.col_widths = colWidthsStr;
    return out;
  },

  _renderColWidthInputs(headers, colWidthsMm, usableWidthMm, gridEl, sumEl, onInputExpr, markDirtyFn) {
    if (!gridEl || !headers || !headers.length) return;
    const existing = gridEl.querySelectorAll("input[data-col-idx]");
    if (existing.length !== headers.length) {
      gridEl.innerHTML = headers.map((h, i) => `
        <label style="display: flex; flex-direction: column; gap: 3px; min-width: 90px; max-width: 145px; font-size: 0.72rem; font-weight: 600; color: var(--slate-700);">
          <span style="white-space: nowrap; overflow: hidden; text-overflow: ellipsis;" title="${this.esc(h)}">${this.esc(h)}</span>
          <input type="number" data-col-idx="${i}" class="form-input" min="4" max="260" step="0.5"
            value="${this.esc(colWidthsMm[i] ?? 20)}"
            oninput="${markDirtyFn} ${onInputExpr}"
            style="padding: 0.28rem 0.45rem; font-size: 0.78rem;">
        </label>
      `).join("");
    }
    if (sumEl) {
      const sum = (colWidthsMm || []).reduce((a, b) => a + (parseFloat(b) || 0), 0);
      sumEl.innerText = `Page Usable Width: ${usableWidthMm} mm (Columns Sum: ${sum.toFixed(1)} mm)`;
    }
  },

  renderPreviewSheetsInto(containerEl, preview) {
    if (!containerEl || !preview) return;
    const isLandscape = preview.orientation === "landscape";
    const paperMaxW = isLandscape ? 1040 : 740;
    const pxPerMm = isLandscape ? 3.2 : 3.45;
    const rowHeightPx = Math.max(16, Math.round((preview.row_height_mm || 7.5) * pxPerMm));
    const headers = preview.headers || [];
    const widthsMm = preview.col_widths_mm || [];
    const totalMm = widthsMm.reduce((a, b) => a + (parseFloat(b) || 0), 0) || 100;
    const widthPcts = widthsMm.map(w => `${((parseFloat(w) || 0) / totalMm * 100).toFixed(2)}%`);
    const sections = preview.sections || [];

    const colGroupHtml = `<colgroup>${widthPcts.map(p => `<col style="width: ${p};">`).join("")}</colgroup>`;

    const summaryBar = `
      <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 0.75rem; font-size: 0.8rem; color: var(--navy-primary); font-weight: 700;">
        <span>📋 Live Preview — ${this.esc(preview.doc_title)} (${sections.length} Sheet${sections.length === 1 ? "" : "s"})</span>
        <span style="font-weight: 600; color: var(--slate-600);">
          ${isLandscape ? "Horizontal (A4 Landscape)" : "Vertical (A4 Portrait)"} • Row Height: ${preview.row_height_mm} mm${preview.rows_per_page ? ` • Rows/Sheet: ${preview.rows_per_page}` : ""}
        </span>
      </div>
    `;

    const sheetsHtml = sections.map((sec, idx) => {
      const metaHtml = (sec.meta_lines || []).map(m => `<div>${this.esc(m)}</div>`).join("");
      const rows = sec.rows || [];
      let bodyHtml = "";
      if (!rows.length) {
        bodyHtml = `<tr><td colspan="${Math.max(1, headers.length)}" style="text-align: center; padding: 14px; color: var(--slate-500);">${this.esc(sec.empty_message || "No records available.")}</td></tr>`;
      } else {
        const highlightLast = headers.length > 0 && /^total\s*(points|pts)$/i.test(String(headers[headers.length - 1] || "").trim());
        bodyHtml = rows.map((row, rIdx) => `
          <tr style="height: ${rowHeightPx}px; background: ${rIdx % 2 === 1 ? "#f8fafc" : "#ffffff"};">
            ${row.map((cell, cIdx) => {
              const isTotalCol = highlightLast && cIdx === row.length - 1;
              return `<td style="height: ${rowHeightPx}px; border: 1px solid ${isTotalCol ? "#f59e0b" : "#cbd5e1"}; ${isTotalCol ? "border-left: 2px solid #d97706; background: #fef3c7; color: #78350f; font-weight: 800; text-align: center;" : "color: #1e293b;"} padding: 3px 6px; font-size: 0.75rem; vertical-align: middle; white-space: pre-line; word-break: break-word;">${this.esc(cell)}</td>`;
            }).join("")}
          </tr>
        `).join("");
      }

      const footerHtml = (sec.footer_lines || []).length
        ? `<div style="margin-top: 6px; font-size: 0.72rem; color: #64748b; text-align: center;">${sec.footer_lines.map(f => this.esc(f)).join(" • ")}</div>`
        : "";

      const judgeHtml = sec.show_judge_signature
        ? `<div style="margin-top: 10px; padding: 8px 12px; background: #fffbeb; border: 1px solid #d4af37; border-radius: 5px; font-size: 0.78rem; color: #0f172a; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px;">
            <span><strong>Name of the Judge:</strong> ____________________________</span>
            <span><strong>Signature:</strong> ________________________</span>
          </div>`
        : "";

      return `
        <div style="background: #ffffff; max-width: ${paperMaxW}px; width: 100%; margin: 0 auto ${idx < sections.length - 1 ? "1rem" : "0"} auto; border: 1px solid #cbd5e1; border-radius: 6px; box-shadow: 0 3px 10px rgba(15,23,42,0.08); padding: 0.9rem 1rem; overflow-x: auto;">
          <div style="text-align: center; border-bottom: 1.5px solid #d4af37; padding-bottom: 6px; margin-bottom: 8px;">
            <div style="font-size: 0.72rem; font-weight: 800; color: #b45309; letter-spacing: 0.04em;">SHEET ${idx + 1} OF ${sections.length}</div>
            <div style="font-size: 0.95rem; font-weight: 800; color: #0f172a;">${this.esc(sec.title)}</div>
            <div style="font-size: 0.74rem; color: #475569; margin-top: 2px;">${metaHtml}</div>
          </div>
          <table style="width: 100%; table-layout: fixed; border-collapse: collapse;">
            ${colGroupHtml}
            <thead>
              <tr>
                ${headers.map(h => `<th style="background: #0f2547; color: #ffffff; border: 1px solid #0f2547; border-bottom: 2px solid #d4af37; padding: 5px 6px; font-size: 0.74rem; text-align: left; word-break: break-word;">${this.esc(h)}</th>`).join("")}
              </tr>
            </thead>
            <tbody>${bodyHtml}</tbody>
          </table>
          ${judgeHtml}
          ${footerHtml}
        </div>
      `;
    }).join("");

    containerEl.innerHTML = summaryBar + sheetsHtml;
  },

  async refreshPreview() {
    if (!this._state) return;
    const layout = this._readLayoutQueryParams();
    const q = Object.assign({ type: this._state.reportType }, this._state.params, layout);
    const url = this.buildUrlWithParams("/api/master/pdf-preview", q);

    const previewEl = document.getElementById("mpdf-preview-container");
    try {
      const data = await Meliora.get(url);
      this._state.lastPreview = data;

      const rowHeightInp = document.getElementById("mpdf-row-height");
      if (rowHeightInp && !rowHeightInp.value.trim()) {
        rowHeightInp.placeholder = `Auto (${data.default_row_height_mm} mm)`;
      }
      const metricsEl = document.getElementById("mpdf-page-metrics");
      if (metricsEl) {
        metricsEl.innerHTML = `
          <div><strong>Orientation:</strong> ${data.orientation === "landscape" ? "Horizontal (A4 Landscape)" : "Vertical (A4 Portrait)"}</div>
          <div><strong>Sheets:</strong> ${(data.sections || []).length} • <strong>Row Height:</strong> ${data.row_height_mm} mm</div>
        `;
      }

      const gridEl = document.getElementById("mpdf-col-widths-grid");
      const sumEl = document.getElementById("mpdf-col-width-sum");
      this._renderColWidthInputs(
        data.headers || [],
        data.col_widths_mm || [],
        data.usable_width_mm,
        gridEl,
        sumEl,
        "MelioraPdfCustomizer.schedulePreview();",
        "MelioraPdfCustomizer._state && (MelioraPdfCustomizer._state.colWidthsDirty = true);"
      );

      this.renderPreviewSheetsInto(previewEl, data);
    } catch (err) {
      if (previewEl) {
        previewEl.innerHTML = `<div style="color: var(--crimson-primary); padding: 1rem;">Preview error: ${this.esc(err.message)}</div>`;
      }
    }
  },

  download() {
    if (!this._state) return;
    const layout = this._readLayoutQueryParams();
    const url = this.buildUrlWithParams(this._state.basePdfUrl, layout);
    Meliora.downloadPdf(url, this._state.defaultFilename);
  },
};
