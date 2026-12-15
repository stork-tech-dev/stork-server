#!/bin/sh
# Corre los tests en Docker con Python 3.12.
exec docker run --rm -v "$PWD:/app" -w /app python:3.12-slim sh -c \
  "pip install -q -r requirements.txt 2>&1 | grep -v -i -E 'notice|warning'; python -B -m unittest discover -s tests"
