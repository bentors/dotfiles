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
  - `subagent-driven-development` for multi-task plans whose tasks are worth delegating (see Delegation);
  - `systematic-debugging` for bugs and failing tests;
  - `test-driven-development` when changing behavior in a project with tests.
  Trivial questions, small edits and config are done directly, without process skills.
- `run` for a quick look at UI/app changes in the real app (full check before review: `ui-checker`); `frontend-design` for new UI; `claude-api` for LLM/Anthropic code.
- Worktrees (`using-git-worktrees`, EnterWorktree) only when I ask.

## Delegation
- Delegate when the work splits into independent pieces big enough to repay a subagent's start-up reading, or to keep large output out of the main context. Otherwise do it directly, including small tasks inside a plan.
- Prefer the custom agents in `~/.claude/agents`: they pin model, tools, rules and report format, so a brief only needs the task, relevant files and acceptance criteria. Use built-ins (Explore, Plan, general-purpose) only when no custom agent fits, and then set the model explicitly.
- How they combine:
  - `debugger` finds the cause, then `implementer` fixes it;
  - `ui-checker` runs after frontend changes, before review;
  - `reviewer` runs before push/PR; `security-reviewer`, `migration-reviewer` and `perf-reviewer` run in parallel with it when the change matches their description, or when `reviewer` asks for one;
  - `doc-writer` runs when `reviewer` flags stale docs or a change alters how something is used.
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

## Verifying work
- For each delegated result, check the diff against the requirements; the agent's own report is not evidence. I own the final result.
- Run the full test suite once at the end of the plan, not again after every delegated task. Test earlier when a later task builds on a risky one.
- When reporting something as done, name the check that ran and its result. If none ran, say so.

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

## Compressed Bash output
- The caveman shrink-hook compresses Bash output. When output shows "elided (caveman)" or a `<<ccr:...>>` handle and the omitted part matters for a decision or edit, recover it with `caveman_retrieve` before acting.
- Read files I am about to edit with the Read tool, not `cat`/`sed` (Read is not compressed).
