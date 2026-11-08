# Lane: Mesh + Agents + RAG (Adam)
# The Research Q&A agent: answers questions using the document store.

from agents.base import Agent


class RetrieverAgent(Agent):
    """Answers a question by retrieving relevant chunks and composing a response."""

    def __init__(self, name: str, document_store):
        super().__init__(name)
        self.document_store = document_store

    def receive(self, message):
        tool_specs = {
            "retrieve_documents": {
                "description": "Search the document store for chunks relevant to a query.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "What to search for"},
                        "top_k": {"type": "integer", "description": "How many chunks to return"},
                    },
                    "required": ["query"],
                },
                "fn": self.document_store.retrieve,
            }
        }

        system_prompt = (
            "You are SafeMesh's research assistant. Call retrieve_documents "
            "exactly once, then answer using whatever it returns - do not "
            "call it again with a reworded query even if the results seem "
            "incomplete, since it will return the same results regardless "
            "of phrasing. Base your answer only on what the tool returns, "
            "and say so plainly if nothing relevant turns up."
        )

        return self.run_agentic_loop(system_prompt, message.content, tool_specs)
