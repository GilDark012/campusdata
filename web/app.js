"use strict";

let currentDataset = null;

const el = (id) => document.getElementById(id);
const message = el("message");

function showMessage(text, isError = false) {
  message.textContent = text;
  message.setAttribute("role", isError ? "alert" : "status");
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Server unreachable: check that the API is running.");
  }
  if (response.status === 204) return null;
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    let detail = body && body.detail !== undefined ? body.detail : response.status;
    if (Array.isArray(detail)) {
      detail = detail.map((e) => e.msg || JSON.stringify(e)).join(" ; ");
    }
    throw new Error(`Error ${response.status}: ${detail}`);
  }
  return body;
}

async function loadDatasets() {
  const list = el("datasets");
  list.textContent = "Loading...";
  try {
    renderDatasets(await request("/api/datasets"));
  } catch (err) {
    list.textContent = "";
    showMessage(err.message, true);
  }
}

function renderDatasets(datasets) {
  const list = el("datasets");
  list.textContent = "";
  if (datasets.length === 0) {
    const li = document.createElement("li");
    li.textContent = "No dataset yet. Create one to start.";
    list.append(li);
    return;
  }
  for (const d of datasets) {
    const li = document.createElement("li");
    const open = document.createElement("button");
    open.type = "button";
    open.textContent = `${d.name} — ${d.owner} (${d.measurement_count})`;
    open.addEventListener("click", () => selectDataset(d));
    const del = document.createElement("button");
    del.type = "button";
    del.textContent = "Delete";
    del.addEventListener("click", () => deleteDataset(d));
    li.append(open, " ", del);
    list.append(li);
  }
}

async function createDataset(event) {
  event.preventDefault();
  const body = { name: el("name").value };
  if (el("owner").value.trim()) body.owner = el("owner").value;
  if (el("description").value.trim()) body.description = el("description").value;
  try {
    await request("/api/datasets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    event.target.reset();
    showMessage("Dataset created.");
    loadDatasets();
  } catch (err) {
    showMessage(err.message, true);
  }
}

async function deleteDataset(d) {
  if (!confirm(`Delete "${d.name}" and its measurements?`)) return;
  try {
    await request(`/api/datasets/${d.id}`, { method: "DELETE" });
    showMessage("Dataset deleted.");
    if (currentDataset && currentDataset.id === d.id) el("detail").hidden = true;
    loadDatasets();
  } catch (err) {
    showMessage(err.message, true);
  }
}

function selectDataset(d) {
  currentDataset = d;
  el("detail").hidden = false;
  el("detail-title").textContent = d.name;
  el("report").textContent = "";
  loadIngestions(d.id);
  loadStats(d.id);
}

async function loadIngestions(datasetId) {
  const body = el("uploads").querySelector("tbody");
  body.textContent = "";
  let rows;
  try {
    rows = await request(`/api/datasets/${datasetId}/ingestions`);
  } catch (err) {
    showMessage(err.message, true);
    return;
  }
  if (rows.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 6;
    td.textContent = "No upload for this dataset.";
    tr.append(td);
    body.append(tr);
    return;
  }
  for (const r of rows) {
    const tr = document.createElement("tr");
    const cells = [r.filename, r.status, r.rows_accepted ?? "", r.rows_rejected ?? "", r.rows_duplicate ?? ""];
    for (const value of cells) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.append(td);
    }
    const actions = document.createElement("td");
    const report = document.createElement("button");
    report.type = "button";
    report.textContent = "Report";
    report.addEventListener("click", () => showReport(r));
    actions.append(report);
    if (r.status === "failed") {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.textContent = "Retry";
      retry.addEventListener("click", () => retryIngestion(r.id, datasetId));
      actions.append(" ", retry);
    }
    tr.append(actions);
    body.append(tr);
  }
}

