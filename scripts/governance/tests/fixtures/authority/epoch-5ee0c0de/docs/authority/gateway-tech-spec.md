# Example Gateway Technical Specification

Synthetic fixture. It mixes the three structural shapes in which an identifier
can be defined, and carries the near-miss cases the identifier checks must keep
apart.

## 0. Overview

Technical specification identifiers run `TS-nn` with an optional lower-case
sub-part letter. `TS-09` and `TS-29` unused: the numbers were retired and no
definition exists for them.

### 0.3 Sub-part registry

| Sub-part group | Members |
|---|---|
| `TS-31a`, `TS-31b` | the two connector sub-parts |
| TS-35c | a sole sub-part, defined here as a first cell |
| TS-44a | a sole sub-part, defined here as a first cell |

## 11. Interfaces

### 11.4 Connector routes

| Id | Route | Purpose |
|---|---|---|
| TS-31a | `/internal/example/read` | read one record |
| TS-31b | `/internal/example/list` | list records |

### 11.5 Feature mapping

| Spec rows | Feature |
|---|---|
| TS-01, TS-31a/b, TS-32 | F-A |
| F-A | TS-01 | owner |

## 14. Components

### 14.1 TS-30a - Query validator

Validates the shape of a query before it runs.

### 14.2 TS-30b - Query rewriter

Rewrites a validated query for the target store.

### 14.3 TS-30c - Result filter

Filters a result to the reader's scope.
