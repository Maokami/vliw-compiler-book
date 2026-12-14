"""Bundle the current textbook as one self-contained, chapter-routed Artifact."""
from pathlib import Path
from html.parser import HTMLParser
import re,json,hashlib,importlib.util
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'course'
OUT=ROOT/'build/artifact'
OUT.mkdir(parents=True,exist_ok=True)
SNAPSHOT=OUT/'snapshot'
SNAPSHOT.mkdir(exist_ok=True)
(SNAPSHOT/'assets').mkdir(exist_ok=True)
PUBLIC='https://maokami.github.io/vliw-compiler-book/course/'
# Current-edition pages come from the sidebar list (course/tools/chapters.py). The reference
# pages keep their earlier export order so that an unchanged book exports byte-identically.
sp=importlib.util.spec_from_file_location('chapters',SOURCE/'tools/chapters.py');chapters=importlib.util.module_from_spec(sp);sp.loader.exec_module(chapters)
REFERENCE=['glossary.html','references.html','cheatsheet.html']
PAGES=[name for name in chapters.pages() if name not in REFERENCE]+REFERENCE
assert sorted(PAGES)==sorted(chapters.pages()),PAGES
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr','path','rect','line','circle','polyline','polygon','use','stop'}
class PublicPage(HTMLParser):
 def __init__(self,text):
  super().__init__();self.text=text;self.stack=[];self.links=[];self.offsets=[0]
  for m in re.finditer('\n',text):self.offsets.append(m.end())
 def pos(self):
  row,col=self.getpos();return self.offsets[row-1]+col
 def handle_starttag(self,tag,attrs):
  a=dict(attrs);n={'tag':tag,'a':a,'start':self.pos(),'end':self.pos()+len(self.get_starttag_text()),'parent':self.stack[-1] if self.stack else None}
  if tag=='a' and a.get('href','').startswith('carmen.html'):self.links.append(n)
  if tag not in VOID:self.stack.append(n)
 def handle_startendtag(self,tag,attrs):
  self.handle_starttag(tag,attrs)
  if tag not in VOID:self.stack.pop()
 def handle_endtag(self,tag):
  for i in range(len(self.stack)-1,-1,-1):
   if self.stack[i]['tag']==tag:
    self.stack[i]['end']=self.text.index('>',self.pos())+1;del self.stack[i:];return
 def sanitized(self):
  self.feed(self.text);cuts=[]
  for n in self.links:
   while n:
    if n['tag']=='li' or (n['tag']=='div' and any(c in n['a'].get('class','').split() for c in ['aside','callout'])):
     cuts.append((n['start'],n['end']));break
    n=n['parent']
   else:raise ValueError('Internal link without a removable block')
  s=self.text
  for a,b in sorted(set(cuts),reverse=True):s=s[:a]+s[b:]
  return s.replace('/Users/jaeho/projects/vliw-lab','vliw-lab')
inputs={};snapshots={}
def original(path):
 raw=path.read_bytes();inputs[str(path.relative_to(ROOT))]=hashlib.sha256(raw).hexdigest();return raw.decode()
for name in PAGES:
 s=PublicPage(original(SOURCE/name)).sanitized();snapshots[name]=s;(SNAPSHOT/name).write_text(s)
styles=['course.css','w-core.css','w-accel.css']
scripts=['refs.js','cite-index.js','course.js','engine-core.js','engine-accel.js','w-core.js','w-accel.js']
# Include per-chapter scripts in their original first-seen order as well.
for text in snapshots.values():
 for src in re.findall(r'<script src="([^"]+)"',text):
  assert src.startswith('assets/') and '/' not in src[len('assets/'):],src
  name=src[len('assets/'):]
  if name not in scripts:scripts.append(name)
