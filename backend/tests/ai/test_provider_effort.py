"""The effort scale, in each provider's own parameter (D140).

One choice rides with the model, and every provider module maps it to what
its API accepts: OpenAI's reasoning effort, Anthropic's output_config
effort, Gemini's thinking level, DeepSeek's low/high/max buckets. Nothing
chosen sends nothing, and a model that does not reason is sent none.
"""

from typing import Any

from app.ai.catalog import EFFORTS, ModelInfo, catalog, effort_of
from app.ai.providers.anthropic import AnthropicModels
from app.ai.providers.credentials import ApiKey, AwsBedrockAccess
from app.ai.providers.deepseek import DeepSeekModels
from app.ai.providers.gemini import GeminiModels
from app.ai.providers.openai import OpenAIModels

KEY = ApiKey("sk-test-not-a-real-key")
BEDROCK = AwsBedrockAccess(
    region="eu-west-1",
    access_key="AKIAEXAMPLE",
    secret_key="secret",
    session_token=None,
    models=("global.anthropic.claude-sonnet-5-6-20261101-v1:0",),
)


def _model(key: str, *, reasoning: bool = True) -> ModelInfo:
    model = catalog().find(key)
    assert model is not None
    return model.model_copy(update={"reasoning": reasoning})


def test_the_stored_text_is_the_closed_set() -> None:
    assert [effort_of(one) for one in EFFORTS] == list(EFFORTS)
    assert effort_of(None) is None
    assert effort_of("ultra") is None


def test_openai_sends_the_effort_with_the_reasoning_summary() -> None:
    model = _model("openai:gpt-6-luna")

    chosen: Any = OpenAIModels().build(model, KEY, max_output_tokens=100, effort="xhigh")
    default: Any = OpenAIModels().build(model, KEY, max_output_tokens=100)
    silent: Any = OpenAIModels().build(
        _model("openai:gpt-6-luna", reasoning=False), KEY, max_output_tokens=100, effort="xhigh"
    )

    assert chosen.reasoning == {"effort": "xhigh", "summary": "auto"}
    assert default.reasoning == {"summary": "auto"}
    assert silent.reasoning is None


def test_anthropic_sends_the_effort_beside_adaptive_thinking() -> None:
    model = _model("anthropic:claude-sonnet-5-6")

    chosen: Any = AnthropicModels().build(model, KEY, max_output_tokens=100, effort="max")
    default: Any = AnthropicModels().build(model, KEY, max_output_tokens=100)
    bedrock: Any = AnthropicModels().build(model, BEDROCK, max_output_tokens=100, effort="low")

    assert chosen.reasoning_effort == "max"
    assert chosen.thinking == {"type": "adaptive", "display": "summarized"}
    assert default.reasoning_effort is None
    assert bedrock.reasoning_effort == "low"


def test_gemini_sends_a_thinking_level_and_no_higher_than_high() -> None:
    model = _model("gemini:gemini-4-neon")

    def level(effort: str | None) -> Any:
        chat: Any = GeminiModels().build(model, KEY, max_output_tokens=100, effort=effort)  # type: ignore[arg-type]
        return chat.reasoning_effort

    assert level("low") == "low"
    assert level("medium") == "medium"
    assert level("high") == "high"
    # The installed integration knows minimal..high only.
    assert level("xhigh") == "high"
    assert level("max") == "high"
    assert level(None) is None


def test_deepseek_sends_its_own_buckets() -> None:
    model = _model("deepseek:deepseek-flash")

    def sent(effort: str | None) -> Any:
        chat: Any = DeepSeekModels().build(model, KEY, max_output_tokens=100, effort=effort)  # type: ignore[arg-type]
        return chat.reasoning_effort

    assert sent("low") == "low"
    # medium and xhigh are DeepSeek's high.
    assert sent("medium") == "high"
    assert sent("high") == "high"
    assert sent("xhigh") == "high"
    assert sent("max") == "max"
    assert sent(None) is None
