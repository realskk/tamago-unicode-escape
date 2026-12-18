#!/usr/bin/env python3
"""Serve copied FreeWnn dictionaries until stdin closes, or 30 minutes elapse."""
import hashlib
import json
from pathlib import Path
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

PUBDIC = Path('/usr/local/lib/wnn/ja_JP/dic/pubdic')


def inventory():
    result = {}
    for path in sorted(PUBDIC.rglob('*')):
        if path.is_file():
            result[str(path.relative_to(PUBDIC))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def stop_for_signal(number, _frame):
    raise SystemExit(128 + number)


def main():
    for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(number, stop_for_signal)
    root = Path.home() / 'tmp/codex'
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='tue-server-', dir=root))
    before = inventory()
    if not before:
        raise RuntimeError('Public dictionaries not found')
    shutil.copytree(PUBDIC, work / 'd/pubdic')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    if port == 22273:
        raise RuntimeError('Refusing production port')
    config = work / 'jserverrc'
    config.write_text(f'listenaddr 127.0.0.1\nmax_client 8\njserver_dir {work / "d"}\n'
                      'def_param 2 10 2 45 100 200 5 1 40 -100 200 -100 200 80 200 200 200\n')
    with (work / 'server.log').open('wb') as log:
        server = subprocess.Popen(['/usr/local/bin/Wnn4/jserver', '-D', '-4', '-a',
                                   '127.0.0.1', '-p', str(port), '-f', str(config)],
                                  cwd=work, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError(f'Private jserver exited; see {work}')
            state = subprocess.check_output(['sockstat', '-4l', '-p', str(port)], text=True)
            rows = []
            for line in state.splitlines()[1:]:
                if line.strip():
                    rows.append(line.split())
            if rows:
                for row in rows:
                    if int(row[2]) != server.pid or row[5] != f'127.0.0.1:{port}':
                        raise RuntimeError('Unexpected listener')
                break
            time.sleep(.05)
        else:
            raise RuntimeError('Private jserver startup timed out')
        ready = dict(ready=True, port=port, work=str(work), ud=str(work / 'd/ud'), pid=server.pid)
        (work / 'ready.json').write_text(json.dumps(ready) + '\n')
        print(json.dumps(ready), flush=True)
        deadline = time.monotonic() + 1800
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError('Private jserver exited unexpectedly')
            if select.select([sys.stdin], [], [], .5)[0]:
                # 接続喪失のEOFも終了要求として扱う。
                sys.stdin.readline()
                break
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        result = dict(stopped=True, original_pubdic_unchanged=inventory() == before,
                      work=str(work))
        (work / 'result.json').write_text(json.dumps(result) + '\n')
        print(json.dumps(result), flush=True)
        if not result['original_pubdic_unchanged']:
            raise RuntimeError('Original public dictionaries changed')


if __name__ == '__main__':
    main()
