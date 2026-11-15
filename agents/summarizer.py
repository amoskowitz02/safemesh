# Lane: Mesh + Agents + RAG (Adam)
# Condenses raw retrieved chunks into a short digest, as the middle step of
# Flow A (Retriever -> Summarizer -> Citation). No tools - just one LLM call.

from agents.base import Agent


class SummarizerAgent(Agent):
    """Condenses raw document-store chunks into a short digest."""

    def receive(self, message):
        system_prompt = (
            "You condense retrieved document excerpts into a short, accurate "
            "digest. Only include information that's actually present in the "
            "text you're given - never add anything not stated there. A few "
            "sentences is usually enough."
        )

        return self.run_agentic_loop(system_prompt, message.content, tool_specs={})
