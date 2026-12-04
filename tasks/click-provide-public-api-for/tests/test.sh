#!/bin/bash
set -u
mkdir -p /logs/verifier
printf '0.0\n' > /logs/verifier/reward.txt
cd /app
cp /tests/test_context_streams.py /app/tests/test_context_streams.py
pytest tests -p no:cacheprovider --junitxml=/tmp/junit.xml > /tmp/pytest-out.txt 2>&1 || true
python3 /tests/compute_reward.py --junit /tmp/junit.xml --reward /logs/verifier/reward.txt
cat /tmp/pytest-out.txt
exit 0
