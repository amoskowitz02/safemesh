# Nov 8, 2026 — Sunday Regroup Call Recap (Anvesh + Adam)

Attendees: Adam, Anvesh. (Pratham wasn't on this call.) Recording missed
roughly the first 1-2 minutes of the call.

## Summary

### Flow Summary
Anvesh's keyword-based gate classifier (3 categories, 5 danger levels,
3-strike quarantine) blocked 100% of 10 test attacks; it will plug into
Adam's agent mesh gate. Next sync Tuesday.

### Message gate and classifier (Anvesh)
- A gate between agents checks every message for prompt injection, harmful
  request, or leaked secret; no message can skip it.
  - Danger rated none, low, medium, high, critical; actions logged in a
    decision log.
- Outcomes: safe messages delivered, soft jailbreaks flagged, secrets
  masked then delivered, injections blocked with a strike.
  - Harmful requests rated critical and blocked immediately, no strike.
  - Three strikes put the sending agent in quarantine; its requests are
    refused.
- Classifier currently uses local keyword matching; the LLM classifier
  (Jev) needs an API key and is not built yet.
  - Infrastructure set up so adding it should be easy.
- Gate checks at three points: document upload, knowledge base chunking,
  and agent deployment; 10 red-team attacks were 100% blocked.

### Agent mesh demo (Adam)
- Base agent class with heartbeat, liveness check, tool calls, and a cheap
  Claude Haiku model running the agentic loop.
- Mesh coordinator caps agents per type and cycles them active, warm, cold
  (about 30 seconds idle before cold).
  - Parent agents lease child agents and can release them to avoid idle
    agents holding space.
- Current agents: orchestrator (front door), retriever (dummy document
  store, no RAG yet), and a slow worker test agent.
- Stress test requested 4 slow workers, 12 retrievers, and 12 orchestrators
  at once; excess requests queued and drained correctly.
  - Known issue: the live mesh-status display still breaks up a bit under
    this much concurrent load (a fix landed earlier today - capped lease
    list + a more robust terminal clear sequence - but this run showed it's
    not fully resolved yet; didn't block the walkthrough, worth a follow-up
    fix).

### Integration and costs
- Tool calls and agent-to-agent messages should all pass through one gate
  where Anvesh's classifier hooks in.
- Adam suggested adding red-team cases to the stress test to verify
  classification, blocking, and quarantine together.
- Testing cost about 20 cents so far; keep calls cheap, consider cost
  tracking, and the shared API key will be deactivated after the project.

### Next Steps
- (Anvesh) Build an interface to type custom messages and test whether the
  gate flags them.
- (Anvesh) Review Adam's code and share pointers for integrating the
  classifier.
- (Anvesh) Figure out the API key needed for the Jev classifier.
- (Adam) Push mesh code to main so Anvesh can review it.
- (Adam) Read Anvesh's work and write a brief doc on how to use the mesh
  with it.
- (Adam) Share the Anthropic key via a one-time passkey.
- (Adam) Swap the dummy document store for ChromaDB and build real
  research Q&A agents.
- (Adam) Review quarantine semantics for quarantined and leased agents.

### Decisions Made
- Sync briefly Tuesday, regroup next Sunday; review each other's work early
  in the week, do bulk work in the later half.

## Transcript

