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
test("ch8 superblock without renaming: mul hoisted to 2 above br@3, res written twice at cycle 5 on the exit path", function () {
  var code = C.scheduleSuperblock(RC, RM, ["B0", "B1", "B3"], { rename: false });
  assert.deepStrictEqual(code.starts.SB, { ld: 0, k: 0, mul: 2, cmp: 2, br: 3, st: 5 });
  assert.deepStrictEqual(code.speculated, [{ op: "mul", above: "br" }]);
  var r = C.regionPaths(RC, code, RM, RI);
  assert.deepStrictEqual(pathRows(r), [["B0B1B3", 6, true], ["B0B2B3", 6, false]]);
  assert.deepStrictEqual(r.paths[1].conflicts, [{ cycle: 5, location: "res", ops: ["mul", "add"] }]);
  assert.deepStrictEqual([r.paths[1].observed.mem.y, r.paths[1].reference.mem.y], [[null], [5]]);
});
test("ch8 superblock with renaming: mul -> prod, exit block B2+B3′ add@4 st@5; both paths 6, expected 6.0, 8 ops", function () {
  var code = C.scheduleSuperblock(RC, RM, ["B0", "B1", "B3"], { rename: true });
  assert.deepStrictEqual(code.renamed, { mul: "prod" });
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
  // Promotion renames the product to prod and the sum to sum; the two stores read them under p and !p.
  var cops = c.blocks.IC.cycles.reduce(function (a, x) { return a.concat(x); }, []);
  assert.deepStrictEqual(cops.filter(function (op) { return op.opcode !== "load" && op.id !== "k"; })
    .map(function (op) { return [op.id, op.dst || op.src[0], op.pred ? (op.pred.neg ? "!" : "") + op.pred.reg : ""]; }),
    [["cmp", "p", ""], ["mul", "prod", ""], ["add", "sum", ""], ["st!p", "sum", "!p"], ["stp", "prod", "p"]]);
  assert.deepStrictEqual([pathRows(C.regionPaths(RC, c, RM, RI)), C.codeSize(c)], [[["B0B1B3", 6, true], ["B0B2B3", 6, true]], 7]);
  // Write-time guards turn the guard edge cmp -> mul into latency ℓ(cmp) − ℓ(mul) = −2 (exercise 8.5).
  assert.ok(C.regionDeps(C.ifConvert(RC).blocks.IC.ops, RM, { predRead: "write" })
    .some(function (e) { return e.src === "cmp" && e.dst === "mul" && e.latency === -2; }));
});
test("ch8 exercise 8.1: block-by-block expected 7.0 at p = 0.5", function () {
  assert.strictEqual(C.regionPaths(RC, C.scheduleBlocks(RC, RM), RM, RI, { profileCfg: C.condLoop({ hot: 50 }) }).expected, 7);
});
test("ch8 exercise 8.4: MUL latency 2, no renaming: mul@2 commits res at 4 < add's 5; paths 5 / 6, both correct", function () {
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

test("ch8 example registers and Out: val, res; Out = {k, a, b}", function () {
  assert.deepStrictEqual([RC.blocks.B0.ops[0].dst, RC.blocks.B1.ops[0].dst, RC.blocks.B2.ops[0].dst, RC.blocks.B3.ops[0].src[0]],
    ["val", "res", "res", "res"]);
  assert.deepStrictEqual(RC.liveOut, ["k", "a", "b"]);
});
test("ch8 trace selection: succ* counts the exit edge, so a block that mostly leaves the region ends its trace", function () {
  var g = { entry: "A", order: ["A", "B"],
    blocks: { A: { ops: [{ id: "br", opcode: "br", src: ["p"], target: "exit" }], next: "B" }, B: { ops: [], next: "exit" } },
    profile: { "entry>A": 100, "A>exit": 90, "A>B": 10, "B>exit": 10 } };
  assert.deepStrictEqual(C.selectTraces(g).traces, [["A"], ["B"]]);
});

/* Tail duplication with a side entrance whose tail lies inside the copied tail (rigor review D3):
 * trace (A, B, C, D), side entrances (X, B) 30 and the skip edge (B, D) 20. */
function skipCfg() {
  return { entry: "A", order: ["A", "X", "B", "C", "D"],
    blocks: { A: { ops: [{ id: "brA", opcode: "br", dst: null, src: ["p"], target: "X" }], next: "B" },
              X: { ops: [{ id: "x1", opcode: "add", dst: "r", src: ["a", 1] }], next: "B" },
              B: { ops: [{ id: "b1", opcode: "add", dst: "r2", src: ["a", 1] }, { id: "brB", opcode: "br", dst: null, src: ["q"], target: "D" }], next: "C" },
              C: { ops: [{ id: "c1", opcode: "add", dst: "r3", src: ["a", 1] }], next: "D" },
              D: { ops: [{ id: "d1", opcode: "add", dst: "r4", src: ["a", 1] }], next: "exit" } },
    profile: { "entry>A": 100, "A>B": 70, "A>X": 30, "X>B": 30, "B>C": 80, "B>D": 20, "C>D": 80, "D>exit": 100 }, liveOut: [] };
}
test("ch8 tail duplication splits a side entrance from inside the copied tail and conserves flow at every block", function () {
  var td = C.tailDuplicate(skipCfg(), ["A", "B", "C", "D"]), counts = {};
  C.cfgEdges(td.cfg).forEach(function (e) { counts[e.src + ">" + e.dst] = Math.round(e.count * 1e9) / 1e9; });
  assert.deepStrictEqual(counts, { "A>X": 30, "A>B": 70, "X>B′": 30, "B>D′": 14, "B>C": 56, "C>D": 56, "D>exit": 56,
    "B′>D′": 6, "B′>C′": 24, "C′>D′": 24, "D′>exit": 44 });
  // Every profile key is a control edge (or the region entry): no count is left on a redirected edge.
  var keys = {}; Object.keys(counts).forEach(function (k) { keys[k] = true; });
  assert.deepStrictEqual(Object.keys(td.cfg.profile).filter(function (k) { return !keys[k] && k.indexOf("entry>") !== 0; }), []);
  var fin = C.blockFreq(td.cfg), fout = {};
  C.cfgEdges(td.cfg).forEach(function (e) { fout[e.src] = (fout[e.src] || 0) + e.count; });
  Object.keys(fin).forEach(function (b) { assert.ok(Math.abs(fin[b] - fout[b]) < 1e-9, b + ": in " + fin[b] + ", out " + fout[b]); });
});

/* Property 8.5 on a nested region (rigor review D1). B0 {val = x[i]; p = val > 0; br !p -> B3},
 * B1 {q = a > 0; br !q -> B3}, B2 {y[i] = b}, B3 {} -> exit. B1 depends on (B0, B1) and B2 on (B1, B2);
 * the if-converted block is val = x[i]; p = val > 0; (p) q = a > 0; (q) y[i] = b. */
function nestedRegion() {
  return { entry: "B0", order: ["B0", "B1", "B2", "B3"],
    blocks: { B0: { ops: [{ id: "ld", opcode: "load", dst: "val", src: [], array: "x", index: "i" },
                          { id: "cp", opcode: "cmp", dst: "p", src: ["val", 0] },
                          { id: "br0", opcode: "br", dst: null, src: ["p"], neg: true, target: "B3" }], next: "B1" },
              B1: { ops: [{ id: "cq", opcode: "cmp", dst: "q", src: ["a", 0] },
                          { id: "br1", opcode: "br", dst: null, src: ["q"], neg: true, target: "B3" }], next: "B2" },
              B2: { ops: [{ id: "st", opcode: "store", dst: null, src: ["b"], array: "y", index: "i" }], next: "B3" },
              B3: { ops: [], next: "exit" } },
    profile: { "entry>B0": 100, "B0>B1": 50, "B0>B3": 50, "B1>B2": 25, "B1>B3": 25, "B2>B3": 25, "B3>exit": 100 }, liveOut: [] };
}
function nestedIfConverted(predDef, predRead) {   // predRead: "issue" (default) or "write"
  var ops = [{ id: "ld", opcode: "load", dst: "val", src: [], array: "x", index: "i" },
             { id: "cp", opcode: "cmp", dst: "p", src: ["val", 0] },
             { id: "cq", opcode: "cmp", dst: "q", src: ["a", 0], pred: { reg: "p", neg: false }, predDef: predDef },
             { id: "st", opcode: "store", dst: null, src: ["b"], array: "y", index: "i", pred: { reg: "q", neg: false } }];
  var s = C.regionList(ops, C.regionDeps(ops, RM, { predRead: predRead }), RM), len = 0;
  ops.forEach(function (op) { len = Math.max(len, s[op.id] + 1); });
  var cycles = []; for (var c = 0; c < len; c++) cycles.push([]);
  ops.forEach(function (op) { cycles[s[op.id]].push(op); });
  return { starts: s, code: { entry: "IC", blocks: { IC: { cycles: cycles, length: len, next: "exit" } }, predRead: predRead || "issue" } };
}
function nestedInputs() {   // x, a, the value q holds on entry (undefined = never written)
  return [[5, 5, undefined], [5, -1, undefined], [-2, 5, undefined], [-2, 5, 1], [5, -1, 1]].map(function (x) {
    var regs = { i: 0, a: x[1], b: 7 };
    if (x[2] !== undefined) regs.q = x[2];
    return { regs: regs, mem: { x: [x[0]], y: [0] } };
  });
}
test("ch8 property 8.5, nested region: a predicate-defining op that writes false under a false guard keeps every path equal", function () {
  var r = nestedIfConverted(true);
  assert.deepStrictEqual(r.starts, { ld: 0, cp: 2, cq: 3, st: 4 });
  var p = C.regionPaths(nestedRegion(), r.code, RM, nestedInputs());
  assert.deepStrictEqual(p.paths.map(function (x) { return [x.path.join(""), x.observed.mem.y[0], x.ok]; }),
    [["B0B1B2B3", 7, true], ["B0B1B3", 0, true], ["B0B3", 0, true], ["B0B3", 0, true], ["B0B1B3", 0, true]]);
  assert.strictEqual(p.ok, true);
});
test("ch8 property 8.5, nested region, guard read at write time: (p) q and the store guarded by q commit in one cycle, and every path is equal", function () {
  // The edge cq -> st has latency l(cq) - l(st) = 0, so both issue at 3 and commit at 4. The store must read the q
  // that (p) q commits in the same cycle (definition 2.3: writes before reads), not the value q held before.
  var r = nestedIfConverted(true, "write");
  assert.deepStrictEqual(r.starts, { ld: 0, cp: 2, cq: 3, st: 3 });
  var p = C.regionPaths(nestedRegion(), r.code, RM, nestedInputs(), { predRead: "write" });
  assert.deepStrictEqual(p.paths.map(function (x) { return [x.path.join(""), x.observed.mem.y[0], x.ok, x.undefinedGuards.length]; }),
    [["B0B1B2B3", 7, true, 0], ["B0B1B3", 0, true, 0], ["B0B3", 0, true, 0], ["B0B3", 0, true, 0], ["B0B1B3", 0, true, 0]]);
  assert.strictEqual(p.ok, true);
});
test("ch8 property 8.5 counterexample: a nullified predicate-defining op leaves the stale q, and the store runs", function () {
  var p = C.regionPaths(nestedRegion(), nestedIfConverted(false).code, RM, nestedInputs());
  // x = -2 with q = 1 on entry: the original path B0 -> B3 leaves y[0] = 0, the if-converted block writes 7.
  assert.deepStrictEqual([p.paths[3].path.join(""), p.paths[3].reference.mem.y[0], p.paths[3].observed.mem.y[0], p.paths[3].ok],
    ["B0B3", 0, 7, false]);
  // x = -2 with q never written: the store reads an undefined guard, which the executor reports.
  assert.deepStrictEqual([p.paths[2].ok, p.paths[2].undefinedGuards], [false, [{ cycle: 4, op: "st", reg: "q" }]]);
  assert.strictEqual(p.ok, false);
});
test("ch8 executor: an unguarded and a true guarded write to one register in one cycle conflict in both guard modes", function () {
  var cycles = [[{ id: "c", opcode: "cmp", dst: "p", src: ["one", 0] }], [{ id: "m", opcode: "mul", dst: "res", src: ["a", "a"] }], [],
                [{ id: "g", opcode: "add", dst: "res", src: ["a", "b"], pred: { reg: "p", neg: false } }],
                [{ id: "s", opcode: "store", dst: null, src: ["res"], array: "y", index: "i" }]];
  var code = { entry: "X", blocks: { X: { cycles: cycles, length: 5, next: "exit" } } };
  ["issue", "write"].forEach(function (mode) {
    var r = C.regionRun(code, RM, { regs: { i: 0, a: 3, b: 7, one: 1 }, mem: { y: [0] } }, { predRead: mode });
    assert.deepStrictEqual([r.conflicts, r.mem.y], [[{ cycle: 4, location: "res", ops: ["m", "g"] }], [null]], mode);
  });
});
test("ch8 if-converted loop with a hardware loop: II 2 at L0 P2 M3 A3 S6; the sum lives 3 cycles > II, so MVE 2 (EQ); II 3 needs 1", function () {
  var hw = C.ifConvertedLoop({ hwloop: true }), r = C.moduloSchedule(hw, RM);
  assert.deepStrictEqual([r.ii, r.starts], [2, { L: 0, P: 2, M: 3, A: 3, S: 6 }]);
  var lt = C.moduloLifetimes(hw, RM, r.starts, r.ii, "eq");
  assert.deepStrictEqual(lt.filter(function (l) { return l.value === "A"; }).map(function (l) { return [l.start, l.end, l.length]; }), [[4, 7, 3]]);
  assert.strictEqual(C.mveFactor(lt, r.ii), 2);
  var base = C.ifConvertedLoop({}), r3 = C.moduloSchedule(base, RM);
  assert.strictEqual(C.mveFactor(C.moduloLifetimes(base, RM, r3.starts, r3.ii, "eq"), r3.ii), 1);
});
test("ch8 example 8.7, promotion version: p lives until both stores read it, [3, 7) at II 3 and [3, 6) at II 2, so MVE 2 either way (EQ)", function () {
  [[{ promote: true }, 3, { K: 0, L: 0, P: 2, M: 2, A: 4, Sp: 5, Sn: 6 }, [3, 7, 4]],
   [{ promote: true, hwloop: true }, 2, { L: 0, P: 2, M: 2, A: 3, Sp: 5, Sn: 4 }, [3, 6, 3]]].forEach(function (c) {
    var L = C.ifConvertedLoop(c[0]), r = C.moduloSchedule(L, RM), lt = C.moduloLifetimes(L, RM, r.starts, r.ii, "eq");
    assert.deepStrictEqual([r.ii, r.starts], [c[1], c[2]]);
    assert.deepStrictEqual(lt.filter(function (l) { return l.length > r.ii; }).map(function (l) { return [l.value, l.start, l.end, l.length]; }),
      [["P"].concat(c[3])]);
    assert.strictEqual(C.mveFactor(lt, r.ii), 2);
  });
});
test("ch8 hyperblock block selection (Mahlke et al. §3.1): main path (B0,B1,B3) runs 90 times with 6 ops; BSV(B2) = 10/1 · 6/90 = 2/3 per unit K", function () {
  var v = C.blockSelectionValue(RC, ["B0", "B1", "B3"], "B2");
  assert.deepStrictEqual([v.mainFreq, v.mainSize, v.freq, v.size], [90, 6, 10, 1]);
  assert.ok(Math.abs(v.value - 2 / 3) < 1e-12);
});
test("ch8 chapter exercise 8 (optional reading): per-tile engine demand from the chapter 12 durations L 4, T 6, V 2, S 3", function () {
  var A = require(path.join(ROOT, "course", "assets", "engine-accel.js")), d = A.NOMINAL;
  assert.deepStrictEqual([d.L + d.S, d.L + d.L + d.S, d.T, d.V], [7, 11, 6, 2]);
});

/* ---------------------------------------------------------------- ch. 9 loop transformations and memory dependences */
var T9 = C.tinyMachine(), LM9 = C.loopMachine();
function len9(loop, m, s) { var L = 0; loop.ops.forEach(function (op) { L = Math.max(L, s[op.id] + C.extent(m.specs[op.opcode])); }); return L; }
test("ch9 may-alias AXPY (example 4.5): S -> L <1,1> closes L-M-A-S with latency sum 7, so RecMII 7, II 7, T(8) = 7·7 + 7 = 56", function () {
  var l = C.aliasAxpyLoop(1), r = C.moduloSchedule(l, T9);
  assert.deepStrictEqual([r.resMII, r.recMII, r.ii, r.starts], [1, 7, 7, { L: 0, M: 2, A: 5, S: 6 }]);
  assert.strictEqual(7 * r.ii + len9(l, T9, r.starts), 56);
  var f = C.moduloSchedule(C.axpyLoop(), T9);
  assert.strictEqual(7 * f.ii + len9(C.axpyLoop(), T9, f.starts), 14);
});
test("ch9 overlap distance k: II = ceil(7/k) for k = 1..8 (7, 4, 3, 2, 2, 2, 1, 1); T(8) 56, 35, 28, 21, 21, 21, 14, 14", function () {
  var got = [];
  for (var k = 1; k <= 8; k++) { var l = C.aliasAxpyLoop(k), r = C.moduloSchedule(l, T9); got.push([r.recMII, r.ii, 7 * r.ii + len9(l, T9, r.starts)]); }
  assert.deepStrictEqual(got, [[7, 7, 56], [4, 4, 35], [3, 3, 28], [2, 2, 21], [2, 2, 21], [2, 2, 21], [1, 1, 14], [1, 1, 14]]);
});
test("ch9 speculative AXPY: the check Ck on the BR slot, S -> Ck <1,1> and Ck -> S <1,0> form a recurrence of 2, so II 2 at L0 M2 A5 Ck5 S6", function () {
  var l = C.specAxpyLoop(), r = C.moduloSchedule(l, LM9);
  assert.deepStrictEqual([r.resMII, r.recMII, r.ii, r.starts], [1, 2, 2, { L: 0, M: 2, A: 5, Ck: 5, S: 6 }]);
  assert.strictEqual(len9(l, LM9, r.starts), 7);
});
test("ch9 versioning guard: g, t, p on ADD and the branch in a chain, so the loop's first bundle issues at cycle 4", function () {
  assert.strictEqual(C.versionGuardCycles(LM9), 4);
});
test("ch9 pointer AXPY, N = 8, dst = src + k for k = -3..9: restrict loop is wrong exactly for 1 <= k <= 6; versioning (phi: k <= 0 or k >= 7) 18 or 60; speculation 21, or 57/52/47 after recovery for k = 1/2/3", function () {
  var ks = [], seq = [], res = [], ver = [], spe = [], fails = [];
  for (var k = -3; k <= 9; k++) {
    ks.push(k);
    var a = C.axpyWays("sequential", 8, k), b = C.axpyWays("restrict", 8, k), v = C.axpyWays("version", 8, k), p = C.axpyWays("speculate", 8, k);
    assert.ok(a.ok && v.ok && p.ok, "k = " + k);
    seq.push(a.cycles); res.push(b.ok ? b.cycles : "wrong"); ver.push(v.cycles); spe.push(p.cycles);
    fails.push(p.failed ? [p.failed.iter, p.failed.cycle] : null);
  }
  assert.deepStrictEqual(seq, [56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56, 56]);
  assert.deepStrictEqual(res, [14, 14, 14, 14, "wrong", "wrong", "wrong", "wrong", "wrong", "wrong", 14, 14, 14]);
  assert.deepStrictEqual(ver, [18, 18, 18, 18, 60, 60, 60, 60, 60, 60, 18, 18, 18]);
  assert.deepStrictEqual(spe, [21, 21, 21, 21, 57, 52, 47, 21, 21, 21, 21, 21, 21]);
  assert.deepStrictEqual(fails.slice(4, 8), [[1, 7], [2, 9], [3, 11], null]);
});
test("ch9 executor sensitivity: a check placed before the previous store lands misses the alias and the result is wrong", function () {
  // Ck at cycle 4 instead of 5 (II 2): S_{j-1} issued at 2j + 4 writes at 2j + 5, after Ck_j at 2j + 4 has passed.
  var l = C.specAxpyLoop(), st = C.axpyMemory(8, 1), ref = C.axpyReference(8, 1);
  var r = C.axpyTimed(LM9, { n: 8, loop: l, starts: { L: 0, M: 2, A: 5, Ck: 4, S: 6 }, ii: 2, alat: true }, st);
  assert.strictEqual(r.failed, null);
  assert.notDeepStrictEqual(r.mem, ref);
  assert.ok(r.errors.some(function (e) { return /\(V1\)/.test(e); }), "the executor reports the (V1) violation");
});
test("ch9 speculation: at most 3 ALAT entries are alive at once (L to Ck is 5 cycles, II 2), for every g = -3..9", function () {
  var m = [];
  for (var k = -3; k <= 9; k++) m.push(C.axpyWays("speculate", 8, k).alatMax);
  assert.deepStrictEqual(m, [3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3]);
});
test("ch9 pointer AXPY on random memory, N = 0..14, g = -16..16: sequential, versioning and speculation always match; the restrict loop is wrong exactly when 1 <= g <= 6 and N > g", function () {
  var seed = 9091;
  function rnd(n) { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed % n; }
  var bad = [], cases = 0;
  for (var n = 0; n <= 14; n++) for (var g = -16; g <= 16; g++) {
    var vals = [], fill = function (t) { while (vals.length <= t) vals.push(rnd(1 << 20)); return vals[t]; };
    var o = { fill: fill };
    ["sequential", "version", "speculate"].forEach(function (w) { if (!C.axpyWays(w, n, g, o).ok) bad.push([w, n, g]); });
    var wrong = !C.axpyWays("restrict", n, g, o).ok;
    if (wrong !== (g >= 1 && g <= 6 && n > g)) bad.push(["restrict", n, g]);
    cases++;
  }
  assert.deepStrictEqual(bad, []);
  assert.strictEqual(cases, 15 * 33);
});
test("ch9 GEMV unroll-and-jam U = 1..4 with x[j] shared: II = U + 1, cycles per MAC 2, 1.5, 4/3, 1.25; MaxLive issue/LEQ/EQ 7/5/3, 10/7/5, 11/8/6, 13/10/7", function () {
  var got = [];
  for (var U = 1; U <= 4; U++) {
    var g = C.gemvJamLoop(U), r = C.moduloSchedule(g, T9);
    var ml = ["issue", "leq", "eq"].map(function (c) { return C.maxLive(C.moduloLifetimes(g, T9, r.starts, r.ii, c), r.ii).max; });
    got.push([r.resMII, r.recMII, r.ii].concat(ml));
  }
  assert.deepStrictEqual(got, [[2, 1, 2, 7, 5, 3], [3, 1, 3, 10, 7, 5], [4, 1, 4, 11, 8, 6], [5, 1, 5, 13, 10, 7]]);
  var noShare = [1, 2, 3, 4].map(function (U) { return C.moduloSchedule(C.gemvJamLoop(U, { share: false }), T9).ii; });
  assert.deepStrictEqual(noShare, [2, 4, 6, 8]);
});
test("ch9 unroll-and-jam legality by brute force: distance (1,-1) legal only at U = 1; (2,-1) legal at U = 1, 2 and not 3, 4; (0,1) legal at every U", function () {
  assert.deepStrictEqual([1, 2, 3].map(function (U) { return C.jamViolations(4, 4, U, [[1, -1]]).length; }), [0, 6, 6]);
  assert.deepStrictEqual([1, 2, 3, 4].map(function (U) { return C.jamViolations(6, 4, U, [[2, -1]]).length; }), [0, 0, 6, 6]);
  assert.deepStrictEqual([1, 2, 3, 4].map(function (U) { return C.jamViolations(6, 4, U, [[0, 1]]).length; }), [0, 0, 0, 0]);
  assert.deepStrictEqual(C.jamViolations(4, 4, 2, [[1, -1]])[0], { from: [0, 1], to: [1, 0], dist: [1, -1] });
  assert.deepStrictEqual(C.jamOrder(4, 4, 2).slice(0, 6), [[0, 0], [1, 0], [0, 1], [1, 1], [0, 2], [1, 2]]);
});
test("ch9 example 4.10 normalized (a[i+1][j] = a[i][j+1] + 1): the jammed order with U = 2 changes the array, U = 1 does not", function () {
  var init = [];
  for (var i = 0; i < 5; i++) { init.push([]); for (var j = 0; j < 4; j++) init[i].push(10 * i + j); }
  function stmt(a, i, j) { a[i + 1][j] = a[i][j + 1] + 1; }   // i < N1 = 4, j < N2 = 3, a is 5 x 4
  assert.strictEqual(C.runNest(4, 3, 1, init, stmt).same, true);
  var r = C.runNest(4, 3, 2, init, stmt);
  assert.strictEqual(r.same, false);
  assert.deepStrictEqual([r.original[1][1], r.original[2][0], r.jammed[2][0]], [3, 4, 12]);
});
test("ch9 scalar replacement on example 4.9: II 3 -> 2 (ResMII 2 -> 1 from bank1, RecMII 3 -> 2); MVE issue/LEQ/EQ 2/1/1 -> 3/2/1", function () {
  var b = C.shiftLoop(), a = C.shiftLoop({ replaced: true });
  var rb = C.moduloSchedule(b, T9), ra = C.moduloSchedule(a, T9);
  assert.deepStrictEqual([rb.resMII, rb.recMII, rb.ii, rb.starts], [2, 3, 3, { Ld: 0, M: 2, St: 5 }]);
  assert.deepStrictEqual([ra.resMII, ra.recMII, ra.ii, ra.starts], [1, 2, 2, { M: 0, St: 3 }]);
  function mve(l, r) { return ["issue", "leq", "eq"].map(function (c) { return C.mveFactor(C.moduloLifetimes(l, T9, r.starts, r.ii, c), r.ii); }); }
  assert.deepStrictEqual([mve(b, rb), mve(a, ra)], [[2, 1, 1], [3, 2, 1]]);
});
test("ch9 back-substitution of R -> R <3,1>: depth U = 1, 2, 3 gives II 3, 2, 1; MVE (issue) 2, 3, 4", function () {
  var got = [1, 2, 3].map(function (U) {
    var l = C.backSubstLoop(U), r = C.moduloSchedule(l, T9);
    return [r.recMII, r.ii, C.mveFactor(C.moduloLifetimes(l, T9, r.starts, r.ii, "issue"), r.ii)];
  });
  assert.deepStrictEqual(got, [[3, 3, 2], [2, 2, 3], [1, 1, 4]]);
});
test("ch9 modulo widget list (data-kernels=loops): every kernel schedules; the default list is unchanged", function () {
  assert.deepStrictEqual(C.KERNELS, ["axpy", "axpy-shared", "axpy-mul3", "recurrence", "dot"]);
  assert.deepStrictEqual(C.LOOP_KERNELS.map(function (k) { var K = C.loopKernel(k); return [k, C.moduloSchedule(K.loop, K.machine).ii]; }),
    [["axpy", 1], ["axpy-alias", 7], ["axpy-alias4", 2], ["axpy-spec", 2], ["gemv1", 2], ["gemv2", 3], ["gemv4", 5], ["gemv4-noshare", 8],
     ["shift", 3], ["shift-replaced", 2], ["backsub2", 2], ["backsub3", 1]]);
});
test("ch9 exercises: alias AXPY with MUL latency 4 has RecMII 8, II 8, T(8) 64; the fast II-1 schedule also meets S -> L <1,7>", function () {
  var m4 = C.tinyMachine({ mulLat: 4 }), l = C.aliasAxpyLoop(1);
  l.edges.forEach(function (e) { if (e.src === "M") e.latency = 4; });   // loop edges carry their own latencies
  var r = C.moduloSchedule(l, m4);
  assert.deepStrictEqual([r.recMII, r.ii, 7 * r.ii + len9(l, m4, r.starts)], [8, 8, 64]);
  var f = C.moduloSchedule(C.axpyLoop(), T9);
  assert.deepStrictEqual(C.validateModulo(C.aliasAxpyLoop(7), T9, f.starts, f.ii), []);
  assert.ok(C.validateModulo(C.aliasAxpyLoop(6), T9, f.starts, f.ii).length > 0);
});
test("ch9 exercises: phi = (g <= 0 or g >= 4) needs the fast loop rescheduled with S -> L <1,4> (II 2, g = 5 takes 4 + 21 = 25); the II-1 loop under that phi is wrong for g = 4..6", function () {
  var v = C.axpyWays("version", 8, 5, { m: 4, fastDistance: 4 });
  assert.deepStrictEqual([v.ok, v.fast, v.ii, v.cycles], [true, true, 2, 25]);
  var bad = [4, 5, 6, 7].map(function (g) { return C.axpyWays("version", 8, g, { m: 4 }).ok; });
  assert.deepStrictEqual(bad, [false, false, false, true]);
});
test("ch9 exercises: a check that can stop the store in its own cycle (Ck -> S latency 0) gives II 1 and T(8) 14", function () {
  var l = C.specAxpyLoop({ gate: 0 }), r = C.moduloSchedule(l, LM9);
  assert.deepStrictEqual([r.recMII, r.ii, r.starts, 7 * r.ii + len9(l, LM9, r.starts)], [1, 1, { L: 0, M: 2, A: 5, Ck: 6, S: 6 }, 14]);
});
test("ch9 exercises: GEMV on a machine whose add has latency 4: II 4, 4, 4, 5 for U = 1..4 (MAC 4, 2, 4/3, 5/4); U = 10 gives II 11", function () {
  var m = C.tinyMachine(); m.specs.add = { latency: 4, uses: [{ resource: "ADD", offset: 0, duration: 1, amount: 1 }] };
  assert.deepStrictEqual([1, 2, 3, 4].map(function (U) { var r = C.moduloSchedule(C.gemvJamLoop(U, { addLat: 4 }), m); return [r.recMII, r.ii]; }),
    [[4, 4], [4, 4], [4, 4], [4, 5]]);
  assert.strictEqual(C.moduloSchedule(C.gemvJamLoop(10), T9, { maxII: 16 }).ii, 11);
});
test("ch9 exercises: prefix sum y[i] = y[i-1] + x[i]: II 4 (RecMII 4, ResMII 2); with the y load replaced, II 1", function () {
  var before = { ops: [{ id: "Ly", opcode: "load", array: "y" }, { id: "Lx", opcode: "load", array: "x" }, { id: "A", opcode: "add" }, { id: "St", opcode: "store", array: "y" }],
                 edges: [{ src: "Ly", dst: "A", latency: 2, distance: 0 }, { src: "Lx", dst: "A", latency: 2, distance: 0 }, { src: "A", dst: "St", latency: 1, distance: 0 },
                         { src: "St", dst: "Ly", latency: 1, distance: 1, reason: "memory" }] };
  var after = { ops: [{ id: "Lx", opcode: "load", array: "x" }, { id: "A", opcode: "add" }, { id: "St", opcode: "store", array: "y" }],
                edges: [{ src: "Lx", dst: "A", latency: 2, distance: 0 }, { src: "A", dst: "St", latency: 1, distance: 0 }, { src: "A", dst: "A", latency: 1, distance: 1 }] };
  var rb = C.moduloSchedule(before, T9), ra = C.moduloSchedule(after, T9);
  assert.deepStrictEqual([rb.resMII, rb.recMII, rb.ii, ra.resMII, ra.recMII, ra.ii], [2, 4, 4, 1, 1, 1]);
});
test("ch9 exercises: distance (3,-2) is legal for U = 2, 3 and illegal for U = 4", function () {
  assert.deepStrictEqual([2, 3, 4].map(function (U) { return C.jamViolations(8, 4, U, [[3, -2]]).length > 0; }), [false, false, true]);
});
test("ch9 exercise: N1 = 5, N2 = 2, U = 2 runs (0,0) (1,0) (0,1) (1,1) (2,0) (3,0) (2,1) (3,1) (4,0) (4,1); distance (1,-1) reverses (0,1)->(1,0) and (2,1)->(3,0) only", function () {
  assert.deepStrictEqual(C.jamOrder(5, 2, 2), [[0, 0], [1, 0], [0, 1], [1, 1], [2, 0], [3, 0], [2, 1], [3, 1], [4, 0], [4, 1]]);
  assert.deepStrictEqual(C.jamViolations(5, 2, 2, [[1, -1]]).map(function (v) { return [v.from, v.to]; }), [[[0, 1], [1, 0]], [[2, 1], [3, 0]]]);
});
test("ch9 definition 9.8, i < d: a store earlier in the same iteration counts. Counterexample S1: q[0] = 100 + i; v: t = q[i]; w: q[i+1] = t + 1 (d = 1, N = 3)", function () {
  var ops = [{ id: "S1", kind: "store", addr: function () { return 0; }, val: function (r, i) { return 100 + i; } },
             { id: "v", kind: "load", addr: function (i) { return i; } },
             { id: "w", kind: "store", addr: function (i) { return i + 1; }, val: function (r) { return r("v") + 1; } }];
  var run = C.scalarReplaceRun(ops, 3, [5, 6, 7, 8, 9], "v", "w", 1);
  assert.deepStrictEqual([run.original, run.replaced], [[102, 101, 102, 103, 9], [102, 6, 7, 8, 9]]);
  // S1 of iteration 0 writes q[0] before v_0 reads it; the condition of definition 9.8 must reject the replacement.
  assert.deepStrictEqual(C.scalarReplaceCheck(ops, 3, "v", "w", 1), { ok: false, why: "store between", iter: 0, store: ["S1", 0] });
  // without S1 the same replacement is allowed and keeps the result
  var ops2 = ops.slice(1);
  assert.ok(C.scalarReplaceCheck(ops2, 3, "v", "w", 1).ok);
  assert.ok(C.scalarReplaceRun(ops2, 3, [5, 6, 7, 8, 9], "v", "w", 1).same);
});
test("ch9 property 9.7 (a) on random bodies: whenever the conditions of definition 9.8 hold, the loop with v removed leaves the same memory", function () {
  var seed = 777;
  function rnd(n) { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed % n; }
  var accepted = 0, rejectedDiffer = 0, broken = [];
  for (var t = 0; t < 6000; t++) {
    var n = rnd(7), len = 2 + rnd(4), ops = [], loads = [];
    for (var k = 0; k < len; k++) {
      var a = rnd(2), b = rnd(4), kind = ["load", "store", "calc"][rnd(3)], prev = ops.map(function (o) { return o.id; });
      if (kind === "calc" && !prev.length) kind = "load";
      var src = prev.length ? prev[rnd(prev.length)] : null, c = 1 + rnd(5);
      var op = { id: "o" + k, kind: kind };
      if (kind !== "calc") op.addr = (function (a, b) { return function (i) { return a * i + b; }; })(a, b);
      if (kind !== "load") op.val = (function (src, c, k) { return function (r, i) { return src ? Math.imul(r(src), c) + i : 100 * k + i; }; })(src, c, k);
      ops.push(op);
      if (kind === "load") loads.push(op.id);
    }
    if (!loads.length) continue;
    var v = loads[rnd(loads.length)], others = ops.filter(function (o) { return o.kind !== "calc" && o.id !== v; });
    if (!others.length) continue;
    var w = others[rnd(others.length)].id, d = rnd(3), mem0 = [];
    for (var q = 0; q < 2 * n + 12; q++) mem0.push(rnd(1000));
    var chk = C.scalarReplaceCheck(ops, n, v, w, d);
    if (chk.why === "shape") continue;   // d = 0 needs w before v in the body
    var run = C.scalarReplaceRun(ops, n, mem0, v, w, d);
    if (chk.ok) { accepted++; if (!run.same) broken.push(t); }
    else if (!run.same) rejectedDiffer++;
  }
  assert.deepStrictEqual(broken, []);
  assert.ok(accepted >= 300 && rejectedDiffer >= 300, "non-vacuous: " + accepted + " accepted, " + rejectedDiffer + " rejected with a different result");
});
test("ch9 example 9.5 values: y[i+2] = 3*y[i] with the load of y[i] replaced by the product of iteration i - 2 (d = 2) keeps the array for N = 0..12 on random data", function () {
  var seed = 4242;
  function rnd(n) { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed % n; }
  var ops = [{ id: "Ld", kind: "load", addr: function (i) { return i; } },
             { id: "M", kind: "calc", val: function (r) { return Math.imul(r("Ld"), 3); } },
             { id: "St", kind: "store", addr: function (i) { return i + 2; }, val: function (r) { return r("M"); } }];
  for (var t = 0; t < 400; t++) {
    var n = t % 13, mem0 = [];
    for (var q = 0; q < n + 2; q++) mem0.push(rnd(1 << 30));
    assert.ok(C.scalarReplaceCheck(ops, n, "Ld", "St", 2).ok);
    assert.ok(C.scalarReplaceRun(ops, n, mem0, "Ld", "St", 2).same, "N = " + n);
  }
});
test("ch9 property 9.8 (a): back-substitution of acc = acc * a keeps every acc_i with 32-bit wrap-around multiplication (U = 1..4, N = 0..13); with doubles the values can differ", function () {
  var seed = 31337;
  function rnd(n) { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed % n; }
  var differ = 0;
  for (var t = 0; t < 2000; t++) {
    var U = 1 + rnd(4), n = rnd(14);
    assert.ok(C.backSubstValues(n, U, rnd(1 << 30) | 1, rnd(1 << 30) | 1, Math.imul).same, "int32 U = " + U + ", N = " + n);
    if (!C.backSubstValues(6, 3, 1 + rnd(1000) / 997, 1 + rnd(1000) / 991, function (x, y) { return x * y; }).same) differ++;
  }
  assert.ok(differ > 0, "double multiplication is not associative on some inputs");
});
test("ch9 GCD test: x[2i+3] and x[2i] never meet (gcd 2 does not divide -3); x[2i] and x[2i+4] may", function () {
  assert.deepStrictEqual([C.gcdTest(2, 3, 2, 0), C.gcdTest(2, 0, 2, 4)], [false, true]);
});

/* ---------------------------------------------------------------- chapter 10: clusters */
/* Bank attachment was generalized from opcode names (load/store) to a spec flag. A spec without the flag
 * keeps the old rule, so every machine and op that existed before chapter 10 reserves exactly as before. */
function legacyReservations(op, machine) {
  var out = [["issue", 0, 1]];
  machine.specs[op.opcode].uses.forEach(function (u) {
    for (var off = u.offset; off < u.offset + u.duration; off++) out.push([u.resource, off, u.amount]);
  });
  if ((op.opcode === "load" || op.opcode === "store") && op.array != null && Object.prototype.hasOwnProperty.call(machine.banks, op.array))
    out.push([machine.banks[op.array], 0, 1]);
  return out;
}
test("ch10 bank generalization: reservations of every pre-chapter-10 machine and op equal the old load/store rule", function () {
  var machines = [C.tinyMachine(), C.tinyMachine({ shared: true }), C.tinyMachine({ mulInterval: 3 }),
                  C.tinyMachine({ ldLat: 3, mulLat: 4 }), C.regionMachine()];
  var ops = C.axpy(8).ops.concat(C.greedyTrap().ops);
  C.KERNELS.forEach(function (k) { ops = ops.concat(C.moduloKernel(k).loop.ops); });
  [{}, { promote: true }, { hwloop: true }, { promote: true, hwloop: true }].forEach(function (o) {
    ops = ops.concat(C.ifConvertedLoop(o).ops);
  });
  var cfg = C.condLoop();
  Object.keys(cfg.blocks).forEach(function (b) { ops = ops.concat(cfg.blocks[b].ops); });
  var n = 0;
  machines.forEach(function (m) {
    ops.forEach(function (op) {
      if (!Object.prototype.hasOwnProperty.call(m.specs, op.opcode)) return;
      assert.deepStrictEqual(C.reservations(op, m), legacyReservations(op, m)); n++;
    });
  });
  assert.ok(n > 100);
});
var CM = C.clusterMachine();
function clusterRun(loop, kappa, o, m) {
  var a = C.assignLoop(loop, m || CM, kappa, o), r = C.clusterModulo(a);
  assert.deepStrictEqual(C.clusterLegal(a, r.starts, r.ii), []);
  return { a: a, r: r, moves: a.copies + a.paths };
}
function allOn(loop, k) { var x = {}; loop.ops.forEach(function (op) { x[op.id] = k; }); return x; }
var SPLIT2 = { L: 0, M: 0, A: 0, S: 0, "L'": 1, "M'": 1, "A'": 1, "S'": 1 };
var DOT_SPLIT2 = { Lx: 0, Ly: 0, M: 0, A: 0, "Lx'": 1, "Ly'": 1, "M'": 1, "A'": 1 };
test("ch10 clustered example machine: units LD0..ST1, shared bank0/bank1 and issue 8, paths X0>1, X1>0, copy latency 1; a load on cluster 1 takes the bank of x", function () {
  assert.strictEqual(CM.issueWidth, 8);
  assert.deepStrictEqual(Object.keys(CM.capacities).sort(),
    ["ADD0", "ADD1", "LD0", "LD1", "MUL0", "MUL1", "ST0", "ST1", "X0>1", "X1>0", "bank0", "bank1"]);
  assert.deepStrictEqual(C.reservations({ id: "L'", opcode: "load.1", array: "x" }, CM), [["issue", 0, 1], ["LD1", 0, 1], ["bank0", 0, 1]]);
  assert.deepStrictEqual(C.reservations({ id: "c", opcode: "copy.1>0" }, CM), [["issue", 0, 1], ["X1>0", 0, 1]]);
  assert.strictEqual(CM.specs["copy.1>0"].latency, 1);
});
test("ch10 AXPY: one cluster II 1; unrolled twice, one iteration per cluster II 2 (bank0 2/1, bank1 2/1, units 1/1) = 1 cycle per iteration, same as all on cluster 0; merged machine 2", function () {
  var one = clusterRun(C.axpyLoop(), { L: 0, M: 0, A: 0, S: 0 });
  assert.deepStrictEqual([one.r.resMII, one.r.recMII, one.r.ii], [1, 0, 1]);
  var two = clusterRun(C.axpyUnrolled2(), SPLIT2), d = {};
  two.r.demand.forEach(function (x) { d[x.resource] = x.demand + "/" + x.capacity; });
  assert.deepStrictEqual([two.r.resMII, two.r.recMII, two.r.ii, two.moves], [2, 0, 2, 0]);
  assert.deepStrictEqual([d.bank0, d.bank1, d.LD0, d.LD1, d.MUL0, d.ST1], ["2/1", "2/1", "1/1", "1/1", "1/1", "1/1"]);
  assert.deepStrictEqual(two.r.starts, { L: 0, M: 2, A: 5, S: 6, "L'": 1, "M'": 3, "A'": 6, "S'": 7 });
  assert.strictEqual(clusterRun(C.axpyUnrolled2(), allOn(C.axpyUnrolled2(), 0)).r.ii, 2);
  var mm = C.moduloSchedule(C.axpyUnrolled2(), C.mergedMachine());
  assert.deepStrictEqual([mm.resMII, mm.ii], [2, 2]);
});
test("ch10 AXPY without the bank on clustered loads (the old opcode-name rule) gives the wrong II 1 = 0.5 cycle per iteration", function () {
  var m = C.clusterMachine();
  Object.keys(m.specs).forEach(function (k) { m.specs[k].memory = false; });
  var a = C.assignLoop(C.axpyUnrolled2(), m, SPLIT2), r = C.clusterModulo(a);
  assert.deepStrictEqual([r.resMII, r.ii], [1, 1]);
});
test("ch10 AXPY with MUL occupancy 3: one cluster II 3, unrolled twice one iteration per cluster II 3 (1.5 per iteration, MUL0 and MUL1 3/1), all on cluster 0 II 6, merged 3", function () {
  var m3 = C.clusterMachine({ mulInterval: 3 });
  assert.strictEqual(clusterRun(C.axpyLoop(), { L: 0, M: 0, A: 0, S: 0 }, null, m3).r.ii, 3);
  assert.strictEqual(clusterRun(C.axpyUnrolled2(), SPLIT2, null, m3).r.ii, 3);
  assert.strictEqual(clusterRun(C.axpyUnrolled2(), allOn(C.axpyUnrolled2(), 0), null, m3).r.ii, 6);
  assert.strictEqual(C.moduloSchedule(C.axpyUnrolled2(), C.mergedMachine({ mulInterval: 3 })).ii, 3);
});
test("ch10 dot product, table 10.3: one cluster II 2; accumulators split II 2 per two elements; loads split II 1 with one copy; accumulator moved II 4 (RecMII 4)", function () {
  var one = clusterRun(C.dotLoop(), allOn(C.dotLoop(), 0));
  assert.deepStrictEqual([one.r.resMII, one.r.recMII, one.r.ii, one.moves], [2, 1, 2, 0]);
  assert.deepStrictEqual(one.r.starts, { Lx: 0, Ly: 1, M: 3, A: 6 });
  var acc = clusterRun(C.dotUnrolled2(true), DOT_SPLIT2);
  assert.deepStrictEqual([acc.r.resMII, acc.r.recMII, acc.r.ii, acc.moves], [2, 1, 2, 0]);
  var ld = clusterRun(C.dotLoop(), { Lx: 0, Ly: 1, M: 0, A: 0 });
  assert.deepStrictEqual([ld.r.resMII, ld.r.recMII, ld.r.ii, ld.moves], [1, 1, 1, 1]);
  assert.deepStrictEqual(ld.r.starts, { Lx: 0, Ly: 0, M: 3, A: 6, "cp(Ly)": 2 });
  var mv = clusterRun(C.dotUnrolled2(false), DOT_SPLIT2);
  assert.deepStrictEqual([mv.r.resMII, mv.r.recMII, mv.r.ii, mv.moves], [2, 4, 4, 2]);
  assert.deepStrictEqual(mv.r.starts, { Lx: 0, Ly: 1, M: 3, A: 6, "Lx'": 1, "Ly'": 0, "M'": 3, "A'": 8, "cp(A)": 7, "cp(A')": 9 });
  var mm = C.mergedMachine();
  assert.deepStrictEqual([C.moduloSchedule(C.dotLoop(), mm).ii, C.moduloSchedule(C.dotUnrolled2(false), mm).ii], [1, 2]);
});
test("ch10 transfer by path: loads split II 1 (M at 2); accumulator moved with path latency 0 RecMII 2, II 2; with path latency 1 RecMII 4, II 4; copy latency 2 RecMII 6", function () {
  var ld = clusterRun(C.dotLoop(), { Lx: 0, Ly: 1, M: 0, A: 0 }, { transfer: "path" });
  assert.deepStrictEqual([ld.r.ii, ld.a.paths, ld.r.starts], [1, 1, { Lx: 0, Ly: 0, M: 2, A: 5 }]);
  var p0 = clusterRun(C.dotUnrolled2(false), DOT_SPLIT2, { transfer: "path" });
  assert.deepStrictEqual([p0.r.recMII, p0.r.ii, p0.a.paths], [2, 2, 2]);
  var p1 = clusterRun(C.dotUnrolled2(false), DOT_SPLIT2, { transfer: "path" }, C.clusterMachine({ pathLat: 1 }));
  assert.deepStrictEqual([p1.r.recMII, p1.r.ii], [4, 4]);
  var c2 = clusterRun(C.dotUnrolled2(false), DOT_SPLIT2, null, C.clusterMachine({ copyLat: 2 }));
  assert.deepStrictEqual([c2.r.recMII, c2.r.ii], [6, 6]);
});
test("ch10 operand-location check: a cross read without path or copy, and more path operands than perOp, are reported", function () {
  var a = C.assignLoop(C.dotLoop(), CM, { Lx: 0, Ly: 1, M: 0, A: 0 }, { transfer: "none" });
  assert.deepStrictEqual(C.clusterOperands(a), ["M (cluster 0) reads Ly of cluster 1 without a path or copy"]);
  var b = C.assignLoop(C.dotLoop(), C.clusterMachine({ perOp: 0 }), { Lx: 0, Ly: 1, M: 0, A: 0 }, { transfer: "path" });
  assert.deepStrictEqual(C.clusterOperands(b), ["M: 1 path operands > 0"]);
});
test("ch10 algorithm 10.1: top-down on dot gives the load split (II 1); bottom-up on the twice-unrolled dot with one accumulator gives II 2 with the bound cost and II 4 with ResMII alone", function () {
  var g = C.greedyAssign(C.dotLoop(), CM);
  assert.deepStrictEqual(g.kappa, { Lx: 0, Ly: 1, M: 0, A: 0 });
  var up = ["A'", "A", "M'", "M", "Ly'", "Lx'", "Ly", "Lx"], d2 = C.dotUnrolled2(false);
  var b = C.greedyAssign(d2, CM, { order: up }), r = C.greedyAssign(d2, CM, { order: up, cost: "resource" });
  assert.deepStrictEqual(b.kappa, { "A'": 0, A: 0, "M'": 0, M: 0, "Ly'": 0, "Lx'": 0, Ly: 1, Lx: 1 });
  assert.deepStrictEqual(b.steps[1].tried.map(function (t) { return [t.res, t.rec, t.bound, t.moves]; }), [[2, 2, 2, 0], [1, 4, 4, 2]]);
  assert.deepStrictEqual(r.kappa, { "A'": 0, A: 1, "M'": 0, M: 1, "Ly'": 0, "Lx'": 0, Ly: 1, Lx: 1 });
  var rb = clusterRun(d2, b.kappa), rr = clusterRun(d2, r.kappa);
  assert.deepStrictEqual([rb.r.ii, rb.r.recMII, rb.moves, rr.r.ii, rr.r.recMII, rr.moves], [2, 2, 2, 4, 4, 2]);
});

test("ch10 exercise 10.1: dot with M and A on cluster 1 needs one copy cp(Lx) into cluster 1, ResMII 1, RecMII 1, II 1", function () {
  var r = clusterRun(C.dotLoop(), { Lx: 0, Ly: 1, M: 1, A: 1 });
  assert.deepStrictEqual([r.r.resMII, r.r.recMII, r.r.ii, r.moves], [1, 1, 1, 1]);
  assert.deepStrictEqual(r.a.loop.ops.filter(function (op) { return op.base === "copy"; }).map(function (op) { return [op.id, op.from, op.cluster]; }), [["cp(Lx)", 0, 1]]);
});
test("ch10 x and y in the same bank: AXPY unrolled twice, one iteration per cluster, II 4 (bank0 4/1) = 2 per iteration, as on one cluster", function () {
  var r = clusterRun(C.axpyUnrolled2(), SPLIT2, null, C.clusterMachine({ shared: true }));
  assert.deepStrictEqual([r.r.resMII, r.r.ii], [4, 4]);
  assert.strictEqual(C.moduloSchedule(C.axpyLoop(), C.tinyMachine({ shared: true })).ii, 2);
});
test("ch10 algorithm 10.1 by hand (exercise 10.4): top-down on dot, candidate (bound, moves) per cluster: Lx (1,0)/(1,0), Ly (2,0)/(1,0), M (1,1)/(1,1), A (1,1)/(1,2)", function () {
  var g = C.greedyAssign(C.dotLoop(), CM);
  assert.deepStrictEqual(g.steps.map(function (st) { return [st.op].concat(st.tried.map(function (t) { return t.bound + "," + t.moves; })); }),
    [["Lx", "1,0", "1,0"], ["Ly", "2,0", "1,0"], ["M", "1,1", "1,1"], ["A", "1,1", "1,2"]]);
});
test("ch10 algorithm 10.1 on AXPY unrolled twice in program order puts everything on cluster 0 (ties go to the smaller cluster); II 2 as with the split", function () {
  var g = C.greedyAssign(C.axpyUnrolled2(), CM);
  assert.deepStrictEqual(g.kappa, allOn(C.axpyUnrolled2(), 0));
  assert.strictEqual(clusterRun(C.axpyUnrolled2(), g.kappa).r.ii, 2);
});

test("ch10 table 10.4: load split at II 1, cycle 6 issues Lx and Ly of iteration 6, cp(Ly) of 4, M of 3, A of 0; the MRT has one op per unit, path and bank, issue 5/8", function () {
  var r = clusterRun(C.dotLoop(), { Lx: 0, Ly: 1, M: 0, A: 0 });
  assert.deepStrictEqual(["Lx", "Ly", "cp(Ly)", "M", "A"].map(function (id) { return 6 - r.r.starts[id]; }), [6, 6, 4, 3, 0]);
  var rows = {};
  C.mrt(r.a.loop, r.a.machine, r.r.starts, r.r.ii).forEach(function (x) { rows[x.resource] = x.cells[0].length + "/" + x.capacity; });
  assert.deepStrictEqual(rows, { issue: "5/8", LD0: "1/1", bank0: "1/1", LD1: "1/1", bank1: "1/1", "X1>0": "1/1", MUL0: "1/1", ADD0: "1/1" });
});
test("ch10 property 10.3 on example 10.4: along the bottom-up run the chosen bound never decreases (bound cost 1,2,2,2,2,2,2,2; ResMII-only cost reaches RecMII 4 once A sits on cluster 1)", function () {
  var up = ["A'", "A", "M'", "M", "Ly'", "Lx'", "Ly", "Lx"], d2 = C.dotUnrolled2(false);
  var b = C.greedyAssign(d2, CM, { order: up });
  assert.deepStrictEqual(b.steps.map(function (st) { return st.tried[st.chosen].bound; }), [1, 2, 2, 2, 2, 2, 2, 2]);
  var r = C.greedyAssign(d2, CM, { order: up, cost: "resource" }), k = {};
  up.slice(0, 2).forEach(function (id) { k[id] = r.kappa[id]; });
  var part = { ops: d2.ops.filter(function (op) { return op.id === "A" || op.id === "A'"; }),
               edges: d2.edges.filter(function (e) { return (e.src === "A" || e.src === "A'") && (e.dst === "A" || e.dst === "A'"); }) };
  assert.strictEqual(C.recurrenceBound(C.assignLoop(part, CM, k).loop), 4);
});

test("ch10 table 10.5: MaxLive per cluster (EQ / issue contract): one cluster 3/0, 7/0; accumulators split 3/3, 7/7; loads split 5/1, 12/3; accumulator moved 3/3, 5/5", function () {
  function ml(loop, kappa) {
    var r = clusterRun(loop, kappa);
    return [C.clusterMaxLive(r.a, r.r.starts, r.r.ii, "eq").perCluster, C.clusterMaxLive(r.a, r.r.starts, r.r.ii, "issue").perCluster];
  }
  assert.deepStrictEqual(ml(C.dotLoop(), allOn(C.dotLoop(), 0)), [[3, 0], [7, 0]]);
  assert.deepStrictEqual(ml(C.dotUnrolled2(true), DOT_SPLIT2), [[3, 3], [7, 7]]);
  assert.deepStrictEqual(ml(C.dotLoop(), { Lx: 0, Ly: 1, M: 0, A: 0 }), [[5, 1], [12, 3]]);
  assert.deepStrictEqual(ml(C.dotUnrolled2(false), DOT_SPLIT2), [[3, 3], [5, 5]]);
});

/* ---- chapter 10, independent review: counterexamples and search robustness ---- */
test("ch10 the bank flag is new: no spec of a pre-chapter-10 machine declares memory, so the old load/store rule applies to all of them", function () {
  [C.tinyMachine(), C.tinyMachine({ shared: true }), C.tinyMachine({ mulInterval: 3 }), C.tinyMachine({ ldLat: 3, mulLat: 4 }),
   C.regionMachine()].forEach(function (m) {
    Object.keys(m.specs).forEach(function (k) { assert.ok(!Object.prototype.hasOwnProperty.call(m.specs[k], "memory"), k); });
  });
});
test("ch10 definition 10.1 connects every pair directly: a path of capacity 0 is rejected", function () {
  assert.throws(function () { C.clusterMachine({ pathCap: 0 }); }, /path capacity/);
});
test("ch10 (P): two path reads from one cluster over a path of capacity 1 are a violation even when m_x = 2 (no II can schedule them); a copy is not a path read (m_x = 0 still allows the copy load split, II 1)", function () {
  var a = C.assignLoop(C.dotLoop(), C.clusterMachine({ perOp: 2 }), { Lx: 1, Ly: 1, M: 0, A: 0 }, { transfer: "path" });
  assert.deepStrictEqual(C.clusterOperands(a), ["M: 2 path operands from cluster 1 > capacity 1 of X1>0"]);
  assert.strictEqual(C.clusterModulo(a).status, "operand_violation");
  var b = C.assignLoop(C.dotLoop(), C.clusterMachine({ perOp: 0 }), { Lx: 0, Ly: 1, M: 0, A: 0 });
  assert.deepStrictEqual(C.clusterOperands(b), []);
  assert.strictEqual(C.clusterModulo(b).ii, 1);
});
test("ch10 algorithm 10.1 with path reads (review counterexample): bottom-up on the twice-unrolled dot no longer returns Lx and Ly on cluster 1 (M would read two operands over one path); that candidate costs infinity, the result is (P)-legal, II 3", function () {
  var up = ["A'", "A", "M'", "M", "Ly'", "Lx'", "Ly", "Lx"], d2 = C.dotUnrolled2(false);
  var g = C.greedyAssign(d2, CM, { order: up, transfer: "path" }), last = g.steps[7].tried;
  assert.deepStrictEqual([last[0].bound, last[1].bound, last[1].violations], [3, Infinity, ["M: 2 path operands > 1", "M: 2 path operands from cluster 1 > capacity 1 of X1>0"]]);
  assert.deepStrictEqual(g.kappa, { "A'": 0, A: 0, "M'": 0, M: 0, "Ly'": 0, "Lx'": 0, Ly: 1, Lx: 0 });
  var r = clusterRun(d2, g.kappa, { transfer: "path" });
  assert.deepStrictEqual([g.bound, r.r.resMII, r.r.recMII, r.r.ii], [3, 3, 2, 3]);
});
test("ch10 example 10.4 step table: per step and cluster (ResMII, RecMII, moves) of the bottom-up run with the bound cost", function () {
  var up = ["A'", "A", "M'", "M", "Ly'", "Lx'", "Ly", "Lx"];
  var g = C.greedyAssign(C.dotUnrolled2(false), CM, { order: up });
  assert.deepStrictEqual(g.steps.map(function (st) {
    return [st.op, st.tried.map(function (t) { return [t.res, t.rec, t.moves]; }), st.chosen];
  }), [["A'", [[1, 0, 0], [1, 0, 0]], 0], ["A", [[2, 2, 0], [1, 4, 2]], 0], ["M'", [[2, 2, 0], [2, 2, 1]], 0],
       ["M", [[2, 2, 0], [2, 2, 1]], 0], ["Ly'", [[2, 2, 0], [2, 2, 1]], 0], ["Lx'", [[2, 2, 0], [2, 2, 1]], 0],
       ["Ly", [[3, 2, 0], [2, 2, 1]], 1], ["Lx", [[3, 2, 1], [2, 2, 2]], 1]]);
});
function allAssignments(loop, m, o, f) {
  var ids = loop.ops.map(function (op) { return op.id; });
  for (var b = 0; b < (1 << ids.length); b++) {
    var k = {};
    ids.forEach(function (id, i) { k[id] = (b >> i) & 1; });
    var a = C.assignLoop(loop, m, k, o);
    if (C.clusterOperands(a).length === 0) f(a, k);
  }
}
test("ch10 clusterModulo finds II = MII for every (P)-legal assignment of dot, dot2, dot2split, axpy2 under copy, path 0 and path 1 (before the review fix, 154/122/158 of the 256 copy assignments of dot2/dot2split/axpy2 ran out of budget); every schedule is legal and equals moduloSchedule's first answer whenever that one is found", function () {
  var kernels = [C.dotLoop(), C.dotUnrolled2(false), C.dotUnrolled2(true), C.axpyUnrolled2()], n = 0, same = 0;
  [[{}, {}], [{}, { transfer: "path" }], [{ pathLat: 1 }, { transfer: "path" }]].forEach(function (mode) {
    var m = C.clusterMachine(mode[0]);
    kernels.forEach(function (loop) {
      allAssignments(loop, m, mode[1], function (a) {
        var r = C.clusterModulo(a);
        assert.strictEqual(r.status, "found");
        assert.strictEqual(r.ii, r.mii);
        assert.deepStrictEqual(C.clusterLegal(a, r.starts, r.ii), []);
        n++;
        var plain = C.moduloSchedule(a.loop, a.machine, { budget: 20000 });
        if (plain.status === "found") { assert.deepStrictEqual([plain.ii, plain.starts], [r.ii, r.starts]); same++; }
      });
    });
  });
  assert.strictEqual(n, 1788);
  assert.ok(same > 1000);
});
test("ch10 practice 10.1: from the accumulator move, putting A' on cluster 0 leaves one copy cp(M') off the cycle, ResMII 2, RecMII 2, II 2", function () {
  var k = Object.assign({}, DOT_SPLIT2, { "A'": 0 }), r = clusterRun(C.dotUnrolled2(false), k);
  assert.deepStrictEqual(r.a.loop.ops.filter(function (op) { return op.base === "copy"; }).map(function (op) { return op.id; }), ["cp(M')"]);
  assert.deepStrictEqual([r.r.resMII, r.r.recMII, r.r.ii], [2, 2, 2]);
});
test("ch10 widget's first move (dot2, all on 0, then M on cluster 1) now schedules: ResMII 4, RecMII 2, II 4", function () {
  var k = allOn(C.dotUnrolled2(false), 0); k.M = 1;
  var r = clusterRun(C.dotUnrolled2(false), k);
  assert.deepStrictEqual([r.r.resMII, r.r.recMII, r.r.ii], [4, 2, 4]);
});
/* The reviewer's random loops (rigor review, random_props.js): 2-7 ops, forward edges of distance 0 and back edges
 * of distance 1-2, 2-3 clusters, random kappa and per-edge transfer, copy latency 1-3, path latency 0-2, path
 * capacity 1-3, m_x 1-3. */
function reviewRandom(seed0, N, f) {
  var seed = seed0;
  function rnd() { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; }
  function ri(a, b) { return a + Math.floor(rnd() * (b - a + 1)); }
  function pick(xs) { return xs[ri(0, xs.length - 1)]; }
  var LAT = { load: 2, mul: 3, add: 1, store: 1 };
  for (var it = 0; it < N; it++) {
    var n = ri(2, 7), ops = [], edges = [], seen = {}, i, j;
    for (i = 0; i < n; i++) {
      var opc = pick(["load", "mul", "add", "add", "mul", "store"]), op = { id: "v" + i, opcode: opc };
      if (opc === "load") op.array = pick(["x", "y"]);
      if (opc === "store") op.array = "y";
      ops.push(op);
    }
    for (i = 0; i < n; i++) for (j = 0; j < n; j++) {
      if (ops[i].opcode === "store" || ops[j].opcode === "load" || seen[i + ">" + j]) continue;
      if (i < j && rnd() < 0.45) { edges.push({ src: "v" + i, dst: "v" + j, latency: LAT[ops[i].opcode], distance: 0, reason: "data" }); seen[i + ">" + j] = 1; }
      else if (i >= j && rnd() < 0.2) { edges.push({ src: "v" + i, dst: "v" + j, latency: LAT[ops[i].opcode], distance: ri(1, 2), reason: "data" }); seen[i + ">" + j] = 1; }
    }
    var nC = pick([2, 2, 2, 3]);
    var mo = { clusters: nC, copyLat: ri(1, 3), pathLat: ri(0, 2), pathCap: ri(1, 3), perOp: ri(1, 3), mulInterval: pick([1, 1, 3]), shared: rnd() < 0.3 };
    var kappa = {}, via = {};
    ops.forEach(function (op) { kappa[op.id] = ri(0, nC - 1); });
    edges.forEach(function (e) { via[e.src + ">" + e.dst] = pick(["copy", "path"]); });
    f({ ops: ops, edges: edges }, C.clusterMachine(mo), kappa, via);
  }
}
test("ch10 clusterModulo on the reviewer's random loops (seeds 7, 11, 23, 99, 600 each): every (P)-legal assignment gets an II (none exhausts the budget) and every schedule is legal; algorithm 10.1 with path reads never returns a (P) violation unless its cost is infinite", function () {
  var cases = 0, legal = 0, found = 0, greedy = 0;
  [7, 11, 23, 99].forEach(function (sd) {
    reviewRandom(sd, 600, function (loop, m, kappa, via) {
      cases++;
      var a = C.assignLoop(loop, m, kappa, { via: via });
      if (C.clusterOperands(a).length === 0) {
        legal++;
        var r = C.clusterModulo(a, { maxII: 40, budget: 300000 });
        assert.strictEqual(r.status, "found");
        assert.deepStrictEqual(C.clusterLegal(a, r.starts, r.ii), []);
        found++;
      }
      var g = C.greedyAssign(loop, m, { transfer: "path" });
      if (g.bound !== Infinity) { assert.deepStrictEqual(C.clusterOperands(C.assignLoop(loop, m, g.kappa, { transfer: "path" })), []); greedy++; }
    });
  });
  assert.strictEqual(cases, 2400);
  assert.strictEqual(found, legal);
  assert.ok(legal > 2200 && greedy > 2300);
});
test("ch10 a loop whose merged bound no assignment reaches: adds A1, A2 and mul M with A1->M <1,0>, M->A1 <3,1>, M->A2 <3,0>, A2->M <1,1>; all on cluster 0 ResMII 2, RecMII 4, II 5 (A1 and A2 would share ADD0's row at II 4); best II over all 8 assignments 5; merged machine MII 4 and II 4; algorithm 10.1 ends with cost 4", function () {
  function e(s, d, l, k) { return { src: s, dst: d, latency: l, distance: k || 0, reason: "data" }; }
  var L = { ops: [{ id: "A1", opcode: "add" }, { id: "M", opcode: "mul" }, { id: "A2", opcode: "add" }],
            edges: [e("A1", "M", 1), e("M", "A1", 3, 1), e("M", "A2", 3), e("A2", "M", 1, 1)] };
  var r = clusterRun(L, allOn(L, 0));
  assert.deepStrictEqual([r.r.resMII, r.r.recMII, r.r.ii], [2, 4, 5]);
  var best = Infinity;
  allAssignments(L, CM, {}, function (a) { best = Math.min(best, C.clusterModulo(a).ii); });
  assert.strictEqual(best, 5);
  var mm = C.moduloSchedule(L, C.mergedMachine());
  assert.deepStrictEqual([Math.max(mm.resMII, mm.recMII), mm.ii], [4, 4]);
  var g = C.greedyAssign(L, CM);
  assert.deepStrictEqual([g.kappa, g.bound], [allOn(L, 0), 4]);
});
test("ch10 numbers the review found unpinned: table 10.2 all-on-0 demands; exercise 10.1 demands; exercise 10.2 MUL0/MUL1 3/1; table 10.3 path rows ResMII 2 and path demand 1 each way (chapter exercise 5); chapter exercise 2 ResMII 2", function () {
  function dem(r) { var d = {}; r.r.demand.forEach(function (x) { d[x.resource] = x.demand + "/" + x.capacity; }); return d; }
  var z = dem(clusterRun(C.axpyUnrolled2(), allOn(C.axpyUnrolled2(), 0)));
  assert.deepStrictEqual([z.LD0, z.MUL0, z.ADD0, z.ST0, z.bank0, z.bank1, z.issue, z.LD1], ["2/1", "2/1", "2/1", "2/1", "2/1", "2/1", "8/8", undefined]);
  var e1 = dem(clusterRun(C.dotLoop(), { Lx: 0, Ly: 1, M: 1, A: 1 }));
  assert.deepStrictEqual([e1.LD0, e1.LD1, e1.MUL1, e1.ADD1, e1["X0>1"], e1.bank0, e1.bank1, e1.issue], ["1/1", "1/1", "1/1", "1/1", "1/1", "1/1", "1/1", "5/8"]);
  var e2 = dem(clusterRun(C.axpyUnrolled2(), SPLIT2, null, C.clusterMachine({ mulInterval: 3 })));
  assert.deepStrictEqual([e2.MUL0, e2.MUL1], ["3/1", "3/1"]);
  var p0 = clusterRun(C.dotUnrolled2(false), DOT_SPLIT2, { transfer: "path" }), d0 = dem(p0);
  var p1 = clusterRun(C.dotUnrolled2(false), DOT_SPLIT2, { transfer: "path" }, C.clusterMachine({ pathLat: 1 }));
  assert.deepStrictEqual([p0.r.resMII, p1.r.resMII, d0["X0>1"], d0["X1>0"]], [2, 2, "1/1", "1/1"]);
  assert.strictEqual(clusterRun(C.dotUnrolled2(false), DOT_SPLIT2, null, C.clusterMachine({ copyLat: 2 })).r.resMII, 2);
});

test("ch11 ISA selection preserves the appendix dependence/resource schedules and width 4", function () {
  [1, 8, 100].forEach(function (n) {
    var a = C.isaCosts(n, false), b = C.isaCosts(n, true);
    assert.deepStrictEqual([a.operations, a.resMII, a.recMII, a.ii, a.cycles], [8, 4, 1, 4, 4*n+3]);
    assert.deepStrictEqual([b.operations, b.resMII, b.recMII, b.ii, b.cycles], [4, 1, 1, 1, n+6]);
    assert.deepStrictEqual(a.errors, []); assert.deepStrictEqual(b.errors, []);
    assert.strictEqual(a.demands.find(function (d) { return d.resource === "issue"; }).capacity, 4);
  });
  assert.strictEqual(C.isaCosts(0, false).cycles, 0); assert.strictEqual(C.isaCosts(0, true).cycles, 0);
});
test("ch11 branch delay and hardware-loop zero-trip boundaries", function () {
  assert.deepStrictEqual(C.delayedBranchTrace(1), [{cycle:0,event:"BR"},{cycle:1,event:"target"}]);
  assert.deepStrictEqual(C.delayedBranchTrace(3).map(function (v) {return v.event;}), ["BR","delay slot","delay slot","target"]);
  assert.deepStrictEqual(C.hardwareLoopTrace(0), []); assert.deepStrictEqual(C.hardwareLoopTrace(3), [3,2,1]);
  assert.throws(function () { C.delayedBranchTrace(0); }); assert.throws(function () { C.hardwareLoopTrace(-1); });
});
test("ch11 a slower exposed MUL invalidates the old time table; rescheduling restores every read", function () {
  for (var n=1; n<=16; n++) {
    var old=C.generationReplay(n,3,false), bad=C.generationReplay(n,4,false), fixed=C.generationReplay(n,4,true);
    assert.strictEqual(old.same,true); assert.strictEqual(old.cycles,n+6);
    assert.strictEqual(bad.same,false); assert.strictEqual(bad.errors.length,n);
    assert.strictEqual(fixed.same,true); assert.strictEqual(fixed.cycles,n+7);
  }
});

test("ch11 register-safe issue order does not by itself preserve memory inputs across generations", function () {
  var store = {id:"S",opcode:"store",src:["a"],array:"x",index:"p"};
  var load = {id:"L",opcode:"load",dst:"r",src:[],array:"x",index:"p"};
  var use = {id:"U",opcode:"add",dst:"out",src:["r",0]};
  var input = {regs:{a:1,p:0},mem:{x:[0]}};
  var code = {entry:"B",blocks:{B:{cycles:[[store],[load],[],[use]],length:4,next:"exit"}}};
  var original = C.regionMachine(), next = C.regionMachine(); next.specs.store.latency = 3;
  assert.deepStrictEqual(C.validate([store,load,use],C.regionDeps([store,load,use],original),original,{S:0,L:1,U:3}),[]);
  // S has no register destination; L reads p, then U reads r only after its cycle-3 write.
  // Neither execution needs a register-hazard stall, but there is no memory interlock in this trace.
  var a = C.regionRun(code,original,input,{liveOut:["out"]});
  var b = C.regionRun(code,next,input,{liveOut:["out"]});
  assert.deepStrictEqual(a.conflicts,[]); assert.deepStrictEqual(b.conflicts,[]);
  assert.deepStrictEqual(a.mem,b.mem);
  assert.deepStrictEqual(a.live,{out:1}); assert.deepStrictEqual(b.live,{out:0});
});

test("ch11 separate address and loop-control support have resource lower bounds 2 and 3", function () {
  var k=C.isaKernel(false);
  function demands(removed) { return C.resourceDemand(k.loop.ops.filter(function (op) {return removed.indexOf(op.id)<0;}),k.machine); }
  var addressOnly=demands(["PX","PY"]), loopOnly=demands(["C","B"]);
  assert.deepStrictEqual([addressOnly.find(function (d) {return d.resource==="ADD";}).demand,
    Math.max.apply(null,addressOnly.map(function (d) {return d.bound;}))],[2,2]);
  assert.deepStrictEqual([loopOnly.find(function (d) {return d.resource==="ADD";}).demand,
    Math.max.apply(null,loopOnly.map(function (d) {return d.bound;}))],[3,3]);
});

console.log("\n" + passed + " passed, " + failed + " failed");
process.exit(failed ? 1 : 0);
