/* Acceptance tests for course/assets/engine-core.js.
 * Run from the vliw-lab root:  node course/tests/test_core.js
 * Part 1 asserts the numbers in CONTRACT.md §4/§7. Part 2 runs the Python toy once
 * (python3 -c, cwd = vliw-lab root) over many small configurations and requires the
 * JS port to produce identical schedules, statuses and node counts.
 */
"use strict";
var assert = require("node:assert");
var path = require("node:path");
var cp = require("node:child_process");

var ROOT = path.resolve(__dirname, "..", "..");
var C = require(path.join(ROOT, "course", "assets", "engine-core.js"));

var passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log("ok   " + name); }
  catch (err) { failed++; console.log("FAIL " + name + "\n     " + String(err && err.message || err).split("\n").join("\n     ")); }
}
function bundleSets(ops, starts, length) {
  return C.bundles(ops, starts, length).map(function (b) { return "{" + b.join(",") + "}"; }).join("");
}
function axpyRun(n, mo) {
  var m = C.tinyMachine(mo || {}), p = C.axpy(n), e = C.dependencies(p, m);
  return { m: m, p: p, e: e, s: C.listSchedule(p.ops, e, m) };
}

/* ---------------------------------------------------------------- Part 1: acceptance */
test("axpy n=8 list makespan 14, iteration i at L=i M=i+2 A=i+5 S=i+6", function () {
  var r = axpyRun(8);
  assert.strictEqual(C.makespan(r.p.ops, r.m, r.s), 14);
  for (var i = 0; i < 8; i++) {
    assert.deepStrictEqual([r.s["L" + i], r.s["M" + i], r.s["A" + i], r.s["S" + i]], [i, i + 2, i + 5, i + 6]);
  }
  assert.deepStrictEqual(C.validate(r.p.ops, r.e, r.m, r.s), []);
});
test("axpy n=8 serial makespan 56", function () {
  var m = C.tinyMachine(), p = C.axpy(8);
  assert.strictEqual(C.makespan(p.ops, m, C.serialSchedule(p, m)), 56);
});
test("axpy n=12 shared memory makespan 24, conservative pressure 14", function () {
  var r = axpyRun(12, { shared: true });
  assert.strictEqual(C.makespan(r.p.ops, r.m, r.s), 24);
  assert.strictEqual(C.peakPressure(C.liveIntervals(r.p, r.m, r.s, "issue")), 14);
  assert.strictEqual(r.s.S0, 12);
});
test("axpy n=8 MUL occupancy 3 makespan 28", function () {
  var r = axpyRun(8, { mulInterval: 3 });
  assert.strictEqual(C.makespan(r.p.ops, r.m, r.s), 28);
});
test("axpy n=8 exact bundles of the list schedule (program order, as the toy prints them)", function () {
  var r = axpyRun(8);
  assert.strictEqual(bundleSets(r.p.ops, r.s, 14),
    "{L0}{L1}{M0,L2}{M1,L3}{M2,L4}{A0,M3,L5}{S0,A1,M4,L6}{S1,A2,M5,L7}{S2,A3,M6}{S3,A4,M7}{S4,A5}{S5,A6}{S6,A7}{S7}");
});

