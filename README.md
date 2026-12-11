# PortfolioAgent

Turns project notes into source-grounded portfolio pages through AI drafting, human review, and GitHub Pages publishing.

[See Catelyn's Live Portfolio (in progress)](https://camtheyam2005.github.io/portfolio-agent/)

## What it does

- **Skills:** Editorial art direction; reviewed GitHub Pages publishing.
- **Read-only agent tools:** `list_projects` — discovery; `read_project` — evidence; `get_design_direction` — style guidance.
- **Monitoring:** Input/output token counts, state traces, repeated-call and cycle detection, tool-call budgets.
- **Verification:** Literal source quotes, draft validation, bounded retries, SHA-256 approval, changed-file checks, live deployment verification.
- **Stack:** Python — CLI; WSL/Ubuntu — Linux environment; NVIDIA NIM/Nemotron — inference; LangChain — tool loop; LangGraph/SQLite — review state; uv — dependencies; pytest — tests; MkDocs Material — website; Git/GitHub Actions/Pages — versioning, CI, hosting; Docker — optional packaging; Codex — development assistance.

## Run with Docker

Install [Git](https://git-scm.com/downloads) and [Docker](https://docs.docker.com/get-docker/), then start Docker. Python 3.12, uv, and project dependencies are installed inside the image. On Windows, use WSL with Docker Desktop's WSL integration; these examples use Bash.

```bash
git clone https://github.com/camtheyam2005/portfolio-agent.git
cd portfolio-agent
docker build -t portfolio-agent .

# Discover projects; no API key needed.
docker run --rm portfolio-agent uv run --no-sync python main.py --list
```

To run the AI agent, create `.env` and set your own `NVIDIA_API_KEY`. An existing `.env` is preserved; credentials are supplied at runtime, not copied into the image.

```bash
test -f .env || cp .env.example .env
# Edit .env before continuing.
docker run --rm --env-file .env --env PORTFOLIO_KNOWLEDGE_DIR=/app/examples/knowledge portfolio-agent \
  uv run --no-sync python main.py fpga --dry-run
```

This prints a draft without changing the website. Replace `fpga` with another project slug. NVIDIA inference requires internet and model access, not a local GPU. The image uses synthetic notes in `examples/knowledge/`. Never copy private notes into the image; mount them read-only as shown below.

To preview the included website instead, run:

```bash
docker run --rm -p 127.0.0.1:8080:8000 portfolio-agent
```

Open `http://localhost:8080/`; press Ctrl+C to stop. The preview needs no API key. Containers started with `--rm` are removed after exit; saved reviews, usage logs, and approved page edits need persistent [volumes or bind mounts](https://docs.docker.com/engine/containers/run/#filesystem-mounts) at `/app/.portfolio-agent` and `/app/docs`. Use the host checkout for GitHub publishing. Docker is an alternative to the direct setup below, and is not used by GitHub Pages.

## Run directly in WSL

Use Python 3.12–3.14 in Ubuntu/WSL with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
cd ~/projects/portfolio-agent
uv sync --locked
test -f .env || cp .env.example .env
# Set NVIDIA_API_KEY in .env before drafting.
uv run python main.py --list
uv run python main.py fpga --dry-run
```

Live NVIDIA inference is the default; no local GPU is required. The default model is `nvidia/nemotron-3.5-super-vl-120b-a12b`; override it with `NVIDIA_MODEL` and `NVIDIA_BASE_URL`.

## Private notes and public samples

Public `examples/knowledge/` files are synthetic fixtures for CI and Docker, not personal project evidence. Store real notes outside the checkout, for example `~/.local/share/portfolio-agent/knowledge/PROJECT.md`, and set an **absolute** `PORTFOLIO_KNOWLEDGE_DIR` in your ignored `.env` or shell environment. Unset it to use the samples. A missing configured folder fails rather than silently substituting sample evidence.

For private notes in Docker (Bash), pass the key with `.env` and override the host path with a read-only mount:

```bash
docker run --rm --env-file .env \
  --env PORTFOLIO_KNOWLEDGE_DIR=/private-knowledge \
  --mount "type=bind,src=$HOME/.local/share/portfolio-agent/knowledge,dst=/private-knowledge,readonly" \
  portfolio-agent uv run --no-sync python main.py fpga --dry-run
```

Private notes are sent to NVIDIA for live drafting and retained in local review checkpoints. Full private source snapshots are omitted from new pages; drafts can still quote or disclose notes, so inspect the full diff before approving. `knowledge/PROJECT.md` in generated citations is a logical source label, not a public file path. Old pending reviews require a fresh proposal after this migration. Previously committed notes remain accessible in Git history and older deployments; this change does not erase them.

## Draft and review

Fresh checkouts use synthetic `examples/knowledge/PROJECT.md` samples. For your own notes, set an external source folder as described below. Use lowercase project slugs of letters, numbers, underscores or hyphens (maximum 64 characters).

```bash
uv run python main.py fpga --stage
uv run python main.py --review REVIEW_ID
uv run python main.py --approve REVIEW_ID --digest PAGE_SHA256
# Or decline the proposal:
uv run python main.py --reject REVIEW_ID
```

Default runs preview a draft. `--stage` saves a private review; approval writes only the reviewed project page. Changed notes or destination files require a fresh proposal. The model has no shell, filesystem-write, or GitHub tools.

Validation checks structure and literal evidence, not every factual claim. Review the prose yourself. Live drafting sends notes to NVIDIA. Keep private notes outside the checkout; keep credentials out of Git and private content out of `docs/`.

## Preview and publish

```bash
uv run mkdocs serve --dev-addr 127.0.0.1:8000
uv run python main.py --publish
# After reviewing the displayed release:
uv run python main.py --publish --execute --digest PUBLISH_SHA256
uv run python main.py --publish-status PUBLISH_SHA256
```

Preview at `http://localhost:8000/`. Publishing requires a clean committed checkout, authenticated GitHub CLI, and Pages configured for GitHub Actions. It tests and builds the site, pushes the reviewed commit to `main`, and verifies the workflow, live commit marker, homepage, and stylesheet. Page and release digests are separate. Failed deployments are reported without automatic reruns.

The public website is static, has search disabled, and needs no NVIDIA key. See the [publishing skill](portfolio_agent/publishing/SKILL.md) for setup and recovery, or use `--pr REVIEW_ID` to preview an optional draft-PR plan.

## Tracking and design

Token summaries appear on stderr; `.portfolio-agent/usage.jsonl` records per-attempt usage without prompts, responses, or credentials. Missing counts are unknown, not zero; partial counts and offline demonstrations are labeled. Counts are not cost estimates. Private reviews use local, unencrypted SQLite checkpoints; this CLI is intended for a trusted single-user workstation.

The [design skill](portfolio_agent/design/SKILL.md) guides editorial layouts and concise copy; `--design-brief` displays it. Edit pages in `docs/`, templates in `overrides/`, and covers through `extra.project_art` in `mkdocs.yml`. Poster covers are labeled placeholders; the electrochemistry, impedance, and LED studies remain illustrative and require verification.

## Development

```bash
uv run pytest -q
uv run python main.py fpga --offline --dry-run
uv run mkdocs build --strict
```

Offline mode is a scripted demo, not a connectivity test. Tests and static builds require no API key. Runtime code lives in `main.py`, `agent_monitor.py`, and `portfolio_agent/`; dependencies are locked in `uv.lock`.
