# Lane: Mesh + Agents + RAG (Adam)
# Terminal 2 of the two-terminal demo: shows the canned test prompts, lets
# you pick one (or type your own), sends it to the mesh running in
# run_mesh.py (Terminal 1), and prints the final response once it comes
# back. Watch Terminal 1 while this runs to see the live agent/mesh log.
#
# Run: python3 send_request.py  (or: uv run send_request.py)
# AI Assistance: Code and wording co-developed with Claude (Anthropic); analysis, review, and testing are Adam Moskowitz's own.

import socket
import sys

from agents.demo_prompts import MESH_PROMPTS, RETRIEVER_PROMPTS, SLOW_WORKER_PROMPTS, STATUS_PROMPTS

HOST = "127.0.0.1"
PORT = 8765

# (agent type to lease, section heading, canned prompts) - add a tuple here
# for any future agent type and it shows up in the menu with no other
# changes needed, matching run_mesh.py's AGENT_TYPES generalization.
SECTIONS = [
    ("retriever", "straight to the retriever agent", RETRIEVER_PROMPTS),
    ("status", "straight to the status agent", STATUS_PROMPTS),
    ("orchestrator", "to the orchestrator (decides direct answer / ask_retriever / ask_status)", MESH_PROMPTS),
    ("slow_worker", "straight to the slow worker agent (watch active -> idle -> cold)", SLOW_WORKER_PROMPTS),
]


def choose_prompt():
    options = [(agent_type, p) for agent_type, _heading, prompts in SECTIONS for p in prompts]

    print("Pick a prompt to send:\n")
    i = 1
    for agent_type, heading, prompts in SECTIONS:
        print(f"-- {heading} --")
        for p in prompts:
            print(f"  {i}. {p}")
            i += 1
    print(f"  {i}. (type my own, sent to the orchestrator)")

    choice = input("\nChoice: ").strip()
    try:
        index = int(choice)
    except ValueError:
        index = -1

    if 1 <= index <= len(options):
        return options[index - 1]

    return "orchestrator", input("Type your own prompt: ").strip()


def send(recipient: str, prompt: str) -> str:
    # recipient leases that exact agent type directly and bypasses the
    # orchestrator - run_mesh.py's AGENT_TYPES set decides what's valid,
    # with "orchestrator" as the uniform front door whose own LLM decides
    # what to do next (answer directly / delegate / run a system check).
    wire_message = f"{recipient}|{prompt}"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((HOST, PORT))
        s.sendall(wire_message.encode("utf-8"))
        s.shutdown(socket.SHUT_WR)
        # A single recv() isn't guaranteed to get the whole response - same
        # bug class already found and fixed in mesh_status.py. Read until
        # the server closes its end instead.
        chunks = []
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks).decode("utf-8")


def main():
    try:
        recipient, prompt = choose_prompt()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(0)

    if not prompt:
        print("Nothing to send.")
        return

    print(f"\nSending to {recipient}: {prompt!r}")
    try:
        response = send(recipient, prompt)
    except ConnectionRefusedError:
        print("Couldn't connect - is run_mesh.py running in another terminal?")
        return

    print("\nResponse:")
    print(response)


if __name__ == "__main__":
    main()