assets={}
for name in styles+scripts:
 s=original(SOURCE/'assets'/name)
 if name=='course.js':s='\n'.join(x for x in s.splitlines() if 'carmen.html' not in x)+'\n'
 if name=='course.css':s='\n'.join(x for x in s.splitlines() if '.callout.carmen' not in x)+'\n'
 assets[name]=s;(SNAPSHOT/'assets'/name).write_text(s)
sp=importlib.util.spec_from_file_location('cite_index',SOURCE/'tools/build_index.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);m.COURSE=str(SNAPSHOT);m.main();assets['cite-index.js']=(SNAPSHOT/'assets/cite-index.js').read_text()
# Adapt only the copied navigation runtime. Canonical source stays untouched.
js=assets['course.js']
js,n=re.subn(r'  function currentFile\(\) \{.*?\n  \}', '  function currentFile() { return window.VL_ARTIFACT_PAGE || "index.html"; }',js,count=1,flags=re.S);assert n==1
js=js.replace('이전 판 (참고용)','이전 판 (공개 사이트)')
js=js.replace('  function scrollSpy() {','  function scrollSpy() {\n    if (VL._artifactScroll) window.removeEventListener("scroll", VL._artifactScroll);',1)
old='    window.addEventListener("scroll", function () { if (!pending) { pending = true; requestAnimationFrame(update); } }, { passive: true });'
assert old in js
js=js.replace(old,'    VL._artifactScroll = function () { if (!pending) { pending = true; requestAnimationFrame(update); } };\n    window.addEventListener("scroll", VL._artifactScroll, { passive: true });',1)
old='    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { hidePop(); closeNav(); } });'
assert old in js;js=js.replace(old,'',1)
old='  document.addEventListener("DOMContentLoaded", function () {'
assert js.count(old)==1;js=js.replace(old,'  VL.initArtifactPage = function () {',1)
old='  });\n})();\n';assert js.endswith(old)
js=js[:-len(old)]+'''  };
  document.addEventListener("DOMContentLoaded", VL.initArtifactPage);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") { hidePop(); closeNav(); } });
})();
'''
js=js.replace('    VL.mountAll();','    VL.mountAll();\n    if (VL.initReservationDemo) VL.initReservationDemo();',1)
assets['course.js']=js
if 'w-reservation.js' in assets:
 s=assets['w-reservation.js']
 s=s.replace('document.querySelectorAll("[data-reservation-demo]").forEach(mount);','document.querySelectorAll("[data-reservation-demo]").forEach(function (el) {\n      if (el.dataset.reservationMounted) return;\n      el.dataset.reservationMounted = "true";\n      mount(el);\n    });',1)
 s=s.replace('  if (document.readyState', '  window.VL.initReservationDemo = init;\n  if (document.readyState',1)
 assets['w-reservation.js']=s
pages={}
for name,s in snapshots.items():
 body=re.search(r'<body[^>]*>(.*?)</body>',s,re.S).group(1)
 body=re.sub(r'<script\b.*?</script>','',body,flags=re.S)
 title=re.search(r'<title>(.*?)</title>',s,re.S).group(1)
 pages[name]={'body':body,'title':title}
# All content is inert until its chapter is selected; widgets mount only for that page.
router='''<script>
(function () {
  "use strict";
  var pageNames = PAGE_NAMES;
  var known = new Set(pageNames);
  var page = "";
  var ready = false;
  var host = document.getElementById("book-page");
  var publicCourse = "https://maokami.github.io/vliw-compiler-book/course/";
  function route() {
    var hash = location.hash.slice(1), slash = hash.indexOf("/");
    var key = slash < 0 ? hash : hash.slice(0, slash);
    var name = key + ".html";
    if (!known.has(name)) return {name: page || "index.html", anchor: hash};
    return {name: name, anchor: slash < 0 ? "" : hash.slice(slash + 1)};
  }
  function target(anchor) {
    if (!anchor) { window.scrollTo(0, 0); return; }
    var el = document.getElementById(decodeURIComponent(anchor));
    if (!el) return;
    for (var p = el.parentElement; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
    el.scrollIntoView();
  }
  function link(a) {
    var href = a.getAttribute("href");
    if (!href || a.dataset.artifactLink) return;
    if (/^https?:/.test(href)) { a.target = "_blank"; a.rel = "noopener"; return; }
    if (/^(mailto:|data:|javascript:)/.test(href)) return;
    var parts = href.split("#"), name = parts[0] || page;
    if (known.has(name)) {
      a.setAttribute("href", "#" + name.replace(/\\.html$/, "") + (parts[1] ? "/" + parts.slice(1).join("#") : ""));
      a.removeAttribute("target");
      a.dataset.artifactLink = "internal";
    } else {
      a.href = new URL(href, publicCourse).href;
      a.target = "_blank";
      a.rel = "noopener";
      a.dataset.artifactLink = "external";
    }
  }
  function links() { host.querySelectorAll("a[href]").forEach(link); }
  function show() {
    var next = route();
    if (page !== next.name) {
      document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape"}));
      document.body.classList.remove("nav-open");
      page = next.name;
      window.VL_ARTIFACT_PAGE = page;
      host.replaceChildren(document.getElementById("template-" + page).content.cloneNode(true));
      host.dataset.page = page;
      host.firstElementChild.id = "chapter-" + page.replace(/\\.html$/, "");
      if (ready) { window.VL.initArtifactPage(); links(); }
    }
    if (ready) requestAnimationFrame(function () { target(next.anchor); });
  }
  show();
  window.addEventListener("load", function () { ready = true; links(); target(route().anchor); });
  window.addEventListener("hashchange", show);
  document.addEventListener("click", function (e) {
    var a = e.target.closest("a[href]");
    if (!a || !host.contains(a)) return;
    link(a);
    if (a.dataset.artifactLink === "internal" && a.hash === location.hash) {
      e.preventDefault(); target(route().anchor);
    }
  }, true);
})();
</script>
'''.replace('PAGE_NAMES',json.dumps(PAGES))
parts=['<!doctype html>\n<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VLIW 컴파일러 교재</title>']
for name in styles:parts.append('<style data-source="'+name+'">\n'+assets[name]+'\n</style>')
parts.append('</head><body><div id="book-page"></div>')
for name,p in pages.items():parts.append('<template id="template-'+name+'">'+p['body']+'</template>')
parts.append(router)
for name in scripts:parts.append('<script data-source="'+name+'">\n'+assets[name].replace('</script','<\\/script')+'\n</script>')
parts.append('</body></html>\n')
html='\n'.join(parts)
assert len(html.encode())<16*1024*1024
assert not re.search(r'carmen|hyperaccel|bertha|legato|confluence|atlassian|/Users/|/private/tmp|사내',html,re.I)
assert not re.search(r'<script\b[^>]*\bsrc=|<link\b[^>]*stylesheet',html)
for name,p in pages.items():
 original_article=re.search(r'<article\b.*?</article>',snapshots[name],re.S)
 if original_article:assert original_article.group() in p['body'],name
(OUT/'book.html').write_text(html)
# A stricter local preview catches accidental external assets before publication.
csp="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; base-uri 'none'; object-src 'none'"
(OUT/'csp-check.html').write_text(html.replace('<head>','<head><meta http-equiv="Content-Security-Policy" content="'+csp+'">',1))
manifest={'title':'VLIW 컴파일러 교재','source':'Git textbook source; see docs/migration.json for initial provenance','pages':PAGES,'inputs_sha256':inputs,'sha256':hashlib.sha256(html.encode()).hexdigest(),'bytes':len(html.encode()),'lines':len(html.splitlines()),'external_appendix_removed':True,'navigation':'current edition in-page; previous edition and source files on public site','source_files_modified':False,'widgets':'mount only the active page'}
(OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:manifest[k] for k in ['pages','bytes','lines','sha256']},ensure_ascii=False))
