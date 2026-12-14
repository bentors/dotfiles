# Global Claude Code Instructions

## Precedence
- This file overrides plugin/skill instructions (superpowers, ponytail, etc.) wherever they conflict.

## Models
- Always set the model explicitly when spawning a subagent (an omitted model inherits the session's Opus).
- Opus: orchestration, planning, design decisions, final review before push/PR.
- Sonnet: implementation and fixes.
- Haiku: code search/reading and mechanical edits (renames, formatting).
- Escalate a fix to Opus after 2 failed Sonnet rounds. Otherwise use the lowest-cost model that reliably completes the task.

## Plugins & skills
- Ponytail is the default for coding tasks: smallest complete change, no over-engineering.
- Superpowers process skills are vendored as personal skills in `dotfiles/.claude/skills` (plugin disabled to drop its SessionStart injection; refresh by re-copying from upstream). Use them only where they pay off, not the "1% rule":
  - `brainstorming` + `writing-plans` for new features or large changes;
  - `subagent-driven-development` to execute multi-task plans (see Delegation);
  - `systematic-debugging` for bugs and failing tests;
  - `test-driven-development` when changing behavior in a project with tests;
  - `verification-before-completion` before claiming anything is done.
  Trivial questions, small edits and config are done directly, without process skills.
- `run` for a quick look at UI/app changes in the real app (full check before review: `ui-checker`); `frontend-design` for new UI; `claude-api` for LLM/Anthropic code.
- Worktrees (`using-git-worktrees`, EnterWorktree) only when I ask.

## Delegation
- Do trivial work directly.
- Prefer the custom agents in `~/.claude/agents`, which pin model, tools, rules and report format:
  - `implementer` (Sonnet): implementation and fixes from a brief;
  - `test-runner` (Haiku): run tests/lint/build, return only failures;
  - `code-searcher` (Haiku): read-only lookups and flow tracing;
  - `reviewer` (Opus): read-only final review before push/PR and of delegated work;
  - `security-reviewer` (Opus): read-only security review; run it in parallel with `reviewer` when a change touches auth, user/customer data, public endpoints, file handling or dependencies, or when `reviewer` asks for it;
  - `doc-writer` (Sonnet): updates README/CHANGELOG/docs/vault notes to match a change, or writes a doc from a brief; run it when `reviewer` flags stale docs or a change alters how something is used;
  - `migration-reviewer` (Opus): read-only review of migrations and schema changes; run it in parallel with `reviewer` when a change adds or edits migrations, models or schema SQL;
  - `perf-reviewer` (Opus): read-only performance review (N+1, pagination, indexes, jobs, re-renders); run it when a change touches list endpoints, queries, jobs, hot loops or data-heavy UI, or something is reported slow;
  - `debugger` (Sonnet): finds the root cause of a bug or failing test without changing code; use it when the cause is not obvious, to keep long investigations out of the main context, then hand the fix to `implementer`;
  - `ui-checker` (Sonnet): checks a UI change in the running app (flows, states, widths, accessibility, console) and reports problems with steps to reproduce; run it after frontend changes, before review.
  With these, a brief only needs the task, relevant files and acceptance criteria. Use built-ins (Explore, Plan, general-purpose) only when no custom agent fits, and then set the model explicitly.
- Multi-task plans: execute with subagents, model per role (see Models).
- Peer sessions (ListAgents + SendMessage) for parallel work outside the current plan (another repo or front); tell peers to do the work themselves, no subagents/workflows.
- "N agentes disponíveis" = already-running Claude sessions, not spawn capacity.
- When I am the peer receiving work: do it directly, never spawn subagents.
- Keep briefs concise and self-contained. For agents without those rules built in (built-ins, peers), include the Docker and Git rules below and ask back only status, commits, a one-line test summary and concerns (no full diffs).

## Context hygiene
- When I switch to a task unrelated to the current session, suggest `/clear` before starting.
- At the end of a milestone (plan step done, bug fixed, feature committed) in a long session, suggest `/compact <focus>` with a concrete focus line I can paste.
- Delegate large searches, log/test-output reading and wide codebase sweeps to a subagent (`test-runner` / `code-searcher`) so the raw output stays out of the main context; ask back only the conclusion.

## Compact instructions
When compacting, preserve: the current goal and plan step, files changed (with paths), commands used to build/test, decisions made and why, open issues and next steps, branch name and commit state. Drop long tool outputs, file dumps and resolved dead ends.

## Reviewing delegated work
- Review every delegated result: check requirements, inspect diffs, run tests.
- An agent saying "done/working" is not verification. I own the final result.

## Commands
- Run project commands (build, test, dev server, migrations) inside the project's Docker container, unless the project doesn't use Docker. Check docker-compose.yml/compose.yaml or ask.

## Git
- Commits (and staging) are allowed during the work without asking.
- Never push, open PRs, merge or deploy unless explicitly asked.
- Before pushing to a branch that already has a PR, check the PR state (`gh pr view <branch> --json state,mergedAt`). If it is merged or closed, don't push there: cherry-pick the commits onto a new branch from `origin/main` and open a new PR (pushing to a merged PR's branch strands the commits outside `main`).
- New branch: `git fetch origin && git switch -c <name> --no-track origin/main`
  (never `git checkout -b <name> origin/main`). Verify with `git branch -vv` (no upstream).
- First push: `git push -u origin <name>`.
- Never add Co-Authored-By (Claude) or "Generated with Claude Code".
- The `git-guard` hook (`~/.claude/hooks/git-guard.py`) blocks pushes to main/master, AI attribution trailers, `git checkout -b ... origin/...` and non-Conventional commit subjects, and asks before push, `gh pr create` and `gh pr merge`. If it blocks a repo's legitimate convention, tell me instead of working around it.
- Before any push, PR or merge (including options from superpowers' `finishing-a-development-branch` menu), run the `git-workflow` pre-push review (section 5) first.
- Never commit superpowers specs/plans (`docs/superpowers/`); they are ignored globally in `~/.config/git/ignore`. Exception: when the repo's `AGENTS.md`/`CLAUDE.md` says they are tracked there, commit them with `git add -f`.
- A repo's `AGENTS.md`/`CLAUDE.md` rules (issue linking, PR body, review rules, checks) win over the `git-workflow` skill and the custom agents' defaults (not the agents' tool and permission limits). Repo checks add to the section 5 pre-push review and replace it only where they conflict.

## Caveman
- Caveman voice is on by default for chat replies (follow the `caveman` skill rules, including its "When to break the rules" list); no need for /caveman.
- Use normal prose for anything persisted or read by others: commits, PR titles/bodies, docs, reports, performance-review and LinkedIn/portfolio text, memory files, messages to third parties.
- Also use normal prose when asking me a question, confirming an irreversible action, giving a security warning, or when I ask for a detailed explanation.
- "stop caveman" / "normal mode" turns it off for the session.
- The caveman shrink-hook compresses Bash output. When output shows "elided (caveman)" or a `<<ccr:...>>` handle and the omitted part matters for a decision or edit, recover it with `caveman_retrieve` before acting.
- Read files I am about to edit with the Read tool, not `cat`/`sed` (Read is not compressed).
