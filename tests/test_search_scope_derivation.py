from __future__ import annotations

from types import SimpleNamespace
import unittest

from bioagent.workflow.executor import WorkflowExecutor


class SearchScopeDerivationTests(unittest.TestCase):
    def test_completed_local_non_publication_search_is_scope_limited(self) -> None:
        executor = WorkflowExecutor(pipeline=None, workflow=None, agent_name="test")
        context = SimpleNamespace(
            homology={
                "search_provenance": [
                    {
                        "backend": "local_blast",
                        "database": "globin_panel",
                        "database_publication_ready": False,
                        "scientific_quality": "curated_panel",
                        "completed": True,
                        "hit_count": 3,
                    }
                ]
            }
        )

        self.assertTrue(executor._search_space_limited(context))
        scope = executor._database_scope(context)
        self.assertEqual(scope["scientific_quality"], "curated_panel")
        self.assertEqual(scope["record_count"], 3)
        self.assertFalse(scope["publication_ready"])

    def test_completed_remote_search_clears_scope_limit_even_with_local_seed_search(self) -> None:
        executor = WorkflowExecutor(pipeline=None, workflow=None, agent_name="test")
        context = SimpleNamespace(
            homology={
                "search_provenance": [
                    {
                        "backend": "local_blast",
                        "database": "nr",
                        "database_publication_ready": False,
                        "scientific_quality": "seed",
                        "completed": True,
                        "hit_count": 0,
                    },
                    {
                        "backend": "ncbi_remote_blast",
                        "database": "nr",
                        "database_publication_ready": False,
                        "scientific_quality": "unknown",
                        "completed": True,
                        "hit_count": 0,
                    },
                ]
            }
        )

        self.assertFalse(executor._search_space_limited(context))
        self.assertEqual(executor._homology_backends(context), ["local_blast", "ncbi_remote_blast"])

    def test_completed_diamond_curated_public_search_is_scope_limited(self) -> None:
        executor = WorkflowExecutor(pipeline=None, workflow=None, agent_name="test")
        context = SimpleNamespace(
            homology={
                "search_provenance": [
                    {
                        "backend": "diamond_local",
                        "database": "swissprot",
                        "database_publication_ready": False,
                        "scientific_quality": "curated_public",
                        "completed": True,
                        "hit_count": 12,
                    }
                ]
            }
        )

        self.assertTrue(executor._search_space_limited(context))
        scope = executor._database_scope(context)
        self.assertEqual(scope["scientific_quality"], "curated_public")
        self.assertEqual(scope["record_count"], 12)
        self.assertFalse(scope["publication_ready"])

    def test_publication_grade_search_clears_diamond_scope_limit(self) -> None:
        executor = WorkflowExecutor(pipeline=None, workflow=None, agent_name="test")
        context = SimpleNamespace(
            homology={
                "search_provenance": [
                    {
                        "backend": "diamond_local",
                        "database": "swissprot",
                        "database_publication_ready": False,
                        "scientific_quality": "curated_public",
                        "completed": True,
                        "hit_count": 12,
                    },
                    {
                        "backend": "local_blast",
                        "database": "nr",
                        "database_publication_ready": True,
                        "scientific_quality": "full",
                        "completed": True,
                        "hit_count": 0,
                    },
                ]
            }
        )

        self.assertFalse(executor._search_space_limited(context))

    def test_failed_local_search_does_not_create_scope_limit(self) -> None:
        executor = WorkflowExecutor(pipeline=None, workflow=None, agent_name="test")
        context = SimpleNamespace(
            homology={
                "search_provenance": [
                    {
                        "backend": "local_blast",
                        "database": "nr",
                        "database_publication_ready": False,
                        "scientific_quality": "seed",
                        "completed": False,
                        "hit_count": 0,
                    }
                ]
            }
        )

        self.assertFalse(executor._search_space_limited(context))


if __name__ == "__main__":
    unittest.main()
