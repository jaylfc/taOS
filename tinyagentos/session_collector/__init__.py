"""The coding sessions collector: one per OS user on a machine or container.

Reads ``tuiui ps --watch --json`` and reports the rows that have a coding tool
to the controller. It only watches: it never stops or types into anything, and
reads no tool's text or database.
"""
