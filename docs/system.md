# Inside PortfolioAgent

An engineering portfolio is a collection of claims. This tool keeps the source
material and the decision to publish close to those claims.

## Three layers, three responsibilities

| Layer | Responsibility in this implementation |
| :--- | :--- |
| NVIDIA NIM | Real inference using configurable `ChatNVIDIA`. The default remains `nvidia/nemotron-3.5-super-vl-120b-a12b` from the original project. |
| LangChain | A bounded tool-calling agent discovers project names and reads local Markdown notes. Existing loop monitoring is preserved. |
| LangGraph | The outer workflow validates, retries once, persists review state when requested, interrupts for approval, and resumes without regenerating the draft. |

LangChain's agent already uses LangGraph. The explicit outer graph adds a
durable human approval boundary across CLI invocations.

## The path from note to page

1. **Retrieve:** resolve a validated slug in public `examples/knowledge/` or a configured external private folder and snapshot its hash. Full private notes are not embedded in pages.
2. **Draft:** call the model with only read-only tools. Successful source retrieval is required.
3. **Validate:** check structure, exact source quotes, citation, verification labeling,
   size, and unsafe markup. Retry once on validation failure.
4. **Review:** inspect the complete diff and the proposed page's SHA-256 digest.
5. **Approve or reject:** approval applies only to that digest. Rejection leaves the site untouched.
6. **Write:** recheck source and destination, then atomically replace only the approved project page.

## Use the real NVIDIA model

From the WSL project directory, with `NVIDIA_API_KEY` in your existing `.env`:

```bash
# Install dependencies, list projects, stage a draft, review it, and approve its exact digest.
uv sync --locked
uv run python main.py --list
uv run python main.py fpga --stage
uv run python main.py --review REVIEW_ID
uv run python main.py --approve REVIEW_ID --digest PAGE_SHA256
```

The website is static MkDocs content. NVIDIA inference runs in the Python CLI;
no API key is included in the browser. `--offline` is a separate test/demo mode
using scripted model messages through the same LangChain tools.

## A consistent visual voice

The agent's `get_design_direction` tool reads the maintained
`portfolio_agent/design/SKILL.md` brief. It guides concise, scannable case studies
and an editorial visual identity, while project facts still come from source
notes. It is a third read-only tool; it cannot edit templates or publish pages.
Run `uv run python main.py --design-brief` to read the brief without inference.
The template and stylesheet apply the visual treatment to reviewed Markdown.

## Review is still an engineering decision

An exact quote demonstrates access to the source. It does not prove that every
surrounding sentence follows from it. Human review must still check factual
claims, attribution, omissions, and completion status. The model receives a
prompt to treat documents as data; prompt injection resistance is not a formal
guarantee. The model has no write, shell, network retrieval, or GitHub tools.

## Publishing is deliberate

The optional GitHub CLI helper prints a single-page command plan. A separate
explicit execution flag and matching digest authorize the branch, commit, push,
and draft pull request. It requires a clean checkout except for the approved
page. GitHub Actions deploys only after changes reach the default branch.

For a complete site release, `--publish` checks a clean committed checkout, runs
tests and a strict build, and saves a review of the exact commit range and GitHub
destination. After inspecting it, `--publish --execute --digest SHA256` authorizes
that release. It uses a normal fast-forward push and follows the Pages workflow.
`--publish-status SHA256` checks an existing release without starting another one.

The publisher verifies the deployed commit using the site's `deployment.json`,
then checks the homepage and stylesheet. It cannot report an unverified page as
published successfully. This capability belongs to the review-first CLI, while the
model's three drafting tools remain read-only.

## Private evidence

Public samples live in `examples/knowledge/`; real notes belong outside the checkout.
Set `PORTFOLIO_KNOWLEDGE_DIR` to their absolute folder in local configuration.
The source location and content hash are bound to each review. Switching folders
or editing notes requires a fresh draft. Full private source snapshots are omitted
from published proposals; quotations still require human privacy review. Local
checkpoints retain notes and must remain private. Existing public case studies
are preserved; the public source index now contains synthetic examples only.
