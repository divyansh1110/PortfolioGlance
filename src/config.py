from __future__ import annotations

import os
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

PROVIDER_BASE_URLS: dict[str, str] = {
    "groq": "https://api.groq.com/openai/v1",
    "nvidia": "https://integrate.api.nvidia.com/v1",
    "bedrock": "",  # placeholder 
}

PROVIDER_API_KEY_ENV: dict[str, str] = {
    "groq": "GROQ_API_KEY",
    "nvidia": "NVIDIA_API_KEY",
    "bedrock": "BEDROCK_API_KEY",
}

DEFAULT_MODELS: dict[str, str] = {
    "groq": "llama-3.3-70b-versatile",
    "nvidia": "meta/llama-3.3-70b-instruct",
    "bedrock": "anthropic.claude-3-5-sonnet-20241022-v2:0",
}

@dataclass(frozen=True)
class ProviderConfig:
    """Configuration for a single LLM provider endpoint."""

    name: str
    api_key: str
    base_url: str
    model: str

    def __post_init__(self):
        if not self.api_key and self.name != "bedrock":
            logger.warning("No API key found for provider '%s' (env var: %s)",
                           self.name, PROVIDER_API_KEY_ENV.get(self.name, "?"))


@dataclass(frozen=True)
class AgentConfig:
    """Full agent configuration — which framework, which provider per step."""

    framework: str  # "langgraph" or "openai_sdk"

    primary: ProviderConfig
    verification: ProviderConfig
    synthesis: ProviderConfig
    tavily_api_key: str = ""
    max_tool_iterations: int = 10
    tool_output_limit: int = 16_000  
    temperature: float = 0.0
    max_web_results: int = 5

    def __post_init__(self):
        valid = ("langgraph", "openai_sdk")
        if self.framework not in valid:
            raise ValueError(
                f"AGENT_FRAMEWORK must be one of {valid}, got '{self.framework}'"
            )

def _build_provider(role: str) -> ProviderConfig:
    """Build a ProviderConfig for a pipeline role (primary/verification/synthesis)."""
    role_upper = role.upper()
    provider_name = os.getenv(f"{role_upper}_PROVIDER", "nvidia").lower()

    api_key_env = PROVIDER_API_KEY_ENV.get(provider_name, "")
    api_key = os.getenv(api_key_env, "")

    base_url = os.getenv(
        f"{role_upper}_BASE_URL",
        PROVIDER_BASE_URLS.get(provider_name, ""),
    )

    model = os.getenv(
        f"{role_upper}_MODEL",
        DEFAULT_MODELS.get(provider_name, ""),
    )

    return ProviderConfig(
        name=provider_name,
        api_key=api_key,
        base_url=base_url,
        model=model,
    )


def get_config() -> AgentConfig:
    """Build and cache the agent configuration from environment variables."""
    framework = os.getenv("AGENT_FRAMEWORK", "openai_sdk").lower()

    config = AgentConfig(
        framework=framework,
        primary=_build_provider("primary"),
        verification=_build_provider("verification"),
        synthesis=_build_provider("synthesis"),
        tavily_api_key=os.getenv("TAVILY_API_KEY", ""),
        max_tool_iterations=int(os.getenv("MAX_TOOL_ITERATIONS", "10")),
        tool_output_limit=int(os.getenv("TOOL_OUTPUT_LIMIT", "16000")),
        temperature=float(os.getenv("LLM_TEMPERATURE", "0.0")),
        max_web_results=int(os.getenv("MAX_WEB_RESULTS", "5")),
    )

    logger.info(
        "AgentConfig loaded: framework=%s primary=%s/%s verification=%s/%s synthesis=%s/%s",
        config.framework,
        config.primary.name, config.primary.model,
        config.verification.name, config.verification.model,
        config.synthesis.name, config.synthesis.model,
    )
    return config
