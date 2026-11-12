# Lane: Mesh + Agents + RAG (Adam)
# Drives ONE agent through its full lifecycle on command, against the real
# running mesh, confirming each transition via the live status endpoint
# rather than just asserting it happened: lease it directly (held open, NOT
# auto-released like every other test path) -> send it work -> confirm
# warm -> wait for it to actually go cold on its own -> confirm cold ->
# send a FOLLOW-UP to the SAME agent_id -> confirm it reloaded -> release.
#
# Run a short WARM_TTL so step 3 doesn't take the real default 30s:
#   SAFEMESH_WARM_TTL=5 uv run run_mesh.py      (terminal 1, instead of the usual command)
#   uv run mesh_status.py                       (terminal 2, to watch it live)
#   uv run lifecycle_demo.py                    (terminal 3, this script)
# AI Assistance: Code and wording co-developed with Claude (Anthropic); analysis, review, and testing are Adam Moskowitz's own.

import json
import socket
import time
import uuid

HOST = "127.0.0.1"
PORT = 8765
MAX_COLD_WAIT = 90  # safety cap - doesn't need to match the server's actual WARM_TTL exactly


def send_raw(wire_msg: str, timeout: float = 90) -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect((HOST, PORT))
        s.sendall(wire_msg.encode("utf-8"))
        s.shutdown(socket.SHUT_WR)
        return s.recv(65536).decode("utf-8")


def get_status() -> dict:
    return json.loads(send_raw("__status__"))


def lease_state(agent_id: str, status: dict) -> str:
    for lease in status["leases"]:
        if lease["agent_id"] == agent_id:
            return lease["state"]
    return "GONE"


def main():
    owner = f"lifecycle-demo-{uuid.uuid4().hex[:8]}"
    print(f"Owner identity for this session: {owner}\n")

    print("1) Leasing a slow_worker directly (held open - NOT auto-released)...")
    agent_id = send_raw(f"__lease__|slow_worker|{owner}")
    print(f"   agent_id = {agent_id}")
    print(f"   confirmed state: {lease_state(agent_id, get_status())}\n")

    print("2) Sending it a short task (sleep 2s)...")
    reply = send_raw(f"__send__|{agent_id}|{owner}|2")
    print(f"   reply: {reply}")
    state_after_reply = lease_state(agent_id, get_status())
    print(f"   confirmed state: {state_after_reply} (expect: warm)\n")
    if state_after_reply != "warm":
        print("   !! expected warm here - something's off, stopping.")
        return

    print(f"3) NOT releasing it - polling live status until it actually goes cold (up to {MAX_COLD_WAIT}s)...")
    start = time.time()
    state = state_after_reply
    while time.time() - start < MAX_COLD_WAIT:
        state = lease_state(agent_id, get_status())
        elapsed = time.time() - start
        print(f"   t+{elapsed:5.1f}s  state={state}", end="\r")
        if state == "cold":
            print(f"\n   Confirmed cold after {elapsed:.1f}s.\n")
            break
        time.sleep(1)
    else:
        print(f"\n   !! still not cold after {MAX_COLD_WAIT}s (state={state}) - stopping.")
        return

    print("4) Sending a FOLLOW-UP to the SAME agent_id (should reload from cold storage)...")
    reply2 = send_raw(f"__send__|{agent_id}|{owner}|3")
    print(f"   reply: {reply2}")
    state_after_reload = lease_state(agent_id, get_status())
    print(f"   confirmed state: {state_after_reload} (expect: warm again - reloaded, not a fresh never-cold instance)\n")

    print("5) Explicitly releasing it...")
    send_raw(f"__release__|{agent_id}|{owner}")
    final_state = lease_state(agent_id, get_status())
    print(f"   confirmed state: {'fully removed' if final_state == 'GONE' else final_state}")


if __name__ == "__main__":
    main()
