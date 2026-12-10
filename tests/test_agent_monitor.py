import contextlib
import io
import unittest

from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.messages import AIMessage

from agent_monitor import AgentLoopError, LoopGuardMiddleware
from portfolio_agent.offline import ToolCallingFakeModel


# Construct one scripted tool request with independently varying message IDs and arguments.
def call(number, project):
    return AIMessage(
        id=f"message-{number}",
        content=f"Decision text {number}",
        tool_calls=[
            {"id": f"call-{number}", "name": "lookup", "args": {"project": project}}
        ],
    )


# Exercise loop detection and budgets using deterministic tool-calling messages.
class AgentMonitorTests(unittest.TestCase):
    # Build a monitored test agent and retain the list of tools it actually executed.
    def make_agent(self, responses, *, changing=False, **limits):
        executed = []

        # Record a test tool execution and return either stable or changing project facts.
        @tool
        def lookup(project: str) -> str:
            """Read project facts."""
            executed.append(project)
            if changing:
                return f"{project}: revision {len(executed)}"
            return f"{project}: fixed documentation"

        graph = create_agent(
            model=ToolCallingFakeModel(responses=responses),
            tools=[lookup],
            middleware=[LoopGuardMiddleware(**limits)],
        )
        return graph, executed

    # Run a test agent while capturing its trace output for assertions.
    def invoke(self, graph):
        with contextlib.redirect_stdout(io.StringIO()):
            return graph.invoke(
                {"messages": [{"role": "user", "content": "Draft my portfolio."}]},
                config={"recursion_limit": 80},
            )

    # Verify that distinct projects finish with state tool tuples.
    def test_distinct_projects_finish_with_state_tool_tuples(self):
        graph, executed = self.make_agent(
            [call(1, "alpha"), call(2, "beta"), AIMessage(content="# Draft")]
        )
        result = self.invoke(graph)
        self.assertEqual(executed, ["alpha", "beta"])
        trace = result["loop_trace"]
        self.assertTrue(all(isinstance(entry, tuple) and len(entry) == 2 for entry in trace))
        self.assertEqual(trace[-1][0]["phase"], "completed")
        self.assertEqual(trace[-1][0]["known_results"], 2)
        self.assertEqual([tool for _, tool in trace if tool], ["lookup", "lookup"])
        self.assertNotEqual(trace[0][0]["state_id"], trace[-1][0]["state_id"])

    # Verify that identical calls stop even as messages and text change.
    def test_identical_calls_stop_even_as_messages_and_text_change(self):
        graph, executed = self.make_agent([call(n, "alpha") for n in range(1, 6)])
        with self.assertRaisesRegex(AgentLoopError, "same tool and arguments") as stopped:
            self.invoke(graph)
        self.assertEqual(executed, ["alpha"] * 3)
        self.assertEqual(stopped.exception.trace[-1][0]["phase"], "stopped")
        self.assertEqual(stopped.exception.trace[-1][1], "lookup")

    # Verify that alternating cycle stops before next tool executes.
    def test_alternating_cycle_stops_before_next_tool_executes(self):
        responses = [call(n, "alpha" if n % 2 else "beta") for n in range(1, 9)]
        graph, executed = self.make_agent(responses)
        with self.assertRaisesRegex(AgentLoopError, "2-tool decision cycle"):
            self.invoke(graph)
        self.assertEqual(executed, ["alpha", "beta", "alpha", "beta", "alpha"])

    # Verify that new information allows same tool and arguments.
    def test_new_information_allows_same_tool_and_arguments(self):
        graph, executed = self.make_agent(
            [*[call(n, "alpha") for n in range(1, 5)], AIMessage(content="# Draft")],
            changing=True,
        )
        result = self.invoke(graph)
        self.assertEqual(len(executed), 4)
        tool_states = [state["state_id"] for state, tool in result["loop_trace"] if tool]
        self.assertEqual(len(set(tool_states)), 4)

    # Verify that tool budget bounds unique calls.
    def test_tool_budget_bounds_unique_calls(self):
        graph, executed = self.make_agent(
            [call(n, f"project-{n}") for n in range(1, 6)], max_tool_calls=2
        )
        with self.assertRaisesRegex(AgentLoopError, "Tool-call limit"):
            self.invoke(graph)
        self.assertEqual(len(executed), 2)

    # Verify that model budget stops before an extra model call.
    def test_model_budget_stops_before_an_extra_model_call(self):
        graph, executed = self.make_agent(
            [call(n, f"project-{n}") for n in range(1, 6)], max_model_calls=2
        )
        with self.assertRaisesRegex(AgentLoopError, "Model-call limit"):
            self.invoke(graph)
        self.assertEqual(len(executed), 2)

    # Verify that rejected parallel batch executes no tools.
    def test_rejected_parallel_batch_executes_no_tools(self):
        batch = AIMessage(
            content="",
            tool_calls=[call(1, "alpha").tool_calls[0], call(2, "beta").tool_calls[0]],
        )
        graph, executed = self.make_agent([batch], max_tool_calls=1)
        with self.assertRaisesRegex(AgentLoopError, "Tool-call limit"):
            self.invoke(graph)
        self.assertEqual(executed, [])

    # Verify that state and counters are separate for each invocation.
    def test_state_and_counters_are_separate_for_each_invocation(self):
        graph, executed = self.make_agent([call(1, "alpha"), AIMessage(content="# Draft")])
        first = self.invoke(graph)
        second = self.invoke(graph)
        self.assertEqual(executed, ["alpha", "alpha"])
        self.assertEqual(first["loop_trace"], second["loop_trace"])
        self.assertEqual(second["loop_trace"][0][0]["known_results"], 0)


if __name__ == "__main__":
    unittest.main()
