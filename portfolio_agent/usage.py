"""Local per-attempt usage records containing counts, never model content."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import sys
from threading import Lock
import uuid

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.messages.ai import add_usage
from langchain_core.outputs import ChatGeneration


# Collect provider-reported token counts through LangChain callback events.
class TokenUsageTracker(BaseCallbackHandler):
    """Aggregate provider counts without requiring model-name response metadata."""

    run_inline = True

    # Initialize a lock and counters for callbacks from this drafting attempt.
    def __init__(self):
        self._lock = Lock()
        self.model_calls = 0
        self.calls_with_usage = 0
        self.usage = None

    # Count every attempted model call, including calls that later fail.
    def on_chat_model_start(self, serialized, messages, **kwargs):
        with self._lock:
            self.model_calls += 1

    # Aggregate usage only when a completed chat generation includes provider counts.
    def on_llm_end(self, response, **kwargs):
        if not response.generations or not response.generations[0]:
            return
        generation = response.generations[0][0]
        if not isinstance(generation, ChatGeneration):
            return
        message = generation.message
        if not isinstance(message, AIMessage) or message.usage_metadata is None:
            return
        with self._lock:
            self.calls_with_usage += 1
            self.usage = add_usage(self.usage, message.usage_metadata)


# Append one content-free usage record to a regular private file.
def _append_record(root: Path, record: dict):
    directory = root / ".portfolio-agent"
    if directory.is_symlink():
        raise ValueError("Unsafe usage directory.")
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / "usage.jsonl"
    if path.is_symlink():
        raise ValueError("Unsafe usage file.")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Unsafe usage file.")
        stream.write(json.dumps(record, ensure_ascii=True) + "\n")


# Record success or failure in finally while preserving the original drafting exception.
@contextmanager
def track_usage(root: Path, *, project: str, model: str, offline=False, is_retry=False):
    """Record successful and failed attempts without masking a drafting error."""
    tracker = TokenUsageTracker()
    status = "success"
    error_type = None
    try:
        yield tracker
    except BaseException as error:
        status = "error"
        error_type = type(error).__name__
        raise
    finally:
        # Distinguish offline, missing, partial, and complete measurements; missing counts stay null.
        if offline:
            usage_status = "offline"
        elif tracker.usage is None:
            usage_status = "unavailable"
        elif tracker.calls_with_usage < tracker.model_calls:
            usage_status = "partial"
        else:
            usage_status = "complete"
        usage = tracker.usage or {}
        # Persist only identifiers and counts, excluding prompts, notes, responses, and error text.
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "attempt_id": uuid.uuid4().hex,
            "project": project,
            "model": model,
            "is_retry": is_retry,
            "status": status,
            "error_type": error_type,
            "usage_status": usage_status,
            "model_calls": tracker.model_calls,
            "calls_with_usage": tracker.calls_with_usage,
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "input_token_details": usage.get("input_token_details", {}),
            "output_token_details": usage.get("output_token_details", {}),
        }
        if tracker.usage is None:
            summary = "counts unavailable"
        else:
            summary = (f"input={record['input_tokens']}, output={record['output_tokens']}, "
                       f"total={record['total_tokens']}")
        print(f"Token usage ({usage_status}): {summary}; model_calls={tracker.model_calls}",
              file=sys.stderr)
        # Logging failure is reported without replacing a successful draft or its original exception.
        try:
            _append_record(root, record)
        except (OSError, ValueError):
            print("Token usage log could not be saved.", file=sys.stderr)
