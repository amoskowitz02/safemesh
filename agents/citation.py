# Lane: Mesh + Agents + RAG (Adam)
# Checks that a Summarizer's digest is actually backed by the raw chunks it
# was built from - the last step of Flow A before Retriever replies to
# Orchestrator. Forces a structured verdict (not free text) via tool_choice,
# validates it, and rejects + retries if the model breaks the contract -
# never trusts the model to just follow the prompt's instructions.

import json

from agents.base import Agent

MAX_ATTEMPTS = 3

CITATION_TOOL = {
    "name": "submit_citation_check",
    "description": "Submit your structured verdict on whether the digest is supported by the source chunks.",
    "input_schema": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["supported", "unsupported"]},
            "digest": {"type": "string", "description": "The digest text, verbatim as given to you."},
            "unsupported_claims": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Specific phrases from the digest not backed by any source chunk. "
                    "Must be empty if status is 'supported', and non-empty if 'unsupported'."
                ),
            },
        },
        "required": ["status", "digest", "unsupported_claims"],
    },
}


def _validate(data):
    """Returns (ok, error_message). error_message is None when ok is True."""
    if not isinstance(data, dict):
        return False, "input must be an object"
    status = data.get("status")
    if status not in ("supported", "unsupported"):
        return False, "status must be exactly 'supported' or 'unsupported'"
    digest = data.get("digest")
    if not isinstance(digest, str) or not digest.strip():
        return False, "digest must be a non-empty string"
    claims = data.get("unsupported_claims")
    if not isinstance(claims, list) or not all(isinstance(c, str) for c in claims):
        return False, "unsupported_claims must be a list of strings"
    if status == "unsupported" and not claims:
        return False, "status is 'unsupported' but unsupported_claims is empty - name at least one specific claim"
    if status == "supported" and claims:
        return False, "status is 'supported' but unsupported_claims is non-empty - clear it or change status"
    return True, None


class CitationAgent(Agent):
    """Verifies a digest against the raw chunks it was summarized from."""

    def receive(self, message):
        try:
            payload = json.loads(message.content)
            digest = payload["digest"]
            chunks = payload["chunks"]
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            return f"(citation check skipped - malformed payload: {e})"

        system_prompt = (
            "You check whether a digest is fully supported by its source chunks. "
            "You must respond by calling submit_citation_check exactly once with "
            "your structured verdict."
        )
        user_content = f"Digest:\n{digest}\n\nSource chunks:\n" + "\n".join(chunks)
        messages = [{"role": "user", "content": user_content}]

        for _ in range(MAX_ATTEMPTS):
            response = self.call_llm(
                messages=messages,
                system=system_prompt,
                tools=[CITATION_TOOL],
                tool_choice={"type": "tool", "name": "submit_citation_check"},
            )
            if isinstance(response, Exception):
                return f"(citation check failed - LLM error: {response})"

            tool_use = next((b for b in response.content if b.type == "tool_use"), None)
            if tool_use is None:
                # Shouldn't happen with a forced tool_choice, but don't trust that blindly.
                return "(citation check failed - model didn't return a structured verdict)"

            ok, error = _validate(tool_use.input)
            if ok:
                data = tool_use.input
                if data["status"] == "unsupported":
                    claims = "; ".join(data["unsupported_claims"])
                    return f"{data['digest']}\n\nUNSUPPORTED CLAIM: {claims}"
                return data["digest"]

            # Reject it and force a corrected retry, rather than silently
            # accepting output that breaks the contract.
            messages.append({"role": "assistant", "content": response.content})
            messages.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": tool_use.id,
                    "content": f"Invalid: {error}. Call submit_citation_check again with corrected input.",
                    "is_error": True,
                }],
            })

        return "(citation check failed - couldn't get a valid structured verdict after retries)"
