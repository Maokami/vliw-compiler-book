import table from "../docs/page-aliases.json" with { type: "json" };
export const PAGE_ALIASES = table.aliases;
function linked(page, aliases) {
  const names = [page];
  for (let i = 0; i < names.length; i++) {
    for (const { from, to } of aliases) {
      if (from === names[i] && !names.includes(to)) names.push(to);
      if (to === names[i] && !names.includes(from)) names.push(from);
    }
  }
  return names;
}
export async function movedPage(page, pages, db, aliases = PAGE_ALIASES) {
  if (!page || pages.includes(page)) return null;
  const live = linked(page, aliases).filter((name) => pages.includes(name));
  if (live.length !== 1) return null;
  if (aliases.some((a) => a.from === page)) return live[0];
  return db && await db.prepare("SELECT 1 FROM content_page_versions WHERE page=? LIMIT 1").bind(page).first() ? live[0] : null;
}
export async function pageNames(page, pages, db, aliases = PAGE_ALIASES) {
  const current = pages.includes(page) ? page : await movedPage(page, pages, db, aliases);
  if (!current) return [page];
  return [page, ...linked(current, aliases).filter((name) => name !== page && (name === current || !pages.includes(name)))];
}
