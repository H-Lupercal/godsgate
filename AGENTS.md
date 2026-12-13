# Biology AI and Bioinformatics Toolbox

The active project lives at the repository root. Help people find and use online biology and bioinformatics tools. Paper generation is not a goal.

- Distinguish links to third-party sites from tested integrations. Document inputs, account requirements, costs, and data transfers before users submit anything.
- Treat `legacy-godsgate/` as an archive. Its own instructions apply to work inside it. Keep the toolbox independent of the archive's runtime and credentials.
- Some local checkouts have compatibility symlinks named `bioagent`, `configs`, and `.venv-hosted` for an existing Hermes service. Do not write through them or commit them.
- Check relative links and run `git diff --check` for directory changes. Test new integrations separately from legacy code. Never commit credentials, private data, uploads, or run logs.
