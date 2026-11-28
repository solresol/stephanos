"""Configurable model pricing used for local operational cost estimates."""

from __future__ import annotations

from dataclasses import dataclass


PRICING_AS_OF = "2026-11-29"


@dataclass(frozen=True)
class ModelPricing:
    model: str
    input_per_million: float
    output_per_million: float
    source_url: str

    def estimate(self, *, input_tokens: int, output_tokens: int) -> float:
        return (
            (int(input_tokens or 0) / 1_000_000) * self.input_per_million
            + (int(output_tokens or 0) / 1_000_000) * self.output_per_million
        )


MODEL_PRICING = {
    "gpt-6.2-sol": ModelPricing(
        model="gpt-6.2-sol",
        input_per_million=2.00,
        output_per_million=10.00,
        source_url="https://developers.openai.com/api/docs/models/gpt-6.2-sol",
    ),
    "gpt-6.1-sol": ModelPricing(
        model="gpt-6.1-sol",
        input_per_million=2.00,
        output_per_million=10.00,
        source_url="https://developers.openai.com/api/docs/pricing",
    ),
    "gpt-6-astra": ModelPricing(
        model="gpt-6-astra",
        input_per_million=10.00,
        output_per_million=50.00,
        source_url="https://developers.openai.com/api/docs/models/gpt-6-astra",
    ),
    "gpt-6-luna": ModelPricing(
        model="gpt-6-luna",
        input_per_million=0.10,
        output_per_million=0.50,
        source_url="https://developers.openai.com/api/docs/models/gpt-6-luna",
    ),
    "gpt-6-sol": ModelPricing(
        model="gpt-6-sol",
        input_per_million=2.00,
        output_per_million=10.00,
        source_url="https://developers.openai.com/api/docs/models/gpt-6-sol",
    ),
    "gpt-5.6-sol": ModelPricing(
        model="gpt-5.6-sol",
        input_per_million=4.00,
        output_per_million=20.00,
        source_url="https://developers.openai.com/api/docs/changelog",
    ),
    "gpt-5.6-luna": ModelPricing(
        model="gpt-5.6-luna",
        input_per_million=0.20,
        output_per_million=1.20,
        source_url="https://developers.openai.com/api/docs/pricing",
    ),
    "gpt-5.5": ModelPricing(
        model="gpt-5.5",
        input_per_million=5.00,
        output_per_million=30.00,
        source_url="https://openai.com/api/pricing/",
    ),
    "gpt-5.4": ModelPricing(
        model="gpt-5.4",
        input_per_million=2.50,
        output_per_million=15.00,
        source_url="https://openai.com/api/pricing/",
    ),
    "gpt-5.4-mini": ModelPricing(
        model="gpt-5.4-mini",
        input_per_million=0.75,
        output_per_million=4.50,
        source_url="https://openai.com/api/pricing/",
    ),
}


def pricing_for_model(model: str | None) -> ModelPricing | None:
    model = (model or "").strip()
    if not model:
        return None
    if model in MODEL_PRICING:
        return MODEL_PRICING[model]
    for known_model, pricing in sorted(MODEL_PRICING.items(), key=lambda item: len(item[0]), reverse=True):
        if model.startswith(known_model):
            return pricing
    return None
