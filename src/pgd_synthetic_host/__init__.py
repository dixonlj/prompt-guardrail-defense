"""A synthetic host that enforces interceptor decisions at its dispatch boundary.

The only effect anywhere in this package is a change to an in-memory dictionary.
There are no network calls, no credentials and nothing is persisted.
"""

from .host import AgentPort, DispatchResult, Outcome, SyntheticHost

__all__ = ["AgentPort", "DispatchResult", "Outcome", "SyntheticHost"]
