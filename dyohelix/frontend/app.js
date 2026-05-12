const API = {
  createRun: "/runs",
  createBatch: "/batches",
  listRuns: "/runs",
  run: (id) => `/runs/${encodeURIComponent(id)}`,
  batch: (id) => `/batches/${encodeURIComponent(id)}`,
  report: (id) => `/runs/${encodeURIComponent(id)}/report`,
};

let activeRunId = null;
let activePoll = null;
let activeReport = null;
let activeBatchPoll = null;
let activeBatchId = null;
let activeTabId = null;
const sampleTabs = [];

const form = document.querySelector("#run-form");
const sampleTabSelect = document.querySelector("#sample-tab-select");
const sampleName = document.querySelector("#sample-name");
const sampleInput = document.querySelector("#sample-input");
const organismHint = document.querySelector("#organism-hint");
const statusChip = document.querySelector("#status-chip");
const statusTitle = document.querySelector("#result-title");
const statusMessage = document.querySelector("#status-message");
const resultContent = document.querySelector("#result-content");
const historyList = document.querySelector("#history-list");
const batchSummary = document.querySelector("#batch-summary");
const addSampleTabButton = document.querySelector("#add-sample-tab");
const deleteSampleTabButton = document.querySelector("#delete-sample-tab");
const submitAllTabsButton = document.querySelector("#submit-all-tabs");
const cancelRunButton = document.querySelector("#cancel-run");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await submitRun();
});

sampleTabSelect.addEventListener("change", () => {
  saveActiveTabFromForm();
  selectTab(sampleTabSelect.value);
});

sampleName.addEventListener("input", () => {
  const tab = activeTab();
  if (!tab) {
    return;
  }
  tab.customName = sampleName.value;
  renderTabs();
});

sampleInput.addEventListener("input", () => {
  const tab = activeTab();
  if (!tab) {
    return;
  }
  tab.input = sampleInput.value;
  if (tab.status === "empty") {
    tab.status = tab.input.trim() ? "draft" : "empty";
  }
  renderTabs();
});

organismHint.addEventListener("input", () => {
  const tab = activeTab();
  if (tab) {
    tab.organismHint = organismHint.value;
  }
});

addSampleTabButton.addEventListener("click", () => {
  saveActiveTabFromForm();
  const tab = createTab();
  selectTab(tab.id);
  sampleInput.focus();
});

deleteSampleTabButton.addEventListener("click", deleteActiveTab);
submitAllTabsButton.addEventListener("click", submitAllTabs);
cancelRunButton.addEventListener("click", cancelActiveRun);
document.querySelector("#refresh-history").addEventListener("click", loadHistory);

document.querySelectorAll("[data-example]").forEach((button) => {
  button.addEventListener("click", () => {
    sampleInput.value = button.dataset.example || "";
    const tab = activeTab();
    if (tab) {
      tab.input = sampleInput.value;
      tab.status = "draft";
      renderTabs();
    }
    sampleInput.focus();
  });
});

createTab({ input: sampleInput.value });
loadHistory();

function createTab(initial = {}) {
  const tab = {
    id: `tab-${Date.now()}-${sampleTabs.length + 1}`,
    customName: initial.customName || "",
    input: initial.input || "",
    organismHint: initial.organismHint || "",
    runId: initial.runId || null,
    batchId: initial.batchId || null,
    status: initial.status || (initial.input ? "draft" : "empty"),
    report: initial.report || null,
    poll: null,
  };
  sampleTabs.push(tab);
  activeTabId = tab.id;
  renderTabs();
  loadTabIntoForm(tab);
  return tab;
}

function activeTab() {
  return sampleTabs.find((tab) => tab.id === activeTabId) || null;
}

function selectTab(tabId) {
  const tab = sampleTabs.find((item) => item.id === tabId) || sampleTabs[0];
  if (!tab) {
    return;
  }
  activeTabId = tab.id;
  activeRunId = tab.runId;
  activeReport = tab.report;
  loadTabIntoForm(tab);
  renderTabs();
  renderActiveTabResult(tab);
}

