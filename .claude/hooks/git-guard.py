#!/usr/bin/env python3
"""PreToolUse hook for Bash: enforce the git rules from CLAUDE.md / git-workflow.

Denies: pushes to main/master (or --all/--mirror), AI attribution trailers in commits
or PRs, `git checkout -b <name> origin/...`, commit subjects that are not
Conventional Commits.
Asks: any other push, `gh pr create`, `gh pr merge`.
Only commands that start a shell segment are checked, so text that merely mentions
git (heredoc bodies, quoted strings, echo, grep) is ignored. A guard against slips,
not a sandbox: `bash -c "..."`, `eval`, scripts and git aliases are not looked into,
and a bare `git push` is judged by the local branch name only. A crash asks
instead of letting the command through.
Run `git-guard.py --self-test` to check the rules.
"""
import json
import os
import re
import shlex
import subprocess
import sys

ATTRIBUTION = re.compile(
    r"^\s*co-authored-by:.*(claude|anthropic)|generated with \[claude code\]|noreply@anthropic\.com",
    re.I | re.M,
)
CC_HEADER = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([^)]+\))?!?: \S"
    r"|^(fixup|squash|amend)! |^Merge |^Revert \""
)
PROTECTED = {"main", "master"}
PREFIXES = {"sudo", "env", "command", "time", "nice", "nohup", "exec", "xargs"}
CONTROL = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "("}
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}


HEREDOC = re.compile(r"(\$\(cat\s+)?<<-?\s*(['\"]?)(\w+)\2[^\n]*\n")


def blank_quotes(s):
    """Same-length copy of s with quoted strings turned into spaces (linear scan)."""
    out, quote, i = list(s), None, 0
    while i < len(s):
        c = s[i]
        if quote:
            if c == "\\" and quote == '"' and i + 1 < len(s):
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if c == quote:
                quote = None
            out[i] = " "
        elif c in "'\"":
            quote, out[i] = c, " "
        i += 1
    return "".join(out)


def segments(cmd):
    """Yield each shell segment (split on && || ; | & and newlines) with heredoc bodies blanked.

    `-m "$(cat <<'EOF' ... EOF)"` messages stay in their segment; plain heredoc bodies
    (`cat > f <<'EOF'`) and quoted strings never split or start a segment.
    """
    text, flat, pos = list(cmd), list(cmd), 0  # text: what is checked; flat: where to split
    while m := HEREDOC.search(cmd, pos):
        end = re.compile(rf"^[ \t]*{m.group(3)}[ \t]*$", re.M).search(cmd, m.end())
        stop = end.end() if end else len(cmd)
        flat[m.start():stop] = " " * (stop - m.start())
        if not m.group(1):  # a plain heredoc body is data, not part of the command
            text[m.end():stop] = " " * (stop - m.end())
        if not end:
            break
        pos = stop
    text, flat = "".join(text), blank_quotes("".join(flat))
    start = 0
    for m in re.finditer(r"&&|\|\||[;|&\n]", flat):
        yield text[start:m.start()]
        start = m.end()
    yield text[start:]


def words(seg):
    """(args, parsed): shlex words, or a whitespace split with parsed=False if shlex fails."""
    try:
        return shlex.split(seg, comments=False), True
    except ValueError:
        return seg.split(), False


def current_branch(path):
    try:
        out = subprocess.run(
            ["git", "-C", path, "branch", "--show-current"],
            capture_output=True, text=True, timeout=5,
        )
        return out.stdout.strip()
    except Exception:
        return ""


def message_values(args):
    """(messages, trailers): values of -m/--message (also -am, -m<msg>, --message=<msg>) and --trailer."""
    msgs, trailers = [], []
    it = iter(range(len(args)))
    for i in it:
        a = args[i]
        if a in ("--message", "--trailer") or re.fullmatch(r"-[a-zA-Z]*m", a):
            if i + 1 < len(args):
                (trailers if a == "--trailer" else msgs).append(args[i + 1])
                next(it, None)
        elif a.startswith(("--message=", "--trailer=")):
            (trailers if a.startswith("--trailer") else msgs).append(a.split("=", 1)[1])
        elif re.fullmatch(r"-m.+", a):
            msgs.append(a[2:])
    return msgs, trailers


def subject(msg):
    m = re.match(r"\$\(cat\s+<<-?\s*['\"]?\w+['\"]?\s*\n", msg)
    if m:
        msg = msg[m.end():]
    elif msg.startswith("$"):
        return ""  # shortcut: a message passed through a shell variable is not checked
    return msg.strip().split("\n", 1)[0].strip()


def option_values(args, names):
    vals = []
    for i, a in enumerate(args):
        if a in names and i + 1 < len(args):
            vals.append(args[i + 1])
        for n in names:
            if n.startswith("--") and a.startswith(n + "="):
                vals.append(a.split("=", 1)[1])
    return vals


