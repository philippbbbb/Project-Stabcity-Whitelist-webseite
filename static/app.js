const form = document.querySelector("#applicationForm");
const message = document.querySelector("#formMessage");

async function refreshStatus() {
  try {
    const response = await fetch("/api/status");
    const status = await response.json();
    const address = `${status.host}:${status.port}`;
    document.querySelector("#serverAddress").textContent = address;
    const statusDot = document.querySelector("#statusDot");
    const pill = document.querySelector("#serverPill");
    statusDot.textContent = status.online ? "Online" : "Offline";
    statusDot.className = status.online ? "online" : "offline";
    pill.classList.toggle("online", status.online);
    pill.querySelector("span").textContent = status.online ? "Server online" : "Server offline";
  } catch {
    document.querySelector("#serverPill span").textContent = "Status nicht verfügbar";
  }
}

document.querySelector("#copyAddress").addEventListener("click", async (event) => {
  const address = document.querySelector("#serverAddress").textContent;
  await navigator.clipboard.writeText(address);
  event.currentTarget.textContent = "Kopiert!";
  setTimeout(() => event.currentTarget.textContent = "IP kopieren", 1500);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector(".submit");
  button.disabled = true;
  message.className = "";
  message.textContent = "";
  const data = Object.fromEntries(new FormData(form));
  data.rulesAccepted = form.elements.rulesAccepted.checked;
  try {
    const response = await fetch("/api/applications", {
      method:"POST",
      headers:{ "Content-Type":"application/json" },
      body:JSON.stringify(data)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Unbekannter Fehler.");
    message.textContent = "Danke! Das Admin-Team kümmert sich um deine Whitelist. Das kann ungefähr 20–30 Minuten dauern.";
    form.reset();
  } catch (error) {
    message.className = "error";
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

refreshStatus();
setInterval(refreshStatus, 30000);

const adminDialog = document.querySelector("#adminDialog");
document.querySelector("#adminOpen").addEventListener("click", () => adminDialog.showModal());
document.querySelector("#adminClose").addEventListener("click", () => adminDialog.close());

document.addEventListener("click", (event) => {
  const button = event.target.closest(".password-toggle");
  if (!button) return;
  const input = button.closest(".password-field")?.querySelector("input");
  if (!input) return;
  const showPassword = input.type === "password";
  input.type = showPassword ? "text" : "password";
  button.setAttribute("aria-pressed", String(showPassword));
  button.setAttribute("aria-label", showPassword ? "Passwort verbergen" : "Passwort anzeigen");
});
