"""LLM-backed criterion compiler and note reviewer, behind small interfaces.

Both are optional: the offline compiler and cue reviewer cover the corpus and
run in CI. When a provider is configured (``TRIAL_LLM=anthropic|openai``),
the LLM compiles criteria the rules do not recognise and reviews free-text
criteria. Its output is constrained by a JSON schema, re-validated against
the vocabulary, and a note finding without a verbatim quote is discarded.
"""
from __future__ import annotations

import json
import os

from pydantic import BaseModel

from . import notes as notes_mod
from .criteria import Criterion, compile_text, validate

DEFAULT_MODEL = os.environ.get("TRIAL_LLM_MODEL", "claude-opus-5-5")

COMPILE_PROMPT = """You convert one clinical trial eligibility criterion into a structured check.
Use kind=lab only for these labs: {labs}. Use kind=condition only for: {conditions}.
Use kind=medication only for: {meds}. Use kind=age for age limits. Anything else is kind=free_text.
Units must be the unit written in the criterion. window_days is how recent a result must be; null if not stated.
Criterion ({section}): {text}"""

REVIEW_PROMPT = """You check one trial eligibility criterion against clinical notes.
Answer true if the notes state the criterion applies, false if they state it does not, null if they do not say.
Quote the single sentence you relied on exactly as written. Do not paraphrase.
Criterion: {criterion}

Notes:
{notes}"""


class NoteAnswer(BaseModel):
    answer: bool | None
    quote: str | None
    note_id: str | None


class _Anthropic:
    def __init__(self, model: str = DEFAULT_MODEL):
        import anthropic  # optional dependency

        self.client = anthropic.Anthropic()
        self.model = model

    def structured(self, prompt: str, schema: type[BaseModel]) -> BaseModel:
        msg = self.client.messages.create(
            model=self.model, max_tokens=1024,
            tools=[{"name": "answer", "description": "Return the answer.", "input_schema": schema.model_json_schema()}],
            tool_choice={"type": "tool", "name": "answer"},
            messages=[{"role": "user", "content": prompt}],
        )
        block = next(b for b in msg.content if b.type == "tool_use")
        return schema.model_validate(block.input)


class _OpenAI:
    def __init__(self, model: str | None = None):
        import openai  # optional dependency

        self.client = openai.OpenAI()
        self.model = model or os.environ.get("TRIAL_OPENAI_MODEL", "gpt-4.1")

    def structured(self, prompt: str, schema: type[BaseModel]) -> BaseModel:
        r = self.client.chat.completions.create(
            model=self.model, messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()}},
        )
        return schema.model_validate(json.loads(r.choices[0].message.content))


def provider():
    name = os.environ.get("TRIAL_LLM", "offline")
    return {"anthropic": _Anthropic, "openai": _OpenAI}.get(name, lambda: None)()


class LLMCompiler:
    """Rules first; the LLM only for criteria the rules leave as free text."""

    def __init__(self, llm):
        self.llm = llm

    def compile(self, text: str, section: str) -> Criterion:
        c = compile_text(text, section)
        if c.kind != "free_text" or self.llm is None:
            return c
        from . import vocab

        prompt = COMPILE_PROMPT.format(labs=", ".join(vocab.LABS), conditions=", ".join(vocab.CONDITIONS), meds=", ".join(vocab.MEDICATIONS),
                                       section=section, text=text)
        out = self.llm.structured(prompt, Criterion)
        return validate(out.model_copy(update={"text": text, "section": section, "compiled_by": "llm"}))


class LLMNoteReviewer:
    def __init__(self, llm):
        self.llm = llm

    def review(self, criterion_text: str, notes: list[dict]) -> notes_mod.Finding:
        body = "\n\n".join(f"[{n['id']}] {n['text']}" for n in notes)
        a = self.llm.structured(REVIEW_PROMPT.format(criterion=criterion_text, notes=body), NoteAnswer)
        return notes_mod.Finding(a.answer, a.quote, a.note_id, "llm")
