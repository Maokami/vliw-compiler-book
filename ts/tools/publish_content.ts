import { readFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';

interface CorpusSection {
  page: string;
  section: string;
  title: string;
  text: string;
}

interface CorpusData {
  revision: string;
  sections: CorpusSection[];
}

interface PublishPayload {
  source_commit: string;
  sequence: number;
  revision: string;
  pages: string[];
  assets: Record<string, string>;
  notes?: unknown;
}

const token = process.env.BOOK_PUBLISH_TOKEN;
if (!token) throw Error('BOOK_PUBLISH_TOKEN is required');
const assets = JSON.parse(await readFile('build/assets.json', 'utf8')) as Record<string, string>;
const corpus = JSON.parse(await readFile('build/corpus.json', 'utf8')) as CorpusData;
const source_commit = execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
const sequence = Number(execFileSync('git', ['rev-list', '--count', 'HEAD'], { encoding: 'utf8' }).trim());
const origin = process.env.BOOK_ORIGIN;
if (!origin || new URL(origin).protocol !== 'https:' || new URL(origin).origin !== origin) throw Error('Expected HTTPS BOOK_ORIGIN');
const data: PublishPayload = {
  source_commit,
  sequence,
  revision: corpus.revision,
  pages: [...new Set(corpus.sections.map(s => s.page))],
  assets: Object.fromEntries(Object.entries(assets).filter(([path]) => path.startsWith('/course/'))),
};
try {
  data.notes = JSON.parse(await readFile('docs/edition-notes.json', 'utf8'));
} catch (error) {
  if ((error as { code?: string }).code !== 'ENOENT') throw error;
}
const response = await fetch(origin + '/api/content/publish', {
  method: 'POST',
  redirect: 'error',
  headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
});
if (!response.ok) throw Error('Content publication failed: ' + response.status);
const status = (await fetch(origin + '/api/content/status', { cache: 'no-store' }).then(r => r.json())) as {
  source_commit?: string;
  revision?: string;
};
if (status.source_commit !== source_commit || status.revision !== corpus.revision) {
  throw Error('Published revision did not match the requested source');
}
console.log('Published textbook commit ' + source_commit + ', revision ' + corpus.revision);
