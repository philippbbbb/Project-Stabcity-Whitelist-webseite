let csrf = "";

async function me() {
  const response = await fetch("/api/admin/me");
  const data = await response.json();
  if (data.authenticated) {
    csrf = data.csrf;
    showAdmin();
  } else if (data.setupRequired) {
    document.querySelector("#loginForm").hidden = true;
    document.querySelector("#setupForm").hidden = false;
  }
}

function showAdmin() {
  const loginView = document.querySelector("#loginView");
  if (loginView) loginView.remove();
  document.querySelector("#adminView").hidden = false;
  const dialog = document.querySelector("#adminDialog");
  if (dialog) {
    dialog.classList.add("authenticated");
    if (!dialog.open) dialog.showModal();
  }
  loadApplications();
  loadDashboard();
}

document.querySelector("#loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const password = new FormData(event.currentTarget).get("password");
  const loginMessage = document.querySelector("#loginMessage");
  loginMessage.textContent = "Anmeldung läuft…";
  try {
    const response = await fetch("/api/admin/login", {
      method:"POST",
      headers:{ "Content-Type":"application/json" },
      body:JSON.stringify({password})
    });
    const data = await response.json();
    if (!response.ok) {
      loginMessage.textContent = data.error || "Anmeldung fehlgeschlagen.";
      return;
    }
    loginMessage.textContent = "";
    csrf = data.csrf;
    showAdmin();
  } catch (error) {
    loginMessage.textContent = "Verbindung zum Server fehlgeschlagen.";
  }
});

document.querySelector("#setupForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.currentTarget));
  const response = await fetch("/api/admin/setup", {
    method:"POST",
    headers:{ "Content-Type":"application/json" },
    body:JSON.stringify(values)
  });
  const data = await response.json();
  const message = document.querySelector("#setupMessage");
  if (!response.ok) {
    message.textContent = data.error;
    return;
  }
  message.textContent = data.message;
  event.currentTarget.hidden = true;
  document.querySelector("#loginForm").hidden = false;
  document.querySelector("#loginForm input[name=password]").focus();
});

async function loadApplications() {
  const list = document.querySelector("#applicationList");
  list.textContent = "Laden…";
  try {
    const response = await fetch("/api/admin/applications");
    if (response.status === 401) {
      document.querySelector("#adminView").hidden = true;
      const loginView = document.querySelector("#loginView");
      if (loginView) loginView.hidden = false;
      return;
    }
    const applications = await response.json();
    if (!Array.isArray(applications)) {
      list.textContent = applications.error || "Bewerbungen konnten nicht geladen werden.";
      return;
    }
    if (!applications.length) {
      list.textContent = "Noch keine Bewerbungen.";
      return;
    }
    list.innerHTML = applications.map(app => `
      <article class="application-card">
        <header>
          <div><h2>${escapeHtml(app.minecraft_name)}</h2><div class="meta">${escapeHtml(app.discord_name)} · ${escapeHtml(app.playstyle || "")} · ${escapeHtml(app.created_at)}</div></div>
          <span class="status ${escapeHtml(app.status)}">${escapeHtml(app.status)}</span>
        </header>
        <p class="reason">${escapeHtml(app.reason)}</p>
        ${app.status === "pending" ? `
          <div class="application-actions">
            <input aria-label="Admin-Notiz" placeholder="Notiz (optional)" data-note>
            <button class="approve" data-action="approve" data-id="${app.id}">Freigeben</button>
            <button class="reject" data-action="reject" data-id="${app.id}">Ablehnen</button>
          </div>` : ""}
      </article>`).join("");
  } catch (error) {
    list.textContent = "Bewerbungen konnten nicht geladen werden.";
  }
}

let dashboardState = null;

async function loadServerStatus() {
  const statusElement = document.querySelector("#currentServerStatus");
  try {
    const response = await fetch("/api/admin/server-status");
    const data = await response.json();
    statusElement.textContent = response.ok ? data.status : (data.error || "Nicht verfügbar");
  } catch (error) {
    statusElement.textContent = "Nicht verfügbar";
  }
}

document.querySelectorAll("[data-server-status]").forEach(button => {
  button.addEventListener("click", async () => {
    const message = document.querySelector("#serverStatusMessage");
    message.textContent = "Wird ausgeführt…";
    const response = await fetch("/api/admin/server-status", {
      method:"POST",
      headers:{ "Content-Type":"application/json" },
      body:JSON.stringify({status:button.dataset.serverStatus, csrf}),
    });
    const data = await response.json();
    if (!response.ok) {
      message.textContent = data.error || "Aktion fehlgeschlagen.";
      return;
    }
    document.querySelector("#currentServerStatus").textContent = data.status;
    message.textContent = button.dataset.serverStatus === "restart"
      ? "Neustart ausgelöst."
      : "Serverstatus geändert.";
  });
});

