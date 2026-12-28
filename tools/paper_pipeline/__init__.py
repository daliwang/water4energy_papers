"""Unified 8-phase Scientific Paper Lifecycle & Review Pipeline orchestrator.

Composes:
  - tools.coscientist_reviewer (author-side adversarial review & preflight)
  - .agents/skills/academic-natural-prose (strict natural-prose & complexity gate)
  - tools.journal_reviewer (strictly blind, journal-affiliated peer review & meta-review)
"""

__all__ = ["__version__"]
__version__ = "1.0.0"
