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
  setupProviders: "/v1/setup/providers",
  setupBegin: (id) => `/v1/setup/providers/${encodeURIComponent(id)}/begin`,
  setupCredential: (id) => `/v1/setup/providers/${encodeURIComponent(id)}/credential`,
};

let activeRunId = null;
let providerSetupToken = "";
let providerCatalog = [];
const openedProviderPages = new Set();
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
const providerDialog = document.querySelector("#provider-setup-dialog");
const providerList = document.querySelector("#provider-list");
const providerSetupStatus = document.querySelector("#provider-setup-status");
const providerConsent = document.querySelector("#provider-setup-consent");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await submitRun();
});

document.querySelector("#refresh-history").addEventListener("click", loadHistory);
document.querySelector("#open-provider-setup").addEventListener("click", async () => {
  await loadProviderSetup(true);
});
document.querySelector("#close-provider-setup").addEventListener("click", () => providerDialog.close());
document.querySelector("#continue-provider-setup").addEventListener("click", continueProviderSetup);
document.querySelectorAll("[data-example]").forEach((button) => {
  button.addEventListener("click", () => {
    sampleInput.value = button.dataset.example || "";
    sampleInput.focus();
  });
});

loadHistory();
loadProviderSetup();

async function loadProviderSetup(forceOpen = false) {
  try {
    const response = await fetch(API.setupProviders);
    const payload = await response.json();
    if (!response.ok) {
      if (response.status === 403) {
        document.querySelector("#open-provider-setup").hidden = true;
        return;
      }
      throw new Error(payload.error || "Provider setup could not be loaded.");
    }
    providerSetupToken = payload.setup_token || "";
    providerCatalog = payload.providers || [];
    renderProviderSetup();
    if ((forceOpen || payload.needs_onboarding) && !providerDialog.open) {
      providerDialog.showModal();
    }
  } catch (error) {
    providerSetupStatus.textContent = error.message || "Provider setup could not be loaded.";
  }
}

function renderProviderSetup() {
  providerList.innerHTML = providerCatalog.map((provider) => `
    <article class="provider-card ${provider.configured ? "provider-configured" : ""}" data-provider-card="${escapeHtml(provider.id)}">
      <div class="provider-card-heading">
        <label class="provider-select">
          <input type="checkbox" data-provider-select="${escapeHtml(provider.id)}" ${provider.configured ? "disabled" : ""}>
          <span><strong>${escapeHtml(provider.name)}</strong>${provider.optional ? " <small>optional</small>" : ""}</span>
        </label>
        <span class="provider-state">${provider.configured ? "Connected" : provider.setup_mode === "automatic" ? "Automatic setup" : "API key required"}</span>
      </div>
      <p>${escapeHtml(provider.description)}</p>
      <ul class="capability-list">${(provider.capabilities || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
      ${provider.configured ? "" : provider.setup_mode === "manual" ? `
        <div class="manual-provider-controls" data-manual-controls="${escapeHtml(provider.id)}" hidden>
          <button type="button" class="secondary-action" data-open-provider="${escapeHtml(provider.id)}">Open official API-key page</button>
          <label>API key
            <input type="password" autocomplete="off" spellcheck="false" data-provider-credential="${escapeHtml(provider.id)}" placeholder="Paste key, then press Enter">
          </label>
          <button type="button" class="primary-action compact-action" data-save-provider="${escapeHtml(provider.id)}">Save key</button>
        </div>` : `
        <button type="button" class="secondary-action" data-auto-provider="${escapeHtml(provider.id)}">Set up automatically</button>
      `}
    </article>
  `).join("");

  providerList.querySelectorAll("[data-provider-select]").forEach((input) => {
    input.addEventListener("change", () => {
      const provider = providerById(input.dataset.providerSelect);
      if (input.checked && provider?.setup_mode === "manual") {
        revealManualProvider(provider, true);
      }
    });
  });
  providerList.querySelectorAll("[data-open-provider]").forEach((button) => {
    button.addEventListener("click", () => {
      const provider = providerById(button.dataset.openProvider);
      if (provider) revealManualProvider(provider, true, true);
    });
  });
  providerList.querySelectorAll("[data-provider-credential]").forEach((input) => {
    input.addEventListener("keydown", async (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        await saveProviderCredential(input.dataset.providerCredential);
      }
    });
  });
  providerList.querySelectorAll("[data-save-provider]").forEach((button) => {
    button.addEventListener("click", () => saveProviderCredential(button.dataset.saveProvider));
  });
  providerList.querySelectorAll("[data-auto-provider]").forEach((button) => {
    button.addEventListener("click", () => runAutomaticProvider(button.dataset.autoProvider));
  });
}

