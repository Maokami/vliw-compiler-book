/* Tests for course/assets/engine-accel.js (node, stdlib only).
 * Run from the project root: node course/tests/test_accel.js
 * Static timelines are regression fixtures retained from the previous edition.
 */
"use strict";
const assert = require("assert");
const A = require("../assets/engine-accel.js");

let passed = 0, failed = 0;
const notes = [];
function test(name, fn) {
  try { fn(); passed++; console.log("ok   " + name); }
  catch (e) { failed++; console.log("FAIL " + name + "\n     " + (e && e.message ? e.message.split("\n").join("\n     ") : e)); }
}
function note(s) { notes.push(s); }
function listing(o) { const r = A.simulateTiles(o); return A.formatTimeline(r.tasks, r.timeline).split("\n"); }

/* ---- fixed example timelines ---- */
const EXPECTED = {
  STATIC: ["makespan=45 cycles", "L0   LOAD   [  0,  4) after=-", "L1   LOAD   [  4,  8) after=-", "T0   TENSOR [  4, 10) after=L0", "L2   LOAD   [ 10, 14) after=T0", "T1   TENSOR [ 10, 16) after=L1", "V0   VECTOR [ 10, 12) after=T0", "S0   STORE  [ 12, 15) after=V0", "L3   LOAD   [ 16, 20) after=T1", "T2   TENSOR [ 16, 22) after=L2,S0", "V1   VECTOR [ 16, 18) after=T1", "S1   STORE  [ 18, 21) after=V1", "L4   LOAD   [ 22, 26) after=T2", "T3   TENSOR [ 22, 28) after=L3,S1", "V2   VECTOR [ 22, 24) after=T2", "S2   STORE  [ 24, 27) after=V2", "L5   LOAD   [ 28, 32) after=T3", "T4   TENSOR [ 28, 34) after=L4,S2", "V3   VECTOR [ 28, 30) after=T3", "S3   STORE  [ 30, 33) after=V3", "T5   TENSOR [ 34, 40) after=L5,S3", "V4   VECTOR [ 34, 36) after=T4", "S4   STORE  [ 36, 39) after=V4", "V5   VECTOR [ 40, 42) after=T5", "S5   STORE  [ 42, 45) after=V5"],
  SHARED: ["makespan=49 cycles", "L0   DMA    [  0,  4) after=-", "L1   DMA    [  4,  8) after=-", "T0   TENSOR [  4, 10) after=L0", "L2   DMA    [ 10, 14) after=T0", "T1   TENSOR [ 10, 16) after=L1", "V0   VECTOR [ 10, 12) after=T0", "S0   DMA    [ 14, 17) after=V0", "V1   VECTOR [ 16, 18) after=T1", "L3   DMA    [ 17, 21) after=T1", "T2   TENSOR [ 17, 23) after=L2,S0", "S1   DMA    [ 21, 24) after=V1", "V2   VECTOR [ 23, 25) after=T2", "L4   DMA    [ 24, 28) after=T2", "T3   TENSOR [ 24, 30) after=L3,S1", "S2   DMA    [ 28, 31) after=V2", "V3   VECTOR [ 30, 32) after=T3", "L5   DMA    [ 31, 35) after=T3", "T4   TENSOR [ 31, 37) after=L4,S2", "S3   DMA    [ 35, 38) after=V3", "V4   VECTOR [ 37, 39) after=T4", "T5   TENSOR [ 38, 44) after=L5,S3", "S4   DMA    [ 39, 42) after=V4", "V5   VECTOR [ 44, 46) after=T5", "S5   DMA    [ 46, 49) after=V5"],
  BUF1: ["makespan=70 cycles", "L0   LOAD   [  0,  4) after=-", "T0   TENSOR [  4, 10) after=L0", "L1   LOAD   [ 10, 14) after=T0", "V0   VECTOR [ 10, 12) after=T0", "S0   STORE  [ 12, 15) after=V0", "T1   TENSOR [ 15, 21) after=L1,S0", "L2   LOAD   [ 21, 25) after=T1", "V1   VECTOR [ 21, 23) after=T1", "S1   STORE  [ 23, 26) after=V1", "T2   TENSOR [ 26, 32) after=L2,S1", "L3   LOAD   [ 32, 36) after=T2", "V2   VECTOR [ 32, 34) after=T2", "S2   STORE  [ 34, 37) after=V2", "T3   TENSOR [ 37, 43) after=L3,S2", "L4   LOAD   [ 43, 47) after=T3", "V3   VECTOR [ 43, 45) after=T3", "S3   STORE  [ 45, 48) after=V3", "T4   TENSOR [ 48, 54) after=L4,S3", "L5   LOAD   [ 54, 58) after=T4", "V4   VECTOR [ 54, 56) after=T4", "S4   STORE  [ 56, 59) after=V4", "T5   TENSOR [ 59, 65) after=L5,S4", "V5   VECTOR [ 65, 67) after=T5", "S5   STORE  [ 67, 70) after=V5"],
  BUF3: ["makespan=45 cycles", "L0   LOAD   [  0,  4) after=-", "L1   LOAD   [  4,  8) after=-", "T0   TENSOR [  4, 10) after=L0", "L2   LOAD   [  8, 12) after=-", "T1   TENSOR [ 10, 16) after=L1", "V0   VECTOR [ 10, 12) after=T0", "L3   LOAD   [ 12, 16) after=T0", "S0   STORE  [ 12, 15) after=V0", "L4   LOAD   [ 16, 20) after=T1", "T2   TENSOR [ 16, 22) after=L2", "V1   VECTOR [ 16, 18) after=T1", "S1   STORE  [ 18, 21) after=V1", "L5   LOAD   [ 22, 26) after=T2", "T3   TENSOR [ 22, 28) after=L3,S0", "V2   VECTOR [ 22, 24) after=T2", "S2   STORE  [ 24, 27) after=V2", "T4   TENSOR [ 28, 34) after=L4,S1", "V3   VECTOR [ 28, 30) after=T3", "S3   STORE  [ 30, 33) after=V3", "T5   TENSOR [ 34, 40) after=L5,S2", "V4   VECTOR [ 34, 36) after=T4", "S4   STORE  [ 36, 39) after=V4", "V5   VECTOR [ 40, 42) after=T5", "S5   STORE  [ 42, 45) after=V5"],
  Q1: ["0: enqueue A0", "0: producer blocked at A1: A FIFO full", "0: A head A0 waits for ['B0']"],
  Q2: ["0: enqueue A0", "0: enqueue A1", "0: enqueue B0", "0: start B0", "1: complete B0", "1: start A0", "2: complete A0", "2: start A1", "3: complete A1"],
  QPF: ["0: enqueue B0", "0: enqueue A0", "0: producer blocked at A1: A FIFO full", "0: start B0", "1: complete B0", "1: producer blocked at A1: A FIFO full", "1: start A0", "2: complete A0", "2: enqueue A1", "2: start A1", "3: complete A1"]
};

