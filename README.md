# PortfolioAgent

## At a glance

- **Function:** Project notes → grounded drafts → human review → portfolio updates
- **Skills:** Editorial art direction; reviewed GitHub Pages publishing
- **Agent tools:** `list_projects` — discovery; `read_project` — evidence; `get_design_direction` — style guidance
- **Monitoring:** Token counts; state traces; repetition/cycle detection; call budgets
- **Verification:** Exact source quotes; draft checks; hash-bound approval; live commit checks
- **Software:** Python — CLI; WSL/Ubuntu — Linux environment; NVIDIA NIM/Nemotron — inference; LangChain — tool loop; LangGraph/SQLite — workflow/checkpoints; uv — dependencies; pytest — tests; MkDocs Material — website; Git/GitHub Actions/Pages — versioning/CI/hosting; Docker — optional container; Codex — development assistance


A runnable continuation of Catelyn Yam's existing WSL project: the same
NVIDIA Nemotron model, LangChain read-only tools, and loop guard, now wrapped
in a durable LangGraph review workflow and a MkDocs Material portfolio.

**Real NVIDIA inference is the default.** The website is static; the Python CLI
calls NVIDIA and prepares pages for review. Your API key never goes to the browser.
The original `knowledge/fpga.md`, `knowledge/portfolio-agent.md`, existing case
studies, and `agent_monitor.py` are preserved.

## Start in Ubuntu / WSL

```bash
# Install the locked environment, preserve local credentials, then discover and draft projects.
cd ~/projects/portfolio-agent
# Install uv if needed: https://docs.astral.sh/uv/getting-started/installation/
uv sync --locked
# Fresh checkout only; preserve an existing .env:
test -f .env || cp .env.example .env
# Edit .env locally and set NVIDIA_API_KEY. Never commit it.
uv run python main.py --list
uv run python main.py fpga
```

Python 3.12 is pinned for new environments; Python 3.12–3.14 is supported.
`uv.lock` records the resolved dependencies. No local GPU or CUDA installation
is needed for NVIDIA-hosted inference. Existing venvs can still use
`python -m pip install -e .` and `python main.py --list`.

The default remains `nvidia/nemotron-3.5-super-vl-120b-a12b`.
`NVIDIA_MODEL` and `NVIDIA_BASE_URL` override it. Select a tool-capable model
available to your NVIDIA account. Existing API keys/settings remain in `.env`.
The endpoint defaults to `https://integrate.api.nvidia.com/v1`.
For an installed CLI used elsewhere, export `PORTFOLIO_ROOT` to this checkout;
`uv run portfolio-agent --list` also works from the project root.

## Draft with the real model, then approve

```bash
# Generate a proposal, retain a review, and explicitly approve or reject that proposal.
# Default: live inference, prints draft + diff, saves only usage metrics.
uv run python main.py fpga --dry-run

# Retain a private review checkpoint. The website is still unchanged.
uv run python main.py fpga --stage --prompt "Write for engineering recruiters."
# Substitute the ID and digest printed by the tool:
uv run python main.py --review REVIEW_ID
uv run python main.py --approve REVIEW_ID --digest PAGE_SHA256
# Or reject without changing the website:
uv run python main.py --reject REVIEW_ID
```

A review shows the complete diff and page SHA-256. Approval is bound to those
exact bytes. Source and destination hashes are checked again before an atomic
write to `docs/PROJECT.md`. A changed source or destination requires a fresh
proposal. The exact, HTML-escaped source snapshot travels inside an approved
page, so evidence does not depend on a separately updated file.

`--stage` stores notes and draft in the ignored `.portfolio-agent/reviews.sqlite3`
with restrictive initial permissions. It is private local data, not encrypted.
Review commands resume the graph across processes without another model call.
The default dry run uses only an in-memory checkpointer.

## Track token usage

Each drafting attempt prints a token summary to stderr and appends a JSON record
to `.portfolio-agent/usage.jsonl`, including dry runs and offline demonstrations.
This directory is already ignored by Git. Records contain a UTC timestamp, unique
attempt ID, project, configured model, retry flag, success/error status, model-call
count, and provider-reported input/output/total tokens and available token details.
Prompts, retrieved notes, model responses, credentials, and error messages are not
included. Newly created usage files have owner-only permissions on Linux.

Counts cover all model calls in the attempt, including calls before an error or
loop-guard stop. `usage_status` is `complete`, `partial`, `unavailable`, or `offline`.
Unavailable counts are `null`, not zero; partial totals cover only calls with
reported usage. An error without provider counts cannot be measured. Offline
demonstrations do not measure real inference usage. A workflow validation retry
gets its own record with `is_retry: true`; `success` means draft generation returned,
not that the outer validation or human approval succeeded.

```bash
# Inspect local usage records and redirect token summaries away from normal draft output.
# Inspect the latest records:
tail -n 5 .portfolio-agent/usage.jsonl
# Keep token summaries separate from normal CLI output:
uv run python main.py fpga --dry-run 2>usage-summary.log
```

