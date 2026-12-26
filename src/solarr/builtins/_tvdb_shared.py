"""Solarr's own TheTVDB API key, used by a TheTVDB source that has none (ADR-0083).

Public by design, as the shared TMDB token is, and a person's own key always
replaces it. A fork, or anyone selling or hosting Solarr commercially, empties
or replaces it; while it is empty a TheTVDB source needs its own key and a new
host starts without one.
"""

SHARED_API_KEY: str = "c20119a2-3a25-45bf-b5f9-d5d37eb2f804"
