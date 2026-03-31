"""Hypothesis profile configuration for property-based tests."""

from hypothesis import settings

settings.register_profile("ci", max_examples=500)
settings.register_profile("default", max_examples=10)
settings.load_profile("default")
