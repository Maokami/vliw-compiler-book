/* VLIW course — core engine (pure computation, no DOM).
 *
 * A line-by-line port of the toy compiler in ../../vliw_lab/:
 *   model.py      reservations, capacity, dependencies, tiny_machine, axpy
 *   schedule.py   topological, heights, fits/reserve, list_schedule, serial, makespan, validate
 *   exact.py      resource_bound, lower_bound, exact_schedule (horizon loop, node counting)
 *   modulo.py     recurrence_bound, modulo_schedule (search order, limits, node counting), validate_modulo
 *   registers.py  live_intervals, peak_pressure, allocate
 * Additions that the toy does not have (marked "course extension"): strict-LEQ and EQ lifetime contracts,
 * per-cycle trace of list scheduling, modulo MRT / unrolled grid / MaxLive / MVE factor,
 * the "dot" kernel, and the instruction-encoding cost model.
 *
 * Conventions: a schedule is a plain object {opId: issueCycle}. Intervals are half-open.
 * Errors that the toy raises as LabError are thrown as Error here; schedule checks
 * (validate, validateModulo) return a list of violation strings instead of throwing.
 */
(function (root, f) {
  if (typeof module === "object" && module.exports) module.exports = f();
  else root.VLCore = f();
})(this, function () {
  "use strict";

  /* ------------------------------------------------------------------ helpers */
  function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function copy(o) { var r = {}; for (var k in o) if (has(o, k)) r[k] = o[k]; return r; }
  function ceilDiv(a, b) { return Math.floor((a + b - 1) / b); }
  function isInt(v) { return typeof v === "number" && isFinite(v) && Math.floor(v) === v; }
  function indexBy(ops) { var m = {}; ops.forEach(function (op) { m[op.id] = op; }); return m; }
  function fail(msg) { throw new Error(msg); }

  /* ------------------------------------------------------------------ model.py */
  function use(resource, offset, duration, amount) {
    return { resource: resource, offset: offset || 0, duration: duration || 1, amount: amount || 1 };
  }
  function spec(latency, uses) { return { latency: latency, uses: uses }; }
  function extent(s) {
    var e = s.latency;
    s.uses.forEach(function (u) { e = Math.max(e, u.offset + u.duration); });
    return e;
  }

  /* tiny_machine(shared_memory, mul_interval) plus course knobs for LD/MUL latency. */
  function tinyMachine(o) {
    o = o || {};
    var mi = o.mulInterval == null ? 1 : o.mulInterval;
    var ld = o.ldLat == null ? 2 : o.ldLat;
    var ml = o.mulLat == null ? 3 : o.mulLat;
    [mi, ld, ml].forEach(function (v) { if (!isInt(v) || v < 1) fail("latency and multiply interval must be positive integers"); });
    return {
      issueWidth: 4,
      specs: {
        load: spec(ld, [use("LD")]),
        mul: spec(ml, [use("MUL", 0, mi)]),
        add: spec(1, [use("ADD")]),
        store: spec(1, [use("ST")]),
        copy: spec(1, [use("ADD")])
      },
      capacities: { LD: 1, MUL: 1, ADD: 1, ST: 1, bank0: 1, bank1: 1 },
      banks: { x: "bank0", y: o.shared ? "bank0" : "bank1" }
    };
  }

  /* Every occupied [resource, relative cycle, amount], including the issue slot. */
  function reservations(op, machine) {
    var out = [["issue", 0, 1]];
    machine.specs[op.opcode].uses.forEach(function (u) {
      for (var off = u.offset; off < u.offset + u.duration; off++) out.push([u.resource, off, u.amount]);
    });
    if ((op.opcode === "load" || op.opcode === "store") && op.array != null && has(machine.banks, op.array))
      out.push([machine.banks[op.array], 0, 1]);
    return out;
  }
  function capacity(machine, resource) {
    return resource === "issue" ? machine.issueWidth : machine.capacities[resource];
  }

  /* The toy's AXPY program: L_i load x[i]; M_i = L_i*a; A_i = M_i+b; S_i store y[i]. */
  function axpy(n, a, b) {
    n = n == null ? 8 : n; a = a == null ? 3 : a; b = b == null ? 7 : b;
    if (!isInt(n) || n < 0) fail("iteration count must be nonnegative");
    var ops = [], x = [], y = [];
    for (var i = 0; i < n; i++) {
      ops.push({ id: "L" + i, opcode: "load", args: [], array: "x", index: i });
      ops.push({ id: "M" + i, opcode: "mul", args: ["L" + i, a], array: null, index: null });
      ops.push({ id: "A" + i, opcode: "add", args: ["M" + i, b], array: null, index: null });
      ops.push({ id: "S" + i, opcode: "store", args: ["A" + i], array: "y", index: i });
      x.push(i + 1); y.push(0);
    }
    return { ops: ops, memory: { x: x, y: y } };
  }

  /* examples/greedy-trap.json */
  function greedyTrap() {
    function op(id, opcode, args, array, index) {
      return { id: id, opcode: opcode, args: args, array: array == null ? null : array, index: index == null ? null : index };
    }
    return {
      ops: [
        op("n0", "copy", [1]), op("n1", "copy", ["n0"]), op("n2", "copy", [2]),
        op("n3", "mul", [2, "n2"]), op("n4", "mul", ["n1", "n2"]), op("n5", "mul", ["n2", "n0"]),
        op("s0", "store", ["n3"], "y", 0), op("s1", "store", ["n4"], "y", 1), op("s2", "store", ["n5"], "y", 2)
      ],
      memory: { y: [0, 0, 0] }
    };
  }

  /* Data edges (producer latency) + exact-address memory edges involving a store.
   * Insertion order follows the Python dict (a re-set key keeps its first position). */
  function dependencies(program, machine) {
    var byId = indexBy(program.ops);
    var keys = [], edges = {};
    function put(src, dst, latency, reason) {
      var k = src + "\u0000" + dst;
      if (!has(edges, k)) keys.push(k);
      edges[k] = { src: src, dst: dst, latency: latency, distance: 0, reason: reason };
    }
    program.ops.forEach(function (op, i) {
      (op.args || []).forEach(function (arg) {
        if (typeof arg === "string") {
          if (!has(byId, arg)) fail(op.id + ": use before definition");
          put(arg, op.id, machine.specs[byId[arg].opcode].latency, "data");
        }
      });
      if (op.opcode !== "load" && op.opcode !== "store") return;
      for (var j = 0; j < i; j++) {
        var pred = program.ops[j];
        if ((pred.opcode === "load" || pred.opcode === "store") && pred.array === op.array &&
            pred.index === op.index && (pred.opcode === "store" || op.opcode === "store"))
          put(pred.id, op.id, machine.specs[pred.opcode].latency, "memory");
      }
    });
    return keys.map(function (k) { return edges[k]; });
  }

  /* ------------------------------------------------------------------ schedule.py */
  /* Repeated ready waves, each wave in source order. */
  function topological(ops, edges) {
    var ids = ops.map(function (op) { return op.id; });
    var preds = {};
    ids.forEach(function (i) { if (has(preds, i)) fail("duplicate operation id"); preds[i] = []; });
    edges.forEach(function (e) {
      if (!has(preds, e.src) || !has(preds, e.dst) || (e.distance || 0) !== 0 || e.latency < 0)
        fail("invalid finite dependence edge");
      if (preds[e.dst].indexOf(e.src) < 0) preds[e.dst].push(e.src);
    });
    var order = [], done = {};
    while (order.length < ids.length) {
      var ready = ids.filter(function (i) {
        return !done[i] && preds[i].every(function (p) { return done[p]; });
      });
      if (!ready.length) fail("cyclic finite dependence graph");
      ready.forEach(function (i) { order.push(i); done[i] = true; });
    }
    return order;
  }

  /* Longest dependence latency to the end, including final resource drain (extent). */
  function heights(ops, edges, machine) {
    var order = topological(ops, edges), byId = indexBy(ops), out = {}, h = {};
    edges.forEach(function (e) { (out[e.src] = out[e.src] || []).push(e); });
    for (var i = order.length - 1; i >= 0; i--) {
      var node = order[i], best = extent(machine.specs[byId[node].opcode]);
      (out[node] || []).forEach(function (e) { best = Math.max(best, e.latency + h[e.dst]); });
      h[node] = best;
    }
    return h;
  }

  function slotKey(resource, t, period) { return resource + "@" + (period == null ? t : ((t % period) + period) % period); }

  /* First over-capacity (resource, cycle) if op were placed at start, else null. */
  function conflict(op, start, used, machine, period) {
    var delta = {}, keys = [], res = {};
    reservations(op, machine).forEach(function (r) {
      var k = slotKey(r[0], start + r[1], period);
      if (!has(delta, k)) { keys.push(k); delta[k] = 0; res[k] = r[0]; }
      delta[k] += r[2];
    });
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i];
      if ((used[k] || 0) + delta[k] > capacity(machine, res[k]))
        return { resource: res[k], cycle: Number(k.slice(k.lastIndexOf("@") + 1)) };
    }
    return null;
  }
  function fits(op, start, used, machine, period) { return conflict(op, start, used, machine, period) === null; }
  function reserve(op, start, used, machine, sign, period) {
    sign = sign == null ? 1 : sign;
    reservations(op, machine).forEach(function (r) {
      var k = slotKey(r[0], start + r[1], period);
      used[k] = (used[k] || 0) + sign * r[2];
    });
  }

  /* Cycle-driven list scheduling, priority (-height, topological rank).
   * If `trace` is an array, one entry per cycle is pushed (course extension):
   *   {t, ready:[{id,h,placed,conflict}], placed:[ids], waiting:[{id, readyAt}]} */
  function listSchedule(ops, edges, machine, trace) {
    var order = topological(ops, edges), h = heights(ops, edges, machine);
    ops.forEach(function (op) {
      if (!fits(op, 0, {}, machine)) fail(op.id + ": operation exceeds resource capacity even in isolation");
    });
    var rank = {};
    order.forEach(function (n, i) { rank[n] = i; });
    var preds = {};
    edges.forEach(function (e) { (preds[e.dst] = preds[e.dst] || []).push(e); });
    var pending = ops.slice(), starts = {}, used = {}, t = 0;
    function readyAt(op) {
      var r = 0;
      var ps = preds[op.id] || [];
      for (var i = 0; i < ps.length; i++) {
        if (!has(starts, ps[i].src)) return null;
        r = Math.max(r, starts[ps[i].src] + ps[i].latency);
      }
      return r;
    }
    while (pending.length) {
      var ready = pending.filter(function (op) { var r = readyAt(op); return r !== null && r <= t; });
      ready.sort(function (a, b) { return (h[b.id] - h[a.id]) || (rank[a.id] - rank[b.id]); });
      var step = trace ? { t: t, ready: [], placed: [], waiting: [] } : null;
      if (step) pending.forEach(function (op) {
        var r = readyAt(op);
        if (r !== null && r > t) step.waiting.push({ id: op.id, readyAt: r });
      });
      ready.forEach(function (op) {
        var c = conflict(op, t, used, machine);
        if (!c) {
          starts[op.id] = t;
          reserve(op, t, used, machine);
          pending.splice(pending.indexOf(op), 1);
        }
        if (step) {
          step.ready.push({ id: op.id, h: h[op.id], placed: !c, conflict: c });
          if (!c) step.placed.push(op.id);
        }
      });
      if (step) trace.push(step);
      t += 1;
    }
    var bad = validate(ops, edges, machine, starts);
    if (bad.length) fail("internal: list schedule failed its own check: " + bad[0]);
    return starts;
  }

  /* Deliberately conservative baseline: each op waits for the previous op's extent. */
  function serialSchedule(program, machine) {
    var starts = {}, t = 0;
    program.ops.forEach(function (op) { starts[op.id] = t; t += extent(machine.specs[op.opcode]); });
    return starts;
  }

  function compileProgram(program, machine, trace) {
    return listSchedule(program.ops, dependencies(program, machine), machine, trace);
  }

  function makespan(ops, machine, starts) {
    var m = 0;
    ops.forEach(function (op) { m = Math.max(m, starts[op.id] + extent(machine.specs[op.opcode])); });
    return m;
  }

  /* Independent checker. Returns a list of violation strings (empty = valid).
   * Order mirrors the toy: coverage, dependences in edge order, resources by (name, cycle). */
  function validate(ops, edges, machine, starts) {
    var out = [], ids = {};
    ops.forEach(function (op) { ids[op.id] = true; });
    var missing = ops.filter(function (op) { return !has(starts, op.id) || !isInt(starts[op.id]) || starts[op.id] < 0; });
    missing.forEach(function (op) { out.push(op.id + ": 시작 cycle이 0 이상의 정수가 아님"); });
    if (missing.length) return out;
    edges.forEach(function (e) {
      if (!ids[e.src] || !ids[e.dst]) { out.push("알 수 없는 의존성 " + e.src + "→" + e.dst); return; }
      var gap = starts[e.dst] - starts[e.src];
      if (gap < e.latency)
        out.push("의존성 " + e.src + "→" + e.dst + ": 간격 " + e.latency + " 필요, 실제 " + gap);
    });
    var occ = {}, keys = [];
    ops.forEach(function (op) {
      reservations(op, machine).forEach(function (r) {
        var t = starts[op.id] + r[1], k = r[0] + "\u0000" + t;
        if (!has(occ, k)) { occ[k] = { resource: r[0], t: t, users: [] }; keys.push(k); }
        for (var a = 0; a < r[2]; a++) occ[k].users.push(op.id);
      });
    });
    keys.map(function (k) { return occ[k]; })
      .sort(function (a, b) { return a.resource < b.resource ? -1 : a.resource > b.resource ? 1 : a.t - b.t; })
      .forEach(function (o) {
        var cap = capacity(machine, o.resource);
        if (o.users.length > cap)
          out.push("자원 " + o.resource + " @ cycle " + o.t + ": " + o.users.join(", ") + " (용량 " + cap + ")");
      });
    return out;
  }

  /* Ops issued per cycle (course helper for bundle tables). */
  function bundles(ops, starts, length) {
    var rows = [];
    for (var t = 0; t < length; t++) rows.push([]);
    ops.forEach(function (op) { var t = starts[op.id]; if (t >= 0 && t < length) rows[t].push(op.id); });
    return rows;
  }

  /* ------------------------------------------------------------------ exact.py */
  /* Per-resource demand in first-seen order (course extension of resource_bound). */
  function resourceDemand(ops, machine) {
    var demand = {}, order = [];
    ops.forEach(function (op) {
      reservations(op, machine).forEach(function (r) {
        if (!has(demand, r[0])) { demand[r[0]] = 0; order.push(r[0]); }
        demand[r[0]] += r[2];
      });
    });
    return order.map(function (r) {
      var cap = capacity(machine, r);
      return { resource: r, demand: demand[r], capacity: cap, bound: ceilDiv(demand[r], cap) };
    });
  }
  function resourceBound(ops, machine) {
    return resourceDemand(ops, machine).reduce(function (m, x) { return Math.max(m, x.bound); }, 0);
  }
  function criticalPath(ops, edges, machine) {
    var h = heights(ops, edges, machine), m = 0;
    for (var k in h) if (has(h, k)) m = Math.max(m, h[k]);
    return m;
  }
  function lowerBound(ops, edges, machine) {
    return Math.max(resourceBound(ops, machine), criticalPath(ops, edges, machine));
  }

  /* Horizon loop from the lower bound; DFS in topological order; one node per tried start.
   * Returns {starts, status, lower, upper, nodes, incumbent, horizons:[{horizon,result,nodes}]}. */
  function exactSchedule(ops, edges, machine, budget) {
    if (budget == null) budget = 100000;
    if (!isInt(budget) || budget < 0) fail("search budget must be nonnegative");
    var incumbent = listSchedule(ops, edges, machine);
    var upper = makespan(ops, machine, incumbent);
    var lower = lowerBound(ops, edges, machine);
    var order = topological(ops, edges), byId = indexBy(ops);
    var remaining = heights(ops, edges, machine);
    var preds = {};
    edges.forEach(function (e) { (preds[e.dst] = preds[e.dst] || []).push(e); });
    var nodes = 0, horizons = [], EXHAUSTED = { exhausted: true };
    function base(starts, status, lo, hi) {
      return { starts: starts, status: status, lower: lo, upper: hi, nodes: nodes,
               incumbent: incumbent, horizons: horizons, lowerBound: lower,
               resourceBound: resourceBound(ops, machine), criticalPath: criticalPath(ops, edges, machine) };
    }
    for (var horizon = lower; horizon < upper; horizon++) {
      var starts = {}, used = {}, before = nodes;
      var search = (function (H) {
        return function search(index) {
          if (index === order.length) return copy(starts);
          var node = order[index], op = byId[node];
          var release = 0;
          (preds[node] || []).forEach(function (e) { release = Math.max(release, starts[e.src] + e.latency); });
          var latest = H - remaining[node];
          for (var t = release; t <= latest; t++) {
            if (nodes >= budget) throw EXHAUSTED;
            nodes += 1;
            if (!fits(op, t, used, machine)) continue;
            starts[node] = t;
            reserve(op, t, used, machine, 1);
            var answer = search(index + 1);
            if (answer) return answer;
            reserve(op, t, used, machine, -1);
            delete starts[node];
          }
          return null;
        };
      })(horizon);
      var answer;
      try { answer = search(0); }
      catch (x) {
        if (x !== EXHAUSTED) throw x;
        horizons.push({ horizon: horizon, result: "budget_exhausted", nodes: nodes - before });
        return base(incumbent, "budget_exhausted", horizon, upper);
      }
      if (answer) {
        horizons.push({ horizon: horizon, result: "found", nodes: nodes - before });
        if (validate(ops, edges, machine, answer).length) fail("internal: exact schedule failed check");
        return base(answer, "optimal", horizon, horizon);
      }
      horizons.push({ horizon: horizon, result: "infeasible", nodes: nodes - before });
    }
    return base(incumbent, "optimal", upper, upper);
  }

  /* ------------------------------------------------------------------ modulo.py */
  function edge(src, dst, latency, distance) {
    return { src: src, dst: dst, latency: latency, distance: distance || 0, reason: "data" };
  }
  function axpyLoop() {
    return {
      ops: [{ id: "L", opcode: "load", array: "x" }, { id: "M", opcode: "mul" },
            { id: "A", opcode: "add" }, { id: "S", opcode: "store", array: "y" }],
      edges: [edge("L", "M", 2), edge("M", "A", 3), edge("A", "S", 1)]
    };
  }
  function recurrenceLoop() {
    return { ops: [{ id: "R", opcode: "mul" }], edges: [edge("R", "R", 3, 1)] };
  }
  /* Course extension: s += x[i]*y[i]; both loads use the single LD slot. */
  function dotLoop() {
    return {
      ops: [{ id: "Lx", opcode: "load", array: "x" }, { id: "Ly", opcode: "load", array: "y" },
            { id: "M", opcode: "mul" }, { id: "A", opcode: "add" }],
      edges: [edge("Lx", "M", 2), edge("Ly", "M", 2), edge("M", "A", 3), edge("A", "A", 1, 1)]
    };
  }
  var KERNELS = {
    "axpy": { label: "axpy", toy: "modulo", make: function () { return { loop: axpyLoop(), machine: tinyMachine() }; } },
    "axpy-shared": { label: "axpy, x·y 같은 bank", toy: "modulo --shared-memory",
      make: function () { return { loop: axpyLoop(), machine: tinyMachine({ shared: true }) }; } },
    "axpy-mul3": { label: "axpy, MUL 점유 3", toy: "modulo --mul-interval 3",
      make: function () { return { loop: axpyLoop(), machine: tinyMachine({ mulInterval: 3 }) }; } },
    "recurrence": { label: "recurrence R→R (3, d=1)", toy: "modulo --kernel recurrence",
      make: function () { return { loop: recurrenceLoop(), machine: tinyMachine() }; } },
    "dot": { label: "dot (s += x·y)", toy: null,
      make: function () { return { loop: dotLoop(), machine: tinyMachine() }; } }
  };
  function moduloKernel(name) {
    var k = KERNELS[name];
    if (!k) fail("unknown kernel " + name);
    var made = k.make();
    return { name: name, label: k.label, toy: k.toy, loop: made.loop, machine: made.machine };
  }

  function loopCheck(loop, machine) {
    var ids = {};
    loop.ops.forEach(function (op) {
      if (has(ids, op.id)) fail("duplicate loop operation");
      if (!has(machine.specs, op.opcode)) fail("unknown loop opcode");
      ids[op.id] = true;
    });
    loop.edges.forEach(function (e) {
      if (!has(ids, e.src) || !has(ids, e.dst) || e.latency < 0 || e.distance < 0) fail("invalid loop dependence");
    });
  }

  /* Difference constraints; an improvement on pass |V| implies a positive cycle. */
  function dependenceFeasible(loop, ii) {
    var s = {};
    loop.ops.forEach(function (op) { s[op.id] = 0; });
    for (var pass = 0; pass < loop.ops.length; pass++) {
      var changed = false;
      loop.edges.forEach(function (e) {
        var bound = s[e.src] + e.latency - e.distance * ii;
        if (s[e.dst] < bound) { s[e.dst] = bound; changed = true; }
      });
      if (!changed) return true;
    }
    return loop.ops.length === 0;
  }
  function recurrenceBound(loop) {
    var sum = 0;
    loop.edges.forEach(function (e) { sum += e.latency; });
    for (var ii = 0; ii < sum + 2; ii++) if (dependenceFeasible(loop, ii)) return ii;
    fail("unsatisfiable zero-distance dependence cycle");
  }
  function resMII(loop, machine) { return resourceDemand(loop.ops, machine); }

  function validateModulo(loop, machine, starts, ii) {
    var out = [];
    if (!isInt(ii) || ii < 1) return ["II must be a positive integer"];
    loop.ops.forEach(function (op) {
      if (!has(starts, op.id) || !isInt(starts[op.id]) || starts[op.id] < 0) out.push(op.id + ": invalid modulo issue time");
    });
    if (out.length) return out;
    loop.edges.forEach(function (e) {
      var gap = starts[e.dst] + e.distance * ii - starts[e.src];
      if (gap < e.latency)
        out.push("modulo 의존성 " + e.src + "→" + e.dst + ", d=" + e.distance + ": " + e.latency + " 필요, 실제 " + gap);
    });
    var occ = {}, keys = [];
    loop.ops.forEach(function (op) {
      reservations(op, machine).forEach(function (r) {
        var k = slotKey(r[0], starts[op.id] + r[1], ii);
        if (!has(occ, k)) { occ[k] = { resource: r[0], n: 0 }; keys.push(k); }
        occ[k].n += r[2];
      });
    });
    keys.forEach(function (k) {
      var cap = capacity(machine, occ[k].resource);
      if (occ[k].n > cap) out.push("modulo 자원 " + k + ": 수요 " + occ[k].n + ", 용량 " + cap);
    });
    return out;
  }

  /* Bounded finite-domain search. Window per II: s(v) in [0, maxStages*II - 1].
   * Returns {starts, ii, resMII, recMII, mii, status, nodes, maxStages, rateOptimal,
   *          demand, tries:[{ii, window, nodes, result}]}. */
  function moduloSchedule(loop, machine, o) {
    o = o || {};
    var maxII = o.maxII == null ? 12 : o.maxII;
    var maxStages = o.maxStages == null ? 8 : o.maxStages;
    var budget = o.budget == null ? 200000 : o.budget;
    loopCheck(loop, machine);
    if (!(maxII >= 1) || !(maxStages >= 1) || !(budget >= 0)) fail("invalid modulo search limits");
    var demand = resourceDemand(loop.ops, machine);
    var res = demand.reduce(function (m, x) { return Math.max(m, x.bound); }, 0);
    var rec = recurrenceBound(loop);
    var mii = Math.max(1, res, rec);
    var nodes = 0, byId = indexBy(loop.ops), ids = loop.ops.map(function (op) { return op.id; });
    var tries = [], EXHAUSTED = { exhausted: true };
    function result(starts, ii, status) {
      return { starts: starts, ii: ii, resMII: res, recMII: rec, mii: mii, status: status, nodes: nodes,
               maxStages: maxStages, maxII: maxII, budget: budget, demand: demand, tries: tries,
               rateOptimal: ii != null && ii === mii };
    }
    for (var ii = mii; ii <= maxII; ii++) {
      var starts = {}, used = {}, limit = maxStages * ii - 1, before = nodes;
      var search = (function (II, LIMIT) {
        return function search(index) {
          if (index === ids.length) return copy(starts);
          var node = ids[index], low = 0, high = LIMIT;
          loop.edges.forEach(function (e) {
            var gap = e.latency - e.distance * II;
            if (e.dst === node && has(starts, e.src)) low = Math.max(low, starts[e.src] + gap);
            if (e.src === node && has(starts, e.dst)) high = Math.min(high, starts[e.dst] - gap);
          });
          for (var t = low; t <= high; t++) {
            if (nodes >= budget) throw EXHAUSTED;
            nodes += 1;
            // A self recurrence has both ends in the current variable.
            if (loop.edges.some(function (e) { return e.src === node && e.dst === node && e.latency > e.distance * II; })) continue;
            var op = byId[node];
            if (!fits(op, t, used, machine, II)) continue;
            starts[node] = t;
            reserve(op, t, used, machine, 1, II);
            var r = search(index + 1);
            if (r) return r;
            reserve(op, t, used, machine, -1, II);
            delete starts[node];
          }
          return null;
        };
      })(ii, limit);
      var found;
      try { found = search(0); }
      catch (x) {
        if (x !== EXHAUSTED) throw x;
        tries.push({ ii: ii, window: limit, nodes: nodes - before, result: "budget_exhausted" });
        return result(null, null, "budget_exhausted");
      }
      if (found) {
        tries.push({ ii: ii, window: limit, nodes: nodes - before, result: "found" });
        var bad = validateModulo(loop, machine, found, ii);
        if (bad.length) fail("internal: modulo schedule failed check: " + bad[0]);
        return result(found, ii, "found");
      }
      tries.push({ ii: ii, window: limit, nodes: nodes - before, result: "none" });
    }
    return result(null, null, "no_solution_in_window");
  }

  /* ---- course extensions on top of a modulo schedule ---- */
  function stageOf(s, ii) { return Math.floor(s / ii); }
  function stageCount(starts, ii) {
    var m = 0;
    for (var k in starts) if (has(starts, k)) m = Math.max(m, stageOf(starts[k], ii));
    return m + 1;
  }

  /* Modulo reservation table: rows = resources, cols = residues 0..II-1, cell = op ids. */
  function mrt(loop, machine, starts, ii) {
    var rows = {}, order = [];
    loop.ops.forEach(function (op) {
      reservations(op, machine).forEach(function (r) {
        if (!has(rows, r[0])) {
          rows[r[0]] = [];
          for (var i = 0; i < ii; i++) rows[r[0]].push([]);
          order.push(r[0]);
        }
        var res = ((starts[op.id] + r[1]) % ii + ii) % ii;
        for (var a = 0; a < r[2]; a++) rows[r[0]][res].push(op.id);
      });
    });
    return order.map(function (r) { return { resource: r, capacity: capacity(machine, r), cells: rows[r] }; });
  }

  /* Flat schedule of `iters` overlapped iterations. SC = max stage + 1.
   * Prologue = first (SC-1)*II cycles, epilogue = last (SC-1)*II cycles of (iters+SC-1)*II. */
  function unrolled(loop, starts, ii, iters) {
    var sc = stageCount(starts, ii), total = (iters + sc - 1) * ii;
    var pro = (sc - 1) * ii, epi = iters * ii, rows = [];
    for (var t = 0; t < total; t++) {
      var cells = [];
      for (var k = 0; k < iters; k++) cells.push([]);
      var region = t < pro && t >= epi ? "overlap" : t < pro ? "prologue" : t >= epi ? "epilogue" : "kernel";
      rows.push({ t: t, region: region, cells: cells });
    }
    for (var k2 = 0; k2 < iters; k2++) loop.ops.forEach(function (op) {
      var t2 = starts[op.id] + k2 * ii;
      if (t2 < total) rows[t2].cells[k2].push(op.id);
    });
    return { stages: sc, total: total, prologue: pro, kernelStart: pro, epilogueStart: epi,
             kernelCycles: Math.max(0, epi - pro), rows: rows };
  }

  /* Value lifetimes of one iteration (absolute cycles of iteration 0). Three contracts:
   *   issue (toy registers.py): [issue,     max(commit, lastUse) + 1)
   *   leq   (strict LEQ):       [issue + 1, max(commit, lastUse) + 1)  result may land at any cycle in (issue, commit]
   *   eq    (EQ):               [commit,    lastUse + 1)               no consumer -> [commit, commit + 1)
   * lastUse defaults to issue when there is no consumer (as in the toy).
   * A consumer over an edge of distance d reads at s(dst) + d*II. */
  function moduloLifetimes(loop, machine, starts, ii, contract) {
    contract = checkContract(contract == null ? "issue" : contract);
    var out = [];
    loop.ops.forEach(function (op) {
      if (op.opcode === "store") return;
      var issue = starts[op.id], lat = machine.specs[op.opcode].latency, commit = issue + lat;
      var lastUse = null;
      loop.edges.forEach(function (e) {
        if (e.src === op.id && e.reason !== "memory") {
          var u = starts[e.dst] + e.distance * ii;
          lastUse = lastUse === null ? u : Math.max(lastUse, u);
        }
      });
      out.push(lifetime(op, issue, commit, lastUse, contract, ii));
    });
    return out;
  }
  var CONTRACTS = ["issue", "leq", "eq"];
  function checkContract(c) {
    if (CONTRACTS.indexOf(c) < 0) fail("unknown lifetime contract " + JSON.stringify(c) + " (issue|leq|eq)");
    return c;
  }
  function lifetime(op, issue, commit, lastUse, contract, ii) {
    var start, end;
    if (contract === "eq") { start = commit; end = (lastUse === null ? commit : Math.max(lastUse, commit)) + 1; }
    else {
      start = contract === "leq" ? issue + 1 : issue;
      end = Math.max(lastUse === null ? issue : lastUse, commit) + 1;
    }
    var r = { value: op.id, opcode: op.opcode, issue: issue, commit: commit, lastUse: lastUse,
              start: start, end: end, length: end - start };
    if (ii) r.copies = ceilDiv(end - start, ii);
    return r;
  }

  /* Steady-state live values at each residue, counted by brute force over iterations. */
  function maxLive(lifetimes, ii) {
    var far = 0;
    lifetimes.forEach(function (l) { far = Math.max(far, l.end); });
    var M = Math.ceil(far / ii) + 2, per = [];
    for (var r = 0; r < ii; r++) {
      var T = r + M * ii, n = 0;
      lifetimes.forEach(function (l) {
        for (var k = 0; k * ii <= T; k++) if (l.start + k * ii <= T && T < l.end + k * ii) n++;
      });
      per.push(n);
    }
    return { perResidue: per, max: per.reduce(function (a, b) { return Math.max(a, b); }, 0) };
  }
  function mveFactor(lifetimes, ii) {
    return lifetimes.reduce(function (m, l) { return Math.max(m, ceilDiv(l.end - l.start, ii)); }, 1);
  }

  /* ------------------------------------------------------------------ registers.py */
  function liveIntervals(program, machine, starts, contract) {
    contract = checkContract(contract == null ? "issue" : contract);
    var out = [];
    program.ops.forEach(function (op) {
      if (op.opcode === "store") return;
      var issue = starts[op.id], commit = issue + machine.specs[op.opcode].latency, lastUse = null;
      program.ops.forEach(function (u) {
        if ((u.args || []).indexOf(op.id) >= 0) lastUse = lastUse === null ? starts[u.id] : Math.max(lastUse, starts[u.id]);
      });
      out.push(lifetime(op, issue, commit, lastUse, contract));
    });
    return out;
  }
  function peakPressure(intervals) {
    var changes = {};
    intervals.forEach(function (i) {
      if (i.start >= i.end) fail("empty or reversed live interval");
      changes[i.start] = (changes[i.start] || 0) + 1;
      changes[i.end] = (changes[i.end] || 0) - 1;
    });
    var live = 0, peak = 0;
    Object.keys(changes).map(Number).sort(function (a, b) { return a - b; })
      .forEach(function (t) { live += changes[t]; peak = Math.max(peak, live); });
    return peak;
  }
  function liveCounts(intervals, length) {
    var c = [];
    for (var t = 0; t < length; t++) c.push(0);
    intervals.forEach(function (i) { for (var t = Math.max(0, i.start); t < Math.min(length, i.end); t++) c[t]++; });
    return c;
  }
  /* Interval allocation in (start, value) order, lowest free register first. */
  function allocate(intervals, count) {
    if (!isInt(count) || count < 0) fail("register budget must be nonnegative");
    var active = [], assignment = {};
    var sorted = intervals.slice().sort(function (a, b) {
      return (a.start - b.start) || (a.value < b.value ? -1 : a.value > b.value ? 1 : 0);
    });
    for (var n = 0; n < sorted.length; n++) {
      var iv = sorted[n];
      active = active.filter(function (x) { return x.end > iv.start; });
      var usedRegs = {};
      active.forEach(function (x) { usedRegs[x.reg] = true; });
      var reg = null;
      for (var r = 0; r < count; r++) if (!usedRegs[r]) { reg = r; break; }
      if (reg === null) return { ok: false, cycle: iv.start, need: active.length + 1, have: count, value: iv.value };
      assignment[iv.value] = reg;
      active.push({ end: iv.end, reg: reg });
    }
    for (var a = 0; a < intervals.length; a++) for (var b = a + 1; b < intervals.length; b++) {
      var x = intervals[a], y = intervals[b];
      if (assignment[x.value] === assignment[y.value] && Math.max(x.start, y.start) < Math.min(x.end, y.end))
        fail("internal: register overlap " + x.value + ", " + y.value);
    }
    var regs = {};
    for (var k in assignment) if (has(assignment, k)) regs[assignment[k]] = true;
    return { ok: true, assignment: assignment, used: Object.keys(regs).length };
  }

  /* ------------------------------------------------------------------ encoding (course extension) */
  var ENCODING_SLOTS = ["TENSOR", "VECTOR", "LDST", "SCALAR"];
  function encodingDemo() {
    return [["QK0", "SMX0", "LD.K", "CNT"], ["", "", "LD.V", ""], ["", "", "", ""], ["", "", "", ""], ["PV0", "SMX1", "", ""]];
  }
  function encodingTemplatesDefault(slots) {
    slots = slots || ENCODING_SLOTS;
    var d = [slots.slice(), ["LDST"], ["TENSOR", "VECTOR"], ["LDST", "SCALAR"]];
    return d.map(function (t) { return t.filter(function (s) { return slots.indexOf(s) >= 0; }); })
            .filter(function (t) { return t.length; });
  }
  function isNop(cell) {
    var c = cell == null ? "" : String(cell).trim();
    return c === "" || c === "-" || c.toLowerCase() === "nop";
  }
  /* Costs in slot-width words ("칸"). Empty bundles in a run collapse to one wait word for
   * every method except 압축 없음. Template ids are assumed to fit in spare bits. */
  function encodingCost(grid, slots, templates) {
    slots = slots || ENCODING_SLOTS;
    templates = templates || encodingTemplatesDefault(slots);
    var S = slots.length, C = grid.length;
    var tpl = templates.map(function (t) {
      var idx = [];
      t.forEach(function (name) { var i = slots.indexOf(name); if (i >= 0 && idx.indexOf(i) < 0) idx.push(i); });
      return idx;
    });
    var ops = 0, emptyBundles = 0, runs = 0;
    var cost = { none: C * S, waitN: 0, mask: 0, stop: 0, template: 0 };
    var unencodable = [], per = [];
    for (var c = 0; c < C; c++) {
      var filled = [];
      for (var j = 0; j < S; j++) if (!isNop(grid[c][j])) filled.push(j);
      var k = filled.length;
      ops += k;
      var row = { cycle: c, ops: k, empty: k === 0, none: S };
      if (k === 0) {
        emptyBundles++;
        var runStart = c === 0 || per[c - 1].ops > 0;
        if (runStart) runs++;
        row.runStart = runStart;
        row.waitN = row.mask = row.stop = row.template = runStart ? 1 : 0;
        row.templateIndex = null;
      } else {
        row.waitN = S; row.mask = 1 + k; row.stop = k;
        var best = null;
        tpl.forEach(function (t, ti) {
          if (filled.every(function (j) { return t.indexOf(j) >= 0; }) && (best === null || t.length < tpl[best].length)) best = ti;
        });
        row.templateIndex = best;
        if (best === null) { unencodable.push(c); row.template = null; }
        else row.template = tpl[best].length;
      }
      ["waitN", "mask", "stop"].forEach(function (m) { cost[m] += row[m]; });
      if (row.template != null) cost.template += row.template;
      per.push(row);
    }
    return {
      cycles: C, slots: S, ops: ops, nops: C * S - ops, emptyBundles: emptyBundles, emptyRuns: runs,
      words: cost, stopBits: ops + runs, templateOk: unencodable.length === 0, unencodable: unencodable,
      perBundle: per
    };
  }

  /* ------------------------------------------------------------------ exports */
  return {
    // model
    extent: extent, tinyMachine: tinyMachine, reservations: reservations, capacity: capacity,
    axpy: axpy, greedyTrap: greedyTrap, dependencies: dependencies,
    // schedule
    topological: topological, heights: heights, fits: fits, conflict: conflict, reserve: reserve,
    listSchedule: listSchedule, serialSchedule: serialSchedule, compileProgram: compileProgram,
    makespan: makespan, validate: validate, bundles: bundles,
    // exact
    resourceDemand: resourceDemand, resourceBound: resourceBound, criticalPath: criticalPath,
    lowerBound: lowerBound, exactSchedule: exactSchedule,
    // modulo
    KERNELS: Object.keys(KERNELS), moduloKernel: moduloKernel,
    axpyLoop: axpyLoop, recurrenceLoop: recurrenceLoop, dotLoop: dotLoop,
    resMII: resMII, recurrenceBound: recurrenceBound, dependenceFeasible: dependenceFeasible,
    moduloSchedule: moduloSchedule, validateModulo: validateModulo,
    stageCount: stageCount, mrt: mrt, unrolled: unrolled,
    CONTRACTS: CONTRACTS, moduloLifetimes: moduloLifetimes, maxLive: maxLive, mveFactor: mveFactor,
    // registers
    liveIntervals: liveIntervals, peakPressure: peakPressure, liveCounts: liveCounts, allocate: allocate,
    // encoding
    ENCODING_SLOTS: ENCODING_SLOTS, encodingDemo: encodingDemo,
    encodingTemplatesDefault: encodingTemplatesDefault, encodingCost: encodingCost, isNop: isNop
  };
});
