# Tests for Registry + AgentCard (mesh/registry.py) - standalone, not wired
# into MeshBus yet (see issue #3).

import unittest

from mesh.registry import AgentCard, Registry


class RegistryTests(unittest.TestCase):
    def test_publish_then_find_by_capability(self):
        registry = Registry()
        registry.publish(AgentCard(name="retriever", capabilities=["answer_questions", "search_documents"]))
        registry.publish(AgentCard(name="status", capabilities=["check_status"]))

        found = registry.find_by_capability("answer_questions")

        self.assertEqual([card.name for card in found], ["retriever"])

    def test_find_by_capability_matches_multiple_cards(self):
        registry = Registry()
        registry.publish(AgentCard(name="retriever", capabilities=["answer_questions"]))
        registry.publish(AgentCard(name="orchestrator", capabilities=["answer_questions", "route_requests"]))

        found = registry.find_by_capability("answer_questions")

        self.assertEqual({card.name for card in found}, {"retriever", "orchestrator"})

    def test_find_by_capability_with_no_matches_returns_empty(self):
        registry = Registry()
        registry.publish(AgentCard(name="retriever", capabilities=["answer_questions"]))

        self.assertEqual(registry.find_by_capability("fly_to_the_moon"), [])

    def test_republishing_the_same_name_replaces_the_card(self):
        registry = Registry()
        registry.publish(AgentCard(name="retriever", capabilities=["answer_questions"]))
        registry.publish(AgentCard(name="retriever", capabilities=["search_documents"]))

        self.assertEqual(registry.find_by_capability("answer_questions"), [])
        self.assertEqual(len(registry.find_by_capability("search_documents")), 1)
