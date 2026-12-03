"""Report bounded error fields from Claude Code Action's SDK execution log."""

import json
import os
import re
from html import escape
from pathlib import Path

MAX_RESULT_CHARS = 300
RESULT_SUBTYPES = {
    'success',
    'error_during_execution',
    'error_max_turns',
    'error_max_budget_usd',
    'error_max_structured_output_retries',
}
ANTHROPIC_KEY = re.compile(r'sk-ant-[a-z0-9_-]*', re.IGNORECASE)
SENSITIVE_FIELDS = re.compile(
    r"""\b(?:(?i:(?:proxy-)?authorization|x-[a-z0-9-]+|cookie|set-cookie|headers?|env(?:ironment)?)"""
    r"""|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)["']?\s*[:=]"""
)


def last_result(execution_file: str) -> dict | None:
    try:
        messages = json.loads(Path(execution_file).read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(messages, list):
        return None
    return next((message for message in reversed(messages)
                 if isinstance(message, dict) and message.get('type') == 'result'), None)


def bounded_error_text(result: str) -> str:
    # Subsequent lines can contain request details. Escape the first line for each sink in main.
    line = next(iter(result.splitlines()), '')
    line = ''.join(char if char.isprintable() else ' ' for char in line).strip()
    if SENSITIVE_FIELDS.search(line):
        return ''
    return ANTHROPIC_KEY.sub('[REDACTED]', line)[:MAX_RESULT_CHARS]


def diagnostic(result: dict | None) -> str:
    fields = ['Claude proposal failed']
    if result is None:
        return ' | '.join(fields + ['no readable SDK result'])

    is_error = result.get('is_error')
    subtype = result.get('subtype')
    status = result.get('api_error_status')
    if isinstance(is_error, bool):
        fields.append(f'is_error={json.dumps(is_error)}')
    if isinstance(subtype, str) and subtype in RESULT_SUBTYPES:
        fields.append(f'subtype={subtype}')
    if type(status) is int and 100 <= status <= 599:
        fields.append(f'api_error_status={status}')
    # A successful SDK result can contain model prose even when structured output is missing.
    message = result.get('result')
    if is_error is True and isinstance(message, str):
        text = bounded_error_text(message)
        if text:
            fields.append(f'result={text}')
    return ' | '.join(fields)


def main() -> None:
    message = diagnostic(last_result(os.environ.get('CLAUDE_EXECUTION_FILE', '')))
    print(f"::error::{message.replace('%', '%25')}")
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with Path(summary).open('a', encoding='utf-8') as output:
            output.write(f'### Claude proposal failure\n\n<pre>{escape(message)}</pre>\n')


if __name__ == '__main__':
    main()
