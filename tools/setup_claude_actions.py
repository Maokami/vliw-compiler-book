#!/usr/bin/env python3
"""Terminal-only subscription setup. Never print or persist child output/tokens."""
import errno
import fcntl
import json
import os
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import time
from urllib.parse import parse_qs, urlsplit

REPO = 'Maokami/vliw-compiler-book'
SECRET = 'CLAUDE_CODE_OAUTH_TOKEN'
LIMIT = 15 * 60
MAX_OUTPUT = 1024 * 1024
ANSI = re.compile(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][\s\S]*?(?:\x07|\x1b\\))')


class SetupError(Exception):
    pass


def clean_env():
    env = dict(os.environ)
    for name in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL',
                 'CLAUDE_CODE_OAUTH_TOKEN', 'CLAUDE_CODE_USE_BEDROCK',
                 'CLAUDE_CODE_USE_VERTEX', 'CLAUDE_CODE_USE_FOUNDRY'):
        env.pop(name, None)
    return env


def remaining(deadline, cap=LIMIT):
    left = deadline - time.monotonic()
    if left <= 0:
        raise SetupError('15분 제한에 도달해 중단했습니다. 다시 실행해 주세요.')
    return min(left, cap)


def run_hidden(args, env, deadline, data=None):
    try:
        result = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=env, timeout=remaining(deadline, 60))
    except (OSError, subprocess.TimeoutExpired):
        raise SetupError('필요한 CLI를 실행하지 못했거나 응답 시간이 초과되었습니다.') from None
    if result.returncode:
        raise SetupError('CLI 작업이 실패했습니다. 원문 출력은 비밀 보호를 위해 표시하지 않습니다.')
    return result.stdout


def secret_exists(env, deadline):
    raw = run_hidden(['gh', 'secret', 'list', '--repo', REPO, '--json', 'name'], env, deadline)
    try:
        entries = json.loads(raw)
        if not isinstance(entries, list) or any(not isinstance(e, dict) or not isinstance(e.get('name'), str) for e in entries):
            raise ValueError()
        return any(e['name'] == SECRET for e in entries)
    except (ValueError, TypeError):
        raise SetupError('GitHub secret 이름 목록을 확인하지 못했습니다.') from None


def plain(raw):
    text = ANSI.sub('', raw.decode('utf-8', errors='replace'))
    return re.sub(r'\r+\n', '\n', text).replace('\r', '\n')


def approval_urls(raw):
    """Only an official authorization URL with public OAuth parameters is displayable."""
    allowed = {'code', 'client_id', 'response_type', 'redirect_uri', 'scope',
               'code_challenge', 'code_challenge_method', 'state', 'orgUUID'}
    urls = set()
    for url in re.findall(r'https://claude\.ai/oauth/authorize\?[^\s<>"\x1b]+(?=[\s<>"\x1b])', plain(raw)):
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        if (parts.netloc != 'claude.ai' or parts.fragment or not set(query) <= allowed
                or not {'client_id', 'state', 'code_challenge'} <= set(query)
                or query.get('response_type') != ['code']
                or ('code' in query and query['code'] != ['true']) or 'sk-ant-' in url):
            continue
        urls.add(url)
    return urls


def extract_token(raw):
    # Parse only after successful child exit. Blank-delimited, token-only blocks
    # tolerate ANSI colors and wrapped lines without consuming surrounding prose.
    tokens = set()
    for block in re.split(r'\n[ \t]*\n', plain(raw)):
        lines = [line.strip() for line in block.strip().splitlines()]
        if not lines or not lines[0].startswith('sk-ant-oat01-'):
            continue
        if any(not re.fullmatch(r'[A-Za-z0-9_-]+', line) for line in lines):
            continue
        if any(line in {'Done', 'Success', 'Complete', 'Completed'} for line in lines[1:]):
            continue
        value = ''.join(lines)
        if re.fullmatch(r'sk-ant-oat01-[A-Za-z0-9_-]{64,512}', value):
            tokens.add(value.encode())
    if len(tokens) != 1:
        raise SetupError('새 토큰 출력을 안전하게 식별하지 못했습니다. 등록하지 않았습니다.')
    return tokens.pop()


