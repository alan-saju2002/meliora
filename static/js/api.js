// MELIORA Universal API & UI Utility Client

const Meliora = {
  // Session Token management
  getToken() {
    return localStorage.getItem("meliora_token") || "";
  },
  
  setToken(token) {
    if (token) {
      localStorage.setItem("meliora_token", token);
      document.cookie = `meliora_session=${token}; path=/; max-age=604800`;
    }
  },
  
  clearToken() {
    localStorage.removeItem("meliora_token");
    localStorage.removeItem("meliora_user");
    document.cookie = "meliora_session=; path=/; max-age=0";
  },

  getUser() {
    try {
      return JSON.parse(localStorage.getItem("meliora_user") || "null");
    } catch (e) {
      return null;
    }
  },

  setUser(user) {
    if (user) {
      localStorage.setItem("meliora_user", JSON.stringify(user));
    }
  },

  // API caller
  async request(endpoint, options = {}) {
    const url = endpoint.startsWith("http") ? endpoint : endpoint;
    const headers = options.headers || {};
    const token = this.getToken();

    if (token && !headers["Authorization"]) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    try {
      const response = await fetch(url, {
        ...options,
        headers
      });

      // Handle 401 Unauthorized
      if (response.status === 401) {
        console.warn("Session expired or unauthorized request to:", endpoint);
      }

      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        const data = await response.json();
        if (!response.ok) {
          throw new Error(data.error || `HTTP error ${response.status}`);
        }
        return data;
      } else if (contentType.includes("text/csv") || contentType.includes("image/")) {
        return response;
      } else {
        const text = await response.text();
        if (!response.ok) {
          throw new Error(text || `HTTP error ${response.status}`);
        }
        return text;
      }
    } catch (err) {
      console.error(`API Error [${endpoint}]:`, err);
      throw err;
    }
  },

  get(endpoint) {
    return this.request(endpoint, { method: "GET" });
  },

  post(endpoint, body) {
    const isForm = body instanceof FormData;
    return this.request(endpoint, {
      method: "POST",
      body: isForm ? body : JSON.stringify(body)
    });
  },

  postMultipart(endpoint, formData) {
    return this.request(endpoint, {
      method: "POST",
      body: formData
    });
  },

  put(endpoint, body) {
    const isForm = body instanceof FormData;
    return this.request(endpoint, {
      method: "PUT",
      body: isForm ? body : JSON.stringify(body)
    });
  },

  /**
   * Formats date strings (YYYY-MM-DD, ISO timestamps, or "Mon DD, YYYY ...") to DD-MM-YYYY.
   */
  formatDateDDMMYYYY(value) {
    if (!value) return "";
    const str = String(value).trim();
    const months = {
      jan: "01", january: "01", feb: "02", february: "02", mar: "03", march: "03",
      apr: "04", april: "04", may: "05", jun: "06", june: "06",
      jul: "07", july: "07", aug: "08", august: "08", sep: "09", sept: "09", september: "09",
      oct: "10", october: "10", nov: "11", november: "11", dec: "12", december: "12"
    };

    // Pure ISO date or timestamp: return DD-MM-YYYY
    const isoMatch = str.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$/);
    if (isoMatch) {
      return `${isoMatch[3]}-${isoMatch[2]}-${isoMatch[1]}`;
    }

    // Already DD-MM-YYYY or DD-MM-YYYY ...
    if (/^\d{2}-\d{2}-\d{4}/.test(str)) {
      return str;
    }

    // Named month format e.g. "Jan 16, 2027 • 09:30 AM" -> "16-01-2027 • 09:30 AM"
    return str.replace(
      /\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{1,2}),?\s+(\d{4})\b/gi,
      (_, mon, day, year) => {
        const mm = months[mon.toLowerCase()] || "01";
        const dd = String(day).padStart(2, "0");
        return `${dd}-${mm}-${year}`;
      }
    );
  },

  extractDateOnlyDDMMYYYY(value) {
    const formatted = this.formatDateDDMMYYYY(value);
    const m = formatted.match(/\d{2}-\d{2}-\d{4}/);
    return m ? m[0] : formatted;
  },

  formatDateTimeDDMMYYYY(value) {
    if (!value) return "";
    const str = String(value).trim();
    const isoMatch = str.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}:\d{2})(?::\d{2})?)?/);
    if (isoMatch) {
      const datePart = `${isoMatch[3]}-${isoMatch[2]}-${isoMatch[1]}`;
      return isoMatch[4] ? `${datePart} ${isoMatch[4]}` : datePart;
    }
    return this.formatDateDDMMYYYY(str);
  },

  delete(endpoint) {
    return this.request(endpoint, { method: "DELETE" });
  },

  async downloadPdf(endpoint, fallbackFilename = "meliora_report.pdf") {
    const headers = {};
    const token = this.getToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    try {
      const response = await fetch(endpoint, { method: "GET", headers });
      if (!response.ok) {
        let errMsg = `Download failed (HTTP ${response.status})`;
        try {
          const j = await response.json();
          if (j && j.error) errMsg = j.error;
        } catch (e) {}
        throw new Error(errMsg);
      }
      const blob = await response.blob();
      const disp = response.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="?([^"]+)"?/i);
      const filename = match ? match[1] : fallbackFilename;
      const blobUrl = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => window.URL.revokeObjectURL(blobUrl), 1000);
    } catch (err) {
      this.toast(err.message || "Failed to download PDF.", "error");
    }
  },

  // Toast Notifications
  toast(message, type = "info", duration = 4000) {
    let container = document.getElementById("toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "toast-container";
      document.body.appendChild(container);
    }

    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    
    let icon = "ℹ️";
    if (type === "success") icon = "✅";
    if (type === "error") icon = "⚠️";
    if (type === "warning") icon = "🔔";

    toast.innerHTML = `
      <span style="font-size: 18px;">${icon}</span>
      <div style="flex: 1; word-break: break-word;">${message}</div>
    `;

    container.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 0.3s ease";
      setTimeout(() => toast.remove(), 300);
    }, duration);
  },

  // Confirmation Modal
  confirm(title, message, onConfirm, isDanger = false, confirmText = "Confirm") {
    let overlay = document.getElementById("meliora-confirm-modal");
    if (!overlay) {
      overlay = document.createElement("div");
      overlay.id = "meliora-confirm-modal";
      overlay.className = "modal-overlay";
      document.body.appendChild(overlay);
    }

    overlay.innerHTML = `
      <div class="modal-container" style="max-width: 480px;">
        <h3 style="color: ${isDanger ? 'var(--crimson-primary)' : 'var(--navy-primary)'}; margin-bottom: 10px; font-size: 1.25rem;">
          ${isDanger ? '⚠️ ' : ''}${title}
        </h3>
        <p style="color: var(--slate-700); font-size: 0.95rem; margin-bottom: 20px; line-height: 1.5;">
          ${message}
        </p>
        <div style="display: flex; justify-content: flex-end; gap: 10px;">
          <button id="modal-cancel-btn" class="btn btn-outline btn-sm">Cancel</button>
          <button id="modal-confirm-btn" class="btn ${isDanger ? 'btn-danger' : 'btn-primary'} btn-sm">
            ${confirmText}
          </button>
        </div>
      </div>
    `;

    overlay.classList.add("active");

    const close = () => {
      overlay.classList.remove("active");
    };

    overlay.querySelector("#modal-cancel-btn").onclick = close;
    overlay.querySelector("#modal-confirm-btn").onclick = () => {
      close();
      if (typeof onConfirm === "function") onConfirm();
    };
  },

  // Immediate page navigation without transition delay
  navigate(url) {
    window.location.href = url;
  },

  // Ensure 20% CSM Logo watermark element is active in DOM
  ensureWatermark() {
    if (!document.querySelector(".csm-global-watermark")) {
      const wm = document.createElement("div");
      wm.className = "csm-global-watermark";
      wm.setAttribute("aria-hidden", "true");
      document.body.prepend(wm);
    }
  }
};

// Auto-initialize watermark when DOM is ready
document.addEventListener("DOMContentLoaded", () => {
  Meliora.ensureWatermark();
});

