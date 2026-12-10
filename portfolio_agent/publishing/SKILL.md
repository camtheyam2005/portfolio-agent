---
name: publish-portfolio
description: Prepare, review, publish, and verify Catelyn Yam's MkDocs portfolio on GitHub Pages using the existing git and GitHub Actions workflow when publication is requested.
---

# Publish the portfolio

Use the existing WSL checkout at `~/projects/portfolio-agent`, or the checkout
explicitly identified by the user. The current origin is
`camtheyam2005/portfolio-agent`; inspect the actual origin rather than assuming
the destination. The publishing implementation is `portfolio_agent/publish.py`.

## Prepare an exact review

The publisher operates on a clean, committed checkout. Inspect the working tree
and intended source changes first. If the user has requested publication and
those changes are ready for review, make a commit containing only the intended
files, preserving unrelated work. Do not stage everything indiscriminately.
Page drafts still pass through the existing source and approval workflow.

Run `uv run python main.py --publish`. This checks the committed deploy workflow,
GitHub authentication, remote main ancestry, tests, and the strict MkDocs build,
then displays the commit range, complete text diff, target repository, and a
publishing review SHA-256. Binary contents are bound by the commit. The review
is saved privately under `.portfolio-agent/publishing/`.

Redisplay a saved review with `uv run python main.py --publish --digest SHA256`.
Confirm that the intended changes and destination are covered by the user's
publication request. If they have not approved the concrete review, show it and
ask for approval before the publish command. Existing explicit approval of that
same review is sufficient; do not ask repeatedly.

## Publish and follow through

Run `uv run python main.py --publish --execute --digest SHA256` for the exact
approved review. The deterministic command checks the source and destination
again, requires GitHub Pages to use GitHub Actions, and performs a normal
fast-forward push of the reviewed commit to main. It never force-pushes, merges
a pull request, changes repository visibility, or edits Pages settings.

A new push triggers `.github/workflows/deploy.yml`. An already-current main
reuses an existing run, or dispatches the workflow only when no run exists.
Dispatch intent and run IDs are recorded so interrupted commands can be checked
without silently publishing again. Follow the exact commit's workflow until it
finishes. On a failure, show the run URL and stop; do not start automatic reruns.

Use `uv run python main.py --publish-status SHA256` to check an interrupted or
pending publication without pushing or dispatching. It performs one status
refresh. Repeat read-only checks when the user has asked to monitor completion.

Report a site as verified only after the workflow succeeds, the live
`deployment.json` identifies the approved commit, and the homepage and stylesheet
load. If verification is pending, distinguish that from a successful deployment.

## Setup and boundaries

GitHub CLI must be installed and authenticated in WSL. GitHub Pages must be
available for the repository with Settings > Pages > Source set to GitHub Actions.
If unavailable, report the returned setup problem; changing a private repository
to public is a separate user decision. Never print, copy, or request an API token
in chat. Use the existing `gh` authentication and Actions' short-lived identity.

The publishing command is part of the agent CLI after review. Do not register
mutating GitHub or shell functions among the model's source-drafting tools. The
static build does not need an NVIDIA API key, and credentials, private usage
records, environments, and checkpoints must remain outside committed releases.
