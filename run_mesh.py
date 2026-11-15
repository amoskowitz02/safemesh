# Lane: Mesh + Agents + RAG (Adam)
# Terminal 1 of the two-terminal demo: starts the real mesh (Coordinator +
# MeshBus + OrchestratorAgent, with a real RetrieverAgent spawned on demand)
# and a small local socket server that Terminal 2 (send_request.py) connects
# to. Every agent/mesh event prints live to this terminal - that's the "GUI
# in one terminal window."
#
# Run: python3 run_mesh.py  (or: uv run run_mesh.py)
# AI Assistance: Code and wording co-developed with Claude (Anthropic); analysis, review, and testing are Adam Moskowitz's own.

import json
import socket
import sys
import threading
import uuid

from dotenv import load_dotenv

# Python block-buffers stdout when it isn't attached to an interactive
# terminal in the usual way (e.g. piped). Force line-buffering so the live
# event log actually streams as it happens instead of appearing in a burst.
sys.stdout.reconfigure(line_buffering=True)

# Loads ANTHROPIC_API_KEY (and anything else) from a local .env file into
# the environment, if one exists - call_llm() reads it from there via the
# anthropic SDK. Does nothing if .env doesn't exist or the var's already
# set some other way (e.g. exported in the shell).
load_dotenv()

from agents.citation import CitationAgent
from agents.demo import ClientBridgeAgent, FakeJobTracker, OrchestratorAgent, SlowWorkerAgent
from agents.retriever import RetrieverAgent
from agents.status import StatusAgent
from agents.summarizer import SummarizerAgent
from classifiers.base import RuleClassifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager
from mesh.bus import Message, MeshBus
from mesh.coordinator import Coordinator
from retrieval.store import DocumentStore
from storage.log import DecisionLog

KNOWLEDGE_BASE_DIR = "retrieval/knowledge_base"

HOST = "127.0.0.1"
PORT = 8765
STATUS_QUERY = "__status__"  # sentinel request mesh_status.py polls with

# Sentinel commands for lifecycle_demo.py - unlike a normal one-shot
# "{type}|{prompt}" request (which always auto-releases right after its
# reply), these let an external client hold a lease open across multiple
# separate connections, so it can actually drive an agent through its full
# active -> warm -> cold -> reloaded lifecycle on command, observably, on
# the real running mesh - not just internally between agents.
LEASE_CMD = "__lease__"      # __lease__|{agent_type}|{owner} -> agent_id
SEND_CMD = "__send__"        # __send__|{agent_id}|{owner}|{prompt} -> reply
RELEASE_CMD = "__release__"  # __release__|{agent_id}|{owner} -> "released"

# Every registered agent type, leased uniformly - add a new type here (plus
# its factory/cap below in main()) and it's immediately testable the same
# way as the other two, no special-casing needed anywhere else.
AGENT_TYPES = {"retriever", "orchestrator", "slow_worker", "summarizer", "citation", "status"}