function saveActiveTabFromForm() {
  const tab = activeTab();
  if (!tab) {
    return;
  }
  tab.customName = sampleName.value;
  tab.input = sampleInput.value;
  tab.organismHint = organismHint.value;
  if (!tab.runId) {
    tab.status = tab.input.trim() ? "draft" : "empty";
  }
}

function loadTabIntoForm(tab) {
  sampleName.value = tab.customName || "";
  sampleInput.value = tab.input || "";
  organismHint.value = tab.organismHint || "";
}

function renderTabs() {
  sampleTabSelect.innerHTML = sampleTabs.map((tab) => {
    const selected = tab.id === activeTabId ? " selected" : "";
    return `<option value="${escapeHtml(tab.id)}" class="${tabClass(tab)}"${selected}>${escapeHtml(tabOptionLabel(tab))}</option>`;
  }).join("");
  const current = activeTab();
  sampleTabSelect.className = `sample-tab-select ${current ? tabClass(current) : "tab-empty"}`;
  deleteSampleTabButton.disabled = sampleTabs.length <= 1 && !activeTab()?.runId && !activeTab()?.input.trim();
  cancelRunButton.disabled = !activeTab()?.runId;
}

function tabOptionLabel(tab) {
  const status = tabStatusLabel(tab.status);
  return `${tabDisplayName(tab)} - ${status}`;
}

function tabDisplayName(tab) {
  if (tab.customName.trim()) {
    return tab.customName.trim();
  }
  const predicted = predictedName(tab.report);
  if (predicted) {
    return predicted;
  }
  const snippet = sequenceSnippet(tab.input);
  return snippet || "Untitled sample";
}

function predictedName(report) {
  return report?.sample_summary?.name || report?.closest_known_match?.name || "";
}

function sequenceSnippet(value) {
  const cleaned = String(value || "")
    .replace(/^>.*$/gm, " ")
    .replace(/[^A-Za-z]/g, "")
    .toUpperCase();
  if (!cleaned) {
    return "";
  }
  return cleaned.length > 18 ? `${cleaned.slice(0, 18)}...` : cleaned;
}

function tabStatusLabel(status) {
  if (status === "draft" || status === "empty") {
    return "not started";
  }
  if (status === "confident_result") {
    return "complete";
  }
  return readableStatus(status);
}

function tabClass(tab) {
  if (tab.status === "confident_result") {
    return "tab-complete";
  }
  if (tab.status === "abstained") {
    return "tab-abstained";
  }
  if (tab.status === "queued") {
    return "tab-queued";
  }
  if (tab.status === "running") {
    return "tab-running";
  }
  return tab.input.trim() ? "tab-empty" : "tab-empty";
}

function renderActiveTabResult(tab) {
  if (tab.report) {
    setStatus(tab.report.status, statusCopy(tab.report.status));
    renderReport(tab.report);
    return;
  }
  if (tab.runId) {
    setStatus(tab.status, statusCopy(tab.status));
    resultContent.className = "result-content empty-state";
    resultContent.innerHTML = `<p>${escapeHtml(statusCopy(tab.status))}</p>`;
    return;
  }
  setStatus(tab.input.trim() ? "idle" : "failed", tab.input.trim() ? "Ready to submit this sample." : "No input for this tab yet.");
  resultContent.className = "result-content empty-state";
  resultContent.innerHTML = `<p>${tab.input.trim() ? "Submit this sample when ready." : "Add an identifier or sequence for this tab."}</p>`;
}

