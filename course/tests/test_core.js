/* Acceptance tests for course/assets/engine-core.js.
 * Run from the project root: node course/tests/test_core.js
 * Asserts the example schedules and lifetime contracts in CONTRACT.md.
 */
"use strict";
var assert = require("node:assert");
var path = require("node:path");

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
test("axpy n=8 exact bundles of the list schedule (program order)", function () {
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


/* ---------------------------------------------------------------- chapter 8: regions */
var RM = C.regionMachine(), RC = C.condLoop(), RI = C.condLoopInputs();
function pathRows(r) { return r.paths.map(function (x) { return [x.path.join(""), x.cycles, x.ok]; }); }
test("ch8 region machine: example machine + BR slot, cmp on ADD (latency 1), issue width 5", function () {
  assert.deepStrictEqual([RM.issueWidth, RM.capacities.BR, RM.specs.cmp.latency, RM.specs.cmp.uses[0].resource,
    RM.specs.br.latency, RM.specs.br.uses[0].resource], [5, 1, 1, "ADD", 1, "BR"]);
  assert.deepStrictEqual(C.blockFreq(RC), { B0: 100, B1: 90, B2: 10, B3: 100 });
});
test("ch8 block-by-block: B0 {ld,k}@0 cmp@2 br@3 length 4; B1 3, B2 1, B3 1; paths 8 / 6, expected 7.8, 7 ops", function () {
  var code = C.scheduleBlocks(RC, RM);
  assert.deepStrictEqual(code.starts.B0, { ld: 0, k: 0, cmp: 2, br: 3 });
  assert.deepStrictEqual(["B0", "B1", "B2", "B3"].map(function (b) { return code.blocks[b].length; }), [4, 3, 1, 1]);
  var r = C.regionPaths(RC, code, RM, RI);
  assert.deepStrictEqual(pathRows(r), [["B0B1B3", 8, true], ["B0B2B3", 6, true]]);
  assert.deepStrictEqual([r.expected, r.mass, C.codeSize(code)], [7.8, 1, 7]);
  // Same code, inverted runtime profile (exercise): 0.1·8 + 0.9·6 = 6.2.
  assert.strictEqual(C.regionPaths(RC, code, RM, RI, { profileCfg: C.condLoop({ hot: 10 }) }).expected, 6.2);
});
test("ch8 trace selection (mutual most likely): [B0,B1,B3], [B2]; inverted profile [B0,B2,B3], [B1]", function () {
  assert.deepStrictEqual(C.selectTraces(RC).traces, [["B0", "B1", "B3"], ["B2"]]);
  assert.deepStrictEqual(C.selectTraces(C.condLoop({ hot: 10 })).traces, [["B0", "B2", "B3"], ["B1"]]);
  // Not mutual: E's most frequent predecessor is X, so the trace through B stops at B.
  var g = { entry: "A", order: ["X", "A", "B", "C", "E"],
    blocks: { X: { ops: [], next: "E" }, A: { ops: [{ id: "br", opcode: "br", src: ["p"], target: "C" }], next: "B" },
              B: { ops: [], next: "E" }, C: { ops: [], next: "E" }, E: { ops: [], next: "exit" } },
    profile: { "entry>A": 100, "entry>X": 200, "A>B": 60, "A>C": 40, "B>E": 60, "C>E": 40, "X>E": 200, "E>exit": 300 } };
  assert.deepStrictEqual(C.selectTraces(g).traces, [["X", "E"], ["A", "B"], ["C"]]);
  // Ties go to the earlier block: at 50 : 50, succ*(B0) = B1 and pred*(B3) = B1.
  assert.deepStrictEqual(C.selectTraces(C.condLoop({ hot: 50 })).traces, [["B0", "B1", "B3"], ["B2"]]);
  // minProb 0.7 cuts A -> B (0.6).
  assert.deepStrictEqual(C.selectTraces(g, { minProb: 0.7 }).traces, [["X", "E"], ["A"], ["B"], ["C"]]);
});
test("ch8 tail duplication of [B0,B1,B3]: copy B3 (1 op), B2 -> B3′ count 10, B3 keeps 90; budget 0 cuts the trace", function () {
  var td = C.tailDuplicate(RC, ["B0", "B1", "B3"]);
  assert.deepStrictEqual([td.growth, td.copies, td.cut], [1, ["B3′"], false]);
  assert.deepStrictEqual(td.entrances, [{ src: "B2", dst: "B3", count: 10 }]);
  assert.deepStrictEqual([td.cfg.blocks.B2.next, td.cfg.profile["B2>B3′"], td.cfg.profile["B3>exit"], td.cfg.profile["B3′>exit"]],
    ["B3′", 10, 90, 10]);
  assert.deepStrictEqual(C.blockFreq(td.cfg)["B3"], 90);
  var cut = C.tailDuplicate(RC, ["B0", "B1", "B3"], { maxGrowth: 0 });
  assert.deepStrictEqual([cut.cut, cut.trace, cut.growth], [true, ["B0", "B1"], 0]);
});
test("ch8 superblock without renaming: mul hoisted to 2 above br@3, w written twice at cycle 5 on the exit path", function () {
  var code = C.scheduleSuperblock(RC, RM, ["B0", "B1", "B3"], { rename: false });
  assert.deepStrictEqual(code.starts.SB, { ld: 0, k: 0, mul: 2, cmp: 2, br: 3, st: 5 });
  assert.deepStrictEqual(code.speculated, [{ op: "mul", above: "br" }]);
  var r = C.regionPaths(RC, code, RM, RI);
  assert.deepStrictEqual(pathRows(r), [["B0B1B3", 6, true], ["B0B2B3", 6, false]]);
  assert.deepStrictEqual(r.paths[1].conflicts, [{ cycle: 5, location: "w", ops: ["mul", "add"] }]);
  assert.deepStrictEqual([r.paths[1].observed.mem.y, r.paths[1].reference.mem.y], [[null], [5]]);
});
test("ch8 superblock with renaming: mul -> t, exit block B2+B3′ add@4 st@5; both paths 6, expected 6.0, 8 ops", function () {
  var code = C.scheduleSuperblock(RC, RM, ["B0", "B1", "B3"], { rename: true });
  assert.deepStrictEqual(code.renamed, { mul: "t" });
  assert.deepStrictEqual(code.starts["B2+B3′"], { add: 0, "st′": 1 });
  var r = C.regionPaths(RC, code, RM, RI);
  assert.deepStrictEqual(pathRows(r), [["B0B1B3", 6, true], ["B0B2B3", 6, true]]);
  assert.deepStrictEqual(r.paths.map(function (x) { return x.scheduledPath.join(","); }), ["SB", "SB,B2+B3′"]);
  assert.deepStrictEqual([r.expected, C.codeSize(code)], [6, 8]);
  assert.strictEqual(C.regionPaths(RC, code, RM, RI, { profileCfg: C.condLoop({ hot: 10 }) }).expected, 6);
});
test("ch8 if-conversion: guard read at issue 7 (mul,add@3 st@6); at write 6 (mul@2 add@3 st@5); promotion 6 (st!p@4 stp@5)", function () {
  var a = C.scheduleIfConverted(RC, RM, {});
  assert.deepStrictEqual(a.starts.IC, { ld: 0, k: 0, cmp: 2, mul: 3, add: 3, st: 6 });
  var ra = C.regionPaths(RC, a, RM, RI);
  assert.deepStrictEqual([pathRows(ra), ra.expected, C.codeSize(a)], [[["B0B1B3", 7, true], ["B0B2B3", 7, true]], 7, 6]);
  var b = C.scheduleIfConverted(RC, RM, { predRead: "write" });
  assert.deepStrictEqual(b.starts.IC, { ld: 0, k: 0, cmp: 2, mul: 2, add: 3, st: 5 });
  assert.deepStrictEqual(pathRows(C.regionPaths(RC, b, RM, RI)), [["B0B1B3", 6, true], ["B0B2B3", 6, true]]);
  var c = C.scheduleIfConverted(RC, RM, { promote: true });
  assert.deepStrictEqual(c.starts.IC, { ld: 0, k: 0, mul: 2, cmp: 2, add: 3, "st!p": 4, stp: 5 });
  assert.deepStrictEqual([pathRows(C.regionPaths(RC, c, RM, RI)), C.codeSize(c)], [[["B0B1B3", 6, true], ["B0B2B3", 6, true]], 7]);
  // Write-time guards turn the guard edge cmp -> mul into latency ℓ(cmp) − ℓ(mul) = −2 (exercise 8.5).
  assert.ok(C.regionDeps(C.ifConvert(RC).blocks.IC.ops, RM, { predRead: "write" })
    .some(function (e) { return e.src === "cmp" && e.dst === "mul" && e.latency === -2; }));
});
test("ch8 exercise 8.1: block-by-block expected 7.0 at p = 0.5", function () {
  assert.strictEqual(C.regionPaths(RC, C.scheduleBlocks(RC, RM), RM, RI, { profileCfg: C.condLoop({ hot: 50 }) }).expected, 7);
});
test("ch8 exercise 8.4: MUL latency 2, no renaming: mul@2 commits w at 4 < add's 5; paths 5 / 6, both correct", function () {
  var m2 = C.regionMachine({ mulLat: 2 });
  var code = C.scheduleSuperblock(RC, m2, ["B0", "B1", "B3"], { rename: false });
  assert.deepStrictEqual(code.starts.SB, { ld: 0, k: 0, cmp: 2, mul: 2, br: 3, st: 4 });
  var r = C.regionPaths(RC, code, m2, RI);
  assert.deepStrictEqual(pathRows(r), [["B0B1B3", 5, true], ["B0B2B3", 6, true]]);
  assert.deepStrictEqual(r.paths[1].conflicts, []);
});
test("ch8 pitfall 4: trace chosen from the inverted profile is (B0,B2,B3): its code takes 8 on B0->B1->B3, 5 on B0->B2->B3", function () {
  var inv = C.condLoop({ hot: 10 }), tr = C.selectTraces(inv).traces[0];
  var code = C.scheduleSuperblock(inv, RM, tr, { rename: true });
  assert.deepStrictEqual(tr, ["B0", "B2", "B3"]);
  assert.deepStrictEqual(pathRows(C.regionPaths(inv, code, RM, RI)), [["B0B1B3", 8, true], ["B0B2B3", 5, true]]);
});
test("ch8 if-converted loop: ADD k,cmp,add -> ResMII 3, II 3; hardware loop drops k -> 2; promoted form 3 / 2", function () {
  [[{}, 3, 3, 1], [{ hwloop: true }, 2, 2, 0], [{ promote: true }, 3, 3, 1], [{ promote: true, hwloop: true }, 2, 2, 0]]
    .forEach(function (x) {
      var r = C.moduloSchedule(C.ifConvertedLoop(x[0]), RM);
      assert.deepStrictEqual([r.status, r.ii, r.resMII, r.recMII], ["found", x[1], x[2], x[3]], JSON.stringify(x[0]));
    });
  var d = C.resMII(C.ifConvertedLoop({ promote: true }), RM).filter(function (x) { return x.resource === "ST" || x.resource === "ADD"; });
  assert.deepStrictEqual(d.map(function (x) { return [x.resource, x.demand]; }), [["ADD", 3], ["ST", 2]]);
});

console.log("\n" + passed + " passed, " + failed + " failed");
process.exit(failed ? 1 : 0);
