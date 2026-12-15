# Fieldkit | Biology toolbox

[Download the desktop app](https://github.com/H-Lupercal/godsgate/releases/latest) · [Browse the source inventory](docs/biology-tools.md) · [CSV](docs/biology-tools.csv)

Fieldkit is a local desktop library for biology and bioinformatics. Search 244 entries by provider, task, field, or tool name. **Run here** lists the 11 integrated tools. The other 233 open a third-party site or installation guide. No Fieldkit account, central backend, or telemetry.

![Fieldkit desktop showing the library and the local leaf classifier](docs/fieldkit.png)

## Start a local project

Choose **Projects → Try a sample table → Plot** to make a chart without an account. The sample is fictional. Choose **Workflow → Run workflow** on the same table to deduplicate sites and validate coordinates. Inspect each node before saving a CSV. No hosted Fieldkit account is needed.

| Workspace | Guide |
| --- | --- |
| Data | [File viewer](desktop/viewers.md), [Charts](desktop/charts.md), [Workflows](desktop/flows.md) |
| Research | [Task matching](desktop/discover.md), [Literature and references](desktop/papers.md) |
| Local setup | [Models](desktop/models.md), [Applications](desktop/apps.md), [Community extensions](desktop/extensions.md) |

**Projects** copies imported or dropped files under the current OS user's Fieldkit profile. Up to 32 MiB per file and 2,000 files per project. Originals are not edited. Data is not encrypted by Fieldkit. Do not import secrets or sensitive human data. Generated results are new files. Select files and choose **Export selection** to create a `.fieldkit` bundle (32 MiB of files total). The optional activity log may identify other inputs and settings, including workflow parameters. Leave it off for private projects. **Restore bundle** verifies file SHA-256 values and creates a separate project. Checksums do not establish who created a file. Only open trusted bundles. A bundle is not a software environment or an automatic replay: include inputs and templates, reselect the source, and review online steps when rerunning. External data can change.

**Activity and checksums** keeps up to 1,000 records per project independently of recent tool history. It covers file additions, approved chat operations and workflow runs, not a full transcript or every external interaction. Agent chat can create approved notes, summaries, plots and workflow templates. Try `/analyze summary` on a selected table, `/recommend count objects in images`, or `/save last` after a lookup. The model does not see the workspace automatically. **Share an excerpt with AI** previews up to 1,100 characters from the selected text file or last result for the next message. That text can remain in recent chat context. Never include secrets. Clearing chat does not delete project files or records.

## Download and open

Choose the asset for your computer under **Releases**, not GitHub's source code archive. Extract the whole archive before launching. The packages include Electron; no terminal, Node, or Python installation is needed for the packaged app.

| Platform | Download | Open |
| --- | --- | --- |
| Windows x64 | `Fieldkit-Windows-x64.zip` | Extract all, then open `Fieldkit.exe` in its folder. |
| macOS, Apple Silicon | `Fieldkit-macOS-arm64.zip` | Unzip and move Fieldkit.app to Applications. |
| macOS, Intel | `Fieldkit-macOS-x64.zip` | Unzip and move Fieldkit.app to Applications. |
| Linux x64 | `Fieldkit-Linux-x64.tar.gz` | Extract and launch `Fieldkit` inside `Fieldkit-linux-x64/`. Use a graphical session with Chromium sandbox support. |

Early community builds are not publisher-signed or notarized. Windows and macOS can warn or block launch. Verify the SHA-256 checksum against `SHA256SUMS.txt` from the release. If security policy prevents launch, build from source rather than disabling OS protections.

## Browse providers

Open **Providers → Biohub** for 27 external resources, including Virtual Cell Models, microscopy software, atlases and model descriptions. The other collections cover Google DeepMind, Arc Institute, NVIDIA BioNeMo, Broad Institute, EMBL-EBI, NCBI, Allen Institute and Hugging Face. Collections can overlap and include hosts and partners. The directory is curated, not exhaustive. Each page shows access notes and a reference link. Use **AI only** or search within the collection. Try `Biohub Census` in the main library or in MCP `search_catalog`.

Opening an external link launches a browser, not an inference job. No files, API keys or agent permissions are passed to these sites. Check the destination's sign-in, license and pricing requirements before submitting data.

## Try it

* **Offline:** Select **Leaf mask → Try the illustration above**. Click a leaf, then a contrasting background pixel, then **Create mask**. This is a nearest-mean color classifier, not calibrated area measurement. **Specimen palette** finds up to five colors using k-means. These examples process PNG/JPEG images locally at up to 1,200 pixels on the longest edge. Use **Save JSON** to keep numeric results.
* **Public lookups:** Select **GBIF → Use example → Look up** to match *Quercus robur*. Also available: iNaturalist taxon search, UniProt annotations, precomputed AlphaFold DB predictions, RCSB PDB metadata and Crossref citations. These send the entered query to the listed provider. No API key required for these example lookups. Network access and provider limits apply.
* **Your keys:** Under **Connections**, open the provider account page and paste an API key for OpenAlex paper search or Pl@ntNet plant identification. A saved key is not a verified subscription. Queries or resized photos go to the indicated provider only on submission. Fees or quotas may apply. Do not submit sensitive data. Keys are encrypted using Electron safeStorage where supported, otherwise held in memory for this session. Keys can be removed in Connections.
* **Optional local model:** Start Ollama with a downloaded model. In **Connections**, enter its loopback port (default 11434, range 1024 to 65535), choose **Find models**, then select a model. Use **Ollama** to suggest catalog entries in plain language. The task and catalog names go to the configured local service. Use a trusted local-only deployment. No model weights are bundled.
* **History:** up to 75 tool names and timestamps are stored in your local profile, not inputs or results. Clear or disable history at any time. Favorites and settings stay on this device.

## Agent chat

Open **Agent chat** in the sidebar. Local commands need no model. For AI, install a current trusted [Codex CLI](https://developers.openai.com/codex/cli/) or [Claude Code](https://code.claude.com/docs/en/setup), sign in outside Fieldkit (`codex login` or `claude auth login`), then open **Connections → Chat agents → Rescan**. If not found, use **Choose executable** and select the trusted `codex` or `claude` binary (`.exe` on Windows). Return to the chat dropdown. Detection checks the file, not the login or version. A selected path stays in the local user profile, not the download or MCP configuration. If the file moves, reselect it or choose **Use automatic detection**. No CLI is needed for the library, local commands or offline tools. Use native executables on PATH or a supported npm installation. Older CLIs can reject the restricted flags. No command-shell fallbacks.

Try “Look up Quercus robur in GBIF and favorite GBIF.” Review the listed actions and destinations. **Approve & run** executes in order and stops on error without undoing completed steps. **Discard** runs nothing. Results stay local unless you explicitly share an excerpt. **Clear** resets chat, not provider records, tool history or exported files. Switching agents starts a fresh chat.

- Local examples: `/provider Biohub`, `/search microscopy`, `/favorite GBIF`, `/run GBIF | Quercus robur`, `/demo Specimen palette`, `/export last`. Slash commands never call the agent. Online actions still contact their provider after approval.
- Chat can navigate sections, visit tools, open listed websites, manage favorites, toggle history recording, run text connectors, start illustrated demos, select an installed Ollama model by port and name, and request a save dialog. Photos, sample selection, file destinations, key entry, history deletion and MCP approval stay manual. The external MCP bridge is independent of chat.
- AI sends the message, up to four prior turns including proposals, and public catalog metadata through the chosen CLI. Provider retention, fees and account rules apply. Fieldkit does not save a chat transcript. It excludes photos, API results and project files from prompts except text explicitly shared by the user. Do not paste confidential data. Saved-key matching and common credential patterns are safeguards, not a guarantee of detection. Fieldkit uses its own keys only for the intended connectors.
- The CLI runs in a fresh directory with a limited environment and restricted flags. Fieldkit validates structured replies, not executable code. Use trusted CLIs only: they still run as your OS user, may use their own login storage and managed policies, and are not isolated by a VM.

## Optional AI agent setup

1. Choose **Agent setup → Enable agent setup**. Copy the generated MCP server entry into a trusted client's stdio configuration. Merge it with existing servers rather than replacing the file. The entry uses the current executable path; recopy it if the app moves. The graphical desktop session needs to be available.
2. Restart your client. Ask: “Use Fieldkit to prepare a workspace for plant photography. Favorite Leaf mask, Specimen palette and GBIF.” The client can use `search_catalog`, `setup_status` and `prepare_setup`.
3. In **Agent setup**, select **Refresh**, inspect the proposed favorites and optional local Ollama port/model, then **Apply setup** or **Discard**. One proposal is held at a time. Disabling the bridge clears pending changes.

The bridge is disabled by default. It has no tool for running commands, installing packages, submitting research data or reading credentials. Enter keys in Fieldkit, not in a chat. The agent client may independently have wider permissions. This is not a sandbox for another process running as your OS user.

## Build from source

Use Node.js 24 and npm. From the repository root:

```sh
cd desktop
npm ci
npm test
npm start
```

`npm run pack` builds the host architecture and smoke-tests the packaged application before writing an archive under `desktop/out/`. Requires a graphical session, plus tar on Linux, 7-Zip on Windows or codesign and ditto on macOS. Linux headless test: `xvfb-run -a dbus-run-session -- npm run pack`. See [the build matrix](.github/workflows/fieldkit.yml).

The runtime catalog is `desktop/app/catalog.json`. Add a named HTTPS entry there for an external resource and update the inventory and tests. Proposed access in the inventory is not proof of an integration. Integrated actions are individually implemented in `desktop/app/core.cjs` and the renderer. External sites can change or require their own accounts.

## Original project

> godsgate is dead... but its ideas will live on

The [original Godsgate project](https://github.com/H-Lupercal/godsgate/tree/archive/godsgate) is preserved on `archive/godsgate`. Fieldkit is independent of that runtime.
