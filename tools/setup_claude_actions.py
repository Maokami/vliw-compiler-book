"""Register an Anthropic API key using hidden input and gh stdin."""
import getpass
import json
import os
import subprocess
import sys
import warnings

REPO = 'Maokami/vliw-compiler-book'
SECRET = 'ANTHROPIC_API_KEY'


class SetupError(Exception):
    pass


def run_gh(args, data=b''):
    env = {name: value for name, value in os.environ.items()
           if name not in (SECRET, 'CLAUDE_CODE_OAUTH_TOKEN')}
    try:
        result = subprocess.run(
            ['gh', 'secret', *args], input=data, capture_output=True,
            env=env, timeout=60, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise SetupError('GitHub CLI를 실행하지 못했거나 응답 시간이 초과되었습니다.') from None
    if result.returncode:
        raise SetupError('GitHub CLI 작업이 실패했습니다.')
    return result.stdout


def secret_exists():
    raw = run_gh(['list', '--repo', REPO, '--json', 'name'])
    try:
        entries = json.loads(raw)
    except ValueError:
        raise SetupError('GitHub secret 이름 목록을 확인하지 못했습니다.') from None
    if not isinstance(entries, list) or any(
        not isinstance(entry, dict) or not isinstance(entry.get('name'), str) for entry in entries
    ):
        raise SetupError('GitHub secret 이름 목록을 확인하지 못했습니다.')
    return any(entry['name'] == SECRET for entry in entries)


def read_key():
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            key = getpass.getpass('Anthropic API 키를 붙여넣고 Enter를 누르세요. ')
    except (EOFError, getpass.GetPassWarning):
        raise SetupError('API 키를 숨겨서 입력할 수 없습니다.') from None
    if not key or any(character.isspace() for character in key):
        raise SetupError('공백 없는 API 키 한 개를 입력해 주세요.')
    return key.encode()


def setup():
    if secret_exists():
        print(f'{SECRET} secret이 이미 있어 변경 없이 건너뜁니다.')
        return
    run_gh(['set', SECRET, '--repo', REPO], read_key())
    if not secret_exists():
        raise SetupError('GitHub secret 등록 확인에 실패했습니다.')
    print(f'{SECRET} secret 등록을 이름 목록으로 확인했습니다.')


def main():
    if sys.argv[1:] in (['--help'], ['-h']):
        print('사용법: python3 tools/setup_claude_actions.py\n대화형 터미널에서 API 키를 숨겨 입력합니다.')
        return 0
    if sys.argv[1:]:
        print('지원하지 않는 인자입니다. --help를 확인해 주세요.', file=sys.stderr)
        return 2
    try:
        if not sys.stdin.isatty():
            raise SetupError('입력을 숨길 수 있는 대화형 터미널에서 실행해 주세요.')
        setup()
        return 0
    except KeyboardInterrupt:
        print('사용자가 취소했습니다.', file=sys.stderr)
    except SetupError as error:
        print(str(error), file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
