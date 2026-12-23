"""Solarr's own TMDB credential, used by a TMDB source that has none (ADR-0083).

Public by design, as Radarr's is: it is the project's read access token, and a
person's own credential always replaces it. A fork, or anyone selling or
hosting Solarr commercially, empties or replaces it; while it is empty a TMDB
source needs its own credential and a new host starts with no metadata source.
"""

SHARED_READ_TOKEN: str = ""
