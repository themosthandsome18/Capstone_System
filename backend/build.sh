#!/usr/bin/env bash
set -euo pipefail

# Validate explicit modes before installing or importing Django. Never infer a
# migration authorization from DEBUG, a request header, or a normal deployment.
python -B cutover_wsgi.py check-build
pip install -r requirements.txt
python -B cutover_wsgi.py build