def check_git(args, path):
    # global options before the subcommand
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args):
            path = os.path.join(path, os.path.expanduser(args[i + 1]))
        i += 2 if args[i] in GIT_OPTS_WITH_VALUE else 1
    if i >= len(args):
        return None
    sub, rest = args[i], args[i + 1:]

    if sub == "commit":
        msgs, trailers = message_values(rest)
        if any(ATTRIBUTION.search(m) for m in msgs) or any(re.search(r"claude|anthropic", t, re.I) for t in trailers):
            return "deny", "AI attribution (Co-Authored-By Claude, 'Generated with [Claude Code]') is not allowed in commits. Remove it."
        head = subject(msgs[0]) if msgs else ""
        # shortcut: -F files and editor messages are not checked
        if head and not CC_HEADER.search(head):
            return "deny", f"Commit subject {head!r} is not Conventional Commits (`type(scope): subject`, in English)."

    elif sub == "checkout":
        if any(a in ("-b", "-B") for a in rest) and any(a.startswith("origin/") for a in rest):
            return "deny", "Create branches with `git fetch origin && git switch -c <name> --no-track origin/main`, not `git checkout -b <name> origin/...`."

    elif sub == "push":
        if "--help" in rest or "-h" in rest:
            return None
        if "--all" in rest or "--mirror" in rest:
            return "deny", "git push --all/--mirror would also push main/master. Push the branch by name."
        refs = [a for a in rest if not a.startswith("-")][1:]  # drop the remote
        # shortcut: push.default=upstream or a configured push refspec is not read; the branch name decides
        targets = {re.split(r"\d*[<>]", r)[0].lstrip("+").split(":")[-1].removeprefix("refs/heads/") for r in refs}
        refs = [r for r in refs if re.split(r"\d*[<>]", r)[0]]
        if not refs and not {"--tags", "--delete", "-d"} & set(rest):
            targets = {current_branch(path)}
        if "HEAD" in targets:
            targets.add(current_branch(path))
        if targets & PROTECTED:
            return "deny", "Pushing to main/master is not allowed. Work on a branch and open a PR."
        return "ask", "git push: confirm the user asked for this push and the pre-push review ran."
    return None


def check_gh(args):
    if len(args) < 2 or args[0] not in ("pr", "issue") or "--help" in args:
        return None
    kind, action = args[0], args[1]
    texts = option_values(args, {"--title", "-t", "--body", "-b"})
    if action in ("create", "edit", "comment") and any(ATTRIBUTION.search(t) for t in texts):
        return "deny", "AI attribution (Co-Authored-By Claude, 'Generated with [Claude Code]') is not allowed in PRs or issues. Remove it."
    if kind == "pr" and action == "create":
        return "ask", "gh pr create: confirm the user asked to open this PR and the pre-push review ran."
    if kind == "pr" and action == "merge":
        return "ask", "gh pr merge: confirm the user asked to merge this PR."
    return None


def check(cmd, cwd):
    """Return (decision, reason) or None; the first deny wins over any ask."""
    if not re.search(r"\b(git|gh)\b", cmd):
        return None
    if len(cmd) > 100_000:  # too long to parse quickly: let the user look at it
        return "ask", "command too long to check; confirm any git push, commit or PR in it."
    path, ask = cwd, None
    for seg in segments(cmd.replace("\\\n", "  ")):  # line continuations join one command
        args, parsed = words(seg)
        # subshells, blocks and control words: `(cd x && git push)`, `{ git ...; }`, `then git ...`
        if args:
            args[0] = args[0].lstrip("({")
            args[-1] = args[-1].rstrip(")}")
        args = [a for a in args if a]
        # redirections: `> log`, `2>&1`, `>log`
        args = [a for i, a in enumerate(args)
                if not re.fullmatch(r"\d*(>>?|<|&>)(&\d)?", a)
                and not (i and re.fullmatch(r"\d*(>>?|<|&>)", args[i - 1]))]
        while args and (args[0] in PREFIXES or args[0] in CONTROL or re.fullmatch(r"\w+=.*", args[0])):
            prefix, args = args[0], args[1:]
            # prefix options: `sudo -u bob`, `env -i`, `nice -n 5`
            # shortcut: only these value options are known; others leave the value as the command
            while prefix in PREFIXES and args and args[0].startswith("-"):
                args = args[2:] if args[0] in ("-u", "-g", "-n", "-C", "-I", "-L", "-d", "-P") else args[1:]
        if not args:
            continue
        name = os.path.basename(args[0])
        if name == "cd" and len(args) > 1:
            path = os.path.join(path, os.path.expanduser(args[1]))
            continue
        if name in ("git", "gh") and not parsed:
            ask = ask or ("ask", "could not parse this git/gh command (unbalanced quotes?); check it by hand.")
            continue
        result = check_git(args[1:], path) if name == "git" else check_gh(args[1:]) if name == "gh" else None
        if result and result[0] == "deny":
            return result
        ask = ask or result
    return ask