var gm = C.tinyMachine(), gp = C.greedyTrap(), ge = C.dependencies(gp, gm);
test("greedy-trap list: 8 bundles {n0}{n2}{n1,n3}{n5}{n4}{s0}{s2}{s1}", function () {
  var trace = [];
  var s = C.listSchedule(gp.ops, ge, gm, trace);
  assert.strictEqual(C.makespan(gp.ops, gm, s), 8);
  assert.strictEqual(bundleSets(gp.ops, s, 8), "{n0}{n2}{n1,n3}{n5}{n4}{s0}{s2}{s1}");
  assert.strictEqual(trace.length, 8);
  assert.deepStrictEqual(trace[0].ready.map(function (r) { return [r.id, r.h, r.placed]; }),
    [["n0", 6, true], ["n2", 5, false]]);
  assert.strictEqual(trace[0].ready[1].conflict.resource, "ADD");
});
test("greedy-trap exact: optimal 7, lower 7 upper 7, nodes 31, {n2}{n0,n3}{n1,n5}{n4}{s0}{s2}{s1}", function () {
  var r = C.exactSchedule(gp.ops, ge, gm, 100000);
  assert.deepStrictEqual([r.status, r.lower, r.upper, r.nodes], ["optimal", 7, 7, 31]);
  assert.strictEqual(bundleSets(gp.ops, r.starts, 7), "{n2}{n0,n3}{n1,n5}{n4}{s0}{s2}{s1}");
  assert.strictEqual(r.lowerBound, 6);
  assert.deepStrictEqual(r.horizons.map(function (x) { return [x.horizon, x.result]; }), [[6, "infeasible"], [7, "found"]]);
  assert.strictEqual(r.horizons[0].nodes + r.horizons[1].nodes, 31);
});
test("greedy-trap exact budget 0: budget_exhausted lower 6 upper 8, incumbent 8", function () {
  var r = C.exactSchedule(gp.ops, ge, gm, 0);
  assert.deepStrictEqual([r.status, r.lower, r.upper, r.nodes], ["budget_exhausted", 6, 8, 0]);
  assert.strictEqual(C.makespan(gp.ops, gm, r.starts), 8);
});
test("greedy-trap validate reports dependence gaps and resource conflicts", function () {
  var s = { n0: 0, n1: 0, n2: 0, n3: 1, n4: 2, n5: 3, s0: 4, s1: 4, s2: 6 };
  var v = C.validate(gp.ops, ge, gm, s);
  assert.deepStrictEqual(v, [
    "의존성 n0→n1: 간격 1 필요, 실제 0",
    "의존성 n4→s1: 간격 3 필요, 실제 2",
    "자원 ADD @ cycle 0: n0, n1, n2 (용량 1)",
    "자원 ST @ cycle 4: s0, s1 (용량 1)",
    "자원 bank1 @ cycle 4: s0, s1 (용량 1)"]);
  assert.deepStrictEqual(C.validate(gp.ops, ge, gm, { n0: 0 }).length, 8);
});

