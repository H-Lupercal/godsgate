const API = {
  createRun: "/v1/research/runs",
  listRuns: "/v1/research/runs",
  run: (id) => `/v1/research/runs/${encodeURIComponent(id)}`,
  events: (id) => `/v1/research/runs/${encodeURIComponent(id)}/events`,
  artifacts: (id) => `/v1/research/runs/${encodeURIComponent(id)}/artifacts`,
  download: (id) => `/v1/research/runs/${encodeURIComponent(id)}/download`,
};

let activeRunId = null;
const form = document.querySelector("#run-form");
const sampleName = document.querySelector("#sample-name");
const sampleInput = document.querySelector("#sample-input");
const organismHint = document.querySelector("#organism-hint");
const targetLength = document.querySelector("#target-length");
const citationStyle = document.querySelector("#citation-style");
const statusChip = document.querySelector("#status-chip");
const statusTitle = document.querySelector("#result-title");
const statusMessage = document.querySelector("#status-message");
const resultContent = document.querySelector("#result-content");
const historyList = document.querySelector("#history-list");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await submitRun();
});

document.querySelector("#refresh-history").addEventListener("click", loadHistory);

document.querySelectorAll("[data-example]").forEach((button) => {
  button.addEventListener("click", () => {
    sampleInput.value = button.dataset.example || "";
    sampleInput.focus();
  });
});

loadHistory();

async function submitRun() {
  const topic = sampleInput.value.trim();
  if (!topic) {
    setStatus("failed", "Topic is required.");
    return;
  }
  setStatus("running", "Creating Godsgate research-paper run...");
  try {
    const response = await fetch(API.createRun, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        topic,
        name: sampleName.value.trim() || null,
        organism_hint: organismHint.value.trim() || null,
        target_length: targetLength.value,
        citation_style: citationStyle.value,
        online_first: true,
        include_supplement: true,
      }),
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "Run creation failed.");
    }
    activeRunId = payload.run_id;
    setStatus("completed", `Run ${payload.run_id} completed.`);
    renderRun(payload.run || payload.result);
    await loadHistory();
  } catch (error) {
    setStatus("failed", error.message || "Run creation failed.");
  }
}

async function loadHistory() {
  const response = await fetch(API.listRuns);
  const payload = await response.json();
  const runs = payload.runs || [];
  historyList.innerHTML = runs.length
    ? runs.map(renderHistoryItem).join("")
    : "<p>No research runs yet.</p>";
  historyList.querySelectorAll("[data-run-id]").forEach((button) => {
    button.addEventListener("click", () => openRun(button.dataset.runId));
  });
}

async function openRun(runId) {
  const response = await fetch(API.run(runId));
  const payload = await response.json();
  if (!response.ok) {
    setStatus("failed", payload.error || "Unable to load run.");
    return;
  }
  activeRunId = runId;
  setStatus("completed", `Loaded run ${runId}.`);
  renderRun(payload);
}

function renderHistoryItem(run) {
  const title = escapeHtml(run.input_value || run.run_id);
  const type = escapeHtml(run.paper_type || "research_paper");
  return `
    <button class="history-item" data-run-id="${escapeHtml(run.run_id)}">
      <strong>${title}</strong>
      <span>${type}</span>
      <span>${run.has_paper ? "paper ready" : "incomplete"}</span>
    </button>
  `;
}

function renderRun(run) {
  const state = run.state || {};
  const context = state.context || {};
  const artifacts = run.artifacts || {};
  const researchPlan = context.research_plan || {};
  const pipelineDecision = context.pipeline_decision || {};
  const claims = context.claims || [];
  const sources = context.sources || [];

  statusTitle.textContent = researchPlan.central_question || state.input_value || "Research Run";
  statusMessage.textContent = pipelineDecision.reason || "Run loaded.";

  resultContent.className = "result-content";
  resultContent.innerHTML = `
    <section class="result-block">
      <h3>Research Plan</h3>
      <p><strong>Type:</strong> ${escapeHtml(researchPlan.paper_type || "n/a")}</p>
      <p><strong>Question:</strong> ${escapeHtml(researchPlan.central_question || state.input_value || "")}</p>
      <p><strong>Hypothesis:</strong> ${escapeHtml(researchPlan.hypothesis || "")}</p>
    </section>
    <section class="result-block">
      <h3>Evidence</h3>
      <p><strong>Sources:</strong> ${sources.length}</p>
      <p><strong>Claims:</strong> ${claims.length}</p>
      <p><strong>Pipeline decision:</strong> ${escapeHtml(pipelineDecision.reason || "n/a")}</p>
    </section>
    <section class="result-block">
      <h3>Artifacts</h3>
      <ul class="artifact-list">
        ${renderArtifact("Markdown paper", artifacts.markdown)}
        ${renderArtifact("HTML paper", artifacts.html)}
        ${renderArtifact("Validation report", artifacts.validation_report)}
        ${renderArtifact("Claims matrix", artifacts.claims)}
        ${renderArtifact("Sources", artifacts.sources)}
        ${activeRunId ? `<li><a href="${API.download(activeRunId)}">Download bundle</a></li>` : ""}
      </ul>
    </section>
  `;
}

function renderArtifact(label, path) {
  if (!path) {
    return `<li>${escapeHtml(label)}: not available</li>`;
  }
  return `<li>${escapeHtml(label)}: <code>${escapeHtml(path)}</code></li>`;
}

function setStatus(status, message) {
  statusChip.textContent = status;
  statusChip.className = `status-chip status-${status}`;
  statusMessage.textContent = message;
}

function escapeHtml(value) {
  return String(value || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