def self_test():
    global current_branch
    real = current_branch
    current_branch = lambda path: "feat/x"  # noqa: E731
    try:
        cases = [
            ("ls -la", None),
            ("git status", None),
            ("git push -u origin feat/x", "ask"),
            ("git push origin main", "deny"),
            ("git push origin +main", "deny"),
            ("git push origin HEAD:master", "deny"),
            ("git push --force origin feat/x:refs/heads/main", "deny"),
            ("git -c core.x=y push origin main", "deny"),
            ("git --no-pager push origin main", "deny"),
            ("git push --all", "deny"),
            ("git push --tags", "ask"),
            ("git push --help", None),
            ("git checkout -b foo origin/main", "deny"),
            ("git checkout --track -b foo origin/main", "deny"),
            ("git checkout main", None),
            ("git switch -c foo --no-track origin/main", None),
            ('git commit -m "feat(hypr): add rule"', None),
            ('git commit -m "added stuff"', "deny"),
            ("git commit -am 'fix: typo'", None),
            ("git commit --fixup=abc123", None),
            ('git commit -m "fixup! feat: x"', None),
            ('git commit -m "$msg"', None),
            ("git commit --amend --no-edit && python3 -m pytest", None),
            ("git add x && git commit -F msg.txt && docker compose exec app python -m pytest", None),
            ("git commit -m \"$(cat <<'EOF'\nfeat: x\n\nbody\nEOF\n)\"", None),
            ("git commit -m \"$(cat <<'EOF'\nupdate files\nEOF\n)\"", "deny"),
            ('git commit -m "feat: x" -m "Co-Authored-By: Claude <noreply@anthropic.com>"', "deny"),
            ("git commit -m \"$(cat <<'EOF'\nfeat: x\n\nCo-Authored-By: Claude Opus <noreply@anthropic.com>\nEOF\n)\"", "deny"),
            ('git commit -m "docs: explain we block Generated with Claude Code"', None),
            ('git commit -m "feat: x" && echo 🤖', None),
            ('gh pr create --title "feat: x" --body "Generated with [Claude Code](https://claude.com)"', "deny"),
            ('gh pr create --title "feat: guard" --body "Blocks Co-Authored-By: Claude trailers"', "ask"),
            ('gh pr create --title "feat: x" --body "Closes #1"', "ask"),
            ("gh pr merge 31 --squash", "ask"),
            ("gh pr merge --help", None),
            ("gh pr view 31", None),
            ("git log --grep 'git push origin main'", None),
            ("git log --grep='git commit -m update'", None),
            ('echo "git commit -m wip"', None),
            ('git commit -m "docs: never git push origin main"', None),
            ("python3 - <<'EOF'\ns = 'git checkout -b <name> origin/main'\nEOF\necho done", None),
            ("cat > f <<'EOF'\ngit push origin main\nEOF", None),
            ("cat > s.sh <<'EOF'\ngit commit -m \"update\"\nEOF", None),
            ("cat > f <<'EOF'\ngit commit\nCo-Authored-By: Claude\nEOF", None),
            ("git add . && git push origin main", "deny"),
            ("git push -u origin feat/x && gh pr create --title 'feat: x' --body 'Closes #1'", "ask"),
            ("cd ~/x && git status", None),
            ("(cd x && git push origin main)", "deny"),
            ("(git push origin main)", "deny"),
            ("{ git push origin main; }", "deny"),
            ("if true; then git push origin main; fi", "deny"),
            ("echo x | xargs git push origin main", "deny"),
            ("git push origin main>log", "deny"),
            ("git push origin feat/x > log 2>&1", "ask"),
            ('git commit -m "feat: x" --trailer "Co-authored-by: Claude <noreply@anthropic.com>"', "deny"),
            ('git commit --trailer "Refs: #1" -m "feat: x"', None),
            ("git push " + "x" * 100_001, "ask"),
            ("git commit -m 'feat: x' \\\n  -m 'body'", None),
            ("git push \\\n  origin main", "deny"),
            ("gh pr create --title 'feat: x' \\\n  --body 'Generated with [Claude Code]'", "deny"),
            ("git commit -m \"$(cat <<'EOF'\nfeat: x\n\nSupports 27\" screens.\nEOF\n)\"", "ask"),
            ("sudo -u bob git push origin main", "deny"),
            ("env -i git push origin main", "deny"),
            ("nice -n 5 git push origin main", "deny"),
        ]
        for cmd, want in cases:
            got = check(cmd, ".")
            assert (got and got[0]) == want, f"{cmd!r}: want {want}, got {got}"
        current_branch = lambda path: "main"  # noqa: E731
        assert check("git push", ".")[0] == "deny"
        assert check("git push origin HEAD", ".")[0] == "deny"
        assert check("git push --tags", ".")[0] == "ask"
        assert check("git -C ~/dotfiles push", ".")[0] == "deny"
    finally:
        current_branch = real
    print("ok")


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            return
        result = check((data.get("tool_input") or {}).get("command") or "", data.get("cwd") or ".")
    except Exception as e:  # fail closed: a crash asks instead of letting the command through
        result = "ask", f"hook error ({type(e).__name__}: {e}); check the command by hand."
    if result:
        decision, reason = result
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": f"git-guard: {reason}",
        }}))


if __name__ == "__main__":
    main()
