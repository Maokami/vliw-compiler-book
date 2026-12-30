import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = String(tagName).toUpperCase();
    this.localName = String(tagName).toLowerCase();
    this.ownerDocument = ownerDocument;
    this.attributes = new Map();
    this.children = [];
    this.parentElement = null;
    this.textContent = '';
    this.className = '';
    this.id = '';
    this.title = '';
    this.type = '';
    this.value = '';
    this.placeholder = '';
    this.href = '';
    this.target = '';
    this.rel = '';
    this.accept = '';
    this.hidden = false;
    this.open = false;
    this.checked = false;
    this.tabIndex = 0;
    this.style = {};
    this.dataset = {};
    this._listeners = new Map();
  }

  setAttribute(name, value) {
    const str = String(value);
    this.attributes.set(name, str);
    if (name === 'id') this.id = str;
    if (name === 'class') this.className = str;
  }

  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  hasAttribute(name) {
    return this.attributes.has(name);
  }

  removeAttribute(name) {
    this.attributes.delete(name);
    if (name === 'id') this.id = '';
    if (name === 'class') this.className = '';
  }

  toggleAttribute(name, force) {
    const shouldHave = force === undefined ? !this.hasAttribute(name) : Boolean(force);
    if (shouldHave) this.attributes.set(name, '');
    else this.attributes.delete(name);
    return shouldHave;
  }

  append(...nodes) {
    for (const node of nodes) {
      if (node && typeof node === 'object') {
        node.parentElement = this;
        this.children.push(node);
      }
    }
  }

  before(node) {
    if (!this.parentElement || !node || typeof node !== 'object') return;
    const idx = this.parentElement.children.indexOf(this);
    node.parentElement = this.parentElement;
    if (idx >= 0) this.parentElement.children.splice(idx, 0, node);
    else this.parentElement.children.push(node);
  }

  after(node) {
    if (!this.parentElement || !node || typeof node !== 'object') return;
    const idx = this.parentElement.children.indexOf(this);
    node.parentElement = this.parentElement;
    if (idx >= 0) this.parentElement.children.splice(idx + 1, 0, node);
    else this.parentElement.children.push(node);
  }

  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }

  remove() {
    if (!this.parentElement) return;
    this.parentElement.children = this.parentElement.children.filter(c => c !== this);
    this.parentElement = null;
  }

  contains(other) {
    for (let cur = other; cur; cur = cur.parentElement) {
      if (cur === this) return true;
    }
    return false;
  }

  addEventListener(type, fn) {
    const list = this._listeners.get(type) || [];
    list.push(fn);
    this._listeners.set(type, list);
  }

  dispatchEvent(event) {
    const list = this._listeners.get(event.type) || [];
    for (const fn of list) fn.call(this, event);
    return true;
  }

  click() {
    this.dispatchEvent({ type: 'click', target: this, preventDefault() {} });
  }

  matchesSelector(sel) {
    const trimmed = sel.trim();
    if (trimmed === 'main') return this.localName === 'main';
    if (trimmed === 'h1') return this.localName === 'h1';
    if (trimmed === 'article.book') return this.localName === 'article' && this.className.split(/\s+/).includes('book');
    if (trimmed.startsWith('.')) {
      const cls = trimmed.slice(1);
      return this.className.split(/\s+/).includes(cls);
    }
    return false;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  querySelectorAll(selector) {
    const results = [];
    const parts = selector.split(',').map(s => s.trim()).filter(Boolean);
    const visit = (node) => {
      for (const child of node.children) {
        if (parts.some(p => child.matchesSelector(p))) results.push(child);
        visit(child);
      }
    };
    visit(this);
    return results;
  }

  get classList() {
    return {
      contains: (cls) => this.className.split(/\s+/).filter(Boolean).includes(cls),
      add: (cls) => {
        const set = new Set(this.className.split(/\s+/).filter(Boolean));
        set.add(cls);
        this.className = [...set].join(' ');
      },
      remove: (cls) => {
        this.className = this.className.split(/\s+/).filter(c => c && c !== cls).join(' ');
      },
    };
  }
}

