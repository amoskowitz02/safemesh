# Oct 25 — Planning call recap + next steps

Attendees: Adam, Anvesh. (Pratham wasn't able to join — this is here to get
you caught up on everything project-related.)

## What we covered

- Walked through the repo structure: three lanes — Mesh + Agents + RAG
  (Adam), Guardrails + Red Team (Anvesh), GUI + Data/Logging (Pratham).
- The code in the repo right now is a scaffold (AI-assisted stub classes,
  not real logic yet) meant to give everyone a starting shape. Nothing in it
  is final — whoever owns a lane has final say on how they actually build it
  out.
- Classes are used throughout, per the professor's requirement to use them
  in the project.
- The GitHub **Issues** tab is our task list, grouped into three milestones:
  - **M1 — Skeleton:** a fake message flows between agents and shows up in
    the GUI. Nothing smart yet.
  - **M2 — Real functionality:** real RAG + real Jev classifier calls, Gate
    actually blocks/flags, GUI shows live decisions.
  - **M3 — Polish + demo:** full attack suite, metrics dashboard, security
    on/off toggle, final refinement before showing it off.
- Confirmed weekly check-in time: Tuesdays, 5:30-6:30pm. No check-in needed
  this week since everyone's focused on the midterm.
- Agreed actual due dates for M1/M2/M3 still need to be set — roughly 6
  weeks left in the semester (4 in November, 2 in December). Plan is about
  one milestone per week, with the last ~2 weeks set aside for testing and
  polish.
- Anvesh flagged that the documentation didn't go deep enough on *how* the
  lanes actually connect, especially the classifiers — agreed this needed
  more detail.

## Since the call

Adam added more detail to the README to close that gap:

- A diagram showing exactly what happens to a message end to end (sent ->
  checked by the Gate -> blocked or delivered -> logged -> shown in the
  GUI).
- A second diagram for the RAG lookup specifically, which surfaced a real
  gap worth discussing: right now only agent-to-agent messages get checked
  by the Gate — documents going into the knowledge base, and chunks coming
  back out of it, aren't checked by anything yet. That's exactly the two
  attacks already planned for the attack suite (a poisoned document, and
  injected instructions inside a retrieved chunk), so worth talking through
  soon.
- An "open questions" list of everything that's genuinely still undecided
  (classifier thresholds, strike limits, GUI framework, etc.), so it's clear
  what's settled vs. still open.

See the README for all of this: https://github.com/amoskowitz02/safemesh#readme

## Next steps (before we meet again)

1. Everyone reviews their own lane in the repo — read through the folders
   and issues for your lane, get familiar with what's being asked.
2. Questions go as comments on the relevant GitHub issue, not DMs — keeps
   the answer visible to the whole team and attached to the task it's about.
3. Pratham — take a look at the repo and README when you get a chance,
   especially the GUI + Data/Logging lane (`gui/`, `storage/`) and its
   issues under M1/M2/M3.
4. We'll reconvene after the midterm to set real milestone due dates and
   work through the open questions above.