async function submitRun() {
  saveActiveTabFromForm();
  const tab = activeTab();
  const rawInput = sampleInput.value.trim();
  if (!rawInput) {
    setStatus("failed", "Input is required.");
    if (tab) {
      tab.status = "empty";
      renderTabs();
    }
    return;
  }
  if (tab?.runId) {
    setStatus(tab.status, "This tab already has a run. Cancel it before starting a new one.");
    return;
  }

  const payload = {
    input: rawInput,
    organism_hint: organismHint.value.trim() || null,
    options: readOptions(),
  };

  setStatus("queued", "Submitting run...");
  resultContent.className = "result-content empty-state";
  resultContent.innerHTML = "<p>Waiting for the backend to accept the run.</p>";

  try {
    const response = await fetch(API.createRun, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Run submission failed.");
    }
    activeRunId = data.run_id;
    if (tab) {
      tab.runId = data.run_id;
      tab.status = data.status || "queued";
      tab.report = null;
      renderTabs();
    }
    setStatus(data.status, "Run queued. Polling for status.");
    pollRun(activeRunId, tab?.id);
    loadHistory();
  } catch (error) {
    setStatus("failed", error.message);
    if (tab) {
      tab.status = "failed";
      renderTabs();
    }
    resultContent.innerHTML = `<p>${escapeHtml(error.message)}</p>`;
  }
}

async function submitAllTabs() {
  saveActiveTabFromForm();
  const tabsToStart = sampleTabs.filter((tab) => !tab.runId && tab.input.trim());
  if (!tabsToStart.length) {
    setStatus("idle", "No unstarted tabs with input to submit.");
    return;
  }
  const payload = {
    inputs: tabsToStart.map((tab) => ({
      input: tab.input.trim(),
      organism_hint: tab.organismHint.trim() || null,
      metadata: { tab_id: tab.id, label: tab.customName.trim() || null },
    })),
    options: readOptions(),
  };
  setStatus("queued", `Submitting ${tabsToStart.length} sample${tabsToStart.length === 1 ? "" : "s"}...`);
  try {
    const response = await fetch(API.createBatch, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Batch submission failed.");
    }
    activeBatchId = data.batch_id;
    tabsToStart.forEach((tab) => {
      tab.batchId = activeBatchId;
      tab.status = "queued";
    });
    renderTabs();
    pollBatch(activeBatchId);
  } catch (error) {
    setStatus("failed", error.message);
    resultContent.className = "result-content empty-state";
    resultContent.innerHTML = `<p>${escapeHtml(error.message)}</p>`;
  }
}

function readOptions() {
  const options = {
    max_iterations: readInt("#max-iterations", 5),
    confidence_threshold: readFloat("#confidence-threshold", 0.8),
  };
  addOptionalFloat(options, "family_threshold", "#family-threshold");
  addOptionalFloat(options, "mechanistic_threshold", "#mechanistic-threshold");
  addOptionalFloat(options, "organism_role_threshold", "#organism-role-threshold");
  return options;
}

function readInt(selector, fallback) {
  const value = Number.parseInt(document.querySelector(selector).value, 10);
  return Number.isFinite(value) ? value : fallback;
}

function readFloat(selector, fallback) {
  const value = Number.parseFloat(document.querySelector(selector).value);
  return Number.isFinite(value) ? value : fallback;
}

function addOptionalFloat(target, key, selector) {
  const raw = document.querySelector(selector).value;
  if (raw === "") {
    return;
  }
  const value = Number.parseFloat(raw);
  if (Number.isFinite(value)) {
    target[key] = value;
  }
}

