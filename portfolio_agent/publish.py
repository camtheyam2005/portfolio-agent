"""Commit-bound review and resumable GitHub Pages publication through git/gh."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import urlopen

import yaml


WORKFLOW = ".github/workflows/deploy.yml"
BRANCH = "main"
HASH = re.compile(r"[0-9a-f]{64}\Z")


def _run(root, command, *, timeout=120):
    try:
        return subprocess.run(command, cwd=root, check=True, capture_output=True,
                              text=True, timeout=timeout).stdout.strip()
    except FileNotFoundError:
        raise ValueError(f"Install {command[0]} in WSL before publishing.") from None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        if command[0] == "uv":
            raise ValueError("Local validation failed or timed out. Run the pytest and strict MkDocs checks to inspect the failure. Nothing was pushed.") from None
        details = getattr(error, "stderr", "") or ""
        if isinstance(details, bytes):
            details = details.decode("utf-8", errors="replace")
        if command[0] == "git" and "workflow" in details.lower() and "oauth" in details.lower():
            raise ValueError("GitHub requires permission to update workflow files. In WSL run gh auth refresh -h github.com -s workflow, then retry this reviewed publication.") from None
        # Command errors can contain credentials or private remote/request details.
        raise ValueError(f"{command[0]} command failed or timed out. Check authentication, permissions, and repository state.") from None


def _git(root, *args):
    return _run(root, ["git", *args])


def _gh(root, *args):
    return _run(root, ["gh", *args])


def _repository(url):
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9_.-]+)/?", url)
    if not match:
        raise ValueError("Publishing requires a credential-free github.com origin URL.")
    owner, name = match.groups()
    name = name.removesuffix(".git")
    if name in {"", ".", ".."}:
        raise ValueError("Invalid GitHub repository name.")
    return f"{owner}/{name}"


def _identity(root):
    fetch_url = _git(root, "remote", "get-url", "origin")
    push_url = _git(root, "remote", "get-url", "--push", "origin")
    repository = _repository(fetch_url)
    if _repository(push_url).lower() != repository.lower():
        raise ValueError("Origin fetch and push destinations must be the same GitHub repository.")
    return {"repository": repository, "fetch_url": fetch_url, "push_url": push_url}


def _clean_head(root):
    if _git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Commit the reviewed implementation/site changes first. Publishing requires a clean checkout and never stages files automatically.")
    return _git(root, "rev-parse", "HEAD")


def _remote_head(root, plan):
    result = _git(root, "ls-remote", plan["fetch_url"], f"refs/heads/{BRANCH}")
    if not result:
        raise ValueError("The GitHub repository needs an existing main branch before publication.")
    return result.split()[0]


def _directory(root):
    directory = Path(root).resolve()
    for name in (".portfolio-agent", "publishing"):
        directory = directory / name
        if directory.is_symlink():
            raise ValueError("Unsafe publishing review directory.")
        directory.mkdir(mode=0o700, exist_ok=True)
    return directory


@contextmanager
def _lock(root):
    path = _directory(root) / "publish.lock"
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Another publishing command holds publish.lock. After an interrupted process, verify it has stopped before removing the lock.") from None
    try:
        os.close(descriptor)
        yield
    finally:
        path.unlink(missing_ok=True)


def _digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def _save(root, record):
    path = _directory(root) / f"{record['digest']}.json"
    if path.is_symlink():
        raise ValueError("Unsafe publishing review file.")
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".publish-", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _load(root, digest):
    if not HASH.fullmatch(digest or ""):
        raise ValueError("Supply the exact 64-character publishing review SHA-256.")
    path = _directory(root) / f"{digest}.json"
    if path.is_symlink():
        raise ValueError("Unsafe publishing review file.")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["digest"] != digest or _digest(record["plan"]) != digest:
            raise ValueError("Publishing review changed; prepare a new review.")
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        raise ValueError("Publishing review not found or invalid. Run --publish to prepare one.") from None
    return record


def _check_workflow(root, head):
    try:
        workflow = yaml.load(_git(root, "show", f"{head}:{WORKFLOW}"), Loader=yaml.BaseLoader)
    except yaml.YAMLError:
        raise ValueError("The committed deploy.yml is invalid YAML.") from None
    triggers = workflow.get("on", {}) if isinstance(workflow, dict) else {}
    push = triggers.get("push", {}) if isinstance(triggers, dict) else {}
    if not isinstance(push, dict) or BRANCH not in push.get("branches", []) or "workflow_dispatch" not in triggers:
        raise ValueError("The committed deploy.yml must support pushes to main and workflow_dispatch.")
    names = _git(root, "ls-tree", "-r", "--name-only", head).splitlines()
    for name in names:
        if name.startswith(("knowledge/", "private-knowledge/")):
            raise ValueError("Legacy/private knowledge is tracked; move notes outside the checkout before publishing.")
        parts = Path(name).parts
        if any(part in {".portfolio-agent", ".venv", "__pycache__"} or
               (part.startswith(".env") and part != ".env.example") for part in parts):
            raise ValueError("The reviewed commit includes local credentials, logs, or environment files. Remove them from the commit before publishing.")


def _validate(root):
    print("Checking tests and the strict site build...", flush=True)
    _run(root, ["uv", "run", "--locked", "pytest", "-q"], timeout=600)
    _run(root, ["uv", "run", "--locked", "mkdocs", "build", "--strict"], timeout=300)


def _pages(root, plan):
    try:
        pages = json.loads(_gh(root, "api", f"repos/{plan['repository']}/pages"))
    except ValueError:
        raise ValueError("GitHub Pages is unavailable for this repository. Enable Settings > Pages > Source: GitHub Actions and confirm your account can use Pages for this repository.") from None
    if pages.get("build_type") != "workflow":
        raise ValueError("Set repository Settings > Pages > Source to GitHub Actions before publishing.")
    url = pages.get("html_url", "")
    address = urlsplit(url)
    if (address.scheme not in {"http", "https"} or not address.hostname
            or address.username or address.password or address.query or address.fragment):
        raise ValueError("GitHub did not return a valid HTTPS Pages URL.")
    # GitHub can return its default github.io address with http even though
    # Pages supports HTTPS. Verification always uses HTTPS, without changing settings.
    return urlunsplit(("https", address.netloc, address.path.rstrip("/") + "/", "", ""))


def show_publish_review(root, digest):
    record = _load(root, digest)
    plan = record["plan"]
    print(f"Repository: {plan['repository']}\nDestination: {BRANCH}\nCommit: {plan['head']}\nBase: {plan['base']}")
    print("\nCommits included:\n" + plan["commits"])
    print("\nChanges included:\n" + (plan["diff"] or "No source changes relative to remote main."))
    print(f"\nPublish review SHA-256: {digest}")
    print(f"Publish this exact review: uv run python main.py --publish --execute --digest {digest}")
    return record


def prepare_publish(root):
    """Build and save an inspectable release review without remote writes."""
    head = _clean_head(root)
    identity = _identity(root)
    _check_workflow(root, head)
    _gh(root, "auth", "status")
    base = _remote_head(root, identity)
    _git(root, "fetch", "--no-tags", identity["fetch_url"], f"refs/heads/{BRANCH}")
    try:
        _git(root, "merge-base", "--is-ancestor", base, head)
    except ValueError:
        raise ValueError("Remote main is not an ancestor of this commit. Merge or rebase the intended changes and review again; publishing never force-pushes.") from None
    _validate(root)
    if _clean_head(root) != head or _identity(root) != identity:
        raise ValueError("Source or destination changed during validation. Prepare a new publishing review.")
    plan = {**identity, "head": head, "base": base, "branch": BRANCH, "workflow": WORKFLOW,
            "commits": _git(root, "log", "--oneline", f"{base}..{head}"),
            "diff": _git(root, "diff", "--no-ext-diff", "--no-textconv", base, head)}
    digest = _digest(plan)
    with _lock(root):
        path = _directory(root) / f"{digest}.json"
        if not path.exists():
            _save(root, {"digest": digest, "plan": plan, "status": "prepared",
                         "created_at": datetime.now(timezone.utc).isoformat()})
    return show_publish_review(root, digest)


def _runs(root, plan):
    # Repository-wide listing also works just after deploy.yml is first pushed,
    # before GitHub's workflow-name lookup has caught up with the new file.
    raw = _gh(root, "api", "--method", "GET", f"repos/{plan['repository']}/actions/runs",
              "-f", f"head_sha={plan['head']}", "-f", f"branch={BRANCH}", "-f", "per_page=50")
    return [{"databaseId": run["id"]} for run in json.loads(raw)["workflow_runs"]
            if run.get("head_sha") == plan["head"] and run.get("head_branch") == BRANCH
            and run.get("path", "").split("@")[0] == WORKFLOW
            and run.get("event") in {"push", "workflow_dispatch"}]


def _run_state(root, plan, run_id):
    run = json.loads(_gh(root, "run", "view", str(run_id), "--repo", plan["repository"],
                         "--json", "databaseId,headSha,headBranch,event,status,conclusion,url"))
    if run.get("headSha") != plan["head"] or run.get("headBranch") != BRANCH:
        raise ValueError("Workflow run does not match the reviewed commit and branch.")
    return run


def _verify_site(url, head):
    """Verify the actual served version, not merely a successful Actions run."""
    try:
        with urlopen(urljoin(url, "deployment.json"), timeout=15) as response:
            marker = json.load(response)
        if marker.get("commit") != head:
            return False
        with urlopen(url, timeout=15) as response:
            home = response.read(1_000_000).decode("utf-8")
        with urlopen(urljoin(url, "assets/styles.css"), timeout=15) as response:
            stylesheet = response.read(500_000)
        return "<html" in home.lower() and bool(stylesheet)
    except (OSError, ValueError, UnicodeError):
        return False


def _finish(root, record, *, wait):
    plan = record["plan"]
    deadline = time.monotonic() + (900 if wait else 0)
    previous = None
    while True:
        run = _run_state(root, plan, record["run_id"])
        record["run_url"] = run["url"]
        record["status"] = run["status"]
        _save(root, record)
        if run["status"] != previous:
            print(f"GitHub Pages: {run['status']} · {run['url']}", flush=True)
            previous = run["status"]
        if run["status"] == "completed":
            if run["conclusion"] != "success":
                record["status"] = "failed"
                _save(root, record)
                raise ValueError(f"Pages workflow finished with {run['conclusion']}. Inspect {run['url']}; no automatic rerun was started.")
            url = _pages(root, plan)
            verification_deadline = time.monotonic() + (120 if wait else 0)
            while True:
                if _verify_site(url, plan["head"]):
                    record.update(status="published", page_url=url,
                                  verified_at=datetime.now(timezone.utc).isoformat())
                    _save(root, record)
                    print(f"Published and verified: {url}")
                    return record
                if time.monotonic() >= verification_deadline:
                    record["status"] = "verification_pending"
                    _save(root, record)
                    raise ValueError("The workflow succeeded, but the live page and assets do not yet verify as the reviewed commit. Check --publish-status with this review digest.")
                time.sleep(5)
        if not wait or time.monotonic() >= deadline:
            print(f"Deployment is still {run['status']}. Resume with --publish-status {record['digest']}.")
            return record
        time.sleep(5)


def publish_portfolio(root, digest):
    """Publish an approved saved review; never commit, merge, or force-push."""
    with _lock(root):
        record = _load(root, digest)
        plan = record["plan"]
        if _clean_head(root) != plan["head"] or _identity(root) != {
                key: plan[key] for key in ("repository", "fetch_url", "push_url")}:
            raise ValueError("Commit or GitHub destination changed after review. Prepare a new publishing review.")
        _pages(root, plan)  # A failed setup check must happen before any push.
        remote = _remote_head(root, plan)
        if remote not in {plan["base"], plan["head"]}:
            raise ValueError("Remote main changed after review. Prepare a new publishing review.")
        record.setdefault("approved_at", datetime.now(timezone.utc).isoformat())
        _save(root, record)
        if remote != plan["head"]:
            record["status"] = "push_requested"
            _save(root, record)
            _git(root, "push", plan["push_url"], f"{plan['head']}:refs/heads/{BRANCH}")
            record["status"] = "pushed"
            _save(root, record)
        if record.get("run_id"):
            return _finish(root, record, wait=True)
        runs = _runs(root, plan)
        # An up-to-date main with no run needs manual dispatch; a new push already
        # starts one. Persist dispatch intent first so a retry cannot duplicate it.
        if not runs and record["status"] == "prepared" and plan["base"] == plan["head"]:
            record["status"] = "dispatch_requested"
            _save(root, record)
            _gh(root, "workflow", "run", Path(WORKFLOW).name, "--repo", plan["repository"], "--ref", BRANCH)
        deadline = time.monotonic() + 120
        while not runs:
            if time.monotonic() >= deadline:
                raise ValueError("No matching Pages run is visible yet. Check --publish-status before retrying; a push or dispatch may already have succeeded.")
            time.sleep(5)
            runs = _runs(root, plan)
        record["run_id"] = runs[0]["databaseId"]
        _save(root, record)
        return _finish(root, record, wait=True)


def publish_status(root, digest):
    """Refresh a saved release without pushing or dispatching a workflow."""
    with _lock(root):
        record = _load(root, digest)
        if not record.get("run_id"):
            runs = _runs(root, record["plan"])
            if not runs:
                print(f"No matching run yet. Saved publishing state: {record['status']}.")
                return record
            record["run_id"] = runs[0]["databaseId"]
            _save(root, record)
        return _finish(root, record, wait=False)


def publishing_skill():
    return (Path(__file__).parent / "publishing" / "SKILL.md").read_text(encoding="utf-8")
