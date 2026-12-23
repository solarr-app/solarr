"""Solarr's own TMDB credential, used by a TMDB source that has none (ADR-0083).

Public by design: it is the project's read access token, and a person's own
credential always replaces it. A fork, or anyone selling or
hosting Solarr commercially, empties or replaces it; while it is empty a TMDB
source needs its own credential and a new host starts with no metadata source.
"""

SHARED_READ_TOKEN: str = "eyJhbGciOiJIUzI1NiJ9.eyJhdWQiOiI4MTE4Y2Y5YTBmNzM4OWJmMjk4NmFmNGQ2MDk3MGFkNCIsIm5iZiI6MTc5ODA2MzE2NC4yMzgwMDAyLCJzdWIiOiI2YjJjNDQzY2MzMDA3ODA2MWFhMTA3OTEiLCJzY29wZXMiOlsiYXBpX3JlYWQiXSwidmVyc2lvbiI6MX0.nJPX3dezYMLXI8hvrCLHH9bRAnX_ZMCO2xdpL7Z0Sr4"