The 16,384-token setting limits generation per model call, not total run usage.
Use provider-reported output counts to include reasoning as accounted for by the
endpoint. Token totals are measurements, not cost estimates. Logging failures
print a warning without discarding the draft or replacing an existing error.

## Portfolio art direction

The portfolio uses an original editorial identity: self-hosted DM Sans and
Instrument Serif, paper and ink colors, a restrained red accent, asymmetric work
galleries, and five original SVG poster placeholders. All covers are visibly
labeled placeholders. Replace them with verified project images in
`docs/assets/posters/` and update `extra.project_art` in `mkdocs.yml`; the templates
apply the selected cover consistently to case-study pages.

`get_design_direction` is a read-only LangChain tool registered alongside the
project discovery and retrieval tools. Its maintained skill is
`portfolio_agent/design/SKILL.md`. The drafting prompt asks the model to consult
it; the offline demo also exercises the tool. It guides concise, editorial copy
while keeping the existing plain-Markdown, source, and approval requirements.
It does not give the model filesystem writes or publish the website.

```bash
uv run python main.py --design-brief
```

The checked inspiration list and additional UI/UX research live in
`portfolio_agent/design/references.md`. References inform hierarchy and browsing;
their identities, source code, compositions, and artwork are not copied.

## Add project evidence

Create `knowledge/my-project.md` using a lowercase slug (letters, numbers,
underscores or hyphens; at most 64 characters). Document objectives, status,
individual contributions, architecture, and only measured results you can support.
Then run `uv run python main.py my-project --stage`.

The supplied FPGA and PortfolioAgent notes are real existing project context.
The electrochemistry PCB/automation, impedance interface, and LED PCB files
are **illustrative, verify-before-publication scaffolds** based only on project
topics. They assert no component values, measurements, completed milestones,
employment history, or performance outcomes. The home-page board art is a
conceptual SVG, not an actual project schematic.

## Show the website

```bash
# Preview the portfolio locally or generate the deployable static site.
uv run mkdocs serve --dev-addr 127.0.0.1:8000
# Open http://localhost:8000/ in Windows or Linux.
# Static output:
uv run mkdocs build --strict
```

The responsive site includes a custom home page, project index, five case
studies, the workflow explanation, and evidence index. Site search is disabled.
The existing FPGA and PortfolioAgent case studies remain intact. Static
`docs/sources/` pages are sample snapshots; newly generated pages contain their
own exact source snapshot. Review the source pages before publishing private notes.

## Test without an API key

```bash
# Run offline behavior checks, exercise scripted tool calls, and strictly build the site.
uv run pytest -q
uv run python main.py fpga --offline --dry-run
uv run mkdocs build --strict
```

`--offline` is explicitly a test/demo mode. Its fake model issues real
LangChain `list_projects` and `read_project` tool calls, then quotes notes
verbatim. It does not verify NVIDIA connectivity and is never selected by default.
Tests cover tool loops and budgets, traversal and symlinks, successful retrieval,
unsafe markup, fabricated quotes, bounded retries, no default write, rejection,
digest-bound approval, changed-file conflicts, SQLite resume, and PR dry runs.
No tests contact NVIDIA or require a secret.

## Why this architecture

- **NVIDIA NIM / ChatNVIDIA:** configurable hosted inference. No self-hosted GPU stack.
- **LangChain create_agent:** model-selected, schema-described, read-only tool calls.
- **Existing loop monitor:** state/tool tracing, repetition/cycle detection, budgets.
- **Outer LangGraph:** retrieve → generate → validate (one retry) → interrupt for
  human approval → guarded write. LangChain agents already use LangGraph; the
  outer graph adds durable review state and deterministic publication controls.
- **Local Markdown retrieval:** a small corpus needs neither a vector database
  nor embeddings. Only top-level knowledge files can be read, each at most 100 KB.
- **uv + MkDocs:** reproducible Python tooling and a portable, static portfolio.

The model has no shell, arbitrary file read, write, web fetch, or GitHub tools.
Slugs, paths, symlinks, source size, exact quotes, citations, verification
notices, unsafe generated markup, and common secret patterns are checked in
Python. Tools refuse common key patterns; this is not comprehensive secret
scanning. Only intentionally shareable notes belong in `knowledge/`.
Live inference sends retrieved notes to your configured NVIDIA endpoint.

Validation is structural and checks literal evidence; it does not prove all
prose is entailed by the source. Human factual review remains required.
Prompt injection resistance relies partly on model instructions; read-only
capabilities limit side effects. The approval CLI and local checkpoint store
are for a trusted single-user workstation, not an authenticated multi-user
service or a defense against concurrent malicious filesystem changes.

## Optional GitHub draft PR

First commit your implementation separately. Approve a generated page and
leave the checkout clean except that one page, with nothing staged. Install
GitHub CLI and authenticate yourself with `gh auth login`.

