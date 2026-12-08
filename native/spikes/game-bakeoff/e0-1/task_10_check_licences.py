"""Task 10: Check licence compliance of all project assets.

Measure: time to complete (seconds), licence issues found.
Engine-agnostic structured operation: scan all project assets
(/assets, /library), report any unknown or non-compatible licences,
and output a summary count per licence class.
"""
TASK_NUMBER = 10
TASK_NAME = "check licences"
SUCCESS_MARKER = "licence_check_complete"
SKIP_REASON = None