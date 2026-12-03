const role = document.body.dataset.role;
const socket = io();
let activeRoom = null;
let employees = [];

const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, c => ({
  "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
}[c]));

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Request failed.");
  return data;
}
function showError(error) { alert(error.message || "Something went wrong."); }

function renderMessages(items) {
  const box = $("messages");
  box.classList.remove("empty-state");
  box.innerHTML = items.map(m => {
    const mine = m.user_id === document.body.dataset.userId;
    const attachment = m.file
      ? `<a class="file-link" href="/api/files/${encodeURIComponent(m.file.id)}">📎 ${escapeHtml(m.file.name)} · Download</a>` : "";
    return `<div class="message ${mine ? "mine" : ""}"><div class="message-meta">${escapeHtml(m.sender)} · ${new Date(m.time).toLocaleString()}</div>${m.message ? `<div>${escapeHtml(m.message)}</div>` : ""}${attachment}</div>`;
  }).join("");
  box.scrollTop = box.scrollHeight;
}
function addMessage(m) {
  const box = $("messages");
  if (box.classList.contains("empty-state")) box.classList.remove("empty-state");
  const mine = m.user_id === document.body.dataset.userId;
  const attachment = m.file ? `<a class="file-link" href="/api/files/${encodeURIComponent(m.file.id)}">📎 ${escapeHtml(m.file.name)} · Download</a>` : "";
  box.insertAdjacentHTML("beforeend", `<div class="message ${mine ? "mine" : ""}"><div class="message-meta">${escapeHtml(m.sender)} · ${new Date(m.time).toLocaleString()}</div>${m.message ? `<div>${escapeHtml(m.message)}</div>` : ""}${attachment}</div>`);
  box.scrollTop = box.scrollHeight;
}
socket.on("history", renderMessages);
socket.on("new_message", m => { if (m.room === activeRoom) addMessage(m); });
socket.on("error_message", d => alert(d.error));

async function openRoom(room, title, subtitle) {
  activeRoom = room;
  $("chat-title").textContent = title;
  $("chat-subtitle").textContent = subtitle || "";
  $("messages").innerHTML = "";
  $("messages").classList.remove("empty-state");
  $("message-input").disabled = false;
  $("file-input").disabled = false;
  $("message-form").querySelector("button").disabled = false;
  try {
    const history = await api(`/api/messages?room=${encodeURIComponent(room)}`);
    renderMessages(history);
    socket.emit("join", {room});
  } catch (e) { showError(e); }
}

async function renderGroupMembers(groupId) {
  const tools = $("group-members-tools");
  const groups = await api("/api/admin/groups");
  const group = groups.find(g => g.id === groupId);

  if (!group) return;

  tools.classList.remove("hidden");
  tools.innerHTML = `
    <strong>Group Members (${group.members.length})</strong>
    <div class="group-member-list">
      ${group.members.map(member => `
        <div class="group-member-row">
          <span>${escapeHtml(member.name)}</span>
          <button class="light"
            data-remove-member="${member.id}"
            data-group-id="${groupId}">Remove</button>
        </div>
      `).join("")}
    </div>
  `;
}

async function loadGroups() {
  const groups = await api("/api/groups");
  const list = $("group-list");
  list.innerHTML = "";

  if (!groups.length) {
    list.innerHTML = '<p class="muted">No groups assigned.</p>';
    return;
  }

  groups.forEach(g => {
    const item = document.createElement("div");
    item.className = "group-item";
    item.innerHTML = `
      <button class="group-button">${escapeHtml(g.name)}</button>
      ${role === "admin" ? `
        <details class="action-menu">
          <summary>⋮</summary>
          <button data-delete-group="${g.id}">Delete Group</button>
        </details>
      ` : ""}
    `;

    item.querySelector(".group-button").onclick = () => {
      document.querySelectorAll(".group-button,.employee-button")
        .forEach(x => x.classList.remove("selected"));

      item.querySelector(".group-button").classList.add("selected");

      if (role === "admin") {
        document.querySelectorAll(".panel").forEach(p => p.classList.add("hidden"));
        $("chat-panel").classList.remove("hidden");
        renderGroupMembers(g.id).catch(showError);
      }

      openRoom(`group:${g.id}`, g.name, "Group conversation");
    };

    list.appendChild(item);
  });
}

$("message-form").addEventListener("submit", e => {
  e.preventDefault();
  const input = $("message-input");
  const message = input.value.trim();
  if (!activeRoom || !message) return;
  socket.emit("send_message", {room: activeRoom, message});
  input.value = "";
});
$("file-input").addEventListener("change", async e => {
  const file = e.target.files[0];
  if (!file || !activeRoom) return;
  const form = new FormData();
  form.append("file", file);
  form.append("room", activeRoom);
  try {
    await api("/api/upload", {method:"POST", body:form});
  } catch (err) { showError(err); }
  e.target.value = "";
});


