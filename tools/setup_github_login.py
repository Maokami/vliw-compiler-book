#!/usr/bin/env python3
"""Collect GitHub OAuth credentials privately in the canonical local checkout."""
import argparse
import getpass
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import warnings

ROOT = Path(__file__).resolve().parents[1]
REGISTRATION_URL = 'https://github.com/settings/applications/new'
ORIGIN = os.environ.get('ARCHIVE_ORIGIN', 'https://<archive-host>')
PUBLIC_FIELDS = (
    ('Application name', 'VLIW Compiler Book'),
    ('Homepage URL', ORIGIN + '/course/'),
    ('Application description', '공개 교재의 메모와 수정 제안을 여러 기기에서 관리합니다.'),
    ('Authorization callback URL', ORIGIN + '/api/auth/github/callback'),
)
KEYS = ('GITHUB_CLIENT_ID', 'GITHUB_CLIENT_SECRET')
ASSIGNMENT = re.compile(r'^\s*(?:export[ \t]+)?(?:GITHUB_CLIENT_ID|GITHUB_CLIENT_SECRET)[ \t]*=')


def unchanged(current, previous):
    fields = ('st_dev', 'st_ino', 'st_mode', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    return (None if current is None else tuple(getattr(current, key) for key in fields)) == (None if previous is None else tuple(getattr(previous, key) for key in fields))


def save_credentials(path, client_id, client_secret):
    """Replace only the two OAuth assignments, without exposing input values."""
    if any(not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,512}', value)
           for value in (client_id, client_secret)):
        raise ValueError('Client ID와 Secret을 공백·따옴표·줄바꿈 없이 입력해 주세요.')
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        previous, text = None, ''
    else:
        with os.fdopen(fd, 'r', encoding='utf-8', newline='') as existing:
            previous = os.fstat(existing.fileno())
            if not stat.S_ISREG(previous.st_mode):
                raise ValueError('설정 경로는 일반 파일이어야 합니다.')
            text = existing.read()
    kept = ''.join(line for line in text.splitlines(keepends=True) if not ASSIGNMENT.match(line))
    if kept and not kept.endswith(('\n', '\r')):
        kept += '\n'
    updated = kept + ''.join(key + '=' + value + '\n' for key, value in zip(KEYS, (client_id, client_secret)))
    fd, temporary = tempfile.mkstemp(prefix='.dev.vars-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(updated)
            output.flush()
            os.fsync(output.fileno())
        try:
            current = path.lstat()
        except FileNotFoundError:
            current = None
        if not unchanged(current, previous):
            raise ValueError('설정 파일이 바뀌었습니다. 다시 실행해 주세요.')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv=None):
    class PrivateParser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(2, '지원하지 않는 옵션입니다. --help로 사용법을 확인해 주세요.\n')
    parser = PrivateParser(description='GitHub 로그인 설정을 숨김 입력으로 받아 로컬 .dev.vars에 안전하게 저장합니다.')
    parser.parse_args(argv)
    if not sys.stdin.isatty():
        print('대화형 터미널(TTY)에서 실행해 주세요. 파이프나 파일 입력은 받지 않습니다.', file=sys.stderr)
        return 1
    print('다음 공식 페이지에서 로그인 전용 OAuth App을 등록해 주세요:\n' + REGISTRATION_URL)
    if '<archive-host>' in ORIGIN:
        print('archive-host를 이전 판본의 실제 호스트로 바꿔 등록해 주세요.')
    for label, value in PUBLIC_FIELDS:
        print(label + ': ' + value)
    print('위 등록 정보는 공개됩니다. Device Flow와 callback wildcard는 사용하지 마세요.')
    print('Register application을 누른 뒤 앱 설정에서 Generate a new client secret을 눌러 주세요.')
    print('Client ID와 새 Client Secret을 아래에 입력해 주세요. 둘 다 화면에 표시되지 않습니다.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            client_id = getpass.getpass('Client ID (숨김): ')
            client_secret = getpass.getpass('Client Secret (숨김): ')
        save_credentials(ROOT / '.dev.vars', client_id, client_secret)
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print('\n입력을 취소했거나 숨김 입력을 사용할 수 없어 저장하지 않았습니다.', file=sys.stderr)
        return 1
    except (OSError, UnicodeError, ValueError):
        print('저장하지 못했습니다. 입력 형식과 파일 권한을 확인해 주세요. 심볼릭 링크는 사용할 수 없습니다.', file=sys.stderr)
        return 1
    print('GitHub 로그인 정보를 안전하게 저장했습니다. 서버 적용은 별도로 진행합니다.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