function mod(kernel, o) { var K = C.moduloKernel(kernel); return C.moduloSchedule(K.loop, K.machine, o || {}); }
test("modulo axpy: II 1, s={L0,M2,A5,S6}, ResMII 1, RecMII 0, nodes 4, rate optimal", function () {
  var r = mod("axpy");
  assert.deepStrictEqual([r.status, r.ii, r.resMII, r.recMII, r.nodes, r.rateOptimal], ["found", 1, 1, 0, 4, true]);
  assert.deepStrictEqual(r.starts, { L: 0, M: 2, A: 5, S: 6 });
});
test("modulo axpy-shared: II 2, s={L0,M2,A5,S7}, ResMII 2, nodes 5, S=7", function () {
  var r = mod("axpy-shared");
  assert.deepStrictEqual([r.status, r.ii, r.resMII, r.nodes, r.rateOptimal], ["found", 2, 2, 5, true]);
  assert.deepStrictEqual(r.starts, { L: 0, M: 2, A: 5, S: 7 });
});
test("modulo axpy-mul3: II 3, ResMII 3", function () {
  var r = mod("axpy-mul3");
  assert.deepStrictEqual([r.status, r.ii, r.resMII, r.nodes], ["found", 3, 3, 4]);
});
test("modulo recurrence: II 3, RecMII 3", function () {
  var r = mod("recurrence");
  assert.deepStrictEqual([r.status, r.ii, r.resMII, r.recMII, r.nodes], ["found", 3, 1, 3, 1]);
});
test("modulo axpy maxStages 4: II 2, rate_optimal false, nodes 11", function () {
  var r = mod("axpy", { maxStages: 4 });
  assert.deepStrictEqual([r.status, r.ii, r.rateOptimal, r.nodes], ["found", 2, false, 11]);
  assert.deepStrictEqual(r.tries.map(function (t) { return [t.ii, t.window, t.result]; }), [[1, 3, "none"], [2, 7, "found"]]);
});
test("modulo axpy maxII 1 maxStages 2: no_solution_in_window, nodes 2", function () {
  var r = mod("axpy", { maxII: 1, maxStages: 2 });
  assert.deepStrictEqual([r.status, r.ii, r.starts, r.nodes, r.rateOptimal], ["no_solution_in_window", null, null, 2, false]);
});
test("modulo budget 0: budget_exhausted", function () {
  assert.strictEqual(mod("axpy", { budget: 0 }).status, "budget_exhausted");
});
function liveMve(kernel, contract) {
  var K = C.moduloKernel(kernel), r = mod(kernel);
  var lt = C.moduloLifetimes(K.loop, K.machine, r.starts, r.ii, contract);
  return [C.maxLive(lt, r.ii).max, C.mveFactor(lt, r.ii)];
}
test("modulo axpy MaxLive/MVE: issue 9/4, leq 6/3, eq 3/1", function () {
  assert.deepStrictEqual(liveMve("axpy", "issue"), [9, 4]);
  assert.deepStrictEqual(liveMve("axpy", "leq"), [6, 3]);
  assert.deepStrictEqual(liveMve("axpy", "eq"), [3, 1]);
  var K = C.moduloKernel("axpy"), r = mod("axpy");
  assert.deepStrictEqual(C.moduloLifetimes(K.loop, K.machine, r.starts, r.ii, "leq").map(function (l) { return [l.value, l.start, l.end]; }),
    [["L", 1, 3], ["M", 3, 6], ["A", 6, 7]]);
});
test("modulo dot: ResMII 2 (LD), RecMII 1, II 2, s={Lx0,Ly1,M3,A6}; MaxLive/MVE issue 7/2, leq 5/2, eq 3/1", function () {
  var K = C.moduloKernel("dot"), r = mod("dot");
  assert.deepStrictEqual([r.status, r.ii, r.resMII, r.recMII, r.nodes], ["found", 2, 2, 1, 5]);
  assert.deepStrictEqual(r.starts, { Lx: 0, Ly: 1, M: 3, A: 6 });
  var ld = r.demand.filter(function (d) { return d.resource === "LD"; })[0];
  assert.deepStrictEqual([ld.demand, ld.bound], [2, 2]);
  assert.deepStrictEqual(liveMve("dot", "issue"), [7, 2]);
  assert.deepStrictEqual(liveMve("dot", "leq"), [5, 2]);
  assert.deepStrictEqual(liveMve("dot", "eq"), [3, 1]);
  assert.strictEqual(K.loop.ops.length, 4);
});
test("modulo other kernels MaxLive/MVE under issue / leq / eq", function () {
  assert.deepStrictEqual(["issue", "leq", "eq"].map(function (c) { return liveMve("axpy-shared", c); }), [[5, 2], [4, 2], [2, 1]]);
  assert.deepStrictEqual(["issue", "leq", "eq"].map(function (c) { return liveMve("axpy-mul3", c); }), [[4, 2], [2, 1], [2, 1]]);
  assert.deepStrictEqual(["issue", "leq", "eq"].map(function (c) { return liveMve("recurrence", c); }), [[2, 2], [1, 1], [1, 1]]);
});
test("maxLive brute force equals sum of lengths / II averaged per residue", function () {
  C.KERNELS.forEach(function (k) {
    var K = C.moduloKernel(k), r = mod(k);
    C.CONTRACTS.forEach(function (c) {
      var lt = C.moduloLifetimes(K.loop, K.machine, r.starts, r.ii, c);
      var sum = lt.reduce(function (a, l) { return a + l.length; }, 0);
      var per = C.maxLive(lt, r.ii).perResidue;
      assert.strictEqual(per.reduce(function (a, b) { return a + b; }, 0), sum, k + " " + c);
    });
  });
});
test("unrolled axpy II 1, 6 iterations: SC 7, 12 cycles, prologue 6, kernel 0", function () {
  var K = C.moduloKernel("axpy"), r = mod("axpy");
  var u = C.unrolled(K.loop, r.starts, r.ii, 6);
  assert.deepStrictEqual([u.stages, u.total, u.prologue, u.kernelCycles], [7, 12, 6, 0]);
  var u2 = C.unrolled(K.loop, r.starts, r.ii, 10);
  assert.deepStrictEqual([u2.total, u2.kernelCycles, u2.rows[6].region, u2.rows[10].region], [16, 4, "kernel", "epilogue"]);
  assert.deepStrictEqual(u2.rows[6].cells.map(function (c) { return c.join(""); }).slice(0, 7), ["S", "A", "", "", "M", "", "L"]);
});
test("mrt axpy-mul3: MUL busy at all residues", function () {
  var K = C.moduloKernel("axpy-mul3"), r = mod("axpy-mul3");
  var mul = C.mrt(K.loop, K.machine, r.starts, r.ii).filter(function (x) { return x.resource === "MUL"; })[0];
  assert.deepStrictEqual(mul.cells, [["M"], ["M"], ["M"]]);
});

