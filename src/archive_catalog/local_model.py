"""Ask a vision model stored on this computer for catalog fields. Nothing leaves the machine."""

from __future__ import annotations

import hashlib
import json
import os
import re
from importlib.metadata import version
from pathlib import Path
from typing import Any

from .enrichment import FIELDS, CardTextProvider, EnrichmentError, Proposal, Reading, words

PROMPT = """This is a museum catalog card with a picture and typed text. Read only the typed text.
Return JSON with these keys: number, date, place, credit, caption.
- number: the accession number
- date: when the photograph was taken, not when it was reprinted
- place: where it was taken
- credit: the photographer's name
- caption: the typed title or subject
Each value is copied exactly from the card. If the card does not state a field, use null.
Do not describe the picture and do not guess. Return only the JSON."""


def parse_answer(text: str) -> dict[str, str]:
    """Read the model's JSON. Extra keys are ignored and empty values are dropped."""
    found = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        data = json.loads(found[0]) if found else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise EnrichmentError("The model did not return a JSON object.")
    return {
        name: data[name].strip()
        for name in FIELDS
        if isinstance(data.get(name), str) and data[name].strip()
    }


def quote(value: str, lines: tuple[str, ...]) -> str:
    """Find the OCR line that holds the value, or nothing if no line does."""
    wanted = f" {' '.join(words(value))} "
    return next((line for line in lines if wanted in f" {' '.join(words(line))} "), "")


class LocalModel:
    """A Transformers image-text model loaded from a folder, with every download disabled."""

    def __init__(self, weights: Path) -> None:
        if not list(weights.glob("*.safetensors")):
            raise EnrichmentError(f"No safetensors weights in {weights}.")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["USE_HUB_KERNELS"] = "0"
        try:
            import torch
            from transformers import AutoModelForImageTextToText, AutoProcessor
        except ImportError as error:
            raise EnrichmentError("Install the model extra: pip install '.[vlm]'") from error
        gpu = torch.cuda.is_available()
        self._torch = torch
        self._processor = AutoProcessor.from_pretrained(weights, local_files_only=True)
        self._model = AutoModelForImageTextToText.from_pretrained(
            weights,
            local_files_only=True,
            use_safetensors=True,
            trust_remote_code=False,
            dtype=torch.float16 if gpu else torch.float32,
        ).to("cuda" if gpu else "cpu")
        prompt = hashlib.sha256(PROMPT.encode()).hexdigest()[:12]
        self.version = f"{weights.name}, transformers {version('transformers')}, prompt {prompt}"

    def ask(self, image: Path) -> str:
        content: list[dict[str, Any]] = [
            {"type": "image", "image": str(image)},
            {"type": "text", "text": PROMPT},
        ]
        inputs = self._processor.apply_chat_template(
            [{"role": "user", "content": content}],
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
        ).to(self._model.device)
        with self._torch.inference_mode():
            made = self._model.generate(**inputs, max_new_tokens=400, do_sample=False)
        start = inputs["input_ids"].shape[1]
        return str(self._processor.decode(made[0][start:], skip_special_tokens=True))


class LocalModelProvider:
    """The model proposes values, and separate OCR text has to contain each one."""

    name = "local-model"

    def __init__(self, weights: Path) -> None:
        self._text = CardTextProvider()
        self._model = LocalModel(weights)
        self.version = f"{self._model.version}; {self._text.version}"

    def read(self, image: Path, key: str) -> Reading:
        lines = self._text.read(image, key).lines
        answer = parse_answer(self._model.ask(image))
        return Reading(lines, tuple(Proposal(n, v, quote(v, lines)) for n, v in answer.items()))
