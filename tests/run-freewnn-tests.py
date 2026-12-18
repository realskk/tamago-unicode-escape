#!/usr/bin/env python3
"""Test against copied dictionaries on FreeBSD, locally or over SSH."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import select
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def run_logged(command, env, log):
    with log.open('w') as output:
        subprocess.run(command, env=env, stdout=output, stderr=subprocess.STDOUT,
                       check=True, timeout=180)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--emacs', default=shutil.which('emacs') or 'emacs')
    parser.add_argument('--ssh-target', help='Optional remote FreeBSD SSH target')
    parser.add_argument('--remote-helper', help='Absolute path to serve-private-wnn.py on the SSH host')
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--local-server', action='store_true', help='FreeBSD development check only')
    parser.add_argument('--interactive', action='store_true')
    parser.add_argument('--display-style', choices=('unicode', 'escape'), default='escape')
    parser.add_argument('--ui', choices=('terminal', 'gui'), default='terminal',
                        help='Interactive Emacs display; gui uses the shell DISPLAY')
    args = parser.parse_args()
    if args.interactive and args.ui == 'gui' and not os.environ.get('DISPLAY'):
        parser.error('--ui gui requires DISPLAY in the launching shell')
    if args.interactive and not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error('--interactive requires a terminal shell')
    args.local_server = args.local_server or args.ssh_target is None
    if not args.local_server and not args.remote_helper:
        parser.error('--remote-helper is required with --ssh-target')
    if args.ssh_target and args.ssh_target.startswith('-'):
        parser.error('Invalid SSH target')
    tests = Path(__file__).resolve().parent
    bundle = tests.parent
    archive = args.archive.expanduser().resolve(strict=True)
    digest = None
    for line in (archive.parent / 'SHA256SUMS').read_text().splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1] == archive.name:
            digest = fields[0]
    if digest is None:
        raise RuntimeError('Archive not listed in SHA256SUMS')
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise RuntimeError('Package checksum mismatch')
    # 個人initは読まず、package.elに登録された配置だけを照会する。
    expression = '''(progn (require 'package) (require 'json) (package-initialize)
      (princ (json-encode
        (mapcar (lambda (name)
          (let ((desc (cadr (assq name package-alist))))
            (unless desc (error "Package not installed: %s" name))
            (cons (symbol-name name) (package-desc-dir desc))))
          '(tamago-yaki wnn-sync)))))'''
    sources = json.loads(subprocess.check_output(
        [args.emacs, '-Q', '--batch', '--eval', expression], text=True))
    sync = Path(sources['wnn-sync'])
    manifest = json.loads((sync / 'manifest.json').read_text())
    for name, expected in manifest['files'].items():
        path = (sync / name).resolve(strict=True)
        if not path.is_relative_to(sync.resolve()):
            raise RuntimeError('Unsafe WnnSync manifest path')
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError('WnnSync source differs: ' + name)
    temp = Path.home() / 'tmp/codex'
    temp.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='tue-client-', dir=temp))
    print(f'Client files and logs: {work}', flush=True)
    for key, destination in (('tamago-yaki', 'core'), ('wnn-sync', 'wnn-sync')):
        shutil.copytree(sources[key], work / destination,
                        ignore=shutil.ignore_patterns('*.eln', '__pycache__', '*.pyc'))
    home = work / 'home'
    home.mkdir()
    state = home / '.emacs.d'
    state.mkdir()
    env = os.environ.copy()
    # 別HOMEでも元のX認証を参照し、認証ファイル自体はコピーしない。
    authority = Path.home() / '.Xauthority'
    if args.interactive and args.ui == 'gui' and not env.get('XAUTHORITY') and authority.is_file():
        env['XAUTHORITY'] = str(authority)
    for key in tuple(env):
        if key.startswith('TUE_') or key.startswith('TAMAGO_TEST_'):
            del env[key]
    env.update(HOME=str(home), TUE_PACKAGE_HOME=str(state),
               TUE_PACKAGE_ARCHIVE=str(archive))
    run_logged([args.emacs, '-Q', '--batch', '-l', str(tests / 'package-check.el')],
               env, work / 'install.log')
    del env['TUE_PACKAGE_ARCHIVE']
    package = state / 'elpa/tamago-unicode-escape-0.1.0'
    if not (package / 'tamago-unicode-escape.elc').is_file():
        raise RuntimeError('Package was not compiled')
    if args.local_server:
        command = [sys.executable, '-B', str(tests / 'serve-private-wnn.py')]
    else:
        command = ['ssh', '-T', '-o', 'ConnectTimeout=15', args.ssh_target,
                   'python3 -u ' + shlex.quote(args.remote_helper)]
    server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True)
    tunnel = None
    try:
        if not select.select([server.stdout], [], [], 60)[0]:
            raise RuntimeError('Server startup timed out')
        ready = json.loads(server.stdout.readline())
        if not ready.get('ready') or ready['port'] == 22273:
            raise RuntimeError('Unsafe server response')
        (work / 'server-ready.json').write_text(json.dumps(ready, indent=2) + '\n')
        port = ready['port']
        if not args.local_server:
            port = free_port()
            if port == 22273:
                raise RuntimeError('Refusing production port')
            # -Wを使わず、loopback限定の転送口だけを開く。
            tunnel = subprocess.Popen(['ssh', '-N', '-T', '-o', 'ExitOnForwardFailure=yes',
                '-o', 'ConnectTimeout=15', '-L', f'127.0.0.1:{port}:127.0.0.1:{ready["port"]}',
                args.ssh_target])
            import time
            for _ in range(300):
                if tunnel.poll() is not None:
                    raise RuntimeError('SSH tunnel exited')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=.2):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('SSH tunnel startup timed out')
        env.update(TAMAGO_TEST_WORK=str(work), TAMAGO_TEST_PORT=str(port),
                   TUE_PACKAGE=str(bundle), TUE_DISPLAY_STYLE=args.display_style,
                   TUE_WNN_SYNC=str(work / 'wnn-sync'), TUE_SERVER_UD=ready['ud'])
        eggrc = ''';;; -*- lexical-binding: nil; -*-
(wnn-define-environment nil)
(wnn-set-fuzokugo "pubdic/full.fzk")
(dolist (name '("kihon" "setsuji" "koyuu" "chimei" "jinmei" "special" "computer" "symbol" "tankan" "bio"))
  (wnn-add-dict (concat "pubdic/" name ".dic") nil 5 nil nil))
(wnn-add-dict (getenv "TUE_SERVER_UD") nil 20 t t)
(wnn-set-param 2 10 2 45 100 200 5 1 40 -100 200 -100 200 80 200 200 200)
'''
        (work / 'test-eggrc.el').write_text(eggrc)
        # 試験先以外の通信を止め、HTTPや本番jserverへの誤接続も拒否する。
        guard = work / 'network-guard.el'
        guard.write_text(''';;; -*- lexical-binding: t; -*-
;; この試験は導入先で生成したbyte-codeを使い、別のJITビルドを起動しない。
(setq native-comp-jit-compilation nil)
(require 'cl-lib)
(advice-add 'make-network-process :around
  (lambda (function &rest args)
    (unless (and (equal (plist-get args :host) "127.0.0.1")
                 (equal (plist-get args :service)
                        (string-to-number (getenv "TAMAGO_TEST_PORT"))))
      (error "Network destination outside private trial: %S" args))
    (apply function args)))
''')
        common = [args.emacs, '-Q', '-L', str(work / 'core'), '-L', str(package),
                  '-l', str(guard)]
        run_logged(common + ['--batch', '-l', str(tests / 'private-wnn-tests.el'),
                              '-l', str(tests / 'editing-wnn-tests.el'),
                              '-f', 'ert-run-tests-batch-and-exit'],
                   env, work / 'ert.log')
        print('Private registration, conversion and editing tests PASSED.', flush=True)
        if args.interactive:
            ui_options = ['-nw'] if args.ui == 'terminal' else ['--display', env['DISPLAY']]
            subprocess.run(common + ui_options + ['-l', str(tests / 'manual-start.el')],
                           env=env, check=True)
        (work / 'client-result.json').write_text(json.dumps(
            dict(passed=True, sources=sources, wnn_sync_version=manifest['package_version'],
                 interactive=args.interactive, ui=args.ui), indent=2) + '\n')
    finally:
        if tunnel is not None:
            tunnel.terminate()
            try:
                tunnel.wait(timeout=10)
            except subprocess.TimeoutExpired:
                tunnel.kill()
                tunnel.wait()
        # stdinのEOFを送り、SSH切断前にサーバーの停止・辞書照合結果を回収する。
        server.stdin.close()
        server.stdin = None
        try:
            final_output, _ = server.communicate(timeout=15)
        except BaseException:
            server.kill()
            server.wait()
            raise
        (work / 'server-final.log').write_text(final_output)
        final = json.loads(final_output.splitlines()[-1])
        if server.returncode != 0 or not final.get('stopped') or not final.get('original_pubdic_unchanged'):
            raise RuntimeError('Server cleanup was not verified')
    print(f'PASSED: {work / "client-result.json"}', flush=True)
    print('Private server stopped; original public dictionaries unchanged.', flush=True)


if __name__ == '__main__':
    main()