function allChecksOk(r) {
  const c = r.checks;
  return c.token.ok && c.engine.ok && c.interval.ok && c.lifetime.ok && c.toy.ok && r.numeric.ok;
}

test("table 9.1 reproduces the published input independently of seed and nominal controls", () => {
  for (const [buffers, expected] of [[1, 92], [2, 64], [3, 63]]) {
    const r = A.simulateTiles({ sample: "table9-1", mode: "tokens", buffers, seed: 999, durations: {L:20,T:20,V:20,S:20} });
    assert.strictEqual(r.makespan, expected);
    assert.ok(allChecksOk(r));
    assert.deepStrictEqual(Array.from({length:6}, (_, i) => r.timeline.durations["L"+i]), [9,10,5,9,7,5]);
  }
  const bad = A.simulateTiles({ sample: "table9-1", mode: "static" });
  assert.strictEqual(bad.checks.token.first, "completion token L0->T0: done=9, start=4");
  assert.throws(() => A.simulateTiles({sample:"table9-1", tiles:7}), /at most six tiles/);
});

/* ================= tiles ================= */
test("defaults: 45 cycles, tensor starts 4,10,16,22,28,34, default timeline fixture", () => {
  const r = A.simulateTiles({});
  assert.strictEqual(r.options.mode, "static");
  assert.strictEqual(r.makespan, 45);
  assert.deepStrictEqual(r.tensorStarts, [4, 10, 16, 22, 28, 34]);
  assert.deepStrictEqual(listing({}), EXPECTED.STATIC);
  assert.deepStrictEqual(listing({ mode: "tokens" }), EXPECTED.STATIC);
  assert.ok(allChecksOk(r));
  assert.strictEqual(r.steadyInterval, 6);
});
test("shared DMA: 49, shared DMA timeline fixture", () => {
  assert.deepStrictEqual(listing({ shared: 1 }), EXPECTED.SHARED);
  assert.strictEqual(A.simulateTiles({ shared: 1 }).makespan, 49);
});
test("buffers 1: 70, timeline fixture", () => {
  assert.deepStrictEqual(listing({ buffers: 1 }), EXPECTED.BUF1);
  assert.strictEqual(A.simulateTiles({ buffers: 1 }).makespan, 70);
});
test("buffers 3: 45, timeline fixture", () => {
  assert.deepStrictEqual(listing({ buffers: 3 }), EXPECTED.BUF3);
});
test("lower bound II_tile: 6 (TENSOR) separate, 7 (DMA) shared", () => {
  assert.deepStrictEqual([A.lowerBoundII({}).value, A.lowerBoundII({}).engine], [6, "TENSOR"]);
  assert.deepStrictEqual([A.lowerBoundII({ shared: true }).value, A.lowerBoundII({ shared: true }).engine], [7, "DMA"]);
});
test("reuse off: 구간 겹침 검사 reports T0, L2 on x0", () => {
  const r = A.simulateTiles({ reuse: 0 });
  const msg = "buffer lifetime conflict T0, L2: [('x0', 'r', 'w')]";
  assert.strictEqual(r.checks.interval.ok, false);
  assert.strictEqual(r.checks.interval.first, msg);
  assert.deepStrictEqual([r.checks.interval.violations[0].a, r.checks.interval.violations[0].b, r.checks.interval.violations[0].buffers], ["T0", "L2", ["x0"]]);
  assert.strictEqual(r.checks.toy.message, msg);
  assert.strictEqual(r.checks.lifetime.ok, false);
});
test("static + jitter (default seed): at least one token violation", () => {
  assert.strictEqual(A.DEFAULT_SEED, 7);
  const r = A.simulateTiles({ mode: "static", jitter: 1 });
  assert.strictEqual(r.options.seed, 7);
  assert.ok(r.checks.token.violations.length >= 1);
  assert.strictEqual(r.checks.toy.ok, false);
  note("static+jitter seed 7: token violations=" + r.checks.token.violations.length + ", first: " + r.checks.token.first +
    "; engine first: " + r.checks.engine.first + "; interval first: " + r.checks.interval.first +
    "; lifetime first: " + r.checks.lifetime.first + "; numeric: " + r.numeric.message + "; makespan " + r.makespan +
    "; durations " + JSON.stringify(r.timeline.durations));
});
test("static + jitter: token violation for every seed 1..50", () => {
  for (let seed = 1; seed <= 50; seed++) assert.ok(!A.simulateTiles({ mode: "static", jitter: 1, seed }).checks.token.ok, "seed " + seed);
});
test("tokens + jitter: all checks and numeric pass (seed 7 and 0..99, all configs)", () => {
  const r = A.simulateTiles({ mode: "tokens", jitter: 1 });
  assert.ok(allChecksOk(r));
  note("tokens+jitter seed 7: makespan " + r.makespan + ", tensor starts " + r.tensorStarts.join(","));
  for (let seed = 0; seed < 100; seed++) for (const shared of [0, 1]) for (const buffers of [1, 2, 3]) for (const policy of ["source", "store-first"]) {
    const x = A.simulateTiles({ mode: "tokens", jitter: 1, seed, shared, buffers, policy });
    assert.ok(allChecksOk(x), JSON.stringify({ seed, shared, buffers, policy }));
  }
});
test("store-first policy, shared default", () => {
  const r = A.simulateTiles({ shared: 1, policy: "store-first" });
  assert.ok(allChecksOk(r));
  note("shared + store-first makespan: " + r.makespan + " (listing identical to source order: " +
    (listing({ shared: 1, policy: "store-first" }).join("\n") === EXPECTED.SHARED.join("\n")) + ")");
  // the policy is a stable reorder of the candidate scan: S tasks are scanned first
  const tasks = A.tileTasks({ shared: true });
  const tl = A.tokenSchedule(tasks, null, { policy: "store-first" });
  assert.strictEqual(tl.makespan, r.makespan);
});
test("gapScenario: token/engine/interval PASS, lifetime FAIL (L1 over x0, live [0,14)), numeric FAIL at T0", () => {
  const g = A.gapScenario();
  const st = g.timeline.starts;
  assert.deepStrictEqual(st, { L0: 0, L1: 4, T0: 8, V0: 14, S0: 16, T1: 19, V1: 25, S1: 27 });
  assert.strictEqual(g.timeline.makespan, 30);
  const c = A.validateTimeline(g.tasks, g.timeline);
  assert.ok(c.token.ok && c.engine.ok && c.interval.ok && c.toy.ok);
  assert.strictEqual(c.lifetime.ok, false);
  assert.strictEqual(c.lifetime.violations.length, 1);
  const v = c.lifetime.violations[0];
  assert.deepStrictEqual([v.writer, v.buffer, v.tile, v.version, v.lastReader, v.live], ["L1", "x0", 0, "L0", "T0", [0, 14]]);
  const n = A.executeTiles(g.tasks, g.timeline);
  assert.strictEqual(n.ok, false);
  assert.strictEqual(n.task, "T0");
  assert.strictEqual(n.message, "T0: stale/unavailable tile in x0");
  const r = A.simulateTiles({ scenario: "gap" });
  assert.strictEqual(r.makespan, 30);
  note("gap lifetime message: " + c.lifetime.first);
});
test("value lifetime check passes on every valid token schedule of the grid", () => {
  for (let tiles = 1; tiles <= 8; tiles++) for (const buffers of [1, 2, 3]) for (const shared of [0, 1]) {
    const r = A.simulateTiles({ tiles, buffers, shared });
    assert.ok(allChecksOk(r), JSON.stringify({ tiles, buffers, shared }));
  }
});