test("lifetimes contracts: exactly issue|leq|eq, default issue, anything else rejected", function () {
  var r = axpyRun(8);
  assert.deepStrictEqual(C.CONTRACTS, ["issue", "leq", "eq"]);
  assert.deepStrictEqual(C.liveIntervals(r.p, r.m, r.s), C.liveIntervals(r.p, r.m, r.s, "issue"));
  ["toy", "LEQ", "commit", ""].forEach(function (bad) {
    assert.throws(function () { C.liveIntervals(r.p, r.m, r.s, bad); }, /unknown lifetime contract/);
  });
  var K = C.moduloKernel("axpy"), mr = mod("axpy");
  assert.throws(function () { C.moduloLifetimes(K.loop, K.machine, mr.starts, mr.ii, "toy"); }, /unknown lifetime contract/);
});
test("lifetimes n=8: peak issue 9, leq 6, eq 3", function () {
  var r = axpyRun(8);
  assert.strictEqual(C.peakPressure(C.liveIntervals(r.p, r.m, r.s, "issue")), 9);
  assert.strictEqual(C.peakPressure(C.liveIntervals(r.p, r.m, r.s, "leq")), 6);
  assert.strictEqual(C.peakPressure(C.liveIntervals(r.p, r.m, r.s, "eq")), 3);
  assert.deepStrictEqual(C.liveIntervals(r.p, r.m, r.s, "leq").slice(0, 3).map(function (l) { return [l.value, l.start, l.end]; }),
    [["L0", 1, 3], ["M0", 3, 6], ["A0", 6, 7]]);
});
test("lifetimes n=8: issue with 8 registers fails at cycle 6 needing 9; 9 ok; leq 6 ok, 5 fails; eq 3 ok, 2 fails", function () {
  var r = axpyRun(8);
  var iss = C.liveIntervals(r.p, r.m, r.s, "issue"), leq = C.liveIntervals(r.p, r.m, r.s, "leq"), eq = C.liveIntervals(r.p, r.m, r.s, "eq");
  var a = C.allocate(iss, 8);
  assert.deepStrictEqual([a.ok, a.cycle, a.need], [false, 6, 9]);
  assert.strictEqual(C.allocate(iss, 9).ok, true);
  assert.strictEqual(C.allocate(leq, 6).ok, true);
  var c = C.allocate(leq, 5);
  assert.deepStrictEqual([c.ok, c.need], [false, 6]);
  assert.strictEqual(C.allocate(eq, 3).ok, true);
  var b = C.allocate(eq, 2);
  assert.deepStrictEqual([b.ok, b.need], [false, 3]);
});

test("encoding demo: 20 칸 / 13 nop / 7 ops; wait-N 13, mask 11, stop 8, template 8", function () {
  var r = C.encodingCost(C.encodingDemo(), C.ENCODING_SLOTS, C.encodingTemplatesDefault());
  assert.deepStrictEqual([r.words.none, r.nops, r.ops], [20, 13, 7]);
  assert.deepStrictEqual([r.words.waitN, r.words.mask, r.words.stop, r.words.template], [13, 11, 8, 8]);
  assert.deepStrictEqual([r.emptyBundles, r.emptyRuns, r.templateOk], [2, 1, true]);
});
test("encoding template without a superset is reported unencodable", function () {
  var r = C.encodingCost(C.encodingDemo(), C.ENCODING_SLOTS, [["LDST"], ["TENSOR", "VECTOR"]]);
  assert.strictEqual(r.templateOk, false);
  assert.deepStrictEqual(r.unencodable, [0]);
});

