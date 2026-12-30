"""SQLite persistence for module-owned library records.

Import a store from its own module. A re-export here would load every store, and the
records each one holds, whenever one of them is imported (ADR-0096).
"""
