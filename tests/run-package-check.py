#!/usr/bin/env python3
"""Install a package in a temporary HOME and check two fresh load orders."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--tamago-source', type=Path, required=True)
    parser.add_argument('--emacs', default='emacs')
    args = parser.parse_args()
    archive = args.archive.expanduser().resolve(strict=True)
    core = args.tamago_source.expanduser().resolve(strict=True)
    if not (core / 'egg.el').is_file():
        parser.error('--tamago-source must contain egg.el')
    temp_root = Path.home() / 'tmp' / 'codex'
    temp_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='tue-package-', dir=temp_root))
    home = work / 'home'
    home.mkdir()
    state = home / '.emacs.d'
    state.mkdir()
    env = os.environ.copy()
    env['HOME'] = str(home)
    env['TUE_PACKAGE_HOME'] = str(state)
    env['TUE_TAMAGO_SOURCE'] = str(core)
    env.pop('TUE_PACKAGE_ARCHIVE', None)
    env.pop('TUE_PACKAGE_ORDER', None)
    check = Path(__file__).resolve().with_name('package-check.el')
    print(f'Logs: {work}', flush=True)
    for stage in ('install', 'early', 'late'):
        current = env.copy()
        if stage == 'install':
            current['TUE_PACKAGE_ARCHIVE'] = str(archive)
        else:
            current['TUE_PACKAGE_ORDER'] = stage
        with (work / f'{stage}.log').open('w') as log:
            subprocess.run([args.emacs, '-Q', '--batch', '-l', str(check)],
                           env=current, stdout=log, stderr=subprocess.STDOUT,
                           check=True, timeout=120)
    result = {'archive': str(archive), 'tamago_source': str(core),
              'stages_passed': ['install', 'early', 'late'],
              'isolated_package_user_dir': str(state / 'elpa')}
    (work / 'report.json').write_text(json.dumps(result, indent=2) + '\n')
    print(f'PASSED: {work / "report.json"}')


if __name__ == '__main__':
    main()
