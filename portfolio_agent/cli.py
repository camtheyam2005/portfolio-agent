"""Review-first CLI. Model tools never get filesystem mutation capabilities."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from portfolio_agent.safety import SLUG
from portfolio_agent.workflow import build_workflow, review_diff


# Choose ephemeral memory or a private SQLite store for resumable human review.
@contextmanager
def checkpoint(root: Path, persistent: bool):
    if not persistent:
        yield InMemorySaver()
        return
    directory = root / ".portfolio-agent"
    if directory.is_symlink():
        raise ValueError("Unsafe checkpoint directory.")
    directory.mkdir(mode=0o700, exist_ok=True)
    database = directory / "reviews.sqlite3"
    if database.is_symlink():
        raise ValueError("Unsafe checkpoint database.")
    descriptor = os.open(database, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(descriptor)
    with sqlite3.connect(str(database), check_same_thread=False) as connection:
        yield SqliteSaver(connection)


# Dispatch listing, generation, review decisions, and optional PR requests from CLI flags.
def run_cli(api, argv=None):
    # Define user-facing modes; mutually exclusive options prevent conflicting review actions.
    parser = argparse.ArgumentParser(description="Draft, review and approve source-grounded portfolio pages.")
    parser.add_argument("project", nargs="?", help="Project slug from --list")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--design-brief", action="store_true", help="Show the portfolio art-direction skill; no inference")
    parser.add_argument("--prompt", default="", help="Audience or style guidance")
    parser.add_argument("--offline", action="store_true", help="Use a scripted fake model; no network")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stage", action="store_true", help="Save a private review checkpoint, not a website page")
    mode.add_argument("--dry-run", action="store_true", help="Default: draft in memory; save only token usage metrics")
    mode.add_argument("--review", metavar="ID")
    mode.add_argument("--approve", metavar="ID")
    mode.add_argument("--reject", metavar="ID")
    mode.add_argument("--pr", metavar="ID", help="Show the optional GitHub PR command plan")
    mode.add_argument("--publish", action="store_true", help="Prepare or inspect a GitHub Pages publishing review; add --execute --digest to publish")
    mode.add_argument("--publish-status", metavar="SHA256", help="Check a saved deployment without publishing again")
    mode.add_argument("--publish-skill", action="store_true", help="Show the publishing skill; no network or inference")
    parser.add_argument("--digest", help="Exact page or publishing review SHA-256")
    parser.add_argument("--execute", action="store_true", help="Execute the reviewed PR or publishing plan")
    args = parser.parse_args(argv)
    # Normalize dispatch inputs before opening review storage or creating a model.
    root = api.BASE_DIR.resolve()
    review_id = args.review or args.approve or args.reject or args.pr
    publishing = args.publish or args.publish_status or args.publish_skill
    if args.design_brief:
        if args.project or review_id or args.list or publishing or args.execute:
            parser.error("Use --design-brief on its own.")
        print(api.get_design_direction.invoke({}))
        return
    if args.project and review_id:
        parser.error("Choose a project or an existing review ID.")
    if args.execute and not (args.pr or args.publish):
        parser.error("--execute is only valid with --pr or --publish.")
    if publishing:
        if args.project or args.list or args.prompt or args.offline:
            parser.error("Publishing modes cannot be combined with project generation, --list, --prompt, or --offline.")
        if args.publish and args.execute and not args.digest:
            parser.error("--publish --execute requires the reviewed --digest.")
        if (args.publish_status or args.publish_skill) and args.digest:
            parser.error("--digest is only used with --publish in publishing modes.")
        from portfolio_agent.publish import (prepare_publish, show_publish_review,
                                            publish_portfolio, publish_status, publishing_skill)
        try:
            if args.publish_skill:
                print(publishing_skill())
            elif args.publish_status:
                publish_status(root, args.publish_status)
            elif args.execute:
                publish_portfolio(root, args.digest)
            elif args.digest:
                show_publish_review(root, args.digest)
            else:
                prepare_publish(root)
        except (ValueError, OSError, UnicodeError) as error:
            raise SystemExit(str(error)) from None
        return
    if not review_id and (args.list or args.project is None):
        print("Available projects:")
        for project in api.list_projects.invoke({}):
            print(f"  {project}")
        return
    if review_id and not SLUG.fullmatch(review_id):
        parser.error("Invalid review ID.")
    # Adapt the main-module API to the outer workflow generator signature.
    generator = lambda project, notes, prompt, errors: api.generate_draft(
        project, notes, prompt, errors, offline=args.offline)
    try:
        with checkpoint(root, bool(args.stage or review_id)) as saver:
            graph = build_workflow(root, generator, saver, knowledge_dir=api.KNOWLEDGE_DIR)
            thread_id = review_id or uuid.uuid4().hex
            config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 30}
            # Resume saved state; reviewing or deciding never regenerates the draft.
            if review_id:
                snapshot = graph.get_state(config)
                if not snapshot.values:
                    raise ValueError("Review not found.")
                state = snapshot.values
                if args.pr:
                    from portfolio_agent.github import create_pr
                    create_pr(root, state, execute=args.execute, approval_digest=args.digest)
                    return
                print(review_diff(root, state))
                print(f"Review: {thread_id}\nStatus: {state['status']}\nSHA-256: {state['digest']}")
                if args.review:
                    return
                if snapshot.next != ("review",):
                    raise ValueError("This review is not awaiting a decision.")
                if args.approve and args.digest != state["digest"]:
                    raise ValueError("Read --review first, then supply its exact --digest.")
                # Send the human decision back into the suspended review node.
                result = graph.invoke(Command(resume={"action": "approve" if args.approve else "reject",
                                                       "digest": args.digest}), config)
                print(f"Review {thread_id}: {result['status']}")
                return
            # Source and target validation happen before any model invocation.
            result = graph.invoke({"project": args.project, "prompt": args.prompt}, config)
            print("\n" + result.get("page", ""))
            if result["errors"]:
                raise ValueError("Draft failed validation after two attempts: " + "; ".join(result["errors"]))
            print(review_diff(root, result))
            print(f"SHA-256: {result['digest']}")
            if args.stage:
                print(f"Review ID: {thread_id}\nWebsite unchanged. Review with: uv run python main.py --review {thread_id}")
            else:
                print("Dry run: no draft or review checkpoint saved. Use --stage to retain a reviewable proposal.")
    except (ValueError, OSError, UnicodeError) as error:
        raise SystemExit(str(error)) from None
    except (api.AgentLoopError, api.GraphRecursionError) as error:
        raise SystemExit(f"Agent stopped: {error} No draft was saved.") from None
