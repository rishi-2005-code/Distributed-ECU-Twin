"use strict";
const $ = (id) => document.getElementById(id),
  enc = new TextEncoder();
let database,
  key,
  salt,
  token = "",
  vault,
  revision = 0,
  busy = false,
  timer;
const notify = (text) => ($("status").textContent = text);
function connection() {
  $("connection").textContent = navigator.onLine
    ? "Network available"
    : "Offline";
}
connection();
window.onoffline = window.ononline = connection;
function lock() {
  if (busy) return;
  clearTimeout(timer);
  key = salt = vault = null;
  token = "";
  revision = 0;
  $("desk").hidden = true;
  $("unlock").hidden = false;
  for (let id of ["queue", "jobs", "owner", "stamp", "pending"])
    $(id).replaceChildren();
  $("login").reset();
  $("unlock").reset();
  notify("Locked on this device.");
}
function touch() {
  clearTimeout(timer);
  if (key) timer = setTimeout(() => (busy ? touch() : lock()), 5 * 60 * 1000);
}
document.addEventListener("pointerdown", touch);
document.addEventListener("keydown", touch);
window.addEventListener("pagehide", lock);
async function guard(fn) {
  if (busy) return;
  busy = true;
  try {
    await fn();
  } catch (e) {
    notify(e.message || "Unable to save. Keep your original notes.");
  } finally {
    busy = false;
    touch();
  }
}
function storage(mode, value) {
  return new Promise((resolve, reject) => {
    const tx = database.transaction(
      "packs",
      mode === "read" ? "readonly" : "readwrite",
    );
    const store = tx.objectStore("packs"),
      req = store.get(1);
    let old;
    req.onsuccess = () => {
      old = req.result;
      if (mode === "read") return;
      if ((old?.revision || 0) !== revision) {
        tx.abort();
        return;
      }
      if (mode === "erase") store.delete(1);
      else store.put({ ...value, revision: revision + 1 }, 1);
    };
    tx.oncomplete = () => resolve(old);
    tx.onabort = tx.onerror = () =>
      reject(
        Error("Local storage changed or unavailable. Reopen this workspace."),
      );
  });
}
async function save(next) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    key,
    enc.encode(JSON.stringify(next)),
  );
  await storage("write", { data, iv, salt });
  revision++;
  vault = next;
  render();
}
async function api(op, params = {}) {
  const r = await fetch("../api", {
    method: "POST",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      "X-Fleet": "1",
      Authorization: "Bearer " + token,
    },
    body: JSON.stringify({ op, params }),
  });
  const v = await r.json();
  if (!r.ok) {
    if (r.status === 403) {
      token = "";
      render();
    }
    throw Error(v.error || "Request failed");
  }
  return v;
}
async function sync() {
  const server = await api("field");
  if (
    vault.owner &&
    (server.owner !== vault.owner || server.installation !== vault.installation)
  ) {
    token = "";
    render();
    throw Error("Wrong user or site. Original work remains on this device.");
  }
  let errors = [];
  for (const queued of [...vault.queue]) {
    try {
      await api("sync", queued);
      await save({
        ...vault,
        queue: vault.queue.filter((x) => x.token !== queued.token),
      });
    } catch (e) {
      errors.push("#" + queued.job + " " + e.message);
      if (!token) break;
    }
  }
  if (token) await save({ ...(await api("field")), queue: vault.queue });
  notify(
    errors.length
      ? "Retained for review. " + errors.join(" / ")
      : "Synchronized. Work saved on this device.",
  );
}
function node(parent, type, text) {
  const el = document.createElement(type);
  el.textContent = text;
  parent.append(el);
  return el;
}
function render() {
  $("desk").hidden = false;
  $("unlock").hidden = true;
  $("login").hidden = !!token;
  $("send").hidden = !token;
  $("owner").textContent = vault.owner || "No pack downloaded";
  $("stamp").textContent = vault.t
    ? "Downloaded " + new Date(vault.t * 1000).toLocaleString()
    : "Connect once before going offline.";
  $("pending").textContent = vault.queue.length + " pending";
  $("queue").replaceChildren();
  $("jobs").replaceChildren();
  for (const q of vault.queue) {
    const el = node($("queue"), "section", "");
    node(el, "h3", "#" + q.job + " · " + q.asset + " · " + q.action);
    node(el, "p", q.text);
    const b = node(el, "button", "Discard local entry");
    b.className = "muted";
    b.onclick = () =>
      guard(async () => {
        if (confirm("Discard this unsynced entry?"))
          await save({ ...vault, queue: vault.queue.filter((x) => x !== q) });
      });
  }
  for (const j of vault.jobs.filter(
    (j) => !vault.queue.some((q) => q.job === j.id),
  )) {
    const form = node($("jobs"), "form", "");
    const repair = j.status === "Scheduled";
    node(form, "h3", "#" + j.id + " · " + j.asset + " · " + j.cause);
    node(
      form,
      "p",
      j.name +
        " / " +
        j.site +
        " / " +
        j.line +
        " · " +
        j.status +
        (j.scheduled
          ? " · " + new Date(j.scheduled * 1000).toLocaleString()
          : ""),
    );
    const notes = node(
      node(form, "label", repair ? "Completed repair" : "Inspection notes"),
      "textarea",
      "",
    );
    notes.required = true;
    notes.maxLength = 950;
    const label = node(form, "label", repair ? "Actual cost (₹)" : "Outcome");
    const field = node(label, repair ? "input" : "select", "");
    field.required = true;
    if (repair) {
      field.type = "number";
      field.min = 0;
      field.step = ".01";
    } else {
      node(field, "option", "Choose an outcome").value = "";
      node(field, "option", "Confirmed");
      node(field, "option", "False alert");
    }
    node(form, "button", "Save on device");
    form.onsubmit = (e) => {
      e.preventDefault();
      guard(async () => {
        if (!notes.value.trim()) throw Error("Describe the work.");
        const q = {
          owner: vault.owner,
          installation: vault.installation,
          asset: j.asset,
          job: j.id,
          revision: j.revision,
          action: repair ? "repair" : "inspect",
          token: crypto.randomUUID(),
          text: notes.value.trim(),
          ...(repair
            ? { cost: Number(field.value) }
            : { confirmed: field.value === "Confirmed" }),
        };
        await save({ ...vault, queue: [...vault.queue, q] });
        notify("Saved offline. Sync to submit.");
      });
    };
  }
}
$("lock").onclick = lock;
$("send").onclick = () => guard(sync);
$("erase").onclick = async () => {
  if (busy || vault.queue.length)
    return notify("Sync or review pending work first.");
  if (confirm("Remove this device’s saved pack?")) {
    await guard(async () => {
      await storage("erase");
      location.reload();
    });
  }
};
$("login").onsubmit = (e) => {
  e.preventDefault();
  guard(async () => {
    const payload = Object.fromEntries(new FormData(e.target));
    e.target.reset();
    const user = await api("login", payload);
    token = user.token;
    await sync();
  });
};
$("unlock").onsubmit = (e) => {
  e.preventDefault();
  guard(async () => {
    const secret = $("passphrase").value;
    $("passphrase").value = "";
    const existing = await storage("read");
    salt = existing?.salt || crypto.getRandomValues(new Uint8Array(16));
    const base = await crypto.subtle.importKey(
      "raw",
      enc.encode(secret),
      "PBKDF2",
      false,
      ["deriveKey"],
    );
    const next = await crypto.subtle.deriveKey(
      { name: "PBKDF2", salt, iterations: 600000, hash: "SHA-256" },
      base,
      { name: "AES-GCM", length: 256 },
      false,
      ["encrypt", "decrypt"],
    );
    if (existing) {
      try {
        vault = JSON.parse(
          new TextDecoder().decode(
            await crypto.subtle.decrypt(
              { name: "AES-GCM", iv: existing.iv },
              next,
              existing.data,
            ),
          ),
        );
      } catch {
        throw Error("Incorrect offline passphrase or damaged work pack.");
      }
      revision = existing.revision;
    } else {
      vault = { jobs: [], queue: [] };
      revision = 0;
    }
    key = next;
    render();
    notify("Offline workspace unlocked.");
  });
};
(async () => {
  try {
    if (!isSecureContext || !navigator.serviceWorker)
      throw Error("Open the site over HTTPS or localhost.");
    await navigator.serviceWorker.register("sw.js");
    await navigator.serviceWorker.ready;
    database = await new Promise((resolve, reject) => {
      const req = indexedDB.open("ecu-field", 1);
      req.onupgradeneeded = () => req.result.createObjectStore("packs");
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    $("access").textContent = (await storage("read"))
      ? "Unlock work pack"
      : "Set offline passphrase";
    $("unlock").hidden = false;
    notify("Field app ready.");
  } catch (e) {
    notify("Offline storage unavailable. " + e.message);
  }
})();
