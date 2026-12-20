from typing import Literal

DiagnosticEntryResponseLevel = Literal["error", "info", "warning"]

DIAGNOSTIC_ENTRY_RESPONSE_LEVEL_VALUES: set[DiagnosticEntryResponseLevel] = {
    "error",
    "info",
    "warning",
}


def check_diagnostic_entry_response_level(value: str) -> DiagnosticEntryResponseLevel:
    if value in DIAGNOSTIC_ENTRY_RESPONSE_LEVEL_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {DIAGNOSTIC_ENTRY_RESPONSE_LEVEL_VALUES!r}"
    )
