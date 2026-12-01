"""Optional, read-only model-assisted research: task mining, eval drafts, and incident analysis.

client                sends requests to the model provider (OpenRouter)
cassette              records and replays model requests and article fetches
provenance            traces the model, prompts, and code version behind each draft
errors                the user-facing ResearchError
prompts               model instructions for task mining, eval briefs, and detailed plans
schemas               output schemas and response validation
tools                 workbook evidence search and article reading
pipelines             task mining, eval briefs, and detailed plans
incidents             incident evidence sources and reward-hacking breakdowns
profile               incident profiles and documentation status
classification        taxonomy labels for an incident, with read-only tools
classification_judge  independent critique of an incident classification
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