/* ---------------------------------------------------------------- Part 2: Python cross-check */
var PY = [
  "import json",
  "from vliw_lab.model import Machine, Spec, Use, Edge, Op, axpy, dependencies, tiny_machine",
  "from vliw_lab.schedule import list_schedule, makespan",
  "from vliw_lab.exact import exact_schedule",
  "from vliw_lab.modulo import Loop, modulo_schedule, axpy_loop, recurrence_loop",
  "from vliw_lab.registers import Interval, live_intervals, peak_pressure, allocate",
  "from vliw_lab.model import LabError",
  "from vliw_lab.io import load_program",
  "def mk(shared, occ, mlat, llat=2):",
  "    specs = {'load': Spec(llat, (Use('LD'),)), 'mul': Spec(mlat, (Use('MUL', duration=occ),)),",
  "             'add': Spec(1, (Use('ADD'),)), 'store': Spec(1, (Use('ST'),)), 'copy': Spec(1, (Use('ADD'),))}",
  "    return Machine(specs, {r: 1 for r in ('LD', 'MUL', 'ADD', 'ST', 'bank0', 'bank1')},",
  "                   banks={'x': 'bank0', 'y': 'bank0' if shared else 'bank1'})",
  "out = {'list': {}, 'exact': {}, 'modulo': {}, 'rec': {}, 'greedy': {}}",
  "for n in range(1, 11):",
  "  for mlat in range(1, 6):",
  "    for occ in range(1, 4):",
  "      for sh in (0, 1):",
  "        for llat in ((1, 2, 3) if n in (3, 7) else (2,)):",
  "          m = mk(sh, occ, mlat, llat); p = axpy(n); s = list_schedule(p.ops, dependencies(p, m), m)",
  "          iv = live_intervals(p, m, s)",
  "          lq = [Interval(i.value, i.start + 1, i.end) for i in iv]  # strict LEQ = toy start + 1",
  "          def alloc(ivs, k):",
  "            try:",
  "              return ('ok', len(set(allocate(ivs, k).values())))",
  "            except LabError as e:",
  "              return ('fail', str(e))",
  "          out['list']['%d,%d,%d,%d,%d' % (n, mlat, occ, sh, llat)] = {'starts': dict(s.starts),",
  "              'makespan': makespan(p.ops, m, s), 'peak': peak_pressure(iv),",
  "              'iv': [[i.value, i.start, i.end] for i in iv], 'alloc6': alloc(iv, 6),",
  "              'peakLeq': peak_pressure(lq), 'ivLeq': [[i.value, i.start, i.end] for i in lq], 'allocLeq4': alloc(lq, 4)}",
  "for n in (1, 2, 3):",
  "  for occ in (1, 2):",
  "    for sh in (0, 1):",
  "      for budget in (0, 7, 50, 3000):",
  "        m = mk(sh, occ, 3); p = axpy(n); e = dependencies(p, m)",
  "        r = exact_schedule(p.ops, e, m, budget)",
  "        out['exact']['%d,%d,%d,%d' % (n, occ, sh, budget)] = {'status': r.status, 'lower': r.lower_bound,",
  "            'upper': r.upper_bound, 'nodes': r.nodes, 'starts': dict(r.schedule.starts)}",
  "g = load_program('examples/greedy-trap.json'); gm = tiny_machine(); ge = dependencies(g, gm)",
  "for budget in (0, 1, 3, 4, 5, 10, 30, 31, 32, 100000):",
  "  r = exact_schedule(g.ops, ge, gm, budget)",
  "  out['greedy'][str(budget)] = {'status': r.status, 'lower': r.lower_bound, 'upper': r.upper_bound,",
  "      'nodes': r.nodes, 'starts': dict(r.schedule.starts)}",
  "def res(r):",
  "  return {'status': r.status, 'ii': r.ii, 'starts': dict(r.starts) if r.starts else None,",
  "          'res': r.res_mii, 'rec': r.rec_mii, 'nodes': r.nodes, 'opt': r.rate_optimal}",
  "for mlat in range(1, 6):",
  "  for occ in range(1, 4):",
  "    for sh in (0, 1):",
  "      for st in range(1, 9):",
  "        for mii in (1, 2, 4, 12):",
  "          lp = Loop((Op('L', 'load', array='x'), Op('M', 'mul'), Op('A', 'add'), Op('S', 'store', array='y')),",
  "                    (Edge('L', 'M', 2), Edge('M', 'A', mlat), Edge('A', 'S', 1)))",
  "          r = modulo_schedule(lp, mk(sh, occ, mlat), mii, st, 200000 if st != 5 else 9)",
  "          out['modulo']['%d,%d,%d,%d,%d' % (mlat, occ, sh, st, mii)] = res(r)",
  "for lat in range(1, 6):",
  "  for d in range(1, 4):",
  "    for occ in (1, 2):",
  "      lp = Loop((Op('R', 'mul'), Op('Q', 'add')), (Edge('R', 'R', lat, d), Edge('R', 'Q', lat), Edge('Q', 'R', 1, 1)))",
  "      r = modulo_schedule(lp, mk(0, occ, lat), 12, 8)",
  "      out['rec']['%d,%d,%d' % (lat, d, occ)] = res(r)",
  "print(json.dumps(out))"
].join("\n");