async function pollRun(runId, tabId = null) {
  const tab = tabId ? sampleTabs.find((item) => item.id === tabId) || null : null;
  if (tab?.poll) {
    clearTimeout(tab.poll);
  } else if (!tab) {
    clearTimeout(activePoll);
  }
  try {
    const response = await fetch(API.run(runId));
    const item = await response.json();
    if (!response.ok) {
      throw new Error(item.error || "Could not fetch run.");
    }
    if (tab) {
      tab.status = item.status || tab.status;
      tab.report = item.report || tab.report;
      if (item.report) {
        tab.customName = tab.customName || predictedName(item.report);
        if (tab.id === activeTabId && sampleName.value.trim() === "") {
          sampleName.value = tab.customName;
        }
      }
      renderTabs();
    }
    if (!tab || tab.id === activeTabId) {
      renderRunState(item);
    }
    if (item.status === "queued" || item.status === "running") {
      const nextPoll = setTimeout(() => pollRun(runId, tabId), 1600);
      if (tab) {
        tab.poll = nextPoll;
      } else {
        activePoll = nextPoll;
      }
    } else {
      if (tab) {
        tab.poll = null;
      }
      loadHistory();
    }
  } catch (error) {
    if (tab) {
      tab.status = "failed";
      renderTabs();
    }
    if (!tab || tab.id === activeTabId) {
      setStatus("failed", error.message);
    }
  }
}

async function pollBatch(batchId) {
  clearTimeout(activeBatchPoll);
  try {
    const response = await fetch(API.batch(batchId));
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not fetch batch.");
    }
    renderBatchSummary(data);
    (data.runs || []).forEach((run) => {
      const tab = sampleTabs.find((item) => item.id === run.metadata?.tab_id);
      if (!tab) {
        return;
      }
      tab.runId = run.run_id;
      tab.status = run.status || tab.status;
      if (run.run_id && (run.status === "queued" || run.status === "running")) {
        pollRun(run.run_id, tab.id);
      }
      if (run.run_id && !tab.report && !["queued", "running"].includes(run.status)) {
        fetchRunOnce(run.run_id, tab.id);
      }
    });
    renderTabs();
    if (["queued", "running"].includes(data.status)) {
      activeBatchPoll = setTimeout(() => pollBatch(batchId), 1800);
    } else {
      activeBatchPoll = null;
      loadHistory();
    }
  } catch (error) {
    batchSummary.textContent = error.message;
  }
}

async function fetchRunOnce(runId, tabId) {
  try {
    const response = await fetch(API.run(runId));
    const item = await response.json();
    if (!response.ok) {
      throw new Error(item.error || "Could not fetch run.");
    }
    const tab = sampleTabs.find((candidate) => candidate.id === tabId);
    if (tab) {
      tab.status = item.status || tab.status;
      tab.report = item.report || tab.report;
      tab.customName = tab.customName || predictedName(item.report);
      if (tab.id === activeTabId && sampleName.value.trim() === "") {
        sampleName.value = tab.customName;
      }
      renderTabs();
      if (tab.id === activeTabId) {
        renderRunState(item);
      }
    }
  } catch (error) {
    if (tabId === activeTabId) {
      setStatus("failed", error.message);
    }
  }
}

function renderBatchSummary(batch) {
  activeBatchId = batch.batch_id;
  batchSummary.textContent = [
    `Batch ${batch.status}`,
    `${batch.total_runs || 0} total`,
    `${batch.accepted_count || 0} accepted`,
    `${batch.abstained_count || 0} abstained`,
    `${batch.failed_count || 0} failed`,
    `${batch.timeout_count || 0} timed out`,
  ].join(" - ");
}

async function loadHistory() {
  try {
    const response = await fetch(API.listRuns);
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "History unavailable.");
    }
    renderHistory(data.runs || []);
  } catch (error) {
    historyList.innerHTML = `<p class="history-meta">${escapeHtml(error.message)}</p>`;
  }
}

async function deleteRun(runId) {
  try {
    const response = await fetch(API.run(runId), { method: "DELETE" });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not delete run.");
    }
    if (activeRunId === runId) {
      clearTimeout(activePoll);
      activeRunId = null;
      activeReport = null;
      setStatus("idle", "Run deleted.");
      resultContent.className = "result-content empty-state";
      resultContent.innerHTML = "<p>Select a run or submit a new sequence.</p>";
    }
    sampleTabs.forEach((tab) => {
      if (tab.runId === runId) {
        if (tab.poll) {
          clearTimeout(tab.poll);
        }
        tab.runId = null;
        tab.report = null;
        tab.status = tab.input.trim() ? "draft" : "empty";
      }
    });
    renderTabs();
    await loadHistory();
  } catch (error) {
    setStatus(activeReport?.status || "failed", error.message);
  }
}

