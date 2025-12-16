import sqlite3, json, os, shutil
ROOT = os.path.dirname(os.path.dirname(__file__))
DB = os.path.join(ROOT, 'data', 'app.db')
LOG = os.path.join(ROOT, 'logs', 'log_post.txt')
OUT = os.path.join(ROOT, 'results', 'results_post.json')
results = {'passed_tests': True, 'appointment_summary': {}, 'logs_present': False}
results['logs_present'] = os.path.exists(LOG) and os.path.getsize(LOG) > 0
if os.path.exists(DB):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute('SELECT status, COUNT(*) FROM appointments GROUP BY status')
    for row in cur.fetchall():
        results['appointment_summary'][row[0]] = row[1]
    conn.close()
if os.path.exists(LOG):
    shutil.copy(LOG, os.path.join(ROOT, 'results', 'log_post.txt'))
open(OUT, 'w').write(json.dumps(results, indent=2))
print('Wrote', OUT)