if (role === "admin") {

  async function loadEmployees() {
    employees = await api("/api/admin/employees");

    $("employee-list").innerHTML = employees.map(u => `
      <div class="employee-row">
        <div>
          <strong>${escapeHtml(u.name)}</strong>
          <small>${escapeHtml(u.username)} · ${u.active ? "Active" : "Deactivated"}</small>
        </div>
        <details class="action-menu">
          <summary>⋮</summary>
          <div class="menu-options">
            <button data-action="chat" data-id="${u.id}" data-name="${escapeHtml(u.name)}">Private Chat</button>
            <button data-action="status" data-id="${u.id}" data-active="${u.active}">
              ${u.active ? "Deactivate" : "Activate"}
            </button>
            <button data-action="reset" data-id="${u.id}">Reset PIN</button>
            ${!u.active ? `<button data-action="delete" data-id="${u.id}">Delete Employee</button>` : ""}
          </div>
        </details>
      </div>
    `).join("") || '<p class="muted">No employees added yet.</p>';

    $("member-options").innerHTML = employees
      .filter(u => u.active)
      .map(u => `
        <label class="check-row">
          <input type="checkbox" value="${u.id}">
          ${escapeHtml(u.name)} (${escapeHtml(u.username)})
        </label>
      `).join("") || '<p class="muted">Create employees first.</p>';
  }

  // Create employee
  $("employee-form").addEventListener("submit", async e => {
    e.preventDefault();
    try {
      await api("/api/admin/employees", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          name: $("emp-name").value,
          username: $("emp-username").value,
          pin: $("emp-pin").value
        })
      });
      e.target.reset();
      await loadEmployees();
    } catch (err) {
      showError(err);
    }
  });

  // Employee three-dot actions
  $("employee-list").addEventListener("click", async e => {
    const b = e.target.closest("[data-action]");
    if (!b) return;

    const {id, action} = b.dataset;

    try {
      if (action === "chat") {
        document.querySelectorAll(".panel").forEach(p => p.classList.add("hidden"));
        $("chat-panel").classList.remove("hidden");
        $("group-members-tools").classList.add("hidden");
        openRoom(`direct:${id}`, b.dataset.name, "Private conversation with employee");
      }

      if (action === "status") {
        const active = b.dataset.active === "true";
        if (!confirm(`Are you sure you want to ${active ? "deactivate" : "activate"} this member?`)) return;

        await api(`/api/admin/employees/${id}/status`, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({active: !active})
        });
        await loadEmployees();
      }

      if (action === "reset") {
        const pin = prompt("Enter a new unique 5-digit PIN:");
        if (pin === null) return;
        if (!/^\d{5}$/.test(pin)) return alert("PIN must contain exactly 5 digits.");

        const result = await api(`/api/admin/employees/${id}/reset-pin`, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({pin})
        });
        alert(result.message);
      }

      if (action === "delete") {
        if (!confirm("Permanently delete this deactivated employee?")) return;

        const result = await api(`/api/admin/employees/${id}`, {method: "DELETE"});
        alert(result.message);
        await loadEmployees();
        await loadGroups();
        $("group-members-tools").classList.add("hidden");
      }
    } catch (err) {
      showError(err);
    }
  });

  // Group-member remove listener — KEEP THIS INSIDE ADMIN
  $("group-members-tools").addEventListener("click", async e => {
    const b = e.target.closest("[data-remove-member]");
    if (!b || !confirm("Remove this member from the group?")) return;

    try {
      await api(
        `/api/admin/groups/${b.dataset.groupId}/members/${b.dataset.removeMember}`,
        {method: "DELETE"}
      );
      await renderGroupMembers(b.dataset.groupId);
    } catch (err) {
      showError(err);
    }
  });

  // Group three-dot delete listener
  $("group-list").addEventListener("click", async e => {
    const b = e.target.closest("[data-delete-group]");
    if (!b) return;

    e.preventDefault();
    e.stopPropagation();

    if (!confirm("Permanently delete this group?")) return;

    try {
      await api(`/api/admin/groups/${b.dataset.deleteGroup}`, {method: "DELETE"});
      await loadGroups();
      $("group-members-tools").classList.add("hidden");
    } catch (err) {
      showError(err);
    }
  });

  // Create group
  $("new-group").onclick = () => $("group-modal").classList.remove("hidden");
  $("close-modal").onclick = () => $("group-modal").classList.add("hidden");

  $("group-form").addEventListener("submit", async e => {
    e.preventDefault();
    const members = [...$("member-options").querySelectorAll("input:checked")]
      .map(x => x.value);

    try {
      await api("/api/admin/groups", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({name: $("group-name").value, members})
      });
      e.target.reset();
      $("group-modal").classList.add("hidden");
      await loadGroups();
    } catch (err) {
      showError(err);
    }
  });

  // Navigation
  document.querySelectorAll(".nav").forEach(b => {
    b.onclick = () => {
      document.querySelectorAll(".nav").forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      document.querySelectorAll(".panel").forEach(x => x.classList.add("hidden"));
      $(b.dataset.tab + "-panel").classList.remove("hidden");
    };
  });

  // Attendance
  $("attendance-month").value = new Date().toISOString().slice(0, 7);

  async function loadAttendance() {
    const month = $("attendance-month").value;
    const rows = await api(`/api/admin/attendance?month=${month}`);

    $("attendance-table").innerHTML = `
      <table>
        <thead><tr><th>Employee</th><th>Login</th><th>Logout</th></tr></thead>
        <tbody>
          ${rows.map(r => `
            <tr>
              <td>${escapeHtml(r.name)}</td>
              <td>${new Date(r.login).toLocaleString()}</td>
              <td>${r.logout ? new Date(r.logout).toLocaleString() : "Not recorded"}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
  }

  $("load-attendance").onclick = () => loadAttendance().catch(showError);

  $("download-attendance").onclick = () => {
    const month = $("attendance-month").value;
    if (month) location.href = `/api/admin/attendance.csv?month=${month}`;
  };

  loadEmployees().then(loadGroups).catch(showError);

} else {
  loadGroups().catch(showError);
}