"""Optional, read-only research tools for model-assisted Ideator drafts.

client      sends requests to the model provider (OpenRouter)
cassette    records and replays model requests and article fetches
provenance  traces the model, prompts, and code version behind each draft
prompts     model instructions
schemas     output schemas and response validation
tools       workbook evidence search and article reading
pipelines   task mining, eval briefs, and detailed plans
"""

from . import cassette
from .client import DEFAULT_MODEL, available, model_name, request_response
from .errors import ResearchError
from .pipelines import public_workflow_findings, run, run_eval_brief, run_ideas
from .provenance import code_version, digest, trace
from .schemas import RECOMMENDATIONS, array_schema, object_schema, parse_plan, response_json
from .tools import find_evidence, read_article

__all__ = [
    "DEFAULT_MODEL", "RECOMMENDATIONS", "ResearchError", "array_schema", "available", "cassette", "code_version",
    "digest", "find_evidence", "model_name", "object_schema", "parse_plan", "public_workflow_findings",
    "read_article", "request_response", "response_json", "run", "run_eval_brief", "run_ideas", "trace",
]
