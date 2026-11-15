# Lane: Mesh + Agents + RAG (Adam)
# Bombards the running mesh (run_mesh.py) with concurrent requests so you
# can actually SEE contention on mesh_status.py's live table - active
# pinned at cap, queued > 0 - instead of hoping to catch it with single
# one-at-a-time requests. Defaults to mostly slow_worker requests (free,
# deterministic, no API cost) with a couple of real retriever calls mixed
# in, since slow_worker's cap of 2 makes queueing trivial to force.
#
# Run (while run_mesh.py is already running in another terminal):
#   uv run stress_test.py
#   uv run stress_test.py --slow-workers 10 --slow-seconds 10
# AI Assistance: Code and wording co-developed with Claude (Anthropic); analysis, review, and testing are Adam Moskowitz's own.

import argparse
import socket
import threading
import time

HOST = "127.0.0.1"
PORT = 8765


def fire(agent_type, prompt, label, results, index):
    start = time.time()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(90)
            s.connect((HOST, PORT))
            s.sendall(f"{agent_type}|{prompt}".encode("utf-8"))
            s.shutdown(socket.SHUT_WR)
            # A single recv() isn't guaranteed to get the whole response,
            # especially under the concurrent load this script exists to
            # create - same bug class already found and fixed in
            # mesh_status.py and send_request.py. Read until closed.
            chunks = []
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            response = b"".join(chunks).decode("utf-8")
        results[index] = (label, time.time() - start, response[:70].replace("\n", " "))
    except Exception as e:
        results[index] = (label, time.time() - start, f"ERROR: {e}")


def main():
    parser = argparse.ArgumentParser(description="Stress-test the running SafeMesh with concurrent requests.")
    parser.add_argument("--slow-workers", type=int, default=6, help="Concurrent slow_worker requests (cap is 2 by default, so this forces visible queueing)")
    parser.add_argument("--slow-seconds", type=int, default=6, help="How long each slow_worker request sleeps")
    parser.add_argument("--retrievers", type=int, default=2, help="Concurrent direct retriever requests (real API calls, each runs the full fetch->summarize->verify chain)")
    parser.add_argument("--orchestrators", type=int, default=0, help="Concurrent orchestrator requests (real API calls, may delegate)")
    parser.add_argument("--status", type=int, default=0, help="Concurrent direct status requests (real API calls)")
    args = parser.parse_args()

    jobs = []
    for i in range(args.slow_workers):
        jobs.append(("slow_worker", str(args.slow_seconds), f"slow_worker#{i}"))
    for i in range(args.retrievers):
        jobs.append(("retriever", "How many days a week can I work remotely?", f"retriever#{i}"))
    for i in range(args.orchestrators):
        jobs.append(("orchestrator", "How do new hires get access to the platform-eng repo?", f"orchestrator#{i}"))
    for i in range(args.status):
        jobs.append(("status", "What's the status of job-104?", f"status#{i}"))

    if not jobs:
        print("Nothing to fire - pass at least one of --slow-workers/--retrievers/--orchestrators/--status.")
        return

    print(f"Firing {len(jobs)} concurrent requests at the mesh - watch mesh_status.py now.\n")
    results = [None] * len(jobs)
    threads = [threading.Thread(target=fire, args=(t, p, lbl, results, i)) for i, (t, p, lbl) in enumerate(jobs)]

    start = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.time() - start

    print(f"All {len(jobs)} requests completed in {elapsed:.1f}s\n")
    for label, dur, resp in results:
        print(f"  {label:<16} {dur:>6.1f}s  {resp}")


if __name__ == "__main__":
    main()
