"""Migration framework and master load (F-05, Feature #36).

Reads a restored copy of the current application's database read-only, checks every table and
column against the registries (``inventory``, ``columns``), and loads into the new database inside
one savepoint per run (``engine``). Reports carry ids and counts only (REQ-MIG-110).
"""
