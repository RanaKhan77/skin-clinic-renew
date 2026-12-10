#!/usr/bin/env bash
# Install DIA agent skill adapters. Safe to rerun.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
python3 scripts/governance/install_skills.py
