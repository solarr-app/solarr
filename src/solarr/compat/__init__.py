"""Inbound compatibility transports for the *arr ecosystem.

Deliberately empty of re-exports. ``vocabulary`` is a leaf that names upstream's
resources and imports nothing, and ``solarr.storage`` depends on it so that
those words are not restated in core (ADR-0018 Decision 5). Re-exporting the
transports here would make importing that leaf pull in the whole surface — and
the surfaces import ``solarr.storage``, so it would close an import cycle.
Import the submodule you want.
"""
