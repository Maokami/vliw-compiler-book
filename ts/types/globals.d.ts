// Pure global ambient declarations (no top-level export/import so TypeScript treats this as a global script).

declare namespace NodeJS {
  interface ProcessEnv {
    [key: string]: string | undefined;
  }
  interface ReadableStream {
    on(event: 'data', listener: (chunk: string | Uint8Array) => void): this;
    on(event: 'end', listener: () => void): this;
  }
  interface Process {
    env: ProcessEnv;
    argv: string[];
    stdin: ReadableStream;
    stdout: { write(text: string): boolean };
    stderr: { write(text: string): boolean };
    cwd(): string;
    exit(code?: number): never;
    on(event: string, listener: (...args: unknown[]) => void): this;
  }
}

declare const process: NodeJS.Process;

declare module 'node:fs' {
  export function readFileSync(path: string, encoding: 'utf8' | 'utf-8'): string;
  export function readFileSync(path: string): Uint8Array;
  export function writeFileSync(path: string, data: string | Uint8Array, encoding?: 'utf8' | 'utf-8'): void;
  export function existsSync(path: string): boolean;
  export function mkdirSync(path: string, options?: { recursive?: boolean }): void;
}

declare module 'node:fs/promises' {
  export function readFile(path: string | URL, encoding: 'utf8' | 'utf-8'): Promise<string>;
  export function readFile(path: string | URL): Promise<Uint8Array>;
  export function writeFile(path: string | URL, data: string | Uint8Array, encoding?: 'utf8' | 'utf-8'): Promise<void>;
  export function mkdir(path: string | URL, options?: { recursive?: boolean }): Promise<string | undefined>;
  export function rm(path: string | URL, options?: { recursive?: boolean; force?: boolean }): Promise<void>;
  export function cp(src: string | URL, dest: string | URL, options?: { recursive?: boolean }): Promise<void>;
}

declare module 'node:path' {
  export const sep: string;
  export function join(...paths: string[]): string;
  export function resolve(...paths: string[]): string;
  export function dirname(p: string): string;
  export function basename(p: string, ext?: string): string;
  export function extname(p: string): string;
  export function relative(from: string, to: string): string;
  const pathDefault: {
    sep: string;
    join: typeof join;
    resolve: typeof resolve;
    dirname: typeof dirname;
    basename: typeof basename;
    extname: typeof extname;
    relative: typeof relative;
  };
  export default pathDefault;
}

declare module 'node:url' {
  export function fileURLToPath(url: string | URL): string;
  export function pathToFileURL(path: string): URL;
}

declare module 'node:child_process' {
  export function execFileSync(
    file: string,
    args?: readonly string[],
    options?: { encoding: 'utf8' | 'utf-8'; cwd?: string; env?: NodeJS.ProcessEnv; stdio?: unknown }
  ): string;
  export function execFileSync(
    file: string,
    args?: readonly string[],
    options?: { cwd?: string; env?: NodeJS.ProcessEnv; stdio?: unknown }
  ): Uint8Array;
}

declare module 'node:assert/strict' {
  function assert(value: unknown, message?: string | Error): asserts value;
  namespace assert {
    function ok(value: unknown, message?: string | Error): asserts value;
    function equal<T>(actual: unknown, expected: T, message?: string | Error): asserts actual is T;
    function deepEqual<T>(actual: unknown, expected: T, message?: string | Error): asserts actual is T;
    function match(string: string, regexp: RegExp, message?: string | Error): void;
  }
  export default assert;
}

declare module 'esbuild' {
  export interface BuildOptions {
    entryPoints: string[];
    bundle?: boolean;
    format?: 'iife' | 'cjs' | 'esm';
    platform?: 'browser' | 'node' | 'neutral';
    target?: string | string[];
    outfile?: string;
    minify?: boolean;
    charset?: 'ascii' | 'utf8';
  }
  export interface TransformOptions {
    loader?: 'ts' | 'js' | 'tsx' | 'jsx' | 'json';
    format?: 'iife' | 'cjs' | 'esm';
    target?: string | string[];
    supported?: Record<string, boolean>;
    charset?: 'ascii' | 'utf8';
    minify?: boolean;
    keepNames?: boolean;
    legalComments?: 'none' | 'inline' | 'eof' | 'linked' | 'external';
  }
  export interface TransformResult {
    code: string;
    map: string;
    warnings: unknown[];
  }
  export function build(options: BuildOptions): Promise<unknown>;
  export function transform(input: string, options?: TransformOptions): Promise<TransformResult>;
}

