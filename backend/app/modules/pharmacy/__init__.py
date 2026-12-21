"""Pharmacy purchasing and stock (F-14; Master PRD CAP-11 stock part, F-14-T01 to F-14-T07).

Stock is held per clinic branch, per item and per batch. ``stock.apply_movement`` is the one writer of
stock; the supplier ledger is written only through ``ledger.post`` (F-14-T3).
"""
