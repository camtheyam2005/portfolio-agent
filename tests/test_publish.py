"""Exercise real local Git transitions with fake GitHub responses; no remote writes."""
import io
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

import main
from portfolio_agent import publish


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                          text=True).stdout.strip()


def test_publisher_refuses_tracked_legacy_private_notes(release):
    root = release["root"]
    (root / "knowledge").mkdir()
    (root / "knowledge/private.md").write_text("Private source must not ship")
    git(root, "add", "knowledge/private.md")
    git(root, "commit", "-m", "Accidentally track legacy notes")
    with pytest.raises(ValueError, match="Legacy/private knowledge"):
        publish._check_workflow(root, git(root, "rev-parse", "HEAD"))


@pytest.fixture
def release(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    root = tmp_path / "project"
    remote.mkdir()
    root.mkdir()
    git(remote, "init", "--bare", "--initial-branch=main")
    git(root, "init", "--initial-branch=main")
    git(root, "config", "user.name", "Publishing Test")
    git(root, "config", "user.email", "test@example.invalid")
    # Keep all actual Git network operations inside the test's bare repository.
    url = "https://github.com/example/portfolio.git"
    git(root, "config", f"url.{remote.as_uri()}.insteadOf", url)
    git(root, "remote", "add", "origin", url)
    (root / ".gitignore").write_text(".portfolio-agent/\nsite/\n")
    (root / "docs").mkdir()
    (root / "docs/index.md").write_text("# Initial portfolio\n")
    workflow = root / publish.WORKFLOW
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: Deploy GitHub Pages\non:\n  push:\n    branches: [main]\n  workflow_dispatch:\njobs: {}\n")
    git(root, "add", ".gitignore", "docs/index.md", publish.WORKFLOW)
    git(root, "commit", "-m", "Initial site")
    git(root, "push", "origin", "main")
    base = git(root, "rev-parse", "HEAD")
    git(root, "switch", "-c", "reviewed-design")
    (root / "docs/index.md").write_text("# Reviewed portfolio\n")
    git(root, "add", "docs/index.md")
    git(root, "commit", "-m", "Refine portfolio")
    state = {"root": root, "remote": remote, "base": base,
             "head": git(root, "rev-parse", "HEAD"), "gh_calls": [],
             "validations": [], "runs": True, "conclusion": "success",
             "run_status": "completed", "pages": True, "verified": True}

    def gh(root, *args):
        state["gh_calls"].append(args)
        if args == ("auth", "status"):
            return "authenticated"
        if args == ("api", "repos/example/portfolio/pages"):
            if not state["pages"]:
                raise ValueError("not available")
            return json.dumps({"build_type": "workflow", "html_url": state.get("page_url", "https://example.github.io/portfolio/")})
        if args[:3] == ("api", "--method", "GET"):
            return json.dumps({"workflow_runs": [{"id": 123, "head_sha": state["head"],
                "head_branch": "main", "path": publish.WORKFLOW, "event": "push"}]
                if state["runs"] else []})
        if args[:2] == ("run", "view"):
            return json.dumps({"databaseId": 123, "headSha": state.get("run_head", state["head"]),
                "headBranch": "main", "status": state["run_status"], "conclusion": state["conclusion"],
                "url": "https://github.com/example/portfolio/actions/runs/123"})
        if args[:2] == ("workflow", "run"):
            state["runs"] = True
            return ""
        pytest.fail(f"Unexpected GitHub call: {args}")

    monkeypatch.setattr(publish, "_gh", gh)
    original_repository = publish._repository
    # Git expands insteadOf in get-url. Allow only this isolated test remote;
    # production still rejects file URLs and credential-bearing remotes.
    monkeypatch.setattr(publish, "_repository", lambda value:
                        "example/portfolio" if value == remote.as_uri() else original_repository(value))
    monkeypatch.setattr(publish, "_validate", lambda root: state["validations"].append(root))
    monkeypatch.setattr(publish, "_verify_site", lambda url, head: state["verified"])
    monkeypatch.setattr(publish.time, "sleep", lambda seconds: None)
    return state


def test_prepare_reviews_exact_diff_and_does_not_push(release, capsys):
    record = publish.prepare_publish(release["root"])
    assert git(release["remote"], "rev-parse", "refs/heads/main") == release["base"]
    assert record["plan"]["head"] == release["head"]
    assert "-# Initial portfolio" in record["plan"]["diff"]
    assert "+# Reviewed portfolio" in record["plan"]["diff"]
    assert release["validations"] == [release["root"]]
    assert not any(call[:2] == ("workflow", "run") for call in release["gh_calls"])
    assert "Publish review SHA-256" in capsys.readouterr().out
    assert publish.show_publish_review(release["root"], record["digest"]) == record


def test_publish_pushes_reviewed_commit_and_verifies_it_without_switching_branch(release):
    record = publish.prepare_publish(release["root"])
    result = publish.publish_portfolio(release["root"], record["digest"])
    assert git(release["remote"], "rev-parse", "refs/heads/main") == release["head"]
    assert git(release["root"], "branch", "--show-current") == "reviewed-design"
    assert result["status"] == "published"
    assert result["run_id"] == 123
    assert result["page_url"] == "https://example.github.io/portfolio/"
    assert result["approved_at"] and result["verified_at"]
    # A resumed call reuses the same run and cannot dispatch a second release.
    publish.publish_portfolio(release["root"], record["digest"])
    assert not any(call[:2] == ("workflow", "run") for call in release["gh_calls"])


@pytest.mark.parametrize("change", ["dirty", "head", "origin", "push_url", "remote"])
def test_changes_after_review_block_publication(release, change):
    root = release["root"]
    record = publish.prepare_publish(root)
    if change == "dirty":
        (root / "unreviewed.txt").write_text("New work")
    elif change == "head":
        git(root, "commit", "--allow-empty", "-m", "Unreviewed commit")
    elif change == "origin":
        git(root, "remote", "set-url", "origin", "https://github.com/another/destination.git")
    elif change == "push_url":
        git(root, "remote", "set-url", "--push", "origin", "https://github.com/another/destination.git")
    else:
        git(root, "commit", "--allow-empty", "-m", "Concurrent update")
        newer = git(root, "rev-parse", "HEAD")
        git(root, "push", "origin", f"{newer}:refs/heads/main")
        git(root, "reset", "--soft", release["head"])
    before = git(release["remote"], "rev-parse", "refs/heads/main")
    with pytest.raises(ValueError):
        publish.publish_portfolio(root, record["digest"])
    assert git(release["remote"], "rev-parse", "refs/heads/main") == before


def test_missing_pages_configuration_blocks_push(release):
    record = publish.prepare_publish(release["root"])
    release["pages"] = False
    with pytest.raises(ValueError, match="Settings > Pages"):
        publish.publish_portfolio(release["root"], record["digest"])
    assert git(release["remote"], "rev-parse", "refs/heads/main") == release["base"]


def test_same_main_dispatches_once_and_then_reuses_run(release):
    git(release["root"], "push", "origin", f"{release['head']}:refs/heads/main")
    release["runs"] = False
    record = publish.prepare_publish(release["root"])
    publish.publish_portfolio(release["root"], record["digest"])
    publish.publish_portfolio(release["root"], record["digest"])
    assert sum(call[:2] == ("workflow", "run") for call in release["gh_calls"]) == 1


def test_uncertain_dispatch_is_not_repeated(release, monkeypatch):
    git(release["root"], "push", "origin", f"{release['head']}:refs/heads/main")
    record = publish.prepare_publish(release["root"])
    release["runs"] = False
    original = publish._gh
    dispatches = []

    def gh(root, *args):
        if args[:2] == ("workflow", "run"):
            dispatches.append(args)
            raise ValueError("Connection lost after submitting")
        return original(root, *args)

    monkeypatch.setattr(publish, "_gh", gh)
    with pytest.raises(ValueError, match="Connection lost"):
        publish.publish_portfolio(release["root"], record["digest"])
    assert publish._load(release["root"], record["digest"])["status"] == "dispatch_requested"
    release["runs"] = True
    publish.publish_portfolio(release["root"], record["digest"])
    assert len(dispatches) == 1


def test_failed_workflow_is_reported_without_automatic_rerun(release):
    record = publish.prepare_publish(release["root"])
    release["conclusion"] = "failure"
    with pytest.raises(ValueError, match="finished with failure"):
        publish.publish_portfolio(release["root"], record["digest"])
    assert publish._load(release["root"], record["digest"])["status"] == "failed"
    with pytest.raises(ValueError, match="finished with failure"):
        publish.publish_status(release["root"], record["digest"])
    assert not any(call[:2] == ("workflow", "run") for call in release["gh_calls"])


def test_status_refresh_never_pushes_or_dispatches_and_checks_exact_run(release):
    record = publish.prepare_publish(release["root"])
    release["run_status"] = "in_progress"
    result = publish.publish_status(release["root"], record["digest"])
    assert result["status"] == "in_progress"
    assert git(release["remote"], "rev-parse", "refs/heads/main") == release["base"]
    assert not any(call[:2] == ("workflow", "run") for call in release["gh_calls"])
    release["run_head"] = "0" * 40
    with pytest.raises(ValueError, match="does not match"):
        publish.publish_status(release["root"], record["digest"])


def test_successful_actions_does_not_claim_unverified_site_is_live(release):
    record = publish.prepare_publish(release["root"])
    release["verified"] = False
    with pytest.raises(ValueError, match="do not yet verify"):
        publish.publish_status(release["root"], record["digest"])
    assert publish._load(release["root"], record["digest"])["status"] == "verification_pending"


def test_tampered_or_missing_approval_never_calls_github(release):
    record = publish.prepare_publish(release["root"])
    path = release["root"] / ".portfolio-agent/publishing" / f"{record['digest']}.json"
    changed = json.loads(path.read_text())
    changed["plan"]["repository"] = "another/repository"
    path.write_text(json.dumps(changed))
    release["gh_calls"].clear()
    with pytest.raises(ValueError, match="review changed"):
        publish.publish_portfolio(release["root"], record["digest"])
    with pytest.raises(ValueError, match="exact 64-character"):
        publish.publish_portfolio(release["root"], "../outside")
    assert release["gh_calls"] == []


def test_dirty_preparation_and_committed_credentials_are_rejected(release):
    root = release["root"]
    (root / ".env").write_text("PRIVATE=test\n")
    with pytest.raises(ValueError, match="clean checkout"):
        publish.prepare_publish(root)
    git(root, "add", ".env")
    git(root, "commit", "-m", "Accidental local config")
    with pytest.raises(ValueError, match="credentials"):
        publish.prepare_publish(root)


def test_cli_requires_approval_and_does_not_invoke_model(release, monkeypatch, capsys):
    monkeypatch.setattr(main, "BASE_DIR", release["root"])
    monkeypatch.setattr(main, "ChatNVIDIA", lambda **kwargs: pytest.fail("Unexpected inference"))
    main.main(["--publish"])
    review = next((release["root"] / ".portfolio-agent/publishing").glob("*.json")).stem
    main.main(["--publish", "--digest", review])
    assert git(release["remote"], "rev-parse", "refs/heads/main") == release["base"]
    with pytest.raises(SystemExit):
        main.main(["--publish", "--execute"])
    main.main(["--publish", "--execute", "--digest", review])
    assert "Published and verified" in capsys.readouterr().out


@pytest.mark.parametrize("args", [
    ["--publish", "fpga"], ["--publish", "--offline"], ["--publish", "--list"],
    ["--publish-status", "0" * 64, "--execute"], ["--design-brief", "--publish"],
])
def test_cli_rejects_conflicting_modes(args):
    with pytest.raises(SystemExit):
        main.main(args)


def test_skill_can_be_read_without_network_or_storage(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(main, "BASE_DIR", tmp_path)
    main.main(["--publish-skill"])
    assert capsys.readouterr().out.strip() == publish.publishing_skill().strip()
    assert not list(tmp_path.iterdir())


def test_live_verification_requires_commit_homepage_and_stylesheet(monkeypatch):
    head = "1" * 40
    payloads = {"https://example.github.io/portfolio/deployment.json": json.dumps({"commit": head}).encode(),
                "https://example.github.io/portfolio/": b"<!doctype html><html></html>",
                "https://example.github.io/portfolio/assets/styles.css": b"body { color: black; }"}
    requests = []

    def fetch(url, timeout):
        requests.append(url)
        return io.BytesIO(payloads[url])

    monkeypatch.setattr(publish, "urlopen", fetch)
    assert publish._verify_site("https://example.github.io/portfolio/", head)
    assert len(requests) == 3
    payloads[requests[0]] = json.dumps({"commit": "another-commit"}).encode()
    assert not publish._verify_site("https://example.github.io/portfolio/", head)


def test_review_store_rejects_symlinked_directory(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / ".portfolio-agent").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="Unsafe"):
        publish.show_publish_review(tmp_path, "0" * 64)
    assert not list(outside.iterdir())


@pytest.mark.parametrize("url", ["file:///tmp/repository", "https://token@github.com/owner/repo",
                                  "https://github.com.attacker.invalid/owner/repo", "--all"])
def test_only_credential_free_github_destinations_are_accepted(url):
    with pytest.raises(ValueError, match="credential-free"):
        publish._repository(url)


def test_validation_failure_cannot_create_an_approved_release_or_push(release, monkeypatch):
    def fail(root):
        raise ValueError("Local test failure")

    monkeypatch.setattr(publish, "_validate", fail)
    with pytest.raises(ValueError, match="Local test failure"):
        publish.prepare_publish(release["root"])
    assert not (release["root"] / ".portfolio-agent").exists()
    assert git(release["remote"], "rev-parse", "refs/heads/main") == release["base"]


def test_workflow_discovery_ignores_other_commits_branches_events_and_workflows(tmp_path, monkeypatch):
    head = "1" * 40
    matching = {"id": 5, "head_sha": head, "head_branch": "main",
                "event": "push", "path": publish.WORKFLOW}
    rows = [{**matching, "id": 1, "head_sha": "2" * 40},
            {**matching, "id": 2, "head_branch": "another-branch"},
            {**matching, "id": 3, "event": "pull_request"},
            {**matching, "id": 4, "path": ".github/workflows/ci.yml"}, matching]
    monkeypatch.setattr(publish, "_gh", lambda *args: json.dumps({"workflow_runs": rows}))
    assert publish._runs(tmp_path, {"repository": "example/portfolio", "head": head}) == [{"databaseId": 5}]


def test_concurrent_publish_is_rejected_before_network_operations(release):
    record = publish.prepare_publish(release["root"])
    lock = release["root"] / ".portfolio-agent/publishing/publish.lock"
    lock.write_text("another-process")
    release["gh_calls"].clear()
    with pytest.raises(ValueError, match="Another publishing command"):
        publish.publish_portfolio(release["root"], record["digest"])
    assert lock.read_text() == "another-process"
    assert release["gh_calls"] == []


def test_pending_run_can_be_resumed_after_bounded_wait(release, monkeypatch):
    record = publish.prepare_publish(release["root"])
    release["run_status"] = "waiting"
    ticks = iter([0, 1000, 2000])
    monkeypatch.setattr(publish.time, "monotonic", lambda: next(ticks))
    result = publish.publish_portfolio(release["root"], record["digest"])
    assert result["status"] == "waiting"
    assert result["run_id"] == 123
    assert git(release["remote"], "rev-parse", "refs/heads/main") == release["head"]


def test_deploy_workflow_actually_writes_a_valid_commit_marker(tmp_path):
    workflow = yaml.load((Path(__file__).resolve().parents[1] / publish.WORKFLOW).read_text(),
                         Loader=yaml.BaseLoader)
    step = next(step for step in workflow["jobs"]["build"]["steps"]
                if step.get("name") == "Record the deployed source commit")
    program = step["run"].split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    (tmp_path / "site").mkdir()
    subprocess.run([sys.executable, "-c", program], cwd=tmp_path,
                   env={"PORTFOLIO_COMMIT": "1" * 40}, check=True)
    assert json.loads((tmp_path / "site/deployment.json").read_text()) == {"commit": "1" * 40}


def test_subprocess_timeouts_do_not_leak_request_details(tmp_path, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("git", 1, stderr=b"private-request-details")

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ValueError) as error:
        publish._run(tmp_path, ["git", "push"])
    assert "private-request-details" not in str(error.value)


def test_pages_http_metadata_is_verified_over_https(release):
    release["page_url"] = "http://example.github.io/portfolio/"
    assert publish._pages(release["root"], {"repository": "example/portfolio"}) == "https://example.github.io/portfolio/"


def test_pages_url_with_embedded_credentials_is_rejected(release):
    release["page_url"] = "https://private-value@example.github.io/portfolio/"
    with pytest.raises(ValueError, match="valid HTTPS"):
        publish._pages(release["root"], {"repository": "example/portfolio"})
