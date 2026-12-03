"""Print GitHub SSH host keys for the Pages publisher's known_hosts file."""

import json
import os
import re
import subprocess
import sys
import time

META_URL = 'https://api.github.com/meta'
MAX_ATTEMPTS = 3
SSH_KEY = re.compile(r'[A-Za-z0-9@._+-]+ [A-Za-z0-9+/]+={0,2}')
RATE_REMAINING = re.compile(
    rb'^x-ratelimit-remaining:[ \t]*([0-9]+)[ \t]*\r?$', re.IGNORECASE | re.MULTILINE,
)


def github_meta(token: str) -> subprocess.CompletedProcess[bytes]:
    # Keep the token out of curl's arguments and ignore runner curl config.
    return subprocess.run(
        ['curl', '--disable', '--silent', '--connect-timeout', '5', '--max-time', '10',
         '--header', '@-', '--dump-header', '/dev/stderr',
         '--write-out', '%{stderr}\n%{http_code}', META_URL],
        input=f'Authorization: Bearer {token}\n'.encode(),
        capture_output=True, check=False,
    )


def ssh_keys(body: bytes) -> list[str] | None:
    try:
        metadata = json.loads(body)
    except (UnicodeError, ValueError):
        return None
    keys = metadata.get('ssh_keys') if isinstance(metadata, dict) else None
    if isinstance(keys, list) and keys and all(isinstance(key, str) and SSH_KEY.fullmatch(key) for key in keys):
        return keys
    return None


def main() -> int:
    token = os.environ.get('GITHUB_TOKEN')
    if not token:
        print(f'GET {META_URL} skipped (unauthenticated): GITHUB_TOKEN is missing', file=sys.stderr)
        return 1

    for attempt in range(1, MAX_ATTEMPTS + 1):
        response = github_meta(token)
        headers, _, status = response.stderr.rpartition(b'\n')
        http = int(status) if re.fullmatch(rb'[0-9]{3}', status) else 0
        remaining = RATE_REMAINING.findall(headers)
        rate = f', x-ratelimit-remaining={remaining[-1].decode()}' if remaining else ''
        context = f'GET {META_URL} (authenticated): HTTP {http:03d}, curl exit {response.returncode}{rate}'
        if response.returncode == 0 and http == 200:
            keys = ssh_keys(response.stdout)
            if keys is None:
                print(f'{context}: invalid ssh_keys', file=sys.stderr)
                return 1
            for key in keys:
                print(f'github.com {key}')
            return 0

        print(f'{context} (attempt {attempt}/{MAX_ATTEMPTS})', end=': ', file=sys.stderr)
        retryable = response.returncode != 0 or http in (403, 429) or 500 <= http <= 599
        if not retryable or attempt == MAX_ATTEMPTS:
            print('giving up', file=sys.stderr)
            break
        print(f'retrying in {attempt}s', file=sys.stderr)
        time.sleep(attempt)
    return 1


if __name__ == '__main__':
    sys.exit(main())
