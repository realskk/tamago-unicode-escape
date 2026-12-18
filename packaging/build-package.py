#!/usr/bin/env python3
"""Build a source-only package.el archive without changing installed packages."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import tarfile


def main():
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    if output.exists():
        parser.error('Choose a new output directory')
    source = (root / 'tamago-unicode-escape.el').read_text(encoding='utf-8')
    version = re.search(r'^;; Version: ([0-9]+(?:\.[0-9]+)+)$', source, re.M).group(1)
    name = f'tamago-unicode-escape-{version}'
    # 配布対象を固定し、個人設定や試験用認証・辞書を混入させない。
    members = {}
    for filename in ('tamago-unicode-escape.el', 'tamago-unicode-escape-codec.el',
                     'README.org', 'SPEC.org', 'COPYING'):
        members[filename] = (root / filename).read_bytes()
    members['tamago-unicode-escape-pkg.el'] = (
        ';;; -*- lexical-binding: t; no-byte-compile: t; -*-\n'
        f'(define-package "tamago-unicode-escape" "{version}" '
        '"Unicode escapes for EUC-based Tamago dictionaries" '
        '\'((emacs "30.1")) :url "https://github.com/realskk/tamago-unicode-escape")\n').encode('utf-8')
    output.mkdir(parents=True)
    archive = output / f'{name}.tar'
    with tarfile.open(archive, 'w', format=tarfile.USTAR_FORMAT) as tar:
        for filename, data in members.items():
            info = tarfile.TarInfo(f'{name}/{filename}')
            info.size = len(data)
            info.mode = 0o644
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / 'SHA256SUMS').write_text(f'{digest}  {archive.name}\n', encoding='utf-8')
    print(archive)


if __name__ == '__main__':
    main()
