# Lane: Mesh + Agents + RAG (Adam)
# The status-check agent: answers questions about a fake research job's
# status, or the real mesh's own live health - Flow B, entirely separate
# from the Retriever/Summarizer/Citation content-question pipeline (Flow A).

from agents.base import Agent


class StatusAgent(Agent):
    """
    Answers two different kinds of status questions with two different
    kinds of tools: a fake one (job status, via FakeJobTracker - a
    permanent placeholder) and a real one (mesh health, via the real
    coordinator this instance is leased from).
    """

    def __init__(self, name: str, job_tracker):
        super().__init__(name)
        self.job_tracker = job_tracker

    def receive(self, message):
        def check_job_status(job_id: str):
            return self.call_tool(self.job_tracker.lookup, job_id)

        def check_mesh_status():
            # self.mesh is the coordinator itself for a leased instance
            # (set by Coordinator.request_lease()'s attach_mesh(self) call)
            # - snapshot() already exists and is real, live mesh data, the
            # same thing mesh_status.py's terminal dashboard polls.
            return self.call_tool(self.mesh.snapshot)

        tool_specs = {
            "check_job_status": {
                "description": "Look up the status of a research job by its job ID.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "The job ID to check, e.g. job-104"},
                    },
                    "required": ["job_id"],
                },
                "fn": check_job_status,
            },
            "check_mesh_status": {
                "description": (
                    "Get the mesh's own live health: how many agents of each type are "
                    "active/warm/cold, and how many requests are queued. Use this for "
                    "questions about the mesh/system itself, not about a specific job."
                ),
                "input_schema": {"type": "object", "properties": {}, "required": []},
                "fn": check_mesh_status,
            },
        }

        system_prompt = (
            "You answer status questions. If the question is about a specific "
            "research job (it will usually name or imply a job ID), use "
            "check_job_status. If it's about the mesh/system's own health "
            "(how many agents are running, queued, etc.), use check_mesh_status "
            "instead - never guess a job ID for a question that's actually about "
            "the mesh itself."
        )

        return self.run_agentic_loop(system_prompt, message.content, tool_specs)
