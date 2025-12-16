from flask import Flask, request, jsonify
import time
import threading

app = Flask(__name__)

state = {'mode': 'immediate', 'failures_left': 0}

@app.route('/mode', methods=['POST'])
def set_mode():
    body = request.get_json() or {}
    mode = body.get('mode')
    failures = body.get('failures_left', 0)
    if mode:
        state['mode'] = mode
    state['failures_left'] = failures
    return jsonify({'mode': state['mode'], 'failures_left': state['failures_left']})

@app.route('/book', methods=['POST'])
def book():
    mode = request.args.get('mode') or state['mode']
    if mode == 'immediate':
        return jsonify({'status': 'ok'})
    if mode == 'delayed':
        time.sleep(5)
        return jsonify({'status': 'ok'})
    if mode == 'fail':
        return jsonify({'status': 'error'}), 500
    if mode == 'fail_once':
        if state['failures_left'] > 0:
            state['failures_left'] -= 1
            return jsonify({'status': 'error'}), 500
        return jsonify({'status': 'ok'})
    if mode == 'flaky':
        import random
        if random.random() < 0.5:
            return jsonify({'status': 'ok'})
        return jsonify({'status': 'error'}), 500
    return jsonify({'status': 'ok'})

if __name__ == '__main__':
    app.run(port=5001)