async function loadSettings() {
  const form = document.querySelector("#settingsForm");
  form.innerHTML = "<p>Einstellungen werden geladen…</p>";
  loadServerStatus();
  try {
    const response = await fetch("/api/admin/settings");
    const settings = await response.json();
    if (!response.ok) {
      form.innerHTML = `<p>${escapeHtml(settings.error || "Einstellungen konnten nicht geladen werden.")}</p>`;
      return;
    }
    const labels = {
      GUILD_ID:"Discord-Server-ID",
      MINECRAFT_HOST:"Minecraft-Server-Adresse",
      MINECRAFT_PORT:"Minecraft-Port",
      APPLICATION_CHANNEL_ID:"Discord-Bewerbungs-Channel",
      WHITELIST_APPLICATION_CHANNEL_ID:"Whitelist-Bewerbungs-Channel",
      WELCOME_CHANNEL_ID:"Willkommens-Channel",
      GOODBYE_CHANNEL_ID:"Abschieds-Channel",
      TICKET_CHANNEL_ID:"Ticket-Channel",
      TICKET_LOG_CHANNEL_ID:"Ticket-Log-Channel",
      ANNOUNCEMENT_CHANNEL_ID:"Ankündigungs-Channel",
    };
    form.innerHTML = Object.entries(settings).map(([key, value]) => `
      <label>${escapeHtml(labels[key] || key)}
        <input name="${escapeHtml(key)}" value="${escapeHtml(value)}">
      </label>
    `).join("") + `
      <button class="submit" type="submit">Einstellungen speichern <span>↗</span></button>
      <p id="settingsMessage" role="status"></p>`;
  } catch (error) {
    form.innerHTML = "<p>Einstellungen konnten nicht geladen werden.</p>";
  }
}

document.querySelector("#settingsForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(event.currentTarget));
  payload.csrf = csrf;
  const response = await fetch("/api/admin/settings", {
    method:"POST",
    headers:{ "Content-Type":"application/json" },
    body:JSON.stringify(payload),
  });
  const result = await response.json();
  const message = event.currentTarget.querySelector("#settingsMessage");
  message.textContent = response.ok ? "Einstellungen gespeichert." : (result.error || "Speichern fehlgeschlagen.");
});

async function loadDashboard() {
  const stats = document.querySelector("#dashboardStats");
  try {
    const connectionResponse = await fetch("/api/admin/connection");
    const connection = await connectionResponse.json();
    if (connectionResponse.ok && connection.configured) {
      stats.dataset.botTarget = connection.target;
      stats.title = `Bot: ${connection.target} — /health ${connection.health_status ?? "nicht erreichbar"}`;
    }
  } catch (error) {
  }
  try {
    const response = await fetch("/api/admin/dashboard");
    const data = await response.json();
    if (!response.ok) {
      stats.textContent = data.error || "Dashboard konnte nicht geladen werden.";
      return;
    }
    dashboardState = data;
    const values = data.stats || {};
    stats.innerHTML = Object.entries(values).map(([key, value]) => `
      <article><span>${escapeHtml(key.replaceAll("_", " "))}</span><strong>${escapeHtml(value)}</strong></article>
    `).join("");
  } catch (error) {
    stats.textContent = "Dashboard konnte nicht geladen werden.";
  }
}

function renderDashboardTab(tab) {
  const data = dashboardState;
  const output = document.querySelector("#dashboardData");
  if (!data) {
    output.textContent = "Dashboard-Daten werden geladen…";
    return;
  }
  const mapping = {
    tickets: data.tickets,
    applications: data.applications,
    verifications: data.verifications,
    claims: data.claims,
    actions: data.actions,
    announcements: data.announcements,
  };
  const rows = mapping[tab] || [];
  output.innerHTML = rows.length
    ? rows.map(row => `<article class="dashboard-row">${Object.entries(row).map(([key, value]) =>
        `<div><small>${escapeHtml(key.replaceAll("_", " "))}</small><span>${escapeHtml(value ?? "-")}</span></div>`
      ).join("")}</article>`).join("")
    : "<p>Keine Einträge vorhanden.</p>";
}

document.querySelectorAll("[data-dashboard-tab]").forEach(button => {
  button.addEventListener("click", () => {
    document.querySelectorAll("[data-dashboard-tab]").forEach(item => item.classList.remove("active"));
    button.classList.add("active");
    const tab = button.dataset.dashboardTab;
    const whitelist = tab === "whitelist";
    const settings = tab === "settings";
    document.querySelector("#applicationList").hidden = !whitelist;
    document.querySelector("#dashboardData").hidden = whitelist || settings;
    document.querySelector("#settingsPanel").hidden = !settings;
    if (whitelist) {
      loadApplications();
    } else if (settings) {
      loadSettings();
    } else {
      renderDashboardTab(tab);
    }
  });
});

function escapeHtml(value) {
  const node = document.createElement("div");
  node.textContent = value == null ? "" : String(value);
  return node.innerHTML;
}

document.querySelector("#applicationList").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const card = button.closest(".application-card");
  button.disabled = true;
  const action = button.dataset.action;
  const response = await fetch(`/api/admin/${action}`, {
    method:"POST",
    headers:{ "Content-Type":"application/json" },
    body:JSON.stringify({id:Number(button.dataset.id), csrf, note:card.querySelector("[data-note]")?.value || ""})
  });
  const data = await response.json();
  if (!response.ok) alert(data.error || "Aktion fehlgeschlagen.");
  else if (data.rcon) alert(data.rcon);
  loadApplications();
});

document.querySelector("#refreshAdmin").addEventListener("click", loadApplications);
document.querySelector("#refreshAdmin").addEventListener("click", loadDashboard);
loadDashboard();
me();
