"""Run-local state tracing and bounded loop detection for the portfolio agent."""

import hashlib
import json
from typing import Any, NotRequired

from langchain.agents.middleware import AgentMiddleware, AgentState


TraceEntry = tuple[dict[str, Any], str | None]
Action = tuple[str, str, str]  # effective state ID, tool name, canonical arguments


# Extend LangChain state with a run-local progress trace.
class MonitoredState(AgentState):
    loop_trace: NotRequired[list[TraceEntry]]


# Carry a stop reason and trace back to the CLI without writing a page.
class AgentLoopError(RuntimeError):
    """The agent must stop without saving an incomplete portfolio draft."""

    # Preserve the stop reason and trace on the raised exception.
    def __init__(self, reason: str, trace: list[TraceEntry]):
        super().__init__(reason)
        self.trace = trace


# Serialize equivalent arguments or tool results consistently for comparison.
def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


# Hash observable tool knowledge so new messages alone do not count as progress.
def _state_id(facts: dict[str, str]) -> str:
    # Exclude message IDs, timestamps, reasoning, counters, and the trace itself.
    return hashlib.sha256(_canonical(facts).encode("utf-8")).hexdigest()[:16]


# Reconstruct known results, proposed tool actions, and model-call counts from messages.
def _history(messages):
    """Rebuild effective knowledge and tool decisions from this run's messages."""
    facts = {}
    pending = {}
    actions = []
    model_calls = 0
    for message in messages:
        if message.type == "ai":
            model_calls += 1
            for call in message.tool_calls:
                arguments = _canonical(call["args"])
                actions.append((_state_id(facts), call["name"], arguments))
                pending[call["id"]] = _canonical([call["name"], arguments])
        elif message.type == "tool" and message.tool_call_id in pending:
            # The latest result for the same tool/arguments replaces its old value.
            # An identical repeated result therefore does not change the state ID.
            facts[pending[message.tool_call_id]] = _canonical(
                {"status": message.status, "content": message.content}
            )
    return facts, actions, model_calls


# Inspect agent progress and reject repeated decisions or exceeded budgets.
class LoopGuardMiddleware(AgentMiddleware):
    """Trace observable progress and reject redundant decisions before tools run.

    This policy fits the current read-only tools. It is a heuristic for repeated
    decisions, not a proof that two differently worded tasks are equivalent.
    """

    state_schema = MonitoredState

    # Store tracing limits and reject nonpositive settings before any agent run.
    def __init__(
        self,
        *,
        max_model_calls: int = 6,
        max_tool_calls: int = 8,
        max_repeated_calls: int = 2,
        max_cycle_length: int = 4,
    ):
        super().__init__()
        limits = (max_model_calls, max_tool_calls, max_repeated_calls, max_cycle_length)
        if any(limit < 1 for limit in limits):
            raise ValueError("Loop guard limits must be positive integers.")
        self.max_model_calls = max_model_calls
        self.max_tool_calls = max_tool_calls
        self.max_repeated_calls = max_repeated_calls
        self.max_cycle_length = max_cycle_length

    # Append and print a trace entry containing progress counters rather than source text.
    def _emit(self, state, phase, tool=None, reason=None, *, tool_count=None):
        facts, actions, model_calls = _history(state["messages"])
        trace = list(state.get("loop_trace", []))
        snapshot = {
            "phase": phase,
            "step": len(trace) + 1,
            "state_id": _state_id(facts),
            "known_results": len(facts),
            "model_calls": model_calls,
            "tool_calls": len(actions) if tool_count is None else tool_count,
        }
        if reason:
            snapshot["reason"] = reason
        entry = (snapshot, tool)
        trace.append(entry)
        print(entry, flush=True)
        return trace

    # Record the stopping decision and abort the agent with its trace.
    def _stop(self, state, reason, tool=None):
        trace = self._emit(state, "stopped", tool, reason)
        raise AgentLoopError(reason, trace)

    # Reset tracing at the start of each invocation so runs do not share counters.
    def before_agent(self, state, runtime):
        return {"loop_trace": []}

    # Enforce the model-call budget before requesting another response.
    def before_model(self, state, runtime):
        _, _, model_calls = _history(state["messages"])
        if model_calls >= self.max_model_calls:
            self._stop(state, f"Model-call limit reached ({self.max_model_calls}).")
        return {"loop_trace": self._emit(state, "model")}

    # Check the complete proposed tool batch before any of its tools execute.
    def after_model(self, state, runtime):
        response = state["messages"][-1]
        if response.type != "ai" or not response.tool_calls:
            return None

        _, actions, _ = _history(state["messages"])
        first_new = len(actions) - len(response.tool_calls)
        # Check the entire proposed batch before allowing any tool in it to run.
        for index in range(first_new, len(actions)):
            prefix = actions[: index + 1]
            current = prefix[-1]
            tool = current[1]
            if len(prefix) > self.max_tool_calls:
                self._stop(state, f"Tool-call limit reached ({self.max_tool_calls}).", tool)
            if prefix.count(current) > self.max_repeated_calls:
                self._stop(
                    state,
                    "Repeated the same tool and arguments in the same knowledge "
                    f"state more than {self.max_repeated_calls} times.",
                    tool,
                )
            for length in range(2, min(self.max_cycle_length, len(prefix) // 2) + 1):
                if prefix[-2 * length : -length] == prefix[-length:]:
                    self._stop(
                        state,
                        f"A {length}-tool decision cycle repeated without new information.",
                        tool,
                    )

        trace_state = dict(state)
        for index, call in enumerate(response.tool_calls, start=first_new + 1):
            trace_state["loop_trace"] = self._emit(
                trace_state, "tool", call["name"], tool_count=index
            )
        return {"loop_trace": trace_state["loop_trace"]}

    # Record successful completion of the inner agent loop.
    def after_agent(self, state, runtime):
        return {"loop_trace": self._emit(state, "completed")}
