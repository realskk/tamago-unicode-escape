#!/usr/bin/env python3
"""Download the fixed GitHub release and install without enabling the extension."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

VERSION = '0.1.0'
ARCHIVE = f'tamago-unicode-escape-{VERSION}.tar'
SHA256 = 'd7c424416adf13e12f2d8aaf52905818f6aa8f21a2ac6f65ed2cab9df6a3bfce'
BASE = f'https://github.com/realskk/tamago-unicode-escape/releases/download/v{VERSION}'


def download(name, destination):
    with urllib.request.urlopen(BASE + '/' + name, timeout=60) as response:
        if not response.geturl().startswith('https://'):
            raise ValueError('Non-HTTPS download refused')
        content = response.read(10 * 1024 * 1024 + 1)
        if len(content) > 10 * 1024 * 1024:
            raise ValueError('Release asset too large')
    destination.write_bytes(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--emacs', default=shutil.which('emacs') or 'emacs')
    parser.add_argument('--emacs-directory', type=Path, default=Path.home() / '.emacs.d')
    args = parser.parse_args()
    directory = args.emacs_directory.expanduser().resolve()
    elpa = directory / 'elpa'
    if not (elpa / 'tamago-yaki-0.1.0/egg.elc').is_file():
        raise ValueError('Tested tamago-yaki-0.1.0 package not found in ' + str(elpa))
    for path in elpa.iterdir():
        if path.name.startswith('tamago-unicode-escape-'):
            raise ValueError('Existing package retained for review: ' + str(path))
    temp_root = Path.home() / 'tmp/codex'
    temp_root.mkdir(parents=True, exist_ok=True)
    job = Path(tempfile.mkdtemp(prefix='tue-github-install-', dir=temp_root))
    print('Download and preparation log:', job, flush=True)
    report = dict(phase='downloading', release=BASE, sha256=SHA256,
                  emacs=args.emacs, emacs_directory=str(directory))
    result = job / 'report.json'
    result.write_text(json.dumps(report, indent=2) + '\n')
    try:
        archive = job / ARCHIVE
        download(ARCHIVE, archive)
        download('SHA256SUMS', job / 'SHA256SUMS')
        listed = None
        for line in (job / 'SHA256SUMS').read_text().splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[1] == ARCHIVE:
                listed = fields[0]
        if listed != SHA256 or hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
            raise ValueError('GitHub release checksum mismatch; installation refused')
        helper = job / 'prepare-install.el'
        helper.write_text(ELISP, encoding='utf-8')
        env = os.environ.copy()
        env.update(TUE_INSTALL_DIRECTORY=str(directory), TUE_INSTALL_JOB=str(job),
                   TUE_INSTALL_ARCHIVE=str(archive))
        for stage in ('install', 'check'):
            env['TUE_INSTALL_STAGE'] = stage
            with (job / f'{stage}.log').open('w') as log:
                subprocess.run([args.emacs, '-Q', '--batch', '-l', str(helper)], env=env,
                               stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
        report['checks'] = json.loads((job / 'checks.json').read_text())
        report['phase'] = 'prepared'
    except BaseException:
        report['phase'] = 'preparation-failed'
        result.write_text(json.dumps(report, indent=2) + '\n')
        print('Stopped. Keep files and logs:', result, flush=True)
        raise
    result.write_text(json.dumps(report, indent=2) + '\n')
    print('PREPARED:', result)
    print(json.dumps(report['checks'], indent=2))
    print('Live Emacs, init and dictionaries unchanged. Extension is not enabled automatically.')


ELISP = r''';;; prepare-install.el --- Install/check in separate Emacs -*- lexical-binding: t; -*-
(require 'cl-lib)
(require 'package)
(require 'json)
(unless (version<= "30.1" emacs-version) (error "Emacs 30.1 or later required"))
(setq user-emacs-directory (file-name-as-directory (getenv "TUE_INSTALL_DIRECTORY"))
      package-user-dir (expand-file-name "elpa" user-emacs-directory)
      package-directory-list nil
      package-load-list '((tamago-yaki t) (tamago-unicode-escape t))
      package-archives nil package-check-signature nil package-native-compile nil
      native-comp-jit-compilation nil
      custom-file (expand-file-name "unused-custom.el" (getenv "TUE_INSTALL_JOB")))
(cl-letf (((symbol-function 'make-network-process)
           (lambda (&rest _) (error "Network prohibited during preparation")))
          ((symbol-function 'open-network-stream)
           (lambda (&rest _) (error "Network prohibited during preparation"))))
  (package-initialize)
  (if (equal (getenv "TUE_INSTALL_STAGE") "install")
      (package-install-file (getenv "TUE_INSTALL_ARCHIVE"))
    (unless (and (package-installed-p 'tamago-unicode-escape '(0 1 0))
                 (featurep 'tamago-yaki) (not (featurep 'egg))
                 (not (featurep 'wnn-sync)))
      (error "Unexpected package activation"))
    (require 'tamago-unicode-escape)
    (let ((target (expand-file-name "tamago-unicode-escape-0.1.0" package-user-dir)))
      (dolist (function '(tamago-unicode-escape-mode tamago-unicode-escape-encode))
        (unless (and (file-in-directory-p (symbol-file function) target)
                     (string-suffix-p ".elc" (symbol-file function)))
          (error "Unexpected compiled library: %s" function)))
      (when tamago-unicode-escape-mode (error "Mode unexpectedly enabled"))
      (when (featurep 'egg) (error "Requiring extension loaded Tamago"))
      (tamago-unicode-escape-mode 1)
      (require 'egg)
      (unless (advice-member-p #'tamago-unicode-escape--commit-context 'egg-decide-before-point)
        (error "Lazy advice installation failed"))
      (let ((original (concat "榊" (string #xE0100) "原")))
        (unless (equal original (tamago-unicode-escape-decode
                                 (tamago-unicode-escape-encode original)))
          (error "Unicode roundtrip failed")))
      (tamago-unicode-escape-mode -1)
      (dolist (entry tamago-unicode-escape--advice)
        (when (advice-member-p (nth 2 entry) (car entry))
          (error "Advice remains after disabling")))
      (when (memq #'tamago-unicode-escape--install after-load-functions)
        (error "Load hook remains after disabling"))
      (with-temp-file (expand-file-name "checks.json" (getenv "TUE_INSTALL_JOB"))
        (insert (json-encode `((emacs_version . ,emacs-version)
                               (package . ,target)
                               (compiled . t)
                               (enable_disable_checked . t)
                               (dictionary_connections . 0)
                               (live_emacs_changed . :json-false))))))))
'''


if __name__ == '__main__':
    main()
