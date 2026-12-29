"""Provider-neutral, schema-validated model analysis contracts."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .adapters import (
        AnthropicMessagesAdapter,
        CodexOpenAIResponsesAdapter,
        DeepSeekOpenAICompatibleAdapter,
        build_analysis_prompt,
    )

from .contracts import (
    AnalysisAdapter,
    AnalysisEnvelope,
    AnalysisOutput,
    AnalysisProvider,
    AnalysisProviderName,
    AnalysisRunStatus,
    AnalysisStatus,
    FAILURE_CLASS_PATTERN,
    CalibrationStatus,
    DataProvenance,
    ForecastFact,
    Freshness,
    Horizon,
    IndicatorFact,
    InstrumentIdentity,
    PortfolioExposure,
    VerifiedAnalysisInput,
)

__all__ = [
    "AnthropicMessagesAdapter",
    "AnalysisAdapter",
    "AnalysisEnvelope",
    "AnalysisOutput",
    "AnalysisProvider",
    "AnalysisProviderName",
    "AnalysisRunStatus",
    "AnalysisStatus",
    "FAILURE_CLASS_PATTERN",
    "CalibrationStatus",
    "CodexOpenAIResponsesAdapter",
    "DeepSeekOpenAICompatibleAdapter",
    "DataProvenance",
    "ForecastFact",
    "Freshness",
    "Horizon",
    "IndicatorFact",
    "InstrumentIdentity",
    "PortfolioExposure",
    "VerifiedAnalysisInput",
    "build_analysis_prompt",
]


# Configuration imports contracts even in the scheduler and every worker probe.
# Load the HTTP clients only when a caller asks for an adapter.
_ADAPTER_EXPORTS = frozenset({
    "AnthropicMessagesAdapter",
    "CodexOpenAIResponsesAdapter",
    "DeepSeekOpenAICompatibleAdapter",
    "build_analysis_prompt",
})


def __getattr__(name: str):
    if name not in _ADAPTER_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from . import adapters

    value = getattr(adapters, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | _ADAPTER_EXPORTS)
