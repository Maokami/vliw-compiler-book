"""Fill <pre class="src" data-src="vliw_lab/schedule.py#list_schedule"> blocks with real toy source.

Run from the vliw-lab root:  python3 course/tools/embed_code.py

The block's content is replaced by the source of the named definition: a
top-level function or class, or 'Class.method'. Without '#name' the whole file
is embedded. The source is tokenized with the standard library and written as
highlighted, line-numbered HTML, so what the book shows is the file on disk:

    <pre class="src" data-src="..." data-label="vliw_lab/schedule.py · 64–90행">
    <code style="counter-reset:cl 63"><span class="cl">...</span>

Each block is followed by a generated <p class="src-more"> link to the full
file in the source appendix (apD-code.html, built by build_code_appendix.py).
Idempotent; reports what changed.
"""
import ast
import html
import io
import keyword
import os
import re
import sys
import tokenize

COURSE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.join(os.path.dirname(COURSE), 'public')
APPENDIX = "apD-code.html"
BLOCK = re.compile(
    r'<pre class="src" data-src="([^"#]+)(?:#([\w.]+))?"[^>]*>.*?</pre>'
    r'(?:\s*<p class="src-more">.*?</p>)?', re.S)


def read(path):
    with open(os.path.join(PROJECT, path), encoding="utf-8") as f:
        return f.read()


def definitions(text):
    """{qualified name: (first line, last line)} for defs, classes and methods."""
    found = {}

    def visit(body, prefix):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                first = min([d.lineno for d in node.decorator_list] + [node.lineno])
                found[prefix + node.name] = (first, node.end_lineno)
                if isinstance(node, ast.ClassDef):
                    visit(node.body, prefix + node.name + ".")

    visit(ast.parse(text).body, "")
    return found


def line_range(path, name):
    text = read(path)
    if not name:
        return 1, len(text.splitlines())
    try:
        return definitions(text)[name]
    except KeyError:
        raise SystemExit(f"{path}: no function, class or method {name!r}")


def token_classes(text):
    """Yield (row, start column, end column, css class) for every colored token."""
    after_def = False
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        kind = tokenize.tok_name[tok.type]
        css = None
        if kind == "COMMENT":
            css = "tk-com"
        elif kind == "STRING" or kind.startswith("FSTRING"):
            css = "tk-str"
        elif kind == "NUMBER":
            css = "tk-num"
        elif kind == "NAME":
            if after_def:
                css = "tk-def"
            elif keyword.iskeyword(tok.string):
                css = "tk-kw"
        elif kind == "OP" and tok.string == "@" and not tok.line[:tok.start[1]].strip():
            css = "tk-kw"
        if kind not in ("NL", "NEWLINE", "INDENT", "DEDENT", "COMMENT"):
            after_def = kind == "NAME" and tok.string in ("def", "class")
        if css is None:
            continue
        (row, col), (end_row, end_col) = tok.start, tok.end
        while row < end_row:        # a multi-line string colors each of its lines
            yield row, col, None, css
            row, col = row + 1, 0
        yield row, col, end_col, css


def highlight(text, first, last, anchors=None):
    """HTML for lines first..last of text; anchors maps a line number to an id."""
    lines = text.splitlines()
    spans = {}
    for row, col, end, css in token_classes(text):
        spans.setdefault(row, []).append((col, end, css))
    out = []
    for number in range(first, last + 1):
        line, pos, parts = lines[number - 1], 0, []
        for col, end, css in sorted(spans.get(number, []), key=lambda s: s[0]):
            end = len(line) if end is None else end
            parts.append(html.escape(line[pos:col], quote=False))
            parts.append(f'<span class="{css}">{html.escape(line[col:end], quote=False)}</span>')
            pos = end
        parts.append(html.escape(line[pos:], quote=False))
        anchor = f' id="{anchors[number]}"' if anchors and number in anchors else ""
        out.append(f'<span class="cl"{anchor}>{"".join(parts)}</span>')
    return "\n".join(out)


def anchor_id(path, name=None):
    module = os.path.splitext(os.path.basename(path))[0].strip("_")
    return "src-" + module + ("-" + name if name else "")


def code_block(path, name, link=True):
    first, last = line_range(path, name)
    label = f"{path} · {first}–{last}행"
    data_src = path + ("#" + name if name else "")
    block = (f'<pre class="src" data-src="{data_src}" data-label="{label}">'
             f'<code style="counter-reset:cl {first - 1}">{highlight(read(path), first, last)}</code></pre>')
    if link:
        block += (f'<p class="src-more"><a href="{APPENDIX}#{anchor_id(path, name)}">'
                  f'부록 D에서 {os.path.basename(path)} 전체 보기</a></p>')
    return block


def main():
    changed = 0
    for fn in sorted(os.listdir(COURSE)):
        if not fn.endswith(".html") or fn == APPENDIX:
            continue
        p = os.path.join(COURSE, fn)
        with open(p, encoding="utf-8") as f:
            s = f.read()
        new = BLOCK.sub(lambda m: code_block(m.group(1), m.group(2)), s)
        if new != s:
            with open(p, "w", encoding="utf-8") as f:
                f.write(new)
            changed += 1
            print("embedded:", fn, len(BLOCK.findall(new)), "block(s)")
    print(f"done, {changed} file(s) changed")


if __name__ == "__main__":
    sys.exit(main())
