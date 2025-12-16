#!/usr/bin/env python
"""Simple mock calendar API that listens on HTTP or provides a callable function.
For this repository we keep it simple and run a small Flask app.
"""
from flask import Flask, request, jsonify
import time
import threading

app = Flask('mock_calendar')

@app.route('/create', methods=['POST'])
def create():
    body = request.get_json() or {}
    simulate = body.get('simulate')
    if simulate == 'delay':
        time.sleep(2)
        return jsonify({'status':'pending', 'calendar_event_id':'mock-evt-123'})
    if simulate == 'fail':
        return jsonify({'error':'failed to create'}), 500
    return jsonify({'status':'ok', 'calendar_event_id':'mock-evt-456'})

if __name__ == '__main__':
    # Run in debug mode on 5001
    app.run(port=5001)
