# Project Module Exploration

Due Nov 1, submitted as a PDF to Canvas. Spec: 1 GUI module, at least 2
advanced data/processing modules, one section per module. Each section needs
the module name, a link to its docs, a description of what it does in your
own words, and an explanation of how it supports your part of the program
with specific functions/classes you'll use. Prose and paragraphs only, no
bulleted lists, that's a grading requirement.

Banned from counting as a data/processing module: numpy, jupyter,
matplotlib, plotly, random, pytest, or anything else already covered in
class, except pandas is allowed.

We're splitting this one module per lane: Pratham picks the GUI module,
Anvesh picks a data/processing module for guardrails/redteam, Adam picks a
data/processing module for mesh/agents/RAG. Once all three sections are
filled in, Adam will assemble it into a PDF and submit it to Canvas.

---

## Pratham Kalpesh Patel — GUI lane (`gui/`)

Module: PySide6

Official Documentation: https://doc.qt.io/qtforpython-6/

For the GUI part of our SafeMesh project, I decided to explore PySide6, which is a Python library used to create graphical user interfaces. It allows us to build applications with windows, buttons, labels, and other visual elements instead of displaying everything through the terminal. I chose this library because our project mainly focuses on showing how a prompt-injection attack can spread between multiple AI agents. We want to make this process easier to understand by showing the agents visually and changing their colors depending on whether they are safe or compromised. PySide6 has some useful classes for this, such as QMainWindow, which creates the main application window, and QGraphicsScene and QGraphicsView, which allow us to display the agents and their connections. We can also use QGraphicsEllipseItem to represent each agent as a circle and setBrush() to change its color when the agent's status changes.

For our project, my idea is to create a GUI that displays ten AI agents connected to each other. At the beginning, all ten agents will be green, meaning they are safe. When we introduce a malicious prompt into one of the agents, that agent will turn red if the attack successfully compromises it. As the agents communicate with each other, we want to observe whether the attack spreads to other agents and how quickly that happens. If another agent becomes compromised, its color will also change to red. To make this more useful, I plan to use QTimer to update the GUI as new information becomes available and QElapsedTimer to help track the time taken for the attack to spread. We can also display the total number of safe and compromised agents along with the messages that were allowed or blocked by our security system. Later, I plan to connect the GUI with the other parts of SafeMesh, such as MeshBus for agent communication and the logging system for security decisions. This should help us visualize how prompt injection affects a network of agents and whether our security mechanisms can prevent the attack from spreading.

---

## Anvesh Kanth Muddasi — Guardrails + Red Team lane (`classifiers/`, `guardrails/`, `redteam/`)

*Fill in your module pick and writeup here.*

---

## Adam Moskowitz — Mesh + Agents + RAG lane (`mesh/`, `agents/`, `retrieval/`)

**Module: chromadb** ([https://docs.trychroma.com/](https://docs.trychroma.com/))

Chromadb is an open-source vector database built specifically for storing
and searching embeddings, the kind of numeric representation of text that
lets a program compare pieces of content by meaning rather than by exact
keyword match. Unlike a traditional database that only matches exact
values, Chroma lets you store a block of text alongside its vector and
later ask for the stored items whose vectors are most similar to a new
query, which is the core operation behind retrieval-augmented generation.
It runs entirely locally, writing its data to a folder on disk through a
`PersistentClient`, so it needs no external server, account, or network
connection, and it can store arbitrary metadata alongside each vector in
addition to the text itself.

For SafeMesh, chromadb will back the RAG document store that the Research
Q&A workflow depends on, replacing the two unfinished methods in
`retrieval/store.py`. When a document is added through
`DocumentStore.add_document()`, it will be split into chunks and handed to
a Chroma `collection.add()` call, passing the chunk text as the document,
an embedding Chroma generates automatically, and a metadata dictionary
built from the `Chunk` dataclass's `doc_id` field. When the
`RetrieverAgent` needs to answer a question, `DocumentStore.retrieve()`
will call `collection.query()` with the question text and a `top_k` value,
and Chroma returns the most semantically similar chunks along with their
metadata and similarity scores, which the agent then uses to compose its
answer. Using chromadb means the document store doesn't need a hand-written
similarity search or a separate table for chunk metadata, since both the
vector search and the associated data are handled by the same `collection`
object.
