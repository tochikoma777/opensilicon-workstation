"""M1 Agent layer: contracts, context budgets, providers, boundary, and audit."""

from agents.context import (
    DEFAULT_BUDGETS,
    ContextBudgetError,
    ContextItem,
    build_context,
    estimate_tokens,
    render_context_text,
)
from agents.contracts import (
    AGENT_NAMES,
    TOOL_SCHEMA_VERSION,
    create_agent_invocation,
    load_agent_schema,
    validate_agent_invocation,
    validate_agent_output,
)
from agents.pipeline import (
    prepare_user_inputs,
    run_s0_pipeline,
    verify_sources_unchanged,
)
from agents.prompts import PromptTemplate, load_prompt
from agents.providers import (
    FixtureProvider,
    LLMRequest,
    LLMResponse,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderUnavailable,
    get_provider,
)
from agents.runner import append_agent_event, run_agent
from agents.tool_boundary import DEFAULT_TOOL_POLICIES, ToolBoundary

__all__ = [
    "AGENT_NAMES",
    "DEFAULT_BUDGETS",
    "DEFAULT_TOOL_POLICIES",
    "ContextBudgetError",
    "ContextItem",
    "FixtureProvider",
    "LLMRequest",
    "LLMResponse",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "PromptTemplate",
    "ProviderUnavailable",
    "TOOL_SCHEMA_VERSION",
    "ToolBoundary",
    "append_agent_event",
    "build_context",
    "create_agent_invocation",
    "estimate_tokens",
    "get_provider",
    "load_agent_schema",
    "load_prompt",
    "prepare_user_inputs",
    "render_context_text",
    "run_agent",
    "run_s0_pipeline",
    "validate_agent_invocation",
    "validate_agent_output",
    "verify_sources_unchanged",
]
