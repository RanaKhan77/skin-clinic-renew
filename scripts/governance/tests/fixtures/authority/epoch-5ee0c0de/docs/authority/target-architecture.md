# Example Target Architecture

Synthetic fixture. Responsibilities are numbered `R1` to `R7`, without a hyphen;
the hyphenated form `R-n` belongs to the baseline's decision register and is a
different namespace.

## Responsibilities

| Id | Responsibility | Owner |
|---|---|---|
| R1 | Accept a request | gateway |
| R2 | Authenticate the caller | gateway |
| R3 | Authorize the request | policy |
| R4 | Plan the fetch | planner |
| R5 | Execute the fetch | executor |
| R6 | Compose the answer | composer |
| R7 | Record the trace | recorder |

No responsibility beyond the seventh is defined.