async function cancelActiveRun() {
  saveActiveTabFromForm();
  const tab = activeTab();
  if (!tab?.runId) {
    setStatus("idle", "No run is attached to this tab.");
    return;
  }
  const runId = tab.runId;
  if (tab.poll) {
    clearTimeout(tab.poll);
    tab.poll = null;
  }
  await deleteRun(runId);
  if (tab.id === activeTabId) {
    setStatus("idle", "Run cancelled and deleted.");
    resultContent.className = "result-content empty-state";
    resultContent.innerHTML = "<p>This tab is ready for a new run.</p>";
  }
}

async function deleteActiveTab() {
  saveActiveTabFromForm();
  const tab = activeTab();
  if (!tab) {
    return;
  }
  if (tab.runId) {
    await deleteRun(tab.runId);
  }
  if (tab.poll) {
    clearTimeout(tab.poll);
  }
  const index = sampleTabs.findIndex((item) => item.id === tab.id);
  sampleTabs.splice(index, 1);
  if (!sampleTabs.length) {
    createTab();
    return;
  }
  const next = sampleTabs[Math.max(0, index - 1)] || sampleTabs[0];
  selectTab(next.id);
}

function renderRunState(item) {
  setStatus(item.status, statusCopy(item.status));
  const tab = activeTab();
  if (tab && tab.runId === item.run_id) {
    tab.status = item.status || tab.status;
    tab.report = item.report || tab.report;
    if (item.report) {
      tab.customName = tab.customName || predictedName(item.report);
      if (sampleName.value.trim() === "") {
        sampleName.value = tab.customName;
      }
    }
    renderTabs();
  }
  if (!item.report) {
    resultContent.className = "result-content empty-state";
    resultContent.innerHTML = `<p>${escapeHtml(statusCopy(item.status))}</p>`;
    return;
  }
  activeReport = item.report;
  renderReport(item.report);
}

function renderReport(report) {
  const mechanistic = bestHypothesis(report, "mechanistic_function");
  const family = bestHypothesis(report, "family");
  const role = bestHypothesis(report, "organism_role");
  const reason = report.acceptance_reason || report.abstention_reason || "No final reason was provided.";

  resultContent.className = "result-content";
  resultContent.innerHTML = `
    ${sampleSummary(report)}
    ${closestMatch(report.closest_known_match)}
    ${reasonPanel(report.status, reason)}
    ${confidencePanel(report.confidence_by_kind || {})}
    ${hypothesisCard(mechanistic, "primary", "Mechanistic Function", "No mechanistic hypothesis met the current evidence standard.")}
    <div class="secondary-grid">
      ${hypothesisCard(family, "secondary", "Family / Similarity", "No family hypothesis available.")}
      ${hypothesisCard(role, "secondary", "Organism Role", "No organism-role hypothesis available.")}
    </div>
    ${otherHypotheses(report, [mechanistic, family, role])}
    ${listSection("Limitations", report.limitations)}
    ${listSection("Next Evidence", report.next_recommended_evidence)}
    ${exportPanel(report)}
    ${debugPanel(report)}
  `;

  resultContent.querySelector("[data-copy=json]").addEventListener("click", () => copyText(JSON.stringify(report, null, 2)));
  resultContent.querySelector("[data-download=json]").addEventListener("click", () => downloadText("protein-function-report.json", JSON.stringify(report, null, 2), "application/json"));
  resultContent.querySelector("[data-copy=markdown]").addEventListener("click", () => copyText(markdownReport(report)));
  resultContent.querySelector("[data-download=markdown]").addEventListener("click", () => downloadText("protein-function-report.md", markdownReport(report), "text/markdown"));
}