/* ================= queues ================= */
test("queues admission depth 1: deadlock at 0, trace fixture", () => {
  const r = A.runQueues(A.queuePreset("admission", "as-is"), 1);
  assert.deepStrictEqual([r.status, r.cycles], ["deadlock", 0]);
  assert.deepStrictEqual(r.trace, EXPECTED.Q1);
  assert.strictEqual(r.snapshots.length, r.trace.length + 1);
});
test("queues admission depth 2: completed in 3, trace fixture", () => {
  const r = A.runQueues(A.queuePreset("admission", "as-is"), 2);
  assert.deepStrictEqual([r.status, r.cycles, r.completed], ["completed", 3, ["A0", "A1", "B0"]]);
  assert.deepStrictEqual(r.trace, EXPECTED.Q2);
});
test("queues admission producer-first depth 1: order B0,A0,A1, completed in 3, trace fixture", () => {
  const cmds = A.queuePreset("admission", "producer-first");
  assert.deepStrictEqual(cmds.map((c) => c.id), ["B0", "A0", "A1"]);
  const r = A.runQueues(cmds, 1);
  assert.deepStrictEqual([r.status, r.cycles], ["completed", 3]);
  assert.deepStrictEqual(r.trace, EXPECTED.QPF);
  const last = r.snapshots[r.snapshots.length - 1];
  assert.deepStrictEqual(last.done, ["A0", "A1", "B0"]);
});
test("queues pipeline preset: depth 1,2 deadlock; depth 3 completes; producer-first depth 1 completes", () => {
  const asis = A.queuePreset("pipeline", "as-is"), pf = A.queuePreset("pipeline", "producer-first");
  assert.deepStrictEqual(pf.map((c) => c.id), ["M0", "M1", "M2", "V0", "M3", "V1", "M4", "V2", "M5"]);
  const rows = [];
  for (const [name, cmds] of [["as-is", asis], ["producer-first", pf]]) for (let d = 1; d <= 4; d++) {
    const r = A.runQueues(cmds, d);
    rows.push(name + " depth " + d + ": " + r.status + " " + r.cycles);
  }
  assert.strictEqual(A.runQueues(asis, 1).status, "deadlock");
  assert.strictEqual(A.runQueues(asis, 2).status, "deadlock");
  assert.strictEqual(A.runQueues(asis, 3).status, "completed");
  assert.strictEqual(A.runQueues(pf, 1).status, "completed");
  note("pipeline: " + rows.join("; "));
});
test("queues: invalid depth / stream rejected", () => {
  assert.throws(() => A.runQueues(A.queuePreset("admission"), 0), /depth/);
  assert.throws(() => A.runQueues([{ id: "X", engine: "A", deps: ["Y"] }], 1), /invalid command stream/);
});

