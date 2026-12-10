# Retention matrix (synthetic fixture)

Each deleted or converted test is mapped to one disposition. Only the rows the test reads are kept.

| Test | Disposition | Surviving nodes |
|---|---|---|
| `test_f710_t28_implement_single_lane.py::test_docs_sync_a` | docs-sync row, covered by surviving test | `test_pf7_every_function_a_live_instruction_names_exists` |
| `test_f710_t29_implement_lanes.py::test_docs_sync_b` | docs-sync row, covered by surviving test | `test_pf7_every_function_a_live_instruction_names_exists` |
| `test_unrelated.py::test_other` | retired with its mechanism | none |
