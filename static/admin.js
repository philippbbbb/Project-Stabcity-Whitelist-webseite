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
  document.querySelector("#loginView").hidden = true;
  document.querySelector("#adminView").hidden = false;
  const dialog = document.querySelector("#adminDialog");
  if (dialog && !dialog.open) dialog.showModal();
  loadApplications();
}

document.querySelector("#loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const password = new FormData(event.currentTarget).get("password");
  const response = await fetch("/api/admin/login", {
    method:"POST",
    headers:{ "Content-Type":"application/json" },
    body:JSON.stringify({password})
  });
  const data = await response.json();
  if (!response.ok) {
    document.querySelector("#loginMessage").textContent = data.error;
    return;
  }
  csrf = data.csrf;
  showAdmin();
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
  const response = await fetch("/api/admin/applications");
  if (response.status === 401) {
    document.querySelector("#adminView").hidden = true;
    document.querySelector("#loginView").hidden = false;
    return;
  }
  const applications = await response.json();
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
}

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
me();