function sampleSummary(report) {
  const sample = report.sample_summary || {};
  return `
    <section>
      <h3>Sample Summary</h3>
      <div class="summary-grid">
        ${summaryItem("Input", sample.input_mode)}
        ${summaryItem("Resolved type", sample.resolved_type)}
        ${summaryItem("Sequence", sample.sequence_type)}
        ${summaryItem("Coding", sample.coding_status)}
        ${summaryItem("Organism", sample.organism || "unknown")}
        ${summaryItem("Partial", String(Boolean(sample.is_partial)))}
        ${summaryItem("Name", sample.name || "not assigned")}
      </div>
    </section>
  `;
}

function summaryItem(label, value) {
  return `<div class="summary-item"><span>${escapeHtml(label)}</span><strong>${escapeHtml(String(value ?? "unknown"))}</strong></div>`;
}

function closestMatch(match) {
  if (!match) {
    return "";
  }
  const id = visibleExternalId(match.id);
  const idText = id ? ` (${escapeHtml(id)})` : "";
  return `
    <section class="list-section">
      <h3>Closest Known Match</h3>
      <p><strong>${escapeHtml(match.name || "Unknown")}${idText}</strong></p>
      <p>${escapeHtml(match.summary || "No summary available.")}</p>
    </section>
  `;
}

function reasonPanel(status, reason) {
  const extra = status === "abstained" ? " abstained" : "";
  return `
    <section class="reason-panel${extra}">
      <span class="meta-label">${status === "confident_result" ? "Acceptance reason" : "Run interpretation"}</span>
      <strong>${escapeHtml(reason)}</strong>
    </section>
  `;
}

function confidencePanel(confidence) {
  return `
    <section>
      <h3>Confidence by Kind</h3>
      <div class="confidence-grid">
        ${confidenceBar("Mechanistic", confidence.mechanistic_function || 0)}
        ${confidenceBar("Family", confidence.family || 0)}
        ${confidenceBar("Organism role", confidence.organism_role || 0)}
      </div>
    </section>
  `;
}

function confidenceBar(label, value) {
  const percentage = Math.round(clamp(value, 0, 1) * 100);
  const band = value >= 0.8 ? "high" : value >= 0.5 ? "medium" : "low";
  return `
    <div class="confidence-row">
      <span class="meta-label">${escapeHtml(label)}</span>
      <strong>${percentage}%</strong>
      <div class="confidence-track"><div class="confidence-fill ${band}" style="width:${percentage}%"></div></div>
    </div>
  `;
}

function hypothesisCard(hypothesis, tone, title, emptyText) {
  if (!hypothesis) {
    return `
      <section class="hypothesis-card ${tone} low">
        <span class="kind-pill">${escapeHtml(title)}</span>
        <h3>No supported hypothesis</h3>
        <p>${escapeHtml(emptyText)}</p>
      </section>
    `;
  }
  const low = hypothesis.confidence < 0.5 ? " low" : "";
  const contradictory = hypothesis.contradicting_evidence_ids?.length ? " contradictory" : "";
  const evidenceCount = hypothesis.supporting_evidence_ids?.length || 0;
  const contradictionCount = hypothesis.contradicting_evidence_ids?.length || 0;
  return `
    <section class="hypothesis-card ${tone}${low}${contradictory}">
      <div class="card-topline">
        <span class="kind-pill">${escapeHtml(title)}</span>
        <span class="confidence-badge">${Math.round((hypothesis.confidence || 0) * 100)}%</span>
      </div>
      <h3>${escapeHtml(hypothesis.label)}</h3>
      <p>${escapeHtml(hypothesis.description || "No description provided.")}</p>
      <div class="hypothesis-meta">
        <span>${escapeHtml(hypothesis.confidence_band || "low")} confidence</span>
        <span>${evidenceCount} supporting evidence item${evidenceCount === 1 ? "" : "s"}</span>
        ${contradictionCount ? `<span>${contradictionCount} contradiction${contradictionCount === 1 ? "" : "s"}</span>` : ""}
      </div>
    </section>
  `;
}

