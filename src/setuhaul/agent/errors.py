"""Errors raised at the LLM boundary."""

from __future__ import annotations


class LLMFailure(Exception):
    """The model refused, timed out or returned invalid output after one retry. The loop turns
    this into an LLM_FAILURE escalation (decision 12); the service never guesses."""
