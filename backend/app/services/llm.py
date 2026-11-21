"""AI calls: prompt loading, provider selection, JSON validation and one retry.

Three tasks exist: parse_jd (once per job), extract_cv and evaluate (once per CV).
Prompts live in versioned files under prompts/ so every score can be traced to
the exact prompt and model that produced it.
"""

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import settings

log = logging.getLogger(__name__)

PROMPT_DIR = Path(__file__).resolve().parents[2] / "prompts"
PROMPTS = {
    "parse_jd": "parse_jd_v1",
    "extract_cv": "extract_cv_v1",
    "evaluate": "evaluate_v1",
}
MAX_CV_CHARS = 40_000  # very long CVs are truncated before reaching the model

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    data: Any  # the validated Pydantic object
    model_version: str
    prompt_version: str


def load_prompt(name: str) -> tuple[str, str]:
    """Return (system, user_template) for a prompt file."""
    text = (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")
    system, _, user = text.partition("---USER---")
    return system.strip(), user.strip()


def render(template: str, variables: dict[str, Any]) -> str:
    # Single pass, so placeholder-like text inside a CV or JD is never substituted.
    return re.sub(
        r"\{(\w+)\}",
        lambda m: str(variables[m.group(1)]) if m.group(1) in variables else m.group(0),
        template,
    )


def inline_schema(schema: dict) -> dict:
    """Inline $ref/$defs and drop keys the Gemini schema subset ignores."""
    defs = schema.get("$defs", {})

    def walk(node: Any, is_property_map: bool = False) -> Any:
        if isinstance(node, dict):
            if is_property_map:  # keys here are field names, not schema keywords
                return {k: walk(v) for k, v in node.items()}
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {
                k: walk(v, is_property_map=(k == "properties"))
                for k, v in node.items()
                if k not in ("$defs", "title", "default")
            }
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


# ---------------------------------------------------------------- providers


class GeminiProvider:
    name = "gemini"

    def __init__(self) -> None:
        from google import genai

        self._client = genai.Client(api_key=settings.gemini_api_key)

    def model_for(self, task: str) -> str:
        return settings.llm_eval_model if task == "evaluate" else settings.llm_extract_model

    def generate(self, task: str, system: str, user: str, schema: type[BaseModel], variables: dict) -> str:
        model = self.model_for(task)
        json_schema = inline_schema(schema.model_json_schema())
        try:
            interaction = self._client.interactions.create(
                model=model,
                input=user,
                system_instruction=system,
                generation_config={"temperature": 0},
                response_format={"type": "text", "mime_type": "application/json", "schema": json_schema},
            )
            return interaction.output_text
        except (AttributeError, TypeError):
            # Older SDKs without the Interactions API: generateContent is still supported.
            from google.genai import types

            resp = self._client.models.generate_content(
                model=model,
                contents=user,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    temperature=0,
                    response_mime_type="application/json",
                    response_json_schema=json_schema,
                ),
            )
            return resp.text


class FakeProvider:
    """Deterministic keyword heuristics. Used in tests and when no API key is set.

    It is a stand-in so the whole pipeline runs offline; it is not a judge of CVs.
    """

    name = "fake"

    def model_for(self, task: str) -> str:
        return "fake-heuristic-v1"

    def generate(self, task: str, system: str, user: str, schema: type[BaseModel], variables: dict) -> str:
        from app.services import fake_llm

        return json.dumps(getattr(fake_llm, task)(variables))


_provider = None


def get_provider():
    global _provider
    if _provider is None:
        _provider = GeminiProvider() if settings.use_gemini else FakeProvider()
    return _provider


def set_provider(provider) -> None:
    """Swap the provider (tests)."""
    global _provider
    _provider = provider


def is_fake() -> bool:
    return get_provider().name == "fake"


# ---------------------------------------------------------------- entry point


def run(task: str, schema: type[T], variables: dict[str, Any]) -> LLMResult:
    """Run one AI task and return validated output. Retries once if validation fails."""
    prompt_version = PROMPTS[task]
    system, template = load_prompt(prompt_version)
    user = render(template, variables)
    provider = get_provider()

    last_error: Exception | None = None
    for attempt in (1, 2):
        try:
            raw = provider.generate(task, system, user, schema, variables)
            data = schema.model_validate_json(raw)
            return LLMResult(data=data, model_version=provider.model_for(task), prompt_version=prompt_version)
        except ValidationError as e:
            last_error = e
            log.warning("AI output failed validation (task=%s attempt=%s): %s", task, attempt, e)
            user = (
                render(template, variables)
                + "\n\nYour previous answer was not valid for the required JSON schema: "
                + str(e)[:600]
                + "\nAnswer again with valid JSON only."
            )
        except Exception as e:  # network, quota, safety block
            last_error = e
            log.warning("AI call failed (task=%s attempt=%s): %s", task, attempt, e)
    raise LLMError(f"AI {task} failed after a retry: {last_error}")
