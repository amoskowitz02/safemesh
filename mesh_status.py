# Lane: Mesh + Agents + RAG (Adam)
# Terminal of the three-terminal demo: a live-updating table of mesh state
# (per agent type: active vs. cap, warm, cold, queued; plus every open
# lease) - polls run_mesh.py's status endpoint and redraws in place. Keep
# this separate from run_mesh.py's own scrolling event log (a continuously-
# redrawn table and an append-only log don't mix well in one stream).
#
# Run: python3 mesh_status.py  (or: uv run mesh_status.py)
# AI Assistance: Code and wording co-developed with Claude (Anthropic); analysis, review, and testing are Adam Moskowitz's own.

import json
import socket
import sys
import time

HOST = "127.0.0.1"
PORT = 8765
STATUS_QUERY = "__status__"
POLL_INTERVAL = 1.0

CLEAR_AND_HOME = "\033[H\033[J"  # cursor home FIRST, then clear to end of screen
MAX_LEASES_SHOWN = 10  # keep a frame's height bounded - see render()


def fetch_status() -> dict | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect((HOST, PORT))
            s.sendall(STATUS_QUERY.encode("utf-8"))
            s.shutdown(socket.SHUT_WR)
            # A single recv() is never guaranteed to return the whole
            # response - under real concurrent load (e.g. stress_test.py
            # with dozens of open leases) the snapshot JSON can arrive
            # split across reads, which used to truncate it here and throw
            # json.JSONDecodeError (shown to the user as the display
            # randomly flashing "Could not reach the mesh"). Keep reading
            # until the server closes its end (run_mesh.py closes the
            # connection right after sending, so an empty recv() means done).
            chunks = []
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            data = b"".join(chunks)
        return json.loads(data.decode("utf-8"))
    except (ConnectionRefusedError, OSError, json.JSONDecodeError):
        return None


def render(status: dict | None) -> str:
    lines = []
    lines.append("SafeMesh - live status (updates every 1s, Ctrl+C to stop)")
    lines.append("=" * 60)

    if status is None:
        lines.append("")
        lines.append("Could not reach the mesh - is run_mesh.py running?")
        return "\n".join(lines)

    lines.append(f"{'TYPE':<14}{'ACTIVE':>8}{'CAP':>6}{'WARM':>7}{'COLD':>7}{'QUEUED':>8}")
    for agent_type, counts in status["by_type"].items():
        lines.append(
            f"{agent_type:<14}{counts['active']:>8}{counts['cap']:>6}"
            f"{counts['warm']:>7}{counts['cold']:>7}{counts['queue_length']:>8}"
        )

    lines.append("")
    leases = status["leases"]
    lines.append(f"Open leases ({len(leases)}):")
    if not leases:
        lines.append("  (none)")
    else:
        # Capped so a frame's height stays bounded under heavy load (e.g.
        # stress_test.py) - an unbounded list can grow taller than the
        # terminal, which makes it scroll and breaks the clear-and-redraw-
        # in-place trick (the "home" position then points at wherever the
        # terminal scrolled to, not the true top).
        for lease in leases[:MAX_LEASES_SHOWN]:
            lines.append(
                f"  {lease['agent_id'][:8]}...  type={lease['agent_type']:<12} "
                f"owner={lease['owner']:<16} state={lease['state']}"
            )
        hidden = len(leases) - MAX_LEASES_SHOWN
        if hidden > 0:
            lines.append(f"  ...and {hidden} more")

    return "\n".join(lines)


def main():
    try:
        while True:
            status = fetch_status()
            sys.stdout.write(CLEAR_AND_HOME)
            sys.stdout.write(render(status))
            sys.stdout.write("\n")
            sys.stdout.flush()
            time.sleep(POLL_INTERVAL)
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
