from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(slots=True)
class AgentConfig:
    ncbi_email: str
    ncbi_tool: str = "protein-function-agent"
    ncbi_api_key: str | None = None
    http_timeout_seconds: float = 30.0
    blast_max_wait_seconds: int = 90
    blast_poll_seconds: int = 10
    blast_retry_count: int = 1
    ebi_max_wait_seconds: int = 180
    ebi_poll_seconds: int = 10
    max_concurrent_runs: int = 4
    max_concurrent_homology_searches: int = 2
    max_concurrent_domain_jobs: int = 2
    browser_pipeline_url: str | None = None
    database_path: str = "protein_function_agent.sqlite3"
    user_agent: str = "protein-function-agent/0.1"

    @classmethod
    def from_env(cls) -> "AgentConfig":
        return cls(
            ncbi_email=os.getenv("PFA_NCBI_EMAIL", "anonymous@example.com"),
            ncbi_tool=os.getenv("PFA_NCBI_TOOL", "protein-function-agent"),
            ncbi_api_key=os.getenv("PFA_NCBI_API_KEY") or None,
            http_timeout_seconds=float(os.getenv("PFA_HTTP_TIMEOUT_SECONDS", "30")),
            blast_max_wait_seconds=int(os.getenv("PFA_BLAST_MAX_WAIT_SECONDS", "90")),
            blast_poll_seconds=int(os.getenv("PFA_BLAST_POLL_SECONDS", "10")),
            blast_retry_count=int(os.getenv("PFA_BLAST_RETRY_COUNT", "1")),
            ebi_max_wait_seconds=int(os.getenv("PFA_EBI_MAX_WAIT_SECONDS", "180")),
            ebi_poll_seconds=int(os.getenv("PFA_EBI_POLL_SECONDS", "10")),
            max_concurrent_runs=int(os.getenv("PFA_MAX_CONCURRENT_RUNS", "4")),
            max_concurrent_homology_searches=int(os.getenv("PFA_MAX_CONCURRENT_HOMOLOGY_SEARCHES", "2")),
            max_concurrent_domain_jobs=int(os.getenv("PFA_MAX_CONCURRENT_DOMAIN_JOBS", "2")),
            browser_pipeline_url=os.getenv("PFA_BROWSER_PIPELINE_URL") or None,
            database_path=os.getenv("PFA_DATABASE_PATH", "protein_function_agent.sqlite3"),
            user_agent=os.getenv("PFA_USER_AGENT", "protein-function-agent/0.1"),
        )