/* ================= blockflag ================= */
function sameBlocks(a, b) {
  return JSON.stringify(a.blocks.map((x) => [x.loadStart, x.loadEnd, x.start, x.end, x.stall])) ===
    JSON.stringify(b.blocks.map((x) => [x.loadStart, x.loadEnd, x.start, x.end, x.stall]));
}
test("blockflag jitter 0: static == flag, no violations", () => {
  for (const blocks of [1, 4, 6, 10]) for (const buffers of [1, 2, 3]) for (const dma of [1, 3, 5, 9]) for (const blen of [5, 6, 9]) {
    const o = { blocks, buffers, dma, blen, jitter: 0 };
    const f = A.blockFlag(Object.assign({ mode: "flag" }, o)), s = A.blockFlag(Object.assign({ mode: "static" }, o));
    assert.ok(sameBlocks(f, s), JSON.stringify(o));
    assert.strictEqual(f.violations.length + s.violations.length, 0, JSON.stringify(o));
    assert.strictEqual(f.makespan, s.makespan);
  }
});
test("blockflag flag mode never violates (seeds 1..50), respects flag, order and buffer slots", () => {
  for (let seed = 1; seed <= 50; seed++) for (const buffers of [1, 2, 3]) {
    const r = A.blockFlag({ seed, buffers, mode: "flag" });
    assert.strictEqual(r.violations.length, 0, "seed " + seed);
    r.blocks.forEach((b, k) => {
      assert.ok(b.start >= b.flag);
      if (k) assert.ok(b.start >= r.blocks[k - 1].end && b.loadStart >= r.blocks[k - 1].loadEnd);
      if (k >= buffers) assert.ok(b.loadStart >= r.blocks[k - buffers].end);
      assert.strictEqual(b.end - b.start, r.blen);
    });
  }
});
test("blockflag static mode with defaults has >= 1 violation", () => {
  const r = A.blockFlag({ mode: "static" });
  assert.ok(r.violations.length >= 1);
  const f = A.blockFlag({});
  assert.strictEqual(f.mode, "flag");
  assert.deepStrictEqual(r.ops.map((o) => o.op + "@" + o.d), ["VLD@0", "PUSH@1", "MMA@2", "POP@4", "VST@5"]);
  note("blockflag defaults (blocks 6, buffers 2, dma 5, jitter 4, seed 7, blen 6): DMA times " + f.dmaDurations.join(",") +
    "; flag mode makespan " + f.makespan + ", total stall " + f.totalStall + ", T_B " + f.blocks.map((b) => b.start).join(",") +
    "; static mode makespan " + r.makespan + ", total stall " + r.totalStall + ", planned T_B " + r.blocks.map((b) => b.start).join(",") +
    ", violations " + r.violations.length + ": " + r.violations.join(" | "));
});

console.log("\n" + notes.map((s) => "note: " + s).join("\n"));
console.log("\n" + passed + " passed, " + failed + " failed");
process.exit(failed ? 1 : 0);