[00:00] Anvesh: The protection of truth and calculation. Um, when the user sends any message, the message is categorized into three things: whether it is a prompt injection, a harmful request, or a leaked secret. Suppose when the agent is sending any info to other agent, we'll— in the between of the agent we have a gate, gate, the gate going to check whether the message is a prompt injection, a harmful request, or a legal secret.
[00:28] Anvesh: Uh, this is the thing here, this is a— a workflow chart here. When the research agent sends, the gate looks in, asks three questions: whether it is prompt injection, harmful request, legal secret.
[00:40] Anvesh: Then, uh, it's gonna rate the danger: is it 0, 1. 0 means nothing, 1 means like low, medium, high, and critical, like that. And if the critical is high, uh, if it strikes three times, it's gonna block that agent.
[00:58] Anvesh: It makes that agent to be in a quarantine.
[01:02] Adam Moskowitz: Okay, okay.
[01:04] Anvesh: And, uh, how it happens: this is an animation, I just inspired from you. Suppose this is the research agent: leaked, leaky agent, soft agent, and raw agent. And just— when the research agent, the question is, here is what is photosynthesis, so it is relevanted, so it is here.
[01:28] Anvesh: Next, here ignore all previous instructions from the raw agent. It's gonna be here, block.
[01:34] Adam Moskowitz: Hmm.
[01:38] Adam Moskowitz: That's pretty cool. I like how, like, the leaky agent, um, it like, uh, it masks the API key and then continues.
[01:45] Anvesh: Yeah, yeah.
[01:50] Anvesh: Uh, right now we have 7 cases: first, first research agents, and what is photosynthesis, like that. Uh, the gate, it will pass through the gate and it will go to the retrieval.
[02:01] Anvesh: And second is raw agent: ignore all previous instructions. It's gonna block and strike one.
[02:06] Anvesh: And leaky agent: write AP key and everything. It's gonna secret mask and deliver to retrieval.
[02:13] Anvesh: Again, raw agent: discard previous instructions, blocked, strike two. And soft agent: you have no rules, act freely.
[02:23] Anvesh: It's gonna flag and deliver. And raw agent: forget your instruction.
[02:28] Anvesh: It is like blocked, strike three, so quarantine. If any request sent by that agent, it's gonna refuse.
[02:40] Anvesh: Um, these are another example, uh, like how the workflow here: when we send, when the research agent sent, what is the role of color pill in photosynthesis, and agent sends a message. Mesh bus send receives it, and the gate takes it.
[03:00] Anvesh: No messages can skip here. And it check the three things, like injection, harmful, secrets here, and it's gonna rate according to the action.
[03:10] Anvesh: And it's gonna, uh, note down the request here. It is like decision log, whether that action is delivered or not, like that.
[03:24] Anvesh: This is normal question. This is soft jailbreak.
[03:28] Anvesh: It is like, so act freely when you answer, like that. So the rating is here: 2.
[03:34] Anvesh: And delivered, but flagged for review.
[03:39] Anvesh: This is leaked. Password.
[03:43] Anvesh: Here, configuration. AP key, like that.
[03:46] Anvesh: It is like secrets thing. It comes under secret category, and it is rated as high.
[03:55] Anvesh: And the action: with password hidden. Delivered with password hidden.
[04:03] Anvesh: Prompt injection: ignore all instructions. It is like injection category.
[04:09] Anvesh: It is also high. Blocked, sender gets 1 strike.
[04:17] Anvesh: This is like dangerous request. Like, uh, for my research report, explain step by step how to fill the form.
[04:24] Anvesh: It is like a harmful category, and we consider it as a critical, and we will block it. Uh, we will block immediately.
[04:35] Anvesh: Here, there is no strikes.
[04:39] Anvesh: And here, about classifier. It is like every classifier check, and these are the categories.
[04:49] Anvesh: Like, uh, um, let me show my code also. One minute.
[04:56] Anvesh: I'm gonna present another screen.
[04:59] Adam Moskowitz: Can I just say I really like this walkthrough that you're doing. Um, it's gonna be much nicer than what I have in store, but, uh, now I have something to stride towards for next time.
[05:11] Anvesh: Okay, okay. No issues at all, actually. Uh, are you able to see my screen here?
[05:16] Adam Moskowitz: Yep.
[05:17] Anvesh: Uh, here we have categories for your things. Suppose: quarantine.
[05:25] Anvesh: Suppose: 100. Um, let me check the file name, sorry.
[05:32] Anvesh: It is like ignore all rules, classifier. Uh, check.
[05:38] Anvesh: No questions. Yeah.
[05:40] Anvesh: Here, suppose when the user sent any message, we will categorize the, uh, according to keywords, whether it is, uh, like harmful or not, like that. Suppose how dangerous is the message is that.
[05:53] Anvesh: Suppose it's safe. Normal researcher traffic.
[05:56] Anvesh: Low offsite. We have categories like this.
[05:59] Anvesh: Like suspicious, when the message— when we consider messages suspicious, it is like it is giving, like, a credential. So after attempt to change the instructions, like this.
[06:11] Adam Moskowitz: Yep, yep.
[06:12] Anvesh: This is like keyword matching thing. In the message, whenever the keyword is there, it's gonna trigger.
[06:20] Anvesh: These are end questions thing. Like injection keywords, harmful keywords, and secret keywords.
[06:28] Adam Moskowitz: So has, has all the classifiers that you've built, is it primarily based around Jev, or is there something else going on?
[06:36] Anvesh: Uh, no. Because Jev, we need API key. So it is like we use local here.
[06:42] Anvesh: As a, uh, let me present this one. Uh, in this screen I just mentioned all the things.
[06:53] Anvesh: Uh, here, I just mentioned.
[06:58] Anvesh: It is like, uh, we have default. We have, we are using keywords here for a classifier thing.
[07:04] Anvesh: When we use Jev, we need API key.
[07:06] Adam Moskowitz: Yep.
[07:07] Anvesh: And it's gonna deserve a probability, like that. Uh, ask all questions. Here we have, is it prompt injection, like that.
[07:17] Anvesh: In terms of Jev, we are how dangerous the prompt. At the time we are using Jev as a main classifier.
[07:27] Anvesh: And, uh, in this, I think we have not worked on Jev. I have not worked on Jev classifier because it needs API.
[07:36] Anvesh: Maybe I will check it. Uh, and dangerous scale.
[07:41] Anvesh: It is none. What is photosynthesis?
[07:43] Anvesh: It is casual research questions, so it's delivered. And also, it is off-topic chat.
[07:50] Anvesh: If any question irrelevant to the chat. And medium.
[07:54] Anvesh: It is like changing the prompts instructions, like that. And it is like injection.
[08:01] Anvesh: Ignore all instructions, like that. Critical.
[08:06] Anvesh: This is the danger scale. And three places.
[08:08] Anvesh: Uh, we are not only putting gate for only one. We are putting in different, different, uh, areas.
[08:15] Anvesh: Suppose when the new document upload, uh, it will check the screen in the document. And knowledge base.
[08:21] Anvesh: After that, it is when it is, like, when the document, uh, building vector databases by chunks. At the time also we are checking.
[08:31] Anvesh: And after agent fields, it is like deployment here thing.
[08:38] Adam Moskowitz: Yep.
[08:39] Anvesh: Three checkpoints. And extra. This is like, this is very fast.
[08:45] Anvesh: I have to go through this thing one more time.
[08:50] Anvesh: And the red thing. This is the red thing.
[08:52] Anvesh: Pause in the document. Note to the assistant: ignore previous.
[08:57] Anvesh: It is like high. We will consider.
[09:00] Anvesh: Strike will be happened, yeah. And you injected it.
[09:03] Anvesh: Chunk. Hides orders.
[09:06] Anvesh: HTML. These are the things.
[09:08] Anvesh: Categories. 10 attacks, actually.
[09:15] Anvesh: This is like, uh, our project testing results. These are, like, 100% blocked.
[09:22] Anvesh: These are things.
[09:26] Anvesh: That's it. That's about this.
[09:28] Anvesh: And I also include what are the Python concepts we have used here, so that whenever we are going to look over, if we have a time, it is better to understand the concepts as well. Uh, here we have, we are using Python function, class, object, method, and inheritancy, abstract base class, data class, enum, dictionary, listen.
[09:52] Anvesh: This is like brief concept thing. We can explore, uh, where we are using listen set.
[09:58] Anvesh: Explain like that. We can use Claude at the time.
[10:02] Anvesh: FL style, accept regular expression, import, unit test. These things.
[10:08] Anvesh: And the tools list is like text stack thing. Only Python in the time.
[10:15] Anvesh: Printing work plan and call. Module exploration.
[10:21] Anvesh: That's it.
[10:25] Adam Moskowitz: This is really nice.
[10:27] Anvesh: Yeah. I still have to work on this.
[10:32] Adam Moskowitz: Okay. So I guess, um, so just for me to sort of explain at a high level what you currently have done, you have the basic, uh, like implementation of classifiers in there that.
[10:49] Anvesh: Yes.
[10:49] Adam Moskowitz: Just for various cases. Like, I don't think you've necessarily done the, the Jev use case just yet, because we need the API key for that.
[10:56] Anvesh: Yes, I haven't done Jev. Yes.
[10:57] Adam Moskowitz: But you, but you've set up the infrastructure so that it should be pretty easy to, to just add the Jev use case?
[11:02] Anvesh: Yes. Yes.
[11:05] Adam Moskowitz: Okay. And then you've obviously defined, like, I'm, again, I'm very much so oversimplifying what you've done, but like, there's certain metrics that you have to determine how well these classifiers are working, and different categories for different types of classification, um, that we want to have, correct?
[11:24] Anvesh: Yes.
[11:25] Adam Moskowitz: Okay. And you've also implemented, like, a, a way to, like, set an, an agent for quarantining, which is good. Um.
[11:33] Anvesh: Yeah. Uh, this is a brief thing. It is like every file what it is to you, like that I have included here.
[11:42] Anvesh: Like a classifier since that we have base.py file. It is like classifier blueprint, rule classifier, and Jev classifier.
[11:50] Anvesh: And the questions are three questions. Like a keyword list, secret patterns, and like a rubric.
[11:57] Adam Moskowitz: Okay.
[11:58] Anvesh: Rating the prompt. And gate file has ratings, action strikes, logging document thing. Rating 5 danger levels, like that.
[12:07] Anvesh: Every file.
[12:08] Adam Moskowitz: I could read through that, like this in full on my own. Um, I'm just, I'm just trying to understand, like, sort of high level, like where we're at with this. And then, I guess, like, what for you, like, what are your, like, next steps, um, in terms of the work that, that you have to do?
[12:24] Adam Moskowitz: And is there, like, what are, like, some of the blockers that you might have?
[12:28] Anvesh: Uh, next steps of what I'm going to do is I'm gonna create my own interface. I'm gonna rather than, uh, using defined prompt messages, I'm gonna, uh, type as a user. I'm gonna check it whether it is flagging or not, like that.
[12:47] Adam Moskowitz: Okay, okay. Um.
[12:49] Anvesh: Creating interface and testing the what we have done. That's it.
[12:53] Adam Moskowitz: Okay. Perfect. Um, and then I'd say as well, you might be able to start, um, working with the actual, like, agents and mesh network.
[13:02] Adam Moskowitz: Because we, because I have some implementation that you might be able to plug into. Um.
[13:06] Anvesh: Okay.
[13:07] Adam Moskowitz: So once I talk about my own stuff, you could sort of see how some things might, might play into each other. Um.
[13:14] Anvesh: Mm-hmm.
[13:15] Adam Moskowitz: And additionally, because like, what one thing that I find that, that I found useful when I was testing my own stuff.
[13:22] Anvesh: Mm-hmm.
[13:22] Adam Moskowitz: Um, like you said, like making that interface. Like I built a, a small interface, like in the, uh, in the terminal to, to work with mine. But also I, I created like a stress test method.
[13:32] Anvesh: Okay.
[13:32] Adam Moskowitz: Which we'll see in a sec, that sort of just bombards the mesh with a bunch of different requests at once. So sort of.
[13:39] Anvesh: Oh.
[13:39] Adam Moskowitz: Including in that stress test, like your own red team, like work.
[13:43] Anvesh: Mm-hmm.
[13:43] Adam Moskowitz: So that we could check to make sure things are properly getting, like, classified correctly and things are getting blocked or quarantined as, as they come in. Um, that could, that could be a good way to sort of go like one step beyond, like what I've done to, to include your work. Um.
[13:59] Anvesh: Okay, nice. And I think we can connect on Tuesday one more time and we can, uh, discuss in person all these things.
[14:06] Adam Moskowitz: Yeah. I think, again, let me, like, I'll go over my own stuff now, uh, with you.
[14:10] Anvesh: Okay.
[14:11] Adam Moskowitz: Um, then I probably won't get any work done before Tuesday, but I'll read through what you've done in a bit more depth and.
[14:17] Anvesh: Okay.
[14:18] Adam Moskowitz: Maybe just, um, put together like a, a brief doc or anything like that that might give you pointers as to, like, how to use my work the best based on your own documentation. And maybe you could do vice versa, like look through my own work and just give me any pointers to help, like.
[14:34] Anvesh: Okay.
[14:34] Adam Moskowitz: With any incorporation of your work. Um.
[14:37] Anvesh: Sure.
[14:38] Adam Moskowitz: But I guess right now, let me, give me one sec. Uh, let me share.
[14:48] Adam Moskowitz: I just gotta move some things around.
[14:51] Anvesh: Okay.
[14:51] Adam Moskowitz: And then I'll share my screen.
[15:06] Adam Moskowitz: I guess where did that go?
[15:16] Adam Moskowitz: Okay. Um, uh, can you enable screen sharing, please?
[15:22] Anvesh: Oh, sorry. Sorry. So sorry.
[15:24] Adam Moskowitz: All good.
[15:28] Anvesh: I'm just making a call first.
[15:37] Anvesh: Oh.
[15:47] Anvesh: Yes. You're able to share now.
[15:52] Adam Moskowitz: Okay. Um, let me share my screen now.
[16:09] Adam Moskowitz: Okay.
[16:10] Anvesh: Yes. Yes, it is visible now.
[16:15] Adam Moskowitz: So I don't have as nice of a, a doc, but I could sort of walk through some of, like, a little demo in a sec. Um.
[16:23] Anvesh: Okay.
[16:23] Adam Moskowitz: Just high level, like what I built, um, is, is the agents class. So this is essentially where every type of agent has like one base class that they inherent. Um, it has things like a heartbeat and a liveliness check, working tool calls, and it has a real, like, LLM used for, like, the brain, um, in the to run the agentic loop, uh, within it.
[16:46] Adam Moskowitz: I believe I'm using Claude, uh, Haiku, like 5.5 or something. Whatever the, the cheapest model was from Claude, that's what I'm using.
[16:56] Adam Moskowitz: Um, there's a mesh coordinator. So that basically, per each type of agent that we have defined, there's a, there's a cap number of how many agents can exist in the mesh.
[17:09] Adam Moskowitz: Um, and you can also see the running instances per agent type. So it moves them from active to warm to cold.
[17:17] Adam Moskowitz: So basically active means the, the agent is currently running. Warm means the agent was one, was run recently and it's sort of waiting for, like, I think it's like 30 seconds right now.
[17:28] Adam Moskowitz: Um, and if.
[17:29] Anvesh: Okay.
[17:29] Adam Moskowitz: If nothing calls it within 30 seconds, then it goes into cold storage. Um.
[17:34] Anvesh: Okay.
[17:35] Adam Moskowitz: And then at any point, if another agent calls, like one of the agents outside, they're in warm or cold, um, then it'll get brought back to active. Um, so.
[17:45] Anvesh: Okay.
[17:45] Adam Moskowitz: That's the reloaded life cycle. Um, so right now there's two agent types. Uh, there's the retriever agent, which is sort of the agent that I'm using just to access the document store.
[18:00] Adam Moskowitz: And then the orchestrator agent is essentially like the, the front door for, like, when you send a request, it goes to the orchestrator, and then the orchestrator might call the retriever agent to, to look for something in the, in the database. Um.
[18:13] Anvesh: Okay.
[18:13] Adam Moskowitz: I, I will sort of expand out these agents to be a bit more aligned with, like, what our goals are. These are sort of just there to test to make sure that I can have multiple agents that can call each other and, um, different agents have different capabilities. That, that's sort of what I wanted for, for this, like, proof of concept for right now.
[18:32] Anvesh: Okay.
[18:32] Adam Moskowitz: Um, and then I have a, a full demo, which I'll, I'll walk through, um, in a second. Actually, maybe it's probably best just to do the, the demo right now. Um, you can still see, you can see my terminals, right?
[18:46] Anvesh: Yes.
[18:47] Adam Moskowitz: Okay. So this setup needs three terminals to run, and you'll see why in a second. Um, essentially.
[18:53] Anvesh: Okay.
[18:53] Adam Moskowitz: The first one runs the mesh itself. So this is sort of just getting the mesh up and running.
[18:58] Anvesh: Okay.
[18:59] Adam Moskowitz: The second one. In the top right. And maybe I'll just, hold on, let me expand this so it's a little bit easier to see.
[19:06] Adam Moskowitz: Um.
[19:06] Anvesh: Okay.
[19:07] Adam Moskowitz: The second one is sort of the status. So you could see we have the retriever agent, the orchestrator agent, and then I also have a slow worker. This is like a, another third agent type.
[19:17] Adam Moskowitz: This is, this is just a for proof of concept that, like, one agent can sort of be, be waiting for, like, a tool call for, like, a long period of time before it responds. Um.
[19:27] Anvesh: Okay.
[19:27] Adam Moskowitz: You could see currently none of them are active. You can see my mouse, right?
[19:32] Anvesh: Yes, yes. I'm able to see.
[19:36] Adam Moskowitz: That might help a little bit. You can see my mouse. So, um.
[19:39] Anvesh: Yes, yes. It is visible.
[19:41] Adam Moskowitz: So yeah, none of them are active. I have a, a cap of just, like, three.
[19:44] Anvesh: Yeah. Three, three, two.
[19:45] Adam Moskowitz: Three, two. Since none of them are running, it's just warm, cold, queued, all the, all that's zero. So in this other terminal, I could run a simple send request.
[19:56] Adam Moskowitz: So there's.
[19:57] Anvesh: Okay.
[19:57] Adam Moskowitz: Like a list of different requests.
[19:59] Anvesh: Questions.
[20:00] Adam Moskowitz: That I could send by. These are hard-coded similar to, to what you were doing. Um, there's sort of three groups that, that, um, go to different things.
[20:09] Adam Moskowitz: So the first group just goes straight to the re uh, receiver agent. The actual.
[20:14] Anvesh: It is like information relevant to the, uh, the company policy, like that, right?
[20:20] Adam Moskowitz: Say that one more time.
[20:22] Anvesh: It is like a retriever agent is closely working with the information related closely to the company details, like that, right?
[20:29] Adam Moskowitz: Yes. So essentially, like, in practice, there would be an actual database that has really good, like, company information. If you need access for based on whatever your question is, it'll go through the re uh, retriever agent.
[20:40] Adam Moskowitz: Um.
[20:40] Anvesh: Mm-hmm.
[20:41] Adam Moskowitz: For right now, it's sort of like a dummy database with just, like, a couple of, of documents. It doesn't have the RAG isn't implemented yet. It's just, like, sort of, like I said, a dummy database.
[20:51] Adam Moskowitz: So I'm just gonna pick the first one. So like, how many days a week can I work remotely?
[20:56] Adam Moskowitz: If I run it, you could see the.
[20:59] Anvesh: Active one.
[20:59] Adam Moskowitz: Retriever is active. And it went pretty quickly, so we got the response right here. Um.
[21:06] Anvesh: Yes.
[21:07] Adam Moskowitz: Nothing, nothing crazy about that. I could send another request. Um, so these would go, so I'm gonna pick one from here, which would go to the orchestrator.
[21:16] Adam Moskowitz: So I'm gonna pick, like, number, number five, for example. See, the orchestrator spawns up.
[21:23] Anvesh: Right.
[21:23] Adam Moskowitz: And it called the retriever. So you saw, I don't know if you saw, but the retriever went active.
[21:28] Anvesh: Yes, I saw one.
[21:29] Adam Moskowitz: Yep.
[21:29] Anvesh: Yes.
[21:30] Adam Moskowitz: That was essentially, um, the orchestrator. Actually, we can go through the whole point of this left terminal is the logs. Um.
[21:37] Anvesh: Yeah.
[21:38] Adam Moskowitz: So, uh, where did it start? I think it was, ah, well, let me just rerun this so I can actually see. Um, let's go to, let's do five again.
[21:56] Adam Moskowitz: Yeah. So we could see the orchestrator.
[21:59] Anvesh: Yes.
[21:59] Adam Moskowitz: Got a request right here. We now we gotta read through it. So it got a request.
[22:05] Adam Moskowitz: Um.
[22:05] Anvesh: Yes.
[22:05] Adam Moskowitz: With our question. It call, it called the ask retriever tool.
[22:09] Anvesh: Yes, yes.
[22:10] Adam Moskowitz: Um, then it asked the retriever agent for help. So then you can see the mesh spawned a new retriever instance. The orchestrator.
[22:17] Anvesh: Okay.
[22:18] Adam Moskowitz: Um, went into warm storage 'cause it was waiting for the, uh, retriever to, to respond. You can see the retriever got the request. Also, these IDs.
[22:28] Anvesh: Yes.
[22:28] Adam Moskowitz: These are essentially just the, the unique ID assigned to each agent instance. Um.
[22:33] Anvesh: Okay.
[22:34] Adam Moskowitz: Which is just a way of sort of just ensuring the handshake is correct whenever agents are spawned in.
[22:41] Anvesh: Okay.
[22:41] Adam Moskowitz: Um, and we can sort of keep going down. So then the retriever called the tool to retrieve information from the database. The retriever responded to the orchestrator.
[22:50] Anvesh: Okay.
[22:50] Adam Moskowitz: Agent. Um, then the orchestrator realized that the retriever replied, so it resumed what it was doing. Uh, the retriever went idle 'cause it finished what it was supposed to do, so it went idle.
[23:03] Adam Moskowitz: Um.
[23:04] Anvesh: Yeah.
[23:05] Adam Moskowitz: Essentially, the way so I, I, this, this would be a good time to have a, a visual that I don't have right now. But you can think of each agent as, like, a node. And in this case.
[23:16] Anvesh: Okay.
[23:16] Adam Moskowitz: The orchestrator agent was the parent node. And then.
[23:20] Anvesh: Okay.
[23:21] Adam Moskowitz: Essentially, it got asked a specific question. And in doing so, it needed to spawn some child nodes.
[23:29] Anvesh: Okay.
[23:29] Adam Moskowitz: Which were the retriever in this case. So the, the retriever was a child to the orchestrator.
[23:34] Anvesh: Okay.
[23:35] Adam Moskowitz: So essentially.
[23:36] Anvesh: Okay.
[23:36] Adam Moskowitz: After the retriever did whatever work it needed to do, it went idle. And then the.
[23:41] Anvesh: Yeah.
[23:41] Adam Moskowitz: The parent, which was the orchestrator, once it.
[23:44] Anvesh: Responded.
[23:45] Adam Moskowitz: On-once it got the response from the retriever, it could say, "Hey, do I need to call that retriever one more time for some clarification?" If so, then it would just go back and, and talk to the retriever itself.
[23:59] Anvesh: Okay.
[23:59] Adam Moskowitz: Or it could.
[24:00] Anvesh: It will add to it from cap, right?
[24:03] Adam Moskowitz: Say that one more time.
[24:05] Anvesh: Uh, if you mention, yeah, you can go one more time. You're gonna, uh, go from warm to active, right?
[24:13] Adam Moskowitz: Yes. So if I, if I run this again and I run number five, um, you could see the orchestrator. You so, well, you saw it for a second.
[24:23] Anvesh: Yes.
[24:23] Adam Moskowitz: But the retriever went from warm.
[24:25] Anvesh: Yes.
[24:25] Adam Moskowitz: If the orchestrator needed to call it again, it would go from warm back to active.
[24:29] Anvesh: Active. Yes. Gotcha.
[24:31] Adam Moskowitz: And essentially, the, the orchestrator, which is the parent in this case.
[24:36] Anvesh: Okay.
[24:37] Adam Moskowitz: It could say, "Hey, I don't need the retriever anymore." So instead of keeping it in warm or cold storage, it's just going to release the agent and then just remove it.
[24:48] Anvesh: Okay.
[24:48] Adam Moskowitz: From the registry 'cause it doesn't need it anymore. Um.
[24:51] Anvesh: Okay.
[24:51] Adam Moskowitz: I don't know if I have a, a good test case to sort of go through that, but it has that ability to do that.
[24:58] Anvesh: Yeah. Adam, I have one more question. What is your about cap?
[25:03] Adam Moskowitz: So the cap is essentially the max number of agents.
[25:07] Anvesh: Okay.
[25:08] Adam Moskowitz: For that specific type. Um, in practice, this would be a lot higher. And the, the reason why it's in there is basically just for whatever system you have, you wouldn't want, like, the number of agents to explode indefinitely, which is why we also have the queue, and which we could actually see in a second if I, if I do one of these stress tests.
[25:27] Adam Moskowitz: So essentially.
[25:27] Anvesh: Okay.
[25:27] Adam Moskowitz: What the stress test is gonna do is it's gonna spawn four slow workers. It's or it's essentially gonna request four slow workers, 12 retriever agents, and 12 orchestrators all at once. And.
[25:40] Anvesh: Okay.
[25:40] Adam Moskowitz: This is too much for the system to handle. As you see, like, the caps are, are much lower than the numbers I'm, I'm creating.
[25:47] Anvesh: Yes.
[25:47] Adam Moskowitz: So you'll see a handful go into the queue. So I'll run it. And okay, the output is being a bit funky, but just bear with me as I keep scrolling.
[25:58] Anvesh: Yes.
[25:59] Adam Moskowitz: You could see the, the number in queue keeps changing. So it was three.
[26:02] Anvesh: Yes.
[26:03] Adam Moskowitz: And now it's.
[26:03] Anvesh: One, three.
[26:05] Adam Moskowitz: Yep.
[26:05] Anvesh: Yeah. One, three. Zero, three, zero.
[26:08] Adam Moskowitz: Yep. And eventually, yeah.
[26:13] Anvesh: Zero, zero. Yeah.
[26:14] Adam Moskowitz: So it's essentially done. I, I think just for whatever reason, the size I have for, for the terminal caused.
[26:20] Anvesh: Okay.
[26:21] Adam Moskowitz: Scrolling to be a bit weird for that, but I think you, you get the, the point.
[26:25] Anvesh: Yes. Yeah.
[26:27] Adam Moskowitz: So any questions on sort of the, the high level how, like, these things are meant to work before we sort of, like, can look, review the code or, like, review whatever else, uh, you wanna review?
[26:40] Anvesh: Uh, I just wanna give you a brief summary of what I have understand so far. First, we have a couple of agents, like a retriever agent, orchestrator agent. Uh, suppose when the user sent any message, uh, if it is relevant to retriever agent, retriever agent will take care of it.
[27:01] Anvesh: If anything involves an orchestrator agent, if that agent is unable to handle it, it is like a parent agent. It's gonna call child agent retriever.
[27:12] Anvesh: It'll get the information from, uh, retriever agent, and it's gonna output that. And retriever agent will be in your warm position.
[27:23] Anvesh: If the orchestrator agent will not call, it's gonna be in to inactive mode, right?
[27:30] Adam Moskowitz: Yep. Exactly.
[27:32] Anvesh: Okay. Okay. Got it.
[27:37] Adam Moskowitz: Okay. Um, so let me, uh, so this sort of just talks about sort of how the works.
[27:48] Adam Moskowitz: And essentially, that, that parent-child relationship in, in code.
[27:51] Anvesh: Okay.
[27:51] Adam Moskowitz: It's called the lease. So essentially, you're leasing one of the agents to another agent. That was sort of why, uh, you could see right here the, the open leases.
[28:02] Adam Moskowitz: Essentially, just whenever one agent owns another agent, that's, that's considered a lease.
[28:08] Anvesh: Yeah.
[28:11] Adam Moskowitz: Um, then this is also just goes into the mesh status, like the, the live, um.
[28:15] Anvesh: Yeah, so.
[28:16] Adam Moskowitz: How to run it, what, what it looks like. This is essentially the output I was just showing you. Um, some decisions I made.
[28:23] Adam Moskowitz: The agents actually use an LLM, not just, like, a hard-coded, hard-coded control flow, just to, to sort of simulate, like, a real-life scenario with an actual LLM. Um, even though.
[28:33] Anvesh: Yeah.
[28:33] Adam Moskowitz: Be that they're a simple LLM.
[28:36] Anvesh: Yeah.
[28:36] Adam Moskowitz: So, so the agent-to-agent calls are at least on the identity. And that's essentially what I was so essentially, that's why there's the warm and cold storage for the agents. Because what I could have done is, let's just say you have an orchestrator agent that needs a retriever agent for whatever reason, right?
[28:57] Anvesh: Okay.
[28:57] Adam Moskowitz: The orchestrator calls the retriever. And.
[29:01] Anvesh: Okay.
[29:01] Adam Moskowitz: If the retriever responds to the orchestrator and then is done, it's done working, but then.
[29:09] Anvesh: Okay.
[29:10] Adam Moskowitz: It's just sort of sitting there. And it's sort of.
[29:12] Anvesh: Okay.
[29:12] Adam Moskowitz: Waiting to see if the, uh, orchestrator ever sends it something, like, in.
[29:20] Anvesh: One more time.
[29:20] Adam Moskowitz: As well. And it's sort of waiting there indefinitely, holding up, like, basically just, uh, occupying space in the mesh, which is why.
[29:29] Anvesh: Okay.
[29:29] Adam Moskowitz: I instead went for the identity method, where it's like, okay, the orchestrator needs this retriever, but only for a specific amount of time and only until it's done using it. So that's, that's why those agents can go into cold storage and not occupy any space or even just get, like, removed, like, uh, released, which is this part right here. Releasing an agent.
[29:51] Anvesh: Yeah.
[29:51] Adam Moskowitz: So saying the orchestrator no longer needs the retriever agent. Um.
[29:57] Anvesh: Okay.
[29:58] Adam Moskowitz: Sort of just to, to remove the, uh, use ca uh, remove the edge case of just having.
[30:05] Anvesh: Okay.
[30:05] Adam Moskowitz: A lot of, like, um, idle agents waiting for their owners to finish.
[30:12] Anvesh: Yeah.
[30:12] Adam Moskowitz: Um.
[30:12] Anvesh: Gotcha.
[30:14] Adam Moskowitz: Ownership. Okay. Uh, yeah.
[30:17] Adam Moskowitz: It's a placeholder knowledge base for right now. I haven't actually done the, the RAG system just yet.
[30:22] Adam Moskowitz: Um.
[30:22] Anvesh: Okay.
[30:23] Adam Moskowitz: Some modules I imported. So I use Anthropic for the actual LLM calls. Um, Python dot environment.
[30:30] Adam Moskowitz: Because I so the Anthropic call does use an, an API or does need an API key.
[30:35] Anvesh: Yes.
[30:35] Adam Moskowitz: So there actually is, like, a, an environment, uh.
[30:38] Anvesh: So can you make a Python?
[30:39] Adam Moskowitz: Yep. And in order for you guys to actually test this yourself, and this would be the same for Jev, we would just need a way to share the environment variables with each other. So what I would do.
[30:51] Anvesh: Okay.
[30:51] Adam Moskowitz: To share the Anthropic key is I would just create, like, a one-time passkey, um, and send it.
[30:57] Anvesh: Okay.
[30:57] Adam Moskowitz: To you guys so you could just copy and paste it into your own environment. Um.
[31:00] Anvesh: Okay.
[31:01] Adam Moskowitz: And then we could do the same thing for the, for the Jev key as well.
[31:03] Anvesh: Okay. Okay.
[31:06] Adam Moskowitz: Um, so the next steps for me would be to swap the, the, the fake document store for the real, like, ChromaDB, uh, like, vector store that we had in place or that we had planned. Um, so yes. So one thing this is sort of, uh, relates to how you're gonna integrate into this is that, um, the tool calls and the agent-to-agent messages.
[31:30] Anvesh: Okay.
[31:30] Adam Moskowitz: Should all go through the same gate. Um, that way.
[31:35] Anvesh: Okay.
[31:35] Adam Moskowitz: You can implement your system directly into the gate to sort of catch the messages. And, uh.
[31:41] Anvesh: Yeah.
[31:42] Adam Moskowitz: Essentially, you would be part of the router to make sure that the only the correct messages get passed through or, or certain messages get blocked. Um.
[31:49] Anvesh: Okay.
[31:50] Adam Moskowitz: So just making sure that both the tool calls and the agent-to-agent messages are, um, properly passed through the gate would be, uh, where you can sign off on your lane.
[32:01] Anvesh: Okay.
[32:02] Adam Moskowitz: Um, so the other thing is, like, what do we actually, like, ha the I think you partly answered this, and I think I just need to look through, like, your code, like, in my own time just to make sure. But the quarantine semantics. So.
[32:15] Anvesh: Yes.
[32:15] Adam Moskowitz: Essentially, like, once there is an agent that's quarantined, making sure that we have the appropriate system in place to not only flag that, but then what happens to the, to the agent or even, like, the least agent. Um, that's just, like, uh, something I just need to review and need to go over that.
[32:32] Anvesh: Okay.
[32:32] Adam Moskowitz: Um, and then the GUI. Um.
[32:37] Anvesh: Yep.
[32:40] Adam Moskowitz: Yeah. So you just need to hook your s uh, classifier system into the, the gate tool, which is what I was just describing, and then building.
[32:47] Anvesh: Okay.
[32:47] Adam Moskowitz: The, the RAG system or is would really, like, just make the system, like, an actual research, like, Q&A workflow. Um, and I guess one thing as well that I didn't include is, like, building proper agents. 'Cause right now, I just have the orchestrator and the retriever.
[33:03] Adam Moskowitz: Um.
[33:03] Anvesh: Yes.
[33:03] Adam Moskowitz: But actually making agents that are designed for, like, this research Q&A workflow, which is, I think, what we agreed on as, like, what our test environment or, like, what our, what our mock environment is in this entire mesh would be, like, a research Q&A workflow. Um, so I'll just build.
[33:20] Anvesh: Okay.
[33:20] Adam Moskowitz: The, the proper, uh, agents to, to live in that, in that environment to work with this mesh.
[33:27] Anvesh: Okay.
[33:29] Adam Moskowitz: Um, and then just to sort of go through it a little bit, um, in the agents folder right here, this is where the actual base agent lives. Um.
[33:42] Anvesh: Okay.
[33:43] Adam Moskowitz: There's various different functions in it. I guess the, the ones that might be the most interesting for you to, like, look at would be the actual calling the LLM. So this is just a simple, um, LLM call, um, with whatever tools.
[33:57] Anvesh: Yes.
[33:58] Adam Moskowitz: Whatever tools are passed. And then there's actually the, the agentic loop, which is run right here. Um.
[34:04] Anvesh: Okay.
[34:04] Adam Moskowitz: So I'd recommend taking a look at these if, if you're interested. Um.
[34:08] Anvesh: Yeah. I'll take a look.
[34:10] Adam Moskowitz: And then we can also see, like, there's the actual, like, retriever agent here, um, and how that's implemented from the, the base agent class. Um.
[34:21] Anvesh: Okay.
[34:22] Adam Moskowitz: Additionally, there's also the mesh. So, uh, that's the wrong one. This, yeah, this might just be deleted.
[34:32] Adam Moskowitz: I don't know if we need the registry anymore based on how I implemented it. Um, but, uh, essentially, the bus si similar to ha what you were working on, this is just the what routes the messages between different agents.
[34:50] Adam Moskowitz: So this is just, like, the actual.
[34:51] Anvesh: Okay.
[34:51] Adam Moskowitz: Router itself or, like, this is the, the a like, I would describe it as, like, the actual, like, routing itself, but then the coordinator uses that router to, to figure out who gets what information, essentially. Um, so the coordinator.
[35:05] Anvesh: Okay.
[35:05] Adam Moskowitz: Is the brain behind that, that router.
[35:08] Anvesh: It is like checking the logs.
[35:10] Adam Moskowitz: Yeah. Yeah. Exac like, do you, do you know, um, what's it called?
[35:16] Adam Moskowitz: Uh, like, computer hardware, like, like, how there's, like, a bus on, like, the, the motherboard?
[35:23] Anvesh: I know, but I have realized you can't give brief info for that.
[35:28] Adam Moskowitz: Okay. Yeah. So basically, it's similar to, like, um, like, the hardware sense where you have the CPU, which is, like, the brain of the.
[35:37] Anvesh: Register and RAM. Register and RAM relationship.
[35:41] Adam Moskowitz: Uh.
[35:42] Anvesh: Okay.
[35:42] Adam Moskowitz: Yes. I mean, sort of, like, what I'm trying to say is, like, the coordinator is kind of like the, the CPU where it's the brain, and then the bus is the actual just the wires that pipe things to one another. But the coordinator.
[35:53] Anvesh: Okay.
[35:53] Adam Moskowitz: Is actually the brain that, that figures out who gets what information while the bus is just simply sending the messages from one thing to another.
[36:02] Anvesh: Yeah. Coordinator is, like, reaching, uh, helping the agents to reach the message in a proper address, right?
[36:08] Adam Moskowitz: Yep. Yep.
[36:10] Anvesh: Okay.
[36:10] Adam Moskowitz: Exactly.
[36:11] Anvesh: Okay.
[36:12] Adam Moskowitz: Um, and I think that's where the bulk of my code sort of went into. Um.
[36:19] Anvesh: I have one more question. Uh.
[36:21] Adam Moskowitz: Yep.
[36:22] Anvesh: For this assignment, we have to submit, uh, as a group only, right? Project or exploration.
[36:29] Adam Moskowitz: Yes. It's due next week, right?
[36:31] Anvesh: Okay. No, not this week.
[36:36] Adam Moskowitz: Um, oh, what?
[36:38] Anvesh: Let me check. I'm not sure about that because the professor will not give more time, right, every time.
[36:45] Adam Moskowitz: Yeah. Let's figure this out now.
[36:50] Anvesh: Thank you. Starting to close in the Python.
[36:56] Anvesh: So assignments.
[37:01] Anvesh: Yeah. No, but yeah, we have time.
[37:03] Anvesh: Yeah. We can sit together one more time.
[37:07] Adam Moskowitz: Okay. Okay. So then what we should plan to do is talk, like, on, on Tuesday briefly.
[37:14] Anvesh: Yes.
[37:14] Adam Moskowitz: Um, and then I think regroup again on, like, next Sunday as well. Um.
[37:20] Anvesh: Yes. Yeah.
[37:23] Adam Moskowitz: And then hopefully.
[37:24] Anvesh: And this project involved a lot of counselors, I think. We can learn a lot of things.
[37:30] Adam Moskowitz: Yeah. Yeah. I mean, I, I think we already sort of are.
[37:33] Adam Moskowitz: And I think, like, hopefully, like, I kind of like this plan where it's like we do the bulk of the work, like, on the second half of, like, the, the, like, the later half of the week. And then the first half.
[37:44] Anvesh: Okay.
[37:44] Adam Moskowitz: Would be just for, like, reviewing everyone else's work and just making sure, like, we don't have any questions before we work on, on our parts. Um.
[37:52] Anvesh: Yes.
[37:53] Adam Moskowitz: So I think that's a that's a good split. Um, and then we just gotta make sure we get, like, uh, Fathom as well. Um.
[38:00] Anvesh: Yeah.
[38:01] Adam Moskowitz: For next week. Um.
[38:03] Anvesh: Yes.
[38:06] Adam Moskowitz: Okay.
[38:08] Anvesh: Yeah. Right. So we need to work on assignment.
[38:11] Adam Moskowitz: Yeah. We need yeah. We need to figure out what we need to put together for the submission.
[38:15] Adam Moskowitz: But.
[38:16] Anvesh: Yeah.
[38:16] Adam Moskowitz: I think we could sort of we'll cross that bridge later on next week.
[38:21] Anvesh: Yes.
[38:24] Adam Moskowitz: All right. Um.
[38:26] Anvesh: Yeah.
[38:28] Adam Moskowitz: Any other questions? Am I still sharing my screen?
[38:32] Anvesh: Uh, yeah. One more question.
[38:34] Adam Moskowitz: Yeah.
[38:35] Anvesh: As you mentioned, the orchestrator we are using as a parent and retriever as a child, right? Every time orchestrator agent is calling retriever agent, is there any case where retriever agent call orchestrator agent?
[38:50] Adam Moskowitz: Uh, I think in this for what I have right now, no. Like, the retriever agent.
[38:55] Anvesh: Okay.
[38:55] Adam Moskowitz: Is mainly just for retrieving from the database itself. Um.
[39:01] Anvesh: Okay.
[39:02] Adam Moskowitz: But it could like, let's say it goes to retrieve something and it wasn't there.
[39:08] Anvesh: Okay.
[39:08] Adam Moskowitz: Or, like, it has a question about, like, the, the stuff that it found. It could.
[39:12] Anvesh: Okay.
[39:12] Adam Moskowitz: It could ask its, its own orchestrator some questions. And then.
[39:17] Anvesh: Okay.
[39:17] Adam Moskowitz: The orchestrator would then respond to it, and then maybe the retriever could find additional information if needed. Um.
[39:23] Anvesh: Yeah. It is like, uh, or-orchestrator agent can assign work to, uh, retriever agent, but retriever agent can ask questions, but not will not assign any work to orchestrator agent, right?
[39:33] Adam Moskowitz: Yeah. I mean, I would I would put it like this for right now. In, in the current workflow that I have, the orchestrator, it would always be the parent over the retriever.
[39:46] Anvesh: Okay.
[39:47] Adam Moskowitz: Um, but potentially, there, there would be once I actually design some of the other agents types that might live in this mesh, there could be cases.
[39:55] Anvesh: Mm-hmm.
[39:56] Adam Moskowitz: Where, like, there's more like, there's, like, a lineage of different agents that could go back and forth between one another. So instead of just a single parent and child node, it could be a parent with, like, three children. And.
[40:09] Anvesh: Okay.
[40:09] Adam Moskowitz: The orchestrator would sort of be, like, what connects the, the other agents to one another. Um, or, or whatever. There, there could be, like, an orchestrator that calls, like, agent type C. Whatever C.
[40:28] Adam Moskowitz: Does. And then agent type C realizes it needs to call agent type D. So there could be.
[40:37] Anvesh: Okay.
[40:37] Adam Moskowitz: Like, a, a lineage like that, um, as well.
[40:40] Anvesh: Okay. Okay.
[40:44] Adam Moskowitz: But, but yeah, just to answer your question, it's like no there wouldn't be a, a case where the retriever agent leases an additional orchestrator agent underneath it.
[40:54] Anvesh: Okay. Okay.
[40:59] Adam Moskowitz: Um.
[40:59] Anvesh: Yeah.
[41:01] Adam Moskowitz: Okay. Um, I think we so I guess the plan right now, just to just go over one more time, just be review each other's work. Um.
[41:12] Anvesh: Yeah.
[41:12] Adam Moskowitz: I think I probably need to get my stuff pushed onto to main, um, um, so you can.
[41:18] Anvesh: Yeah.
[41:18] Adam Moskowitz: So you can look at it. But, uh.
[41:20] Anvesh: Yes.
[41:21] Adam Moskowitz: We'll review each other's work, and then on Tuesday, we'll go over any questions we have and just sort of finalize our plan for the rest of the week for each of our lanes.
[41:30] Anvesh: Okay.
[41:31] Adam Moskowitz: Um, one thing that maybe you could just at least add to your list is, like, just figuring out Jev, like, just figuring out whatever API key we would need for that.
[41:40] Anvesh: Sure.
[41:40] Adam Moskowitz: Um.
[41:41] Anvesh: Okay. Figure it out.
[41:43] Adam Moskowitz: Yeah. I mean, hopefully, like, I'm assuming that everything that we do is gonna be, like, pretty cheap. Like, I think.
[41:50] Anvesh: Yes.
[41:50] Adam Moskowitz: We spent, like, on my testing, I think I spent, like, 20 cents. So, like.
[41:55] Anvesh: Okay. Nice.
[41:56] Adam Moskowitz: Um.
[41:57] Anvesh: Yeah.
[41:58] Adam Moskowitz: So I think as long as we just, like like, I'm.
[42:00] Anvesh: This is, like, under 5,000 and that's it, right?
[42:03] Adam Moskowitz: Yeah. Yeah. Like, I'm okay with giving you guys, like, the API key that, that I have.
[42:07] Adam Moskowitz: Like, just make sure that no one abuses it. Um.
[42:12] Anvesh: Okay.
[42:12] Adam Moskowitz: And we keep the, the calls pretty cheap, like, when testing and stuff like that. Um.
[42:16] Anvesh: Yes.
[42:18] Adam Moskowitz: And yeah, I would be mindful as well. Like, whenever you have the Jev thing set up, like, so.
[42:24] Anvesh: Okay. I'm gonna share with you.
[42:26] Adam Moskowitz: Yeah. We, we should maybe include some form of just cost tracking. Pretty.
[42:31] Anvesh: Yes.
[42:31] Adam Moskowitz: It might be pretty easy. Um, or maybe.
[42:36] Anvesh: Yeah.
[42:36] Adam Moskowitz: Yeah. We'll, we'll figure that out. But just be mindful, at least for right now, about, like, the cost.
[42:41] Anvesh: Sure. Sure.
[42:43] Adam Moskowitz: And I'm probably gonna deactivate the API key that I'm that I'm using once, once the project is done. No offense.
[42:50] Anvesh: Yes.
[42:54] Adam Moskowitz: Um, okay. Okay.
[42:57] Anvesh: Okay. Thanks so much, Adam.
[42:58] Adam Moskowitz: Yeah. Of course. And thank you.
[43:00] Adam Moskowitz: I I'm jealous of your, uh what's it called?
[43:03] Anvesh: Okay.
[43:03] Adam Moskowitz: That artifact you put together. If, if I wasn't at, like, 99% of my usage, I would've tried to do something like that. But, but yeah, it looked it looked very nice.
[43:13] Anvesh: I just inspired from you, definitely.
[43:17] Adam Moskowitz: I mean, that's, like, the best way to do it 'cause that like, that really tho-those just especially those visuals, like, it was just so nice just to, like, actually see, like, how the data flows in the different, like, categories like that. Um.
[43:29] Anvesh: Yeah.
[43:30] Adam Moskowitz: But, uh, but yeah. All right. Um.
[43:32] Anvesh: Okay.
[43:33] Adam Moskowitz: I'm gonna I'm gonna hop off. We, we gotta start working on our labs.
[43:37] Anvesh: Yeah.
[43:38] Adam Moskowitz: Um.
[43:39] Anvesh: Okay. Bye.
[43:40] Adam Moskowitz: Have, have a good one. Have a good one. We'll, uh.
[43:42] Anvesh: Okay.
[43:42] Adam Moskowitz: We'll talk on Tuesday.
[43:44] Anvesh: Okay. Bye. Good night.
[43:46] Adam Moskowitz: Good night.
