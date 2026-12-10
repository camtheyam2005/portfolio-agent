"""Optional user-approved, single-page PR creation through installed git/gh."""
import json
from pathlib import Path
import shlex
import subprocess

from portfolio_agent.safety import bounded_path, digest


# Print the approved-page PR plan and execute it only with separate digest-bound authorization.
def create_pr(root: Path, state: dict, *, execute=False, approval_digest=None):
    if state.get("status") != "written":
        raise ValueError("Approve and write this review before creating a PR.")
    project = state["project"]
    path = bounded_path(root, "docs", project)
    if digest(path.read_text(encoding="utf-8")) != state["digest"]:
        raise ValueError("Page changed after approval; create a fresh review.")
    branch = f"portfolio/{project}-{state['digest'][:12]}"
    relative = f"docs/{project}.md"
    # Require a clean checkout except the one reviewed page. Never stage others' work.
    # Run one git or gh argument list in the project root and return captured output.
    def run(command):
        return subprocess.run(command, cwd=root, check=True, capture_output=True, text=True).stdout.strip()

    # Keep the command plan inspectable; pass argument lists directly to subprocess.
    commands = [
        ["git", "switch", "-c", branch],
        ["git", "add", "--", relative],
        ["git", "commit", "-m", f"Update {project} portfolio page"],
        ["git", "push", "-u", "origin", branch],
        ["gh", "pr", "create", "--draft", "--head", branch,
         "--title", f"Update {project} portfolio page", "--body",
         f"Human-reviewed portfolio page. Source SHA-256: {state['source_hash']}. Page SHA-256: {state['digest']}."]]
    print(json.dumps({"page_sha256": state["digest"], "commands": [shlex.join(c) for c in commands]}, indent=2))
    if not execute:
        print("Plan only. Repeat --pr ID --execute --digest SHA256 to authorize commit, push, and draft PR.")
        return
    # Authorize the remote mutation separately from local page approval.
    if approval_digest != state["digest"]:
        raise ValueError("PR approval requires the exact reviewed page digest.")
    # Check authentication, staged files, worktree scope, and origin before changing Git state.
    try:
        run(["gh", "auth", "status"])
        if run(["git", "diff", "--cached", "--name-only"]):
            raise ValueError("Unstage existing changes before running the PR command.")
        changes = run(["git", "status", "--porcelain", "--untracked-files=all"])
        if not changes or any(line[3:] != relative for line in changes.splitlines()):
            raise ValueError("PR creation needs a clean checkout except the reviewed page. Commit your implementation separately first.")
        if not run(["git", "remote", "get-url", "origin"]).startswith(("https://github.com/", "git@github.com:")):
            raise ValueError("The optional PR helper currently supports github.com origins only.")
        for command in commands:
            print(run(command))
    except (subprocess.CalledProcessError, FileNotFoundError):
        raise ValueError("GitHub command failed. Check git/gh authentication and local branch state; any completed git steps remain visible.") from None
