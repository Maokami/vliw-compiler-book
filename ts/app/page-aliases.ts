import table from '../../docs/page-aliases.json' with { type: 'json' };
import type { D1Database } from '../types/ambient.d.ts';

export interface PageAlias {
  from: string;
  to: string;
}

// Renamed chapter files keep their notes, published history and links. D1 rows
// are never rewritten: each keeps the file name of the edition it belongs to,
// and reads join the names linked here. The table may ship before the renamed
// files; it changes nothing until an edition publishes the new name.
export const PAGE_ALIASES: PageAlias[] = table.aliases;

function linked(page: string, aliases: PageAlias[]): string[] {
  const names = [page];
  for (let i = 0; i < names.length; i++) {
    for (const { from, to } of aliases) {
      if (from === names[i] && !names.includes(to)) names.push(to);
      if (to === names[i] && !names.includes(from)) names.push(from);
    }
  }
  return names;
}

// The live chapter that replaced `page`, or null while `page` is itself live.
// A name known only as a rename target (seen after a revert) counts as moved
// only if an edition published it, so the table alone never adds a redirect.
export async function movedPage(
  page: string | null | undefined,
  pages: string[],
  db: D1Database | null | undefined,
  aliases: PageAlias[] = PAGE_ALIASES
): Promise<string | null> {
  if (!page || pages.includes(page)) return null;
  const live = linked(page, aliases).filter(name => pages.includes(name));
  if (live.length !== 1) return null;
  if (aliases.some(a => a.from === page)) return live[0];
  return db && (await db.prepare('SELECT 1 FROM content_page_versions WHERE page=? LIMIT 1').bind(page).first()) ? live[0] : null;
}

// Stored page names whose notes and history belong to `page`, `page` first:
// the live chapter it is or moved to, and that chapter's names that are not
// live. Two names that are both live chapters are separate pages.
export async function pageNames(
  page: string,
  pages: string[],
  db: D1Database | null | undefined,
  aliases: PageAlias[] = PAGE_ALIASES
): Promise<string[]> {
  const current = pages.includes(page) ? page : await movedPage(page, pages, db, aliases);
  if (!current) return [page];
  return [page, ...linked(current, aliases).filter(name => name !== page && (name === current || !pages.includes(name)))];
}