function providerById(providerId) {
  return providerCatalog.find((provider) => provider.id === providerId);
}

function revealManualProvider(provider, openPage, forceOpen = false) {
  const controls = providerList.querySelector(`[data-manual-controls="${provider.id}"]`);
  if (controls) controls.hidden = false;
  if (openPage && (forceOpen || !openedProviderPages.has(provider.id))) {
    window.open(provider.acquisition_url, "_blank", "noopener,noreferrer");
    openedProviderPages.add(provider.id);
  }
  const input = providerList.querySelector(`[data-provider-credential="${provider.id}"]`);
  if (input) input.focus();
}

async function saveProviderCredential(providerId) {
  const provider = providerById(providerId);
  const input = providerList.querySelector(`[data-provider-credential="${providerId}"]`);
  const credential = input?.value.trim() || "";
  if (!credential) {
    providerSetupStatus.textContent = "Paste the API key before continuing.";
    input?.focus();
    return;
  }
  if (provider?.post_credential_setup && !providerConsent.checked) {
    providerSetupStatus.textContent = "Approve setup so Godsgate can install this provider's pinned hosted client.";
    return;
  }
  providerSetupStatus.textContent = `Saving ${providerById(providerId)?.name || "provider"} credential locally...`;
  try {
    const result = await setupRequest(API.setupCredential(providerId), {
      credential,
      approved: providerConsent.checked,
    });
    input.value = "";
    providerSetupStatus.textContent = result.next || "Credential saved. Continuing setup...";
    await loadProviderSetup(true);
  } catch (error) {
    input.value = "";
    providerSetupStatus.textContent = error.message || "Credential could not be saved.";
  }
}

async function runAutomaticProvider(providerId) {
  if (!providerConsent.checked) {
    providerSetupStatus.textContent = "Approve the setup actions before continuing.";
    return;
  }
  const name = providerById(providerId)?.name || providerId;
  providerSetupStatus.textContent = `Setting up ${name}. Follow any browser sign-in prompt that opens...`;
  try {
    const result = await setupRequest(API.setupBegin(providerId), { approved: true });
    providerSetupStatus.textContent = result.next || `${name} setup completed.`;
    await loadProviderSetup(true);
  } catch (error) {
    providerSetupStatus.textContent = error.message || `${name} setup failed.`;
  }
}

async function continueProviderSetup() {
  const selected = [...providerList.querySelectorAll("[data-provider-select]:checked")]
    .map((input) => providerById(input.dataset.providerSelect))
    .filter(Boolean);
  if (!selected.length) {
    providerDialog.close();
    return;
  }
  const automatic = selected.filter((provider) => provider.setup_mode === "automatic");
  if (automatic.length && !providerConsent.checked) {
    providerSetupStatus.textContent = "Approve the setup actions before continuing.";
    return;
  }
  const manual = selected.filter((provider) => provider.setup_mode === "manual");
  for (const provider of automatic) {
    await runAutomaticProvider(provider.id);
  }
  if (manual.length) {
    manual.forEach((provider) => revealManualProvider(provider, true));
    providerSetupStatus.textContent = "Paste each key in its masked box and press Enter. Then Continue.";
    return;
  }
  providerDialog.close();
}

async function setupRequest(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "X-Godsgate-Setup-Token": providerSetupToken,
    },
    body: JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Provider setup failed.");
  return payload;
}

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
