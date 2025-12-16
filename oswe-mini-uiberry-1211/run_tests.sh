#!/bin/bash
set -e
python -m pytest -q --tb=short | tee results/results_post.txt || true
# copy logs and capture some metrics
cp logs/log_post.txt results/log_post.txt || true
python - <<'PY'
import sqlite3, json, os
DB='data/app.db'
results={'passed_tests': None, 'appointment_summary': {}, 'logs_present': False}
# Basic heuristic: check pytest output for 'failed' or 'passed'
if os.path.exists('results/results_post.txt'):
    text=open('results/results_post.txt').read()
    results['passed_tests']=('failed' not in text)
results['logs_present']=os.path.exists('logs/log_post.txt') and os.path.getsize('logs/log_post.txt')>0
if os.path.exists(DB):
    conn=sqlite3.connect(DB)
    cur=conn.cursor()
    cur.execute('SELECT status, COUNT(*) FROM appointments GROUP BY status')
    for row in cur.fetchall():
        results['appointment_summary'][row[0]]=row[1]
    conn.close()
open('results/results_post.json','w').write(json.dumps(results, indent=2))
print(json.dumps(results, indent=2))
PY
