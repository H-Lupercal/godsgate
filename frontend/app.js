const API = {
  createRun: "/v1/research/runs",
  listRuns: "/v1/research/runs",
  run: (id) => `/v1/research/runs/${encodeURIComponent(id)}`,
  events: (id) => `/v1/research/runs/${encodeURIComponent(id)}/events`,
  artifacts: (id) => `/v1/research/runs/${encodeURIComponent(id)}/artifacts`,
  download: (id) => `/v1/research/runs/${encodeURIComponent(id)}/download`,
  sources: (id) => `/v1/research/runs/${encodeURIComponent(id)}/sources`,
  claims: (id) => `/v1/research/runs/${encodeURIComponent(id)}/claims`,
  citations: (id) => `/v1/research/runs/${encodeURIComponent(id)}/citations`,
  evidenceGraph: (id) => `/v1/research/runs/${encodeURIComponent(id)}/evidence-graph`,
  contradictions: (id) => `/v1/research/runs/${encodeURIComponent(id)}/contradictions`,
  route: "/v1/tools/route",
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
    await openRun(payload.run_id);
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
  setStatus("running", `Loading run ${runId}...`);
  try {
    const [runRes, eventsRes, sourcesRes, claimsRes, citationsRes, graphRes, contradictionsRes] = await Promise.all([
      fetch(API.run(runId)),
      fetch(API.events(runId)),
      fetch(API.sources(runId)),
      fetch(API.claims(runId)),
      fetch(API.citations(runId)),
      fetch(API.evidenceGraph(runId)),
      fetch(API.contradictions(runId)),
    ]);

    const run = await runRes.json();
    const events = await safeJson(eventsRes);
    const sources = await safeJson(sourcesRes);
    const claims = await safeJson(claimsRes);
    const citations = await safeJson(citationsRes);
    const graph = await safeJson(graphRes);
    const contradictions = await safeJson(contradictionsRes);

    if (!runRes.ok) {
      throw new Error(run.error || "Unable to load run.");
    }
    activeRunId = runId;
    setStatus("completed", `Loaded run ${runId}.`);
    renderRun(
      run,
      events.events || [],
      sources.sources || [],
      claims.claims || [],
      citations.citations || [],
      graph.evidence_graph || { nodes: [], edges: [] },
      contradictions.contradictions || []
    );
  } catch (error) {
    setStatus("failed", error.message || "Unable to load run.");
  }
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

function renderRun(run, events, sources, claims, citations, graph, contradictions) {
  const state = run.state || {};
  const context = state.context || {};
  const artifacts = run.artifacts || {};
  const researchPlan = context.research_plan || {};
  const pipelineDecision = context.pipeline_decision || {};
  const routePlan = context.database_route_plan || [];
  const sectionDrafts = context.section_drafts || [];

  statusTitle.textContent = researchPlan.central_question || state.input_value || "Research Run";
  statusMessage.textContent = pipelineDecision.reason || "Run loaded.";

  resultContent.className = "result-content";
  resultContent.innerHTML = `
    <section class="result-block">
      <h3>Run Dashboard</h3>
      <p><strong>Type:</strong> ${escapeHtml(researchPlan.paper_type || "n/a")}</p>
      <p><strong>Question:</strong> ${escapeHtml(researchPlan.central_question || state.input_value || "")}</p>
      <p><strong>Hypothesis:</strong> ${escapeHtml(researchPlan.hypothesis || "")}</p>
      <p><strong>Pipeline decision:</strong> ${escapeHtml(pipelineDecision.reason || "n/a")}</p>
    </section>
    <section class="result-block">
      <h3>Tool Trace</h3>
      <ul class="artifact-list">
        ${events.slice(0, 8).map((event) => `<li><strong>${escapeHtml(event.event || "event")}</strong> ${escapeHtml(JSON.stringify(event.payload || {}))}</li>`).join("") || "<li>No events recorded.</li>"}
      </ul>
    </section>
    <section class="result-block">
      <h3>Database Results</h3>
      <ul class="artifact-list">
        ${routePlan.map((item) => `<li><strong>${escapeHtml(item.connector_name || "connector")}</strong>: ${escapeHtml(item.reason || "")}</li>`).join("") || "<li>No routed connectors recorded.</li>"}
      </ul>
    </section>
    <section class="result-block">
      <h3>Source Library</h3>
      <p><strong>Sources:</strong> ${sources.length}</p>
      <ul class="artifact-list">
        ${sources.slice(0, 6).map((source) => `<li><strong>${escapeHtml(source.source_id)}</strong>: ${escapeHtml(source.title || "")}</li>`).join("")}
      </ul>
    </section>
    <section class="result-block">
      <h3>Claim Matrix</h3>
      <p><strong>Claims:</strong> ${claims.length}</p>
      <ul class="artifact-list">
        ${claims.slice(0, 6).map((claim) => `<li><strong>${escapeHtml(claim.claim_id)}</strong>: ${escapeHtml(claim.claim || "")}</li>`).join("")}
      </ul>
    </section>
    <section class="result-block">
      <h3>Evidence Graph</h3>
      <p><strong>Nodes:</strong> ${(graph.nodes || []).length} <strong>Edges:</strong> ${(graph.edges || []).length}</p>
      <p><strong>Contradictions:</strong> ${contradictions.length}</p>
    </section>
    <section class="result-block">
      <h3>Manuscript Outline</h3>
      <ul class="artifact-list">
        ${sectionDrafts.map((draft) => `<li>${escapeHtml(draft.section_name || "Section")} (${(draft.citations || []).length} citations)</li>`).join("") || "<li>No section drafts recorded.</li>"}
      </ul>
    </section>
    <section class="result-block">
      <h3>Figures and Tables</h3>
      <ul class="artifact-list">
        ${renderArtifact("Route plan", artifacts.route_plan)}
        ${renderArtifact("Evidence graph", artifacts.evidence_graph)}
        ${renderArtifact("Claims matrix", artifacts.claims)}
      </ul>
    </section>
    <section class="result-block">
      <h3>Validation Report</h3>
      <ul class="artifact-list">
        ${renderArtifact("Validation report", artifacts.validation_report)}
        ${renderArtifact("Paper score", artifacts.paper_score)}
        ${renderArtifact("Unsupported claims", artifacts.unsupported_claims)}
        ${renderArtifact("Citation errors", artifacts.citation_errors)}
        ${renderArtifact("Reproducibility check", artifacts.reproducibility_check)}
      </ul>
    </section>
    <section class="result-block">
      <h3>Artifact Downloads</h3>
      <ul class="artifact-list">
        ${renderArtifact("Markdown paper", artifacts.markdown)}
        ${renderArtifact("HTML paper", artifacts.html)}
        ${renderArtifact("DOCX paper", artifacts.docx)}
        ${renderArtifact("PDF paper", artifacts.pdf)}
        ${renderArtifact("Sources", artifacts.sources)}
        ${renderArtifact("Citations", artifacts.citations)}
        ${renderArtifact("Contradictions", artifacts.contradictions)}
        ${renderArtifact("Debug bundle", artifacts.debug_bundle)}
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

async function safeJson(response) {
  try {
    return await response.json();
  } catch (_error) {
    return {};
  }
}