```bash
# Inspect the single-page GitHub plan before explicitly authorizing its execution.
uv run python main.py --pr REVIEW_ID
# Inspect the displayed commands; this is a separate approval from local writing:
uv run python main.py --pr REVIEW_ID --execute --digest PAGE_SHA256
```

The helper creates a new branch, stages only the approved page, commits,
pushes to `origin`, and opens a draft PR. Unknown local changes or staged
files block execution. Supported origins are on github.com. No GitHub action
runs unless explicitly requested with `--execute` and the matching digest.
If a git command fails, completed steps remain visible for manual recovery;
the helper never resets, deletes branches, or force-pushes.

The PR helper prepares a draft pull request. The separate publishing command
below can publish an explicitly reviewed commit to GitHub Pages.
`.github/workflows/ci.yml` tests and strictly builds on pushes/PRs.
`.github/workflows/deploy.yml` repeats verification and deploys on `main`.
Enable repository Settings → Pages → Source: GitHub Actions after review and
merge. The publisher and workflow both target `main`; another destination branch
requires updating both `publish.BRANCH` and `deploy.yml` together.
Never put the NVIDIA key in Pages or CI: site building is fully offline.

## Publish GitHub Pages after review

The `publish-portfolio` skill is maintained in
`portfolio_agent/publishing/SKILL.md`. Read it with
`uv run python main.py --publish-skill`. Publishing is wired into the CLI after
human review; mutating GitHub functions are not exposed to the drafting model.

One-time setup: authenticate GitHub CLI in WSL with `gh auth login`, and enable
repository **Settings → Pages → Source → GitHub Actions**. Pages must be available
for your repository and account. The command reports unavailable settings without
changing visibility or enabling Pages automatically. If GitHub rejects a workflow
file push because the OAuth token lacks workflow scope, use
`gh auth refresh -h github.com -s workflow` in WSL.

First review and commit only the intended implementation/site changes. Generated
pages should already have passed their local approval step. The publisher requires
a clean checkout: it never automatically stages, commits, or merges unrelated work.

```bash
# Prepare a release review: test, build, and display the exact source diff.
uv run python main.py --publish

# Read the saved review again, using the SHA-256 printed above.
uv run python main.py --publish --digest PUBLISH_SHA256

# After reviewing, authorize that exact commit and GitHub destination.
uv run python main.py --publish --execute --digest PUBLISH_SHA256

# Check a pending/interrupted deployment without pushing or dispatching again.
uv run python main.py --publish-status PUBLISH_SHA256
```

The publishing SHA-256 binds the repository, origin URLs, base commit, destination,
reviewed commit, and displayed changes. It differs from a single page's SHA-256.
Edits, a new local commit, a changed destination, or unexpected remote main changes
require a fresh review. A normal fast-forward push sends the approved commit to
main without switching your local branch. GitHub branch protection still applies;
use the repository's PR/merge process when required, then prepare a new review.

Publishing follows the exact commit's Pages run and records state privately under
`.portfolio-agent/publishing/`. It reuses a matching run, or dispatches once if main
is already current and has no matching run. Failed runs are reported without
automatic reruns. Interrupted commands can be checked with `--publish-status`.
A process killed before cleanup may leave `publish.lock`; verify that no publisher
is running before removing that one local lock file.

The workflow writes `deployment.json` into the built site. A publication is reported
as verified only when its workflow succeeds, this live marker matches the reviewed
commit, and the homepage and stylesheet load. Pending verification and failed
workflows are reported separately. The public website remains a static site.

## Optional container

```bash
# Build the optional image, serve it, or supply runtime credentials for a live draft.
docker build -t portfolio-agent .
docker run --rm -p 8000:8000 portfolio-agent
# Live draft with a runtime-provided key, never baked into the image:
docker run --rm --env-file .env portfolio-agent uv run --no-sync python main.py fpga
```

The image serves the static website by default. For durable CLI approval,
use the WSL checkout directly or mount the project and private checkpoint
storage into the container. Docker is optional and not needed for development.

## Project map

```text
main.py                    Existing NVIDIA agent and CLI entry
agent_monitor.py           Existing state tracing and loop guard
portfolio_agent/           Safety, scripted test model, workflow, CLI, PR helper
knowledge/                 Allowlisted project notes (not secrets)
docs/                      Portfolio pages, CSS/SVG, sample evidence snapshots
overrides/                 MkDocs Material template customization
mkdocs.yml                 Website navigation and theme
tests/                     Offline behavioral tests
.github/workflows/         Linux tests, strict site build, Pages deployment
pyproject.toml / uv.lock    Dependencies and reproducible environment
```

Integration references: [ChatNVIDIA](https://docs.langchain.com/oss/python/integrations/chat/nvidia_ai_endpoints),
[LangChain agents](https://docs.langchain.com/oss/python/langchain/agents),
[LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).
