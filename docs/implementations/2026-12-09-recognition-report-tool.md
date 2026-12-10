# Recognition outcome reporting tool — 2026-12-09

Added a local diagnostic for separately counting known-person search misses, unknown-person automatic false answers and wrong automatic existing-identity attachments. Failed detections remain in the applicable search denominator; unsure labels are excluded. It rejects duplicate trial IDs and contradictory fields. The testing guide describes its local JSON format.

The tool cannot verify labels, independence or representativeness and cannot promote a recognition policy. Zero-error bounds require independent identically distributed trials; nonzero-error bounds are not calculated. No application recognition setting changed.

The four synthetic reporter tests passed, as did scoped Ruff lint, formatting and mypy. Independent representative validation remains open. Keep inputs and private results outside version control.

An independent review caught an invalid PowerShell placeholder in the example command; the guide now uses a quoted example path.