async function bootUiNext({ initialStorage = {}, systemDark = false, forcedColors = false } = {}) {
  const code = await readFile(new URL('../tools/pages/ui-next.js', import.meta.url), 'utf8');
  const store = new Map(Object.entries(initialStorage));
  const localStorage = {
    getItem(k) { return store.has(k) ? store.get(k) : null; },
    setItem(k, v) { store.set(k, String(v)); },
    removeItem(k) { store.delete(k); },
  };

  const docListeners = new Map();
  const winListeners = new Map();
  const document = {
    readyState: 'complete',
    baseURI: 'https://maokami.github.io/vliw-compiler-book/course/index.html',
    activeElement: null,
    createElement(tag) { return new FakeElement(tag, document); },
    addEventListener(type, fn) {
      const list = docListeners.get(type) || [];
      list.push(fn);
      docListeners.set(type, list);
    },
    dispatchEvent(event) {
      for (const fn of docListeners.get(event.type) || []) fn(event);
      return true;
    },
    querySelector(sel) { return document.documentElement.querySelector(sel); },
    querySelectorAll(sel) { return document.documentElement.querySelectorAll(sel); },
  };

  const html = new FakeElement('html', document);
  const body = new FakeElement('body', document);
  const main = new FakeElement('main', document);
  const article = new FakeElement('article', document);
  article.className = 'content book';
  const h1 = new FakeElement('h1', document);
  h1.textContent = 'VLIW 컴파일러 교재';
  article.append(h1);
  main.append(article);
  body.append(main);
  html.append(body);
  document.documentElement = html;
  document.body = body;
  document.activeElement = body;

  const mediaQueries = new Map();
  function matchMedia(query) {
    if (!mediaQueries.has(query)) {
      const listeners = [];
      const mql = {
        media: query,
        matches: query.includes('prefers-color-scheme: dark')
          ? Boolean(systemDark)
          : query.includes('forced-colors: active')
            ? Boolean(forcedColors)
            : false,
        addEventListener(_type, fn) { listeners.push(fn); },
        _trigger(nextMatches) {
          mql.matches = nextMatches;
          for (const fn of listeners) fn({ matches: nextMatches });
        },
      };
      mediaQueries.set(query, mql);
    }
    return mediaQueries.get(query);
  }

  class FakeMutationObserver {
    constructor(cb) { this.cb = cb; }
    observe() {}
    disconnect() {}
  }

  const location = {
    href: 'https://maokami.github.io/vliw-compiler-book/course/index.html',
    pathname: '/vliw-compiler-book/course/index.html',
    hash: '',
  };

  const windowObj = {
    document,
    location,
    localStorage,
    matchMedia,
    MutationObserver: FakeMutationObserver,
    CustomEvent: globalThis.CustomEvent || class CustomEvent {
      constructor(type, init = {}) { this.type = type; this.detail = init.detail; }
    },
    Event: globalThis.Event || class Event {
      constructor(type) { this.type = type; }
    },
    URL,
    innerHeight: 900,
    innerWidth: 1280,
    addEventListener(type, fn) {
      const list = winListeners.get(type) || [];
      list.push(fn);
      winListeners.set(type, list);
    },
    dispatchEvent(event) {
      for (const fn of winListeners.get(event.type) || []) fn(event);
      return true;
    },
    requestAnimationFrame(fn) { fn(); return 1; },
    getSelection() { return { isCollapsed: true }; },
    print() {},
  };
  windowObj.window = windowObj;
  windowObj.globalThis = windowObj;

  vm.runInNewContext(code, {
    ...windowObj,
    window: windowObj,
    document,
    location,
    localStorage,
    matchMedia,
    MutationObserver: FakeMutationObserver,
    URL,
    setTimeout,
    clearTimeout,
    console,
  });

  const toggleBtn = article.querySelector('.reader-theme');
  return { html, article, toggleBtn, localStorage, store };
}

test('legacy vliw-theme=dark on light OS migrates to dark instead of clobbering to system', async () => {
  const { html, toggleBtn, localStorage } = await bootUiNext({
    initialStorage: { 'vliw-theme': 'dark' },
    systemDark: false,
  });

  assert.ok(toggleBtn, 'theme toggle button should mount');
  assert.equal(localStorage.getItem('vliw-reader:theme'), '"dark"');
  assert.equal(localStorage.getItem('vliw-theme'), 'dark');
  assert.equal(html.getAttribute('data-theme'), 'dark');
  assert.equal(html.hasAttribute('data-textbook-dark'), true);
  assert.equal(toggleBtn.textContent, '테마 · 다크');
});

test('legacy vliw-theme=light on dark OS migrates to light instead of system', async () => {
  const { html, toggleBtn, localStorage } = await bootUiNext({
    initialStorage: { 'vliw-theme': 'light' },
    systemDark: true,
  });

  assert.equal(localStorage.getItem('vliw-reader:theme'), '"light"');
  assert.equal(localStorage.getItem('vliw-theme'), 'light');
  assert.equal(html.getAttribute('data-theme'), 'light');
  assert.equal(html.hasAttribute('data-textbook-dark'), false);
  assert.equal(toggleBtn.textContent, '테마 · 라이트');
});

test('explicit vliw-reader:theme=system overrides stale vliw-theme and fresh storage defaults to system', async () => {
  const explicitSystem = await bootUiNext({
    initialStorage: { 'vliw-reader:theme': '"system"', 'vliw-theme': 'dark' },
    systemDark: false,
  });
  assert.equal(explicitSystem.localStorage.getItem('vliw-theme'), null);
  assert.equal(explicitSystem.html.getAttribute('data-theme'), null);
  assert.equal(explicitSystem.html.hasAttribute('data-textbook-dark'), false);
  assert.equal(explicitSystem.toggleBtn.textContent, '테마 · 시스템');

  const fresh = await bootUiNext({ initialStorage: {}, systemDark: true });
  assert.equal(fresh.localStorage.getItem('vliw-reader:theme'), null);
  assert.equal(fresh.html.getAttribute('data-theme'), null);
  assert.equal(fresh.html.hasAttribute('data-textbook-dark'), true);
  assert.equal(fresh.toggleBtn.textContent, '테마 · 시스템');
});