def capture_token(env, deadline, input_fd, emit=print, command=('claude', 'setup-token')):
    raw = bytearray()
    saved_terminal = None
    pid, master = pty.fork()
    if pid == 0:
        try:
            os.execvpe(command[0], list(command), env)
        except Exception:
            os._exit(127)
    exited = False
    status = None
    seen_urls = set()
    enter_prompt_shown = False
    try:
        # Avoid software wrapping in the official CLI; parser also accepts wrapped tokens.
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 4096, 0, 0))
        if os.isatty(input_fd):
            saved_terminal = termios.tcgetattr(input_fd)
            hidden = list(saved_terminal)
            hidden[3] &= ~(termios.ECHO | termios.ECHONL)
            termios.tcsetattr(input_fd, termios.TCSANOW, hidden)
        emit('브라우저에서 Claude 구독 승인을 완료해 주세요. 코드가 나오면 이 터미널에 붙여넣고 Enter를 누르세요. 입력은 표시되지 않습니다.')
        live_input = input_fd
        while True:
            watched = [master] + ([] if live_input is None else [live_input])
            ready, _, _ = select.select(watched, [], [], min(remaining(deadline), 0.25))
            if master in ready:
                try:
                    chunk = os.read(master, 8192)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    chunk = b''
                if not chunk:
                    break
                raw.extend(chunk)
                if len(raw) > MAX_OUTPUT:
                    raise SetupError('CLI 출력 한도를 초과해 등록하지 않고 중단했습니다.')
                for url in sorted(approval_urls(raw) - seen_urls):
                    emit('Claude 승인 링크: ' + url)
                    seen_urls.add(url)
                if not enter_prompt_shown and 'press enter' in plain(raw).lower():
                    emit('Claude CLI가 Enter 입력을 기다립니다. 이 터미널에서 Enter를 눌러 주세요.')
                    enter_prompt_shown = True
            if live_input is not None and live_input in ready:
                data = os.read(live_input, 4096)
                if data:
                    os.write(master, data)
                else:
                    live_input = None
        while status is None:
            child, status_value = os.waitpid(pid, os.WNOHANG)
            if child:
                exited, status = True, status_value
            else:
                time.sleep(min(0.05, remaining(deadline)))
        if os.waitstatus_to_exitcode(status) != 0:
            raise SetupError('Claude 토큰 발급이 완료되지 않았습니다. 등록하지 않았습니다.')
        return extract_token(raw)
    finally:
        if saved_terminal is not None:
            try:
                termios.tcsetattr(input_fd, termios.TCSANOW, saved_terminal)
            except termios.error:
                pass
        if not exited:
            try:
                os.killpg(pid, signal.SIGTERM)
                until = time.monotonic() + 1
                while time.monotonic() < until:
                    if os.waitpid(pid, os.WNOHANG)[0]:
                        exited = True
                        break
                    time.sleep(0.05)
                if not exited:
                    os.killpg(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
            except ProcessLookupError:
                pass
        os.close(master)
        raw[:] = b'\0' * len(raw)


def setup(input_fd, emit=print):
    deadline = time.monotonic() + LIMIT
    env = clean_env()
    if secret_exists(env, deadline):
        emit('Claude Actions secret이 이미 있어 변경 없이 건너뜁니다.')
        return
    claude_env = {key: value for key, value in env.items() if key not in ('GH_TOKEN', 'GITHUB_TOKEN')}
    raw = run_hidden(['claude', 'auth', 'status'], claude_env, deadline)
    try:
        auth = json.loads(raw)
        subscribed = (auth.get('loggedIn') is True and auth.get('authMethod') == 'claude.ai'
                      and auth.get('apiProvider') == 'firstParty'
                      and auth.get('subscriptionType') in ('pro', 'max', 'ultra', 'team', 'enterprise'))
    except (ValueError, AttributeError):
        subscribed = False
    if not subscribed:
        raise SetupError('먼저 공식 Claude CLI에 Claude 구독 계정으로 로그인해 주세요. API 키 인증은 사용하지 않습니다.')
    token = capture_token(claude_env, deadline, input_fd, emit)
    try:
        run_hidden(['gh', 'secret', 'set', SECRET, '--repo', REPO], env, deadline, token)
    finally:
        token = None
    if not secret_exists(env, deadline):
        raise SetupError('GitHub secret 등록 확인에 실패했습니다. 성공으로 처리하지 않습니다.')
    emit('Claude Actions secret 등록을 이름 목록으로 확인했습니다. AI 작업은 실행하지 않았습니다.')


def interrupted(_signal, _frame):
    raise KeyboardInterrupt


def main():
    if sys.argv[1:] in (['--help'], ['-h']):
        print('사용법: python3 tools/setup_claude_actions.py\nClaude 구독 브라우저 승인 후 새 토큰을 GitHub Actions secret으로 안전하게 전달합니다. 대화형 터미널이 필요합니다.')
        return 0
    if sys.argv[1:]:
        print('지원하지 않는 인자입니다. --help를 확인해 주세요.', file=sys.stderr)
        return 2
    previous = signal.signal(signal.SIGTERM, interrupted)
    try:
        if not sys.stdin.isatty():
            raise SetupError('이 도구는 입력을 숨길 수 있는 대화형 터미널에서 실행해 주세요.')
        setup(sys.stdin.fileno())
        return 0
    except KeyboardInterrupt:
        print('사용자가 취소했습니다. CLI 원문과 토큰은 표시하지 않습니다.', file=sys.stderr)
    except SetupError as error:
        print(str(error), file=sys.stderr)
    except Exception:
        print('설정을 완료하지 못했습니다. 비밀 보호를 위해 상세 CLI 출력은 표시하지 않습니다.', file=sys.stderr)
    finally:
        signal.signal(signal.SIGTERM, previous)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
