"""Scripted model for offline demos; still executes real LangChain tools."""
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage


# Accept the tool-binding interface while replaying scripted chat messages offline.
class ToolCallingFakeModel(FakeMessagesListChatModel):
    # Return the scripted model unchanged; its predefined messages already name the tools.
    def bind_tools(self, tools, **kwargs):
        return self


# Script discovery, retrieval, and a verbatim evidence draft without contacting NVIDIA.
def offline_model(project: str, notes: str):
    lines = [line.strip() for line in notes.splitlines()
             if line.strip() and not line.startswith("#")]
    quotes = "\n\n".join(f"> {line}" for line in lines)
    draft = (f"# {notes.splitlines()[0].lstrip('# ').strip()}\n\n"
             "Review draft — verify every statement before publication. "
             "This offline demonstration reproduces source notes verbatim.\n\n"
             "## Documented evidence\n\n" + quotes +
             f"\n\n[source: knowledge/{project}.md]\n\n"
             "## Verification needed\n\n"
             "Completion, individual contribution, specifications, and measured "
             "outcomes are unspecified unless explicitly documented above.\n")
    return ToolCallingFakeModel(responses=[
        AIMessage(content="", tool_calls=[{"id": "discover", "name": "list_projects", "args": {}}]),
        AIMessage(content="", tool_calls=[{"id": "retrieve", "name": "read_project",
                                           "args": {"project_name": project}},
                                          {"id": "direction", "name": "get_design_direction", "args": {}}]),
        AIMessage(content=draft),
    ])