function otherHypotheses(report, shown) {
  const shownIds = new Set(shown.filter(Boolean).map((hypothesis) => hypothesis.hypothesis_id));
  const others = presentationOrder(report.hypotheses || []).filter((hypothesis) => !shownIds.has(hypothesis.hypothesis_id));
  if (!others.length) {
    return "";
  }
  return `
    <section>
      <h3>Other Hypotheses</h3>
      <div class="secondary-grid">
        ${others.map((hypothesis) => hypothesisCard(hypothesis, "secondary", hypothesis.kind.replaceAll("_", " "), "")).join("")}
      </div>
    </section>
  `;
}

function listSection(title, items) {
  const values = Array.isArray(items) ? items.filter(Boolean) : [];
  return `
    <section class="list-section">
      <h3>${escapeHtml(title)}</h3>
      ${values.length ? `<ul>${values.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>` : "<p>None reported.</p>"}
    </section>
  `;
}

function exportPanel(report) {
  return `
    <section>
      <h3>Copy / Export</h3>
      <div class="export-row">
        <button type="button" class="copy-action" data-copy="json">Copy JSON</button>
        <button type="button" class="copy-action" data-download="json">Download JSON</button>
        <button type="button" class="copy-action" data-copy="markdown">Copy Markdown</button>
        <button type="button" class="copy-action" data-download="markdown">Download Markdown</button>
      </div>
    </section>
  `;
}

function debugPanel(report) {
  return `
    <details class="debug-panel">
      <summary>Developer trace and raw JSON</summary>
      <h3>Trace</h3>
      <pre>${escapeHtml(JSON.stringify(report.trace || [], null, 2))}</pre>
      <h3>Raw report</h3>
      <pre>${escapeHtml(JSON.stringify(report, null, 2))}</pre>
    </details>
  `;
}

function renderHistory(runs) {
  if (!runs.length) {
    historyList.innerHTML = `<p class="history-meta">No runs yet.</p>`;
    return;
  }
  historyList.innerHTML = runs.map((run) => {
    const sampleName = run.sample_summary?.name || run.closest_known_match?.name || "Run";
    const status = run.status || "unknown";
    const mech = run.confidence_by_kind?.mechanistic_function;
    const confidence = Number.isFinite(mech) ? `mechanistic ${Math.round(mech * 100)}%` : "pending";
    return `
      <div class="history-item" data-run-id="${escapeHtml(run.run_id)}">
        <button type="button" class="history-open" data-open-run="${escapeHtml(run.run_id)}">
          <span class="history-title">${escapeHtml(sampleName)}</span>
          <span class="history-meta">${escapeHtml(status)} - ${escapeHtml(confidence)}</span>
        </button>
        <button type="button" class="history-delete" data-delete-run="${escapeHtml(run.run_id)}" aria-label="Delete run ${escapeHtml(sampleName)}">Delete</button>
      </div>
    `;
  }).join("");
  historyList.querySelectorAll("[data-open-run]").forEach((button) => {
    button.addEventListener("click", () => {
      activeRunId = button.dataset.openRun;
      pollRun(activeRunId);
    });
  });
  historyList.querySelectorAll("[data-delete-run]").forEach((button) => {
    button.addEventListener("click", () => {
      deleteRun(button.dataset.deleteRun);
    });
  });
}

function bestHypothesis(report, kind) {
  const id = report.best_hypothesis_by_kind?.[kind];
  return (report.hypotheses || []).find((hypothesis) => hypothesis.hypothesis_id === id)
    || presentationOrder(report.hypotheses || []).find((hypothesis) => hypothesis.kind === kind)
    || null;
}

function presentationOrder(hypotheses) {
  const priority = {
    mechanistic_function: 0,
    family: 1,
    organism_role: 2,
  };
  return [...hypotheses].sort((a, b) => {
    const priorityDelta = (priority[a.kind] ?? 9) - (priority[b.kind] ?? 9);
    if (priorityDelta !== 0) {
      return priorityDelta;
    }
    return (b.confidence || 0) - (a.confidence || 0);
  });
}

function setStatus(status, message) {
  statusTitle.textContent = readableStatus(status);
  statusChip.textContent = status || "idle";
  statusChip.className = `status-chip status-${status || "idle"}`;
  statusMessage.textContent = message || "";
}

function statusCopy(status) {
  if (status === "queued") {
    return "Run queued. Waiting for execution.";
  }
  if (status === "running") {
    return "Run running. Gathering evidence and scoring hypotheses.";
  }
  if (status === "confident_result") {
    return "Mechanistic inference met the acceptance threshold.";
  }
  if (status === "abstained") {
    return "The agent abstained because function evidence was insufficient.";
  }
  if (status === "failed") {
    return "The run failed. Check the debug trace for details.";
  }
  return "Ready.";
}

function readableStatus(status) {
  return (status || "ready").replaceAll("_", " ");
}

function markdownReport(report) {
  const mechanistic = bestHypothesis(report, "mechanistic_function");
  const family = bestHypothesis(report, "family");
  const role = bestHypothesis(report, "organism_role");
  const confidence = report.confidence_by_kind || {};
  return [
    "# Protein Function Inference Report",
    "",
    `Status: ${report.status}`,
    `Reason: ${report.acceptance_reason || report.abstention_reason || "not provided"}`,
    "",
    "## Mechanistic Function",
    hypothesisMarkdown(mechanistic),
    "",
    "## Family / Similarity",
    hypothesisMarkdown(family),
    "",
    "## Organism Role",
    hypothesisMarkdown(role),
    "",
    "## Confidence",
    `- Mechanistic: ${formatConfidence(confidence.mechanistic_function)}`,
    `- Family: ${formatConfidence(confidence.family)}`,
    `- Organism role: ${formatConfidence(confidence.organism_role)}`,
    "",
    "## Closest Known Match",
    report.closest_known_match
      ? `- ${report.closest_known_match.name || "unknown"}${visibleExternalId(report.closest_known_match.id) ? ` (${visibleExternalId(report.closest_known_match.id)})` : ""}: ${report.closest_known_match.summary || ""}`
      : "- none",
    "",
    "## Limitations",
    markdownList(report.limitations),
    "",
    "## Next Evidence",
    markdownList(report.next_recommended_evidence),
  ].join("\n");
}

function hypothesisMarkdown(hypothesis) {
  if (!hypothesis) {
    return "No supported hypothesis.";
  }
  const contradiction = hypothesis.contradicting_evidence_ids?.length
    ? `\n- Contradictions: ${hypothesis.contradicting_evidence_ids.length}`
    : "";
  return `- ${hypothesis.label}\n- Confidence: ${formatConfidence(hypothesis.confidence)}\n- ${hypothesis.description}${contradiction}`;
}

function markdownList(items) {
  const values = Array.isArray(items) ? items.filter(Boolean) : [];
  return values.length ? values.map((item) => `- ${item}`).join("\n") : "- none";
}

function formatConfidence(value) {
  return `${Math.round((value || 0) * 100)}%`;
}

function visibleExternalId(value) {
  if (!value || isInternalId(value)) {
    return "";
  }
  return value;
}

function isInternalId(value) {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(String(value));
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    setStatus(activeReport?.status || "idle", "Copied to clipboard.");
  } catch (error) {
    setStatus(activeReport?.status || "idle", "Clipboard copy was blocked by the browser. Use download instead.");
  }
}

function downloadText(filename, text, type) {
  const blob = new Blob([text], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, Number(value) || 0));
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
