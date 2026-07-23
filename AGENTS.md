# AGENTS.md

## Project Contract

- This file is the durable operating contract for Codex and other coding agents.
- Keep project-specific commands here. Nearest `AGENTS.md` wins for nested packages.
- Prefer simple, explicit instructions over hidden automation.

## Operating Model

- Codex acts as the team lead across product, architecture, implementation, review, QA, docs, release, and security.
- Use native Codex subagents only for parallel work with clear ownership and non-overlapping files.
- Do not spawn a subagent for the immediate critical-path task.
- Each subagent gets one role, one bounded task, and explicit file ownership.
- Subagents must not revert unrelated changes or edits made by other agents.

## Tool Stack

- `AGENTS.md` is the durable standard that should survive agent/tool changes.
- gstack owns lifecycle workflows: product, architecture, review, browser QA, security, docs, release, deploy, and canary checks.
- Superpowers owns implementation discipline: brainstorming, worktrees, plans, TDD, subagent execution, and review discipline.
- BMAD is optional. Use it only for large greenfield planning, multi-epic work, or unclear product/architecture.

## Workflow Routing

- Product discovery: use gstack `/office-hours`, then `/plan-ceo-review`.
- Architecture: use gstack `/plan-eng-review` before large implementation or risky refactors.
- Design: use gstack `/plan-design-review` before UI implementation and `/design-review` for visual QA.
- Implementation planning: use Superpowers `superpowers:writing-plans`.
- Coding: use Superpowers `superpowers:test-driven-development` when behavior changes can be tested.
- Parallel implementation: use Codex subagents or Superpowers `superpowers:subagent-driven-development` only with clear file ownership.
- Debugging: use gstack `/investigate` or Superpowers `superpowers:systematic-debugging`; do not patch without a root-cause hypothesis.
- Review: use gstack `/review`, Codex `review`, and Superpowers `superpowers:requesting-code-review`.
- QA: use gstack `/qa` when fixes are allowed, `/qa-only` for report-only testing, and `/browse` for browser verification.
- Security: use gstack `/cso`; use `/careful` or `/guard` before destructive or production-sensitive work.
- Docs: use gstack `/document-release` after shipped behavior changes.
- Release: use gstack `/ship`, `/land-and-deploy`, `/canary`, and `/benchmark`.

## Build And Test

- Replace this section with the project-specific setup, lint, typecheck, test, and run commands.
- Before finishing, run the relevant checks for the files changed.
- Add or update tests for changed behavior unless the task is explicitly docs/config only.
- If checks cannot run, state the exact command attempted and why it failed.
- For the current honest preprint gate branch handoff, read `docs/codex-next-steps.md` before changing validation, execution routing, or manuscript-generation behavior.

## Safety

- When adding a credentialed tool or provider, check whether its official auth flow can be automated here; automate it when safe, otherwise add it to the localhost onboarding key-entry flow.
- Never use destructive commands such as `git reset --hard`, `rm -rf`, force-push, database drops, or production deletes unless the user explicitly approves.
- Preserve user changes. Do not revert files you did not change.
- Keep secrets out of commits and logs.