var py = null;
try {
  py = JSON.parse(cp.execFileSync("python3", ["-c", PY], { cwd: path.join(ROOT, "public"), encoding: "utf8", maxBuffer: 64 * 1024 * 1024 }));
} catch (err) {
  failed++;
  console.log("FAIL python3 cross-check could not run: " + (err && err.message || err));
}

function eqStarts(a, b) {
  var ka = Object.keys(a).sort(), kb = Object.keys(b).sort();
  if (ka.join() !== kb.join()) return false;
  return ka.every(function (k) { return a[k] === b[k]; });
}

if (py) {
  function allocTuple(a, k) {
    return a.ok ? ["ok", a.used] : ["fail", "register pressure at cycle " + a.cycle + ": need at least " + a.need +
      ", have " + k + "; no spill insertion in toy"];
  }
  function ivTriples(iv) { return JSON.stringify(iv.map(function (x) { return [x.value, x.start, x.end]; })); }
  test("cross-check list_schedule starts/makespan + issue intervals/peak/allocate + leq (= toy start+1) vs Python (" + Object.keys(py.list).length + " configs)", function () {
    var bad = [];
    Object.keys(py.list).forEach(function (key) {
      var k = key.split(",").map(Number), want = py.list[key];
      var m = C.tinyMachine({ mulLat: k[1], mulInterval: k[2], shared: !!k[3], ldLat: k[4] });
      var p = C.axpy(k[0]), s = C.listSchedule(p.ops, C.dependencies(p, m), m);
      var iv = C.liveIntervals(p, m, s, "issue"), lq = C.liveIntervals(p, m, s, "leq");
      var alloc6 = allocTuple(C.allocate(iv, 6), 6), allocLeq4 = allocTuple(C.allocate(lq, 4), 4);
      if (!eqStarts(s, want.starts)) bad.push(key + " starts");
      else if (C.makespan(p.ops, m, s) !== want.makespan) bad.push(key + " makespan");
      else if (C.peakPressure(iv) !== want.peak) bad.push(key + " issue peak");
      else if (ivTriples(iv) !== JSON.stringify(want.iv)) bad.push(key + " issue intervals");
      else if (JSON.stringify(alloc6) !== JSON.stringify(want.alloc6)) bad.push(key + " issue alloc " + JSON.stringify(alloc6) + " vs " + JSON.stringify(want.alloc6));
      else if (C.peakPressure(lq) !== want.peakLeq) bad.push(key + " leq peak");
      else if (ivTriples(lq) !== JSON.stringify(want.ivLeq)) bad.push(key + " leq intervals");
      else if (JSON.stringify(allocLeq4) !== JSON.stringify(want.allocLeq4)) bad.push(key + " leq alloc " + JSON.stringify(allocLeq4) + " vs " + JSON.stringify(want.allocLeq4));
    });
    assert.deepStrictEqual(bad, []);
  });
  test("cross-check exact_schedule on axpy n<=3 vs Python (" + Object.keys(py.exact).length + " configs)", function () {
    var bad = [];
    Object.keys(py.exact).forEach(function (key) {
      var k = key.split(",").map(Number), want = py.exact[key];
      var m = C.tinyMachine({ mulInterval: k[1], shared: !!k[2] }), p = C.axpy(k[0]);
      var r = C.exactSchedule(p.ops, C.dependencies(p, m), m, k[3]);
      if (r.status !== want.status || r.lower !== want.lower || r.upper !== want.upper || r.nodes !== want.nodes || !eqStarts(r.starts, want.starts))
        bad.push(key + " js=" + [r.status, r.lower, r.upper, r.nodes] + " py=" + [want.status, want.lower, want.upper, want.nodes]);
    });
    assert.deepStrictEqual(bad, []);
  });
  test("cross-check exact_schedule on greedy-trap across budgets vs Python", function () {
    var bad = [];
    Object.keys(py.greedy).forEach(function (b) {
      var want = py.greedy[b], r = C.exactSchedule(gp.ops, ge, gm, Number(b));
      if (r.status !== want.status || r.lower !== want.lower || r.upper !== want.upper || r.nodes !== want.nodes || !eqStarts(r.starts, want.starts))
        bad.push("budget " + b + " js=" + [r.status, r.lower, r.upper, r.nodes] + " py=" + [want.status, want.lower, want.upper, want.nodes]);
    });
    assert.deepStrictEqual(bad, []);
  });
  function sameModulo(r, want) {
    return r.status === want.status && r.ii === want.ii && r.resMII === want.res && r.recMII === want.rec &&
      r.nodes === want.nodes && r.rateOptimal === want.opt &&
      (want.starts === null ? r.starts === null : r.starts !== null && eqStarts(r.starts, want.starts));
  }
  test("cross-check modulo_schedule on axpy variants vs Python (" + Object.keys(py.modulo).length + " configs)", function () {
    var bad = [];
    Object.keys(py.modulo).forEach(function (key) {
      var k = key.split(",").map(Number), want = py.modulo[key];
      var loop = C.axpyLoop();
      loop.edges[1].latency = k[0];
      var m = C.tinyMachine({ mulLat: k[0], mulInterval: k[1], shared: !!k[2] });
      var r = C.moduloSchedule(loop, m, { maxStages: k[3], maxII: k[4], budget: k[3] !== 5 ? 200000 : 9 });
      if (!sameModulo(r, want)) bad.push(key + " js=" + [r.status, r.ii, r.nodes] + " py=" + [want.status, want.ii, want.nodes]);
    });
    assert.deepStrictEqual(bad, []);
  });
  test("cross-check recurrence_bound + modulo_schedule on 2-op recurrences vs Python", function () {
    var bad = [];
    Object.keys(py.rec).forEach(function (key) {
      var k = key.split(",").map(Number), want = py.rec[key];
      var loop = { ops: [{ id: "R", opcode: "mul" }, { id: "Q", opcode: "add" }],
        edges: [{ src: "R", dst: "R", latency: k[0], distance: k[1] }, { src: "R", dst: "Q", latency: k[0], distance: 0 },
                { src: "Q", dst: "R", latency: 1, distance: 1 }] };
      var r = C.moduloSchedule(loop, C.tinyMachine({ mulLat: k[0], mulInterval: k[2] }), { maxII: 12, maxStages: 8 });
      if (!sameModulo(r, want)) bad.push(key + " js=" + [r.status, r.ii, r.recMII, r.nodes] + " py=" + [want.status, want.ii, want.rec, want.nodes]);
    });
    assert.deepStrictEqual(bad, []);
  });
}

console.log("\n" + passed + " passed, " + failed + " failed");
process.exit(failed ? 1 : 0);
