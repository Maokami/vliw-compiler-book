import { build } from 'esbuild';
import { mkdir, writeFile, readFile, cp, rm } from 'node:fs/promises';

await rm('dist', { recursive: true, force: true });
await mkdir('dist/server', { recursive: true });
await mkdir('dist/.openai', { recursive: true });
await build({ entryPoints: ['app/client.js'], bundle: true, format: 'esm', outfile: 'build/client.js', minify: true });
const assets = JSON.parse(await readFile('build/assets.json', 'utf8')) as Record<string, string>;
assets['/collab/client.js'] = await readFile('build/client.js', 'utf8');
assets['/collab/collab.css'] = await readFile('app/collab.css', 'utf8');
await writeFile('build/assets.json', JSON.stringify(assets));
await build({ entryPoints: ['app/worker.js'], bundle: true, format: 'esm', platform: 'browser', target: 'es2022', outfile: 'dist/server/index.js', minify: true });
await cp('.openai/hosting.json', 'dist/.openai/hosting.json');
await cp('drizzle', 'dist/.openai/drizzle', { recursive: true });
console.log('Built Worker with embedded textbook and collaboration client.');