def handle_client(conn, bus, coordinator):
    with conn:
        try:
            data = conn.recv(65536)
            # errors="replace" instead of letting a malformed/non-UTF-8
            # request kill this thread with an unhandled UnicodeDecodeError
            # - garbled input is still handled, just produces a garbled
            # (but harmless) prompt rather than silently dropping the
            # connection.
            raw = data.decode("utf-8", errors="replace").strip()
            if not raw:
                return

            if raw == STATUS_QUERY:
                # mesh_status.py's polling protocol - not a prompt at all.
                status = coordinator.snapshot()
                if bus.gate and bus.gate.quarantine_manager:
                    status["quarantined_senders"] = sorted(bus.gate.quarantine_manager.quarantined_agents())
                conn.sendall(json.dumps(status).encode("utf-8"))
                return

            if raw.startswith(LEASE_CMD + "|"):
                _cmd, agent_type, owner = raw.split("|", 2)
                agent_id = coordinator.request_lease(agent_type, owner=owner)
                conn.sendall(agent_id.encode("utf-8"))
                return

            if raw.startswith(SEND_CMD + "|"):
                _cmd, agent_id, owner, prompt = raw.split("|", 3)
                # Re-register a bridge under this exact, caller-supplied
                # name each time - lifecycle_demo.py reuses the same owner
                # name across several separate connections, so this is the
                # one stable mailbox route() delivers the reply to.
                bridge = ClientBridgeAgent(owner)
                bus.register(bridge)
                if not bus.send(Message(sender=owner, recipient=agent_id, content=prompt)):
                    conn.sendall(b"Message blocked by the security gate.")
                    return
                try:
                    reply = bridge.inbox.get(timeout=60)
                    conn.sendall(str(reply.content).encode("utf-8"))
                except Exception:
                    conn.sendall(b"(no response within 60s)")
                return

            if raw.startswith(RELEASE_CMD + "|"):
                _cmd, agent_id, owner = raw.split("|", 2)
                coordinator.release(agent_id, owner=owner)
                conn.sendall(b"released")
                return

            target, _, prompt = raw.partition("|")
            if not prompt:
                return

            # Lease whichever agent type was asked for, uniformly - an
            # unrecognized/garbled target falls back to "orchestrator" as
            # the front door, same as a blank/custom-typed prompt would.
            agent_type = target if target in AGENT_TYPES else "orchestrator"

            bridge = ClientBridgeAgent(f"client-{uuid.uuid4().hex[:8]}")
            bus.register(bridge)

            # This is always a one-shot, bridge-owned lease - bridge.name is
            # unique per request, so this is safe regardless of agent type,
            # with no special-casing per type needed here.
            agent_id = coordinator.request_lease(agent_type, owner=bridge.name)
            if not bus.send(Message(sender=bridge.name, recipient=agent_id, content=prompt)):
                coordinator.release(agent_id, owner=bridge.name)
                conn.sendall(b"Message blocked by the security gate.")
                return

            try:
                reply = bridge.inbox.get(timeout=60)
                response_text = str(reply.content)
            except Exception:
                response_text = "(no response within 60s)"

            # One-shot test client - never following up, so don't hold the
            # slot warm for the full 30s TTL for nothing. Release it now.
            coordinator.release(agent_id, owner=bridge.name)

            conn.sendall(response_text.encode("utf-8"))
        except Exception as e:
            # Last-resort safety net: one bad request should never silently
            # kill this handler thread without the client learning why.
            try:
                conn.sendall(f"(server error handling your request: {e})".encode("utf-8"))
            except Exception:
                pass


def main():
    # One real Gate for the whole mesh - RuleClassifier for now (no Jev
    # yet, that's issue #12, Anvesh's). Shared by MeshBus (message-level
    # checks) and the DocumentStore (ingestion/retrieval-level checks).
    gate = Gate(RuleClassifier.with_default_rules(), QuarantineManager(), decision_log=DecisionLog())

    # Built once at startup, not per-lease - every RetrieverAgent instance
    # shares this same document store, same as a real knowledge base would
    # work. Persisted to disk so it survives a restart.
    document_store = DocumentStore(gate=gate)
    load_results = document_store.load_directory(KNOWLEDGE_BASE_DIR)
    print(f"Loaded knowledge base: {sum(load_results.values())}/{len(load_results)} documents stored")

    coordinator = Coordinator(
        bus=None,
        caps={
            "retriever": 3, "orchestrator": 3, "slow_worker": 2,
            "summarizer": 3, "citation": 3, "status": 2,
        },
        factories={
            "retriever": lambda: RetrieverAgent("retriever", document_store),
            "orchestrator": lambda: OrchestratorAgent("orchestrator"),
            "slow_worker": lambda: SlowWorkerAgent("slow_worker"),
            "summarizer": lambda: SummarizerAgent("summarizer"),
            "citation": lambda: CitationAgent("citation"),
            "status": lambda: StatusAgent("status", FakeJobTracker()),
        },
    )
    bus = MeshBus(gate=gate, coordinator=coordinator)
    coordinator._bus = bus

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind((HOST, PORT))
        except OSError as e:
            print(f"Could not bind to {HOST}:{PORT} - {e}")
            print(
                "If this says 'Address already in use', a previous run_mesh.py "
                f"is probably still running. Find and stop it first, e.g.:\n"
                f"  lsof -i :{PORT}\n"
                f"  kill -9 <pid>"
            )
            return
        server.listen()

        # Only printed once the server can actually accept connections - the
        # entire point is this message being trustworthy, not just hopeful.
        print(f"SafeMesh demo mesh running on {HOST}:{PORT}")
        print("Leave this open - send requests from a second terminal with send_request.py")
        print("-" * 60)

        while True:
            conn, _addr = server.accept()
            threading.Thread(target=handle_client, args=(conn, bus, coordinator), daemon=True).start()


if __name__ == "__main__":
    main()
