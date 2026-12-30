// Chapter list for Node tools: the CHAPTERS literal in assets/course.js, read as data.
// Same reader and rules as chapters.py; tests/chapters.test.mjs checks both against
// the value the browser sees. course.js stays the only place the list is written.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export interface ChapterGroup {
  part: string;
  items: [string, string, string][];
  collapsed?: boolean;
}

export interface ChapterQueryOptions {
  archived?: boolean;
  source?: string;
}

export const SOURCE: string = fileURLToPath(new URL('../assets/course.js', import.meta.url));
export const CHAPTER = /^ch\d{2}-[a-z]+\.html$/;
const PAGE = /^[A-Za-z0-9][\w-]*\.html$/;
const TOKEN = /\s+|"(?:[^"\\\n]|\\.)*"|[[\]{},:]|true\b|false\b|(?<key>[A-Za-z_$][\w$]*)(?=\s*:)/y;

export function groups(source: string = SOURCE): ChapterGroup[] {
  const text = readFileSync(source, 'utf8');
  const start = /\bvar CHAPTERS\s*=\s*/.exec(text);
  if (!start || text[start.index + start[0].length] !== '[') throw new Error('CHAPTERS array not found in ' + source);
  const out: string[] = [];
  let depth = 0;
  TOKEN.lastIndex = start.index + start[0].length;
  do {
    const at = TOKEN.lastIndex, token = TOKEN.exec(text);
    if (!token) throw new Error('unexpected text in CHAPTERS at offset ' + at);
    depth += Number(['[', '{'].includes(token[0])) - Number([']', '}'].includes(token[0]));
    out.push(token.groups?.key ? JSON.stringify(token[0]) : token[0]);
  } while (depth > 0);
  const value: unknown = JSON.parse(out.join(''));
  if (!Array.isArray(value)) throw new Error('CHAPTERS must be an array');
  const files: string[] = [];
  for (const group of value) {
    if (!(group && typeof group === 'object' && Object.keys(group).every(k => ['part', 'items', 'collapsed'].includes(k))
      && typeof (group as Record<string, unknown>).part === 'string'
      && Array.isArray((group as Record<string, unknown>).items)
      && typeof ((group as Record<string, unknown>).collapsed ?? false) === 'boolean'))
      throw new Error('malformed CHAPTERS group ' + JSON.stringify(group));
    for (const item of (group as ChapterGroup).items) {
      if (!(Array.isArray(item) && item.length === 3 && item.every(x => typeof x === 'string') && PAGE.test(item[0])))
        throw new Error('malformed CHAPTERS item ' + JSON.stringify(item));
      files.push(item[0]);
    }
  }
  if (new Set(files).size !== files.length) throw new Error('duplicate page in CHAPTERS');
  return value as ChapterGroup[];
}

/** [file, label, title] of the current edition, or of the collapsed previous edition. */
export const items = ({ archived = false, source }: ChapterQueryOptions = {}): [string, string, string][] =>
  groups(source).filter(group => (group.collapsed ?? false) === archived).flatMap(group => group.items);
export const pages = (options?: ChapterQueryOptions): string[] => items(options).map(item => item[0]);
/** Numbered chapter files (chNN-name.html) of the current edition, in order. */
export const chapters = (options?: ChapterQueryOptions): string[] => pages(options).filter(name => CHAPTER.test(name));