async function uploadFile(event) {
  event.preventDefault();
  const file = el("file").files[0];
  if (!file || !currentDataset) return;
  const button = event.target.querySelector("button");
  button.disabled = true;
  try {
    const created = await request(
      `/api/datasets/${currentDataset.id}/ingestions?filename=${encodeURIComponent(file.name)}`,
      { method: "POST", headers: { "Content-Type": "text/csv" }, body: file }
    );
    showMessage(`Upload received (${created.status}).`);
    event.target.reset();
    await loadIngestions(currentDataset.id);
    followIngestion(created.id);
  } catch (err) {
    showMessage(err.message, true);
  } finally {
    button.disabled = false;
  }
}

async function followIngestion(id) {
  for (let i = 0; i < 60; i++) {
    let r;
    try {
      r = await request(`/api/ingestions/${id}`);
    } catch {
      return;
    }
    if (r.status === "succeeded" || r.status === "failed") {
      if (currentDataset) {
        await loadIngestions(currentDataset.id);
        await loadStats(currentDataset.id);
      }
      showMessage(
        `Upload ${r.status} — ${r.rows_accepted ?? 0} accepted, ` +
          `${r.rows_rejected ?? 0} rejected, ${r.rows_duplicate ?? 0} duplicate.`
      );
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
  showMessage("Not processed yet (is the worker running?).");
}

function showReport(r) {
  const report = el("report");
  report.textContent = "";
  const title = document.createElement("h3");
  title.textContent = `${r.filename}: ${r.status}`;
  report.append(title);
  if (r.error_message) {
    const p = document.createElement("p");
    p.textContent = r.error_message;
    report.append(p);
    return;
  }
  const summary = document.createElement("p");
  summary.textContent = `Accepted ${r.rows_accepted}, rejected ${r.rows_rejected}, duplicate ${r.rows_duplicate}.`;
  report.append(summary);
  const ul = document.createElement("ul");
  for (const e of r.errors) {
    const li = document.createElement("li");
    li.textContent = `Line ${e.line}: ${e.reason}`;
    ul.append(li);
  }
  report.append(ul);
  if (r.rows_rejected > r.errors.length) {
    const p = document.createElement("p");
    p.textContent = `... and ${r.rows_rejected - r.errors.length} other rejected lines.`;
    report.append(p);
  }
}

async function retryIngestion(id, datasetId) {
  try {
    await request(`/api/ingestions/${id}/retry`, { method: "POST" });
    showMessage("Retry queued.");
    await loadIngestions(datasetId);
    followIngestion(id);
  } catch (err) {
    showMessage(err.message, true);
  }
}

function toIso(value) {
  return value ? new Date(value).toISOString() : null;
}

async function loadStats(datasetId) {
  const body = el("stats").querySelector("tbody");
  const params = new URLSearchParams();
  const room = el("room").value.trim();
  const from = toIso(el("from").value);
  const to = toIso(el("to").value);
  if (room) params.set("room", room);
  if (from) params.set("from", from);
  if (to) params.set("to", to);
  let data;
  try {
    data = await request(`/api/datasets/${datasetId}/stats?${params.toString()}`);
  } catch (err) {
    showMessage(err.message, true);
    return;
  }
  body.textContent = "";
  if (data.rooms.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 8;
    td.textContent = "No measurement matches this filter.";
    tr.append(td);
    body.append(tr);
    return;
  }
  for (const r of data.rooms) {
    const tr = document.createElement("tr");
    const cells = [
      r.room, r.measurements, r.co2_avg, r.co2_min, r.co2_max,
      r.temperature_avg, r.humidity_avg, r.last_measured_at,
    ];
    for (const value of cells) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.append(td);
    }
    body.append(tr);
  }
}

async function loadVersion() {
  try {
    const v = await request("/api/version");
    el("version").textContent = `API version: ${v.version}`;
  } catch {
    el("version").textContent = "API version: unknown";
  }
}

el("new-dataset").addEventListener("submit", createDataset);
el("upload-form").addEventListener("submit", uploadFile);
el("stats-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (currentDataset) loadStats(currentDataset.id);
});

loadDatasets();
loadVersion();