declare module 'miniflare' {
  export interface MiniflareOptions {
    modules?: boolean;
    scriptPath?: string;
    compatibilityDate?: string;
    d1Databases?: string[];
    d1Persist?: string;
    port?: number;
    bindings?: Record<string, unknown>;
  }
  export class Miniflare {
    constructor(options: MiniflareOptions);
    ready: Promise<URL>;
    getD1Database(bindingName: string): Promise<import('./ambient.d.ts').D1Database>;
    dispose(): Promise<void>;
  }
}

declare module 'playwright' {
  export interface PlaywrightResponse {
    status(): number;
  }
  export interface PlaywrightLocator {
    waitFor(options?: { state?: string }): Promise<void>;
  }
  export interface PlaywrightPage {
    on(event: 'pageerror', listener: (error: Error) => void): void;
    goto(url: string, options?: { waitUntil?: 'load' | 'domcontentloaded' | 'networkidle' }): Promise<PlaywrightResponse | null>;
    locator(selector: string): PlaywrightLocator;
    evaluate<R>(fn: () => R | Promise<R>): Promise<R>;
    screenshot(options: { path: string; fullPage?: boolean }): Promise<Uint8Array>;
    viewportSize(): { width: number; height: number } | null;
    close(): Promise<void>;
  }
  export interface PlaywrightBrowserContext {
    newPage(): Promise<PlaywrightPage>;
    close(): Promise<void>;
  }
  export interface PlaywrightBrowser {
    newContext(options?: {
      viewport?: { width: number; height: number };
      isMobile?: boolean;
      hasTouch?: boolean;
    }): Promise<PlaywrightBrowserContext>;
    close(): Promise<void>;
  }
  export const chromium: {
    launch(options?: { headless?: boolean; channel?: string }): Promise<PlaywrightBrowser>;
  };
}

interface TurnstileOptions {
  sitekey: string;
  action?: string;
  language?: string;
  size?: 'normal' | 'compact' | 'flexible';
  callback?: (token: string) => void;
  'expired-callback'?: () => void;
  'error-callback'?: () => void;
}

interface TurnstileApi {
  render(container: HTMLElement, options: TurnstileOptions): string;
  reset(widgetId: string): void;
  remove(widgetId: string): void;
}

interface VLBibEntry {
  type: string;
  authors?: string;
  title: string;
  venue?: string;
  year?: number;
  url?: string;
  doi?: string;
  note?: string;
  checked?: string;
}

type VLChapterTuple = [string, string, string];

interface VLChapterGroup {
  part: string;
  items: VLChapterTuple[];
  collapsed?: boolean;
}

type VLChild = Node | string | number | boolean | null | undefined | VLChild[];

interface VLNamespace {
  CHAPTERS: VLChapterGroup[];
  REFS?: Record<string, VLBibEntry>;
  CITE_INDEX?: Record<string, [string, string, string][]>;
  register(name: string, mount: (el: HTMLElement, opts: Record<string, unknown>) => void): void;
  h(tag: string, attrs?: Record<string, unknown> | null, ...children: VLChild[]): Element & HTMLElement & SVGElement;
  opts(el: HTMLElement): Record<string, unknown>;
  color(name: string): string;
  mountAll(root?: ParentNode): void;
  initArtifactPage?: () => void;
  initReservationDemo?: () => void;
  _artifactScroll?: () => void;
}

interface ReaderAnnotationsCommand {
  title: string;
  href?: string;
  open?: () => void;
}

interface ReaderAnnotationsApi {
  mount(tools: HTMLElement, lane: HTMLElement | null): void;
  note(block: HTMLElement): void;
  commands(query: string): ReaderAnnotationsCommand[];
}

interface Window {
  VL: VLNamespace;
  VLCore?: Record<string, any>;
  VLAccel?: Record<string, any>;
  VL_ARTIFACT_PAGE?: string;
  turnstile?: TurnstileApi;
  readerAnnotations?: ReaderAnnotationsApi;
}

declare class Highlight {
  constructor(...ranges: AbstractRange[]);
}

interface HighlightRegistry {
  set(name: string, highlight: Highlight): this;
  delete(name: string): boolean;
  clear(): void;
}

declare namespace CSS {
  const highlights: HighlightRegistry | undefined;
}
