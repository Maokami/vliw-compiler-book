(function(root, f) {
  if (typeof module === "object" && module && "exports" in module) module.exports = f();
  else root.VLAccel = f();
})(typeof globalThis !== "undefined" ? globalThis : {}, function() {
  "use strict";
  var NOMINAL = { L: 4, T: 6, V: 2, S: 3 };
  var KINDS = ["L", "T", "V", "S"];
  var DEFAULT_SEED = 7;
  function def(v, d) {
    return v === void 0 || v === null || v === "" ? d : v;
  }
  function flag(v, d) {
    if (v === void 0 || v === null || v === "") return d;
    return v === true || v === 1 || v === "1" || v === "true";
  }
  function isPosInt(v) {
    return typeof v === "number" && Number.isInteger(v) && v >= 1;
  }
  function pyList(xs) {
    return "[" + xs.map(function(x) {
      return "'" + x + "'";
    }).join(", ") + "]";
  }
  function cmpStr(a, b) {
    return a < b ? -1 : a > b ? 1 : 0;
  }
  function mulberry32(seed) {
    var a = seed >>> 0;
    return function() {
      a = a + 1831565813 | 0;
      var t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  function randInt(rng, lo, hi) {
    return lo + Math.floor(rng() * (hi - lo + 1));
  }
  function tileTasks(o) {
    var cfg = o || {};
    var tiles = def(cfg.tiles, 6), buffers = def(cfg.buffers, 2);
    var shared = flag(cfg.shared, false), reuse = flag(cfg.reuse, true);
    var d = Object.assign({}, NOMINAL, cfg.durations || {});
    if (!(tiles >= 0) || !(buffers >= 1)) throw new Error("tiles >= 0 and buffers >= 1 required");
    KINDS.forEach(function(k2) {
      if (!isPosInt(d[k2])) throw new Error("duration " + k2 + " must be a positive integer");
    });
    var tasks = [];
    for (var k = 0; k < tiles; k++) {
      var x = "x" + k % buffers, y = "y" + k % buffers;
      var inFree = reuse && k >= buffers ? ["T" + (k - buffers)] : [];
      var outFree = reuse && k >= buffers ? ["S" + (k - buffers)] : [];
      tasks.push(
        { id: "L" + k, kind: "L", tile: k, duration: d.L, engine: shared ? "DMA" : "LOAD", deps: inFree, accesses: [{ buffer: x, mode: "w" }] },
        { id: "T" + k, kind: "T", tile: k, duration: d.T, engine: "TENSOR", deps: ["L" + k].concat(outFree), accesses: [{ buffer: x, mode: "r" }, { buffer: y, mode: "w" }] },
        { id: "V" + k, kind: "V", tile: k, duration: d.V, engine: "VECTOR", deps: ["T" + k], accesses: [{ buffer: y, mode: "rw" }] },
        { id: "S" + k, kind: "S", tile: k, duration: d.S, engine: shared ? "DMA" : "STORE", deps: ["V" + k], accesses: [{ buffer: y, mode: "r" }] }
      );
    }
    return tasks;
  }
  function validateTasks(tasks) {
    var ids = {};
    tasks.forEach(function(t) {
      if (ids[t.id]) throw new Error("duplicate task id");
      ids[t.id] = 1;
    });
    tasks.forEach(function(t) {
      if (!isPosInt(t.duration) || KINDS.indexOf(t.kind) < 0) throw new Error("invalid task " + t.id);
      t.deps.forEach(function(dep) {
        if (!ids[dep]) throw new Error(t.id + ": unknown completion token");
      });
      t.accesses.forEach(function(a) {
        if (["r", "w", "rw"].indexOf(a.mode) < 0) throw new Error("invalid buffer access mode");
      });
    });
  }
  function nominalDurations(tasks) {
    var m = {};
    tasks.forEach(function(t) {
      m[t.id] = t.duration;
    });
    return m;
  }
  function endOf(tl, id) {
    return tl.starts[id] + tl.durations[id];
  }
  function makespanOf(tl) {
    var m = 0;
    Object.keys(tl.starts).forEach(function(id) {
      m = Math.max(m, endOf(tl, id));
    });
    return m;
  }
  function timeline(starts, durations) {
    var base = { starts, durations };
    return { starts, durations, makespan: makespanOf(base) };
  }
  function tokenSchedule(tasks, actualDurations, opts) {
    var cfg = opts || {};
    validateTasks(tasks);
    var actual = actualDurations == null ? nominalDurations(tasks) : Object.assign({}, actualDurations);
    var idsA = Object.keys(actual).sort(), idsT = tasks.map(function(t) {
      return t.id;
    }).sort();
    if (idsA.join(",") !== idsT.join(",") || idsA.some(function(id) {
      return !isPosInt(actual[id]);
    }))
      throw new Error("every task needs a positive integer duration");
    var pending = cfg.policy === "store-first" ? tasks.filter(function(t) {
      return t.kind === "S";
    }).concat(tasks.filter(function(t) {
      return t.kind !== "S";
    })) : tasks.slice();
    var running = /* @__PURE__ */ new Map();
    var done = /* @__PURE__ */ new Set();
    var starts = {};
    var now = 0;
    while (pending.length || running.size) {
      Array.from(running.entries()).forEach(function(e) {
        if (e[1].end <= now) {
          done.add(e[1].id);
          running.delete(e[0]);
        }
      });
      var still = [];
      pending.forEach(function(task) {
        if (!running.has(task.engine) && task.deps.every(function(dep) {
          return done.has(dep);
        })) {
          starts[task.id] = now;
          running.set(task.engine, { id: task.id, end: now + actual[task.id] });
        } else still.push(task);
      });
      pending = still;
      if (running.size) {
        now = Math.min.apply(null, Array.from(running.values()).map(function(r) {
          return r.end;
        }));
      } else if (pending.length) {
        throw new Error("dependency deadlock: " + pending.map(function(t) {
          return t.id + " waits " + pyList(t.deps.filter(function(dep) {
            return !done.has(dep);
          }).sort(cmpStr));
        }).join("; "));
      }
    }
    return timeline(starts, actual);
  }
  function staticPlan(tasks, opts) {
    return tokenSchedule(tasks, null, opts);
  }
  function jitterDurations(tasks, seed, maxExtra) {
    var rng = mulberry32(def(seed, DEFAULT_SEED)), extra = def(maxExtra, 7), m = {};
    tasks.forEach(function(t) {
      m[t.id] = t.duration + (t.kind === "L" || t.kind === "S" ? randInt(rng, 0, extra) : 0);
    });
    return m;
  }
  function table91Durations(tasks) {
    var loads = [9, 10, 5, 9, 7, 5], stores = [5, 3, 4, 3, 3, 9], actual = {};
    tasks.forEach(function(t) {
      var index = Number(t.id.slice(1));
      actual[t.id] = t.kind === "L" ? loads[index] : t.kind === "S" ? stores[index] : t.duration;
      if (!isPosInt(actual[t.id])) throw new Error("Table 9.1 supports at most six tiles");
    });
    return actual;
  }
  function conflictingAccesses(a, b) {
    var out = [];
    a.accesses.forEach(function(x) {
      b.accesses.forEach(function(y) {
        if (x.buffer === y.buffer && (x.mode.indexOf("w") >= 0 || y.mode.indexOf("w") >= 0)) out.push([x.buffer, x.mode, y.mode]);
      });
    });
    return out;
  }
  function pyTuples(list) {
    return "[" + list.map(function(t) {
      return "(" + t.map(function(s) {
        return "'" + s + "'";
      }).join(", ") + ")";
    }).join(", ") + "]";
  }
  function valueVersions(tasks, tl) {
    var byTile = /* @__PURE__ */ new Map();
    tasks.forEach(function(t) {
      if (!byTile.has(t.tile)) byTile.set(t.tile, []);
      byTile.get(t.tile).push(t);
    });
    var versions = [];
    byTile.forEach(function(list, tile) {
      list.forEach(function(w, i) {
        w.accesses.forEach(function(acc) {
          if (acc.mode.indexOf("w") < 0) return;
          var readers = [];
          for (var j = i + 1; j < list.length; j++) {
            var a2 = list[j].accesses.filter(function(a) {
              return a.buffer === acc.buffer;
            })[0];
            if (!a2) continue;
            if (a2.mode.indexOf("r") >= 0) readers.push(list[j].id);
            if (a2.mode.indexOf("w") >= 0) break;
          }
          var end = endOf(tl, w.id), last = null;
          readers.forEach(function(r) {
            var e = endOf(tl, r);
            if (e >= end) {
              end = e;
              last = r;
            }
          });
          versions.push({
            buffer: acc.buffer,
            tile,
            writer: w.id,
            writerKind: w.kind,
            readers,
            lastReader: last,
            start: tl.starts[w.id],
            end
          });
        });
      });
    });
    return versions;
  }
  function validateTimeline(tasks, tl) {
    validateTasks(tasks);
    tasks.forEach(function(t) {
      if (!(t.id in tl.starts) || !(t.id in tl.durations)) throw new Error("timeline must cover every task");
      if (!Number.isInteger(tl.starts[t.id]) || tl.starts[t.id] < 0) throw new Error("invalid task start time");
      if (!isPosInt(tl.durations[t.id])) throw new Error("invalid task duration");
    });
    var s = function(id) {
      return tl.starts[id];
    }, e = function(id) {
      return endOf(tl, id);
    };
    var token = [];
    var engine = [];
    var interval = [];
    var lifetime = [];
    var pairFirst = null;
    tasks.forEach(function(t) {
      t.deps.forEach(function(dep) {
        if (e(dep) > s(t.id)) token.push({
          dep,
          task: t.id,
          done: e(dep),
          start: s(t.id),
          message: "completion token " + dep + "->" + t.id + ": done=" + e(dep) + ", start=" + s(t.id)
        });
      });
    });
    for (var i = 0; i < tasks.length; i++) {
      for (var j = i + 1; j < tasks.length; j++) {
        var a = tasks[i], b = tasks[j];
        var lo = Math.max(s(a.id), s(b.id)), hi = Math.min(e(a.id), e(b.id));
        if (!(lo < hi)) continue;
        if (a.engine === b.engine) {
          var ev = {
            a: a.id,
            b: b.id,
            engine: a.engine,
            from: lo,
            to: hi,
            message: "engine conflict " + a.engine + ": " + a.id + ", " + b.id
          };
          engine.push(ev);
          if (!pairFirst) pairFirst = ev;
          continue;
        }
        var c = conflictingAccesses(a, b);
        if (c.length) {
          var iv = {
            a: a.id,
            b: b.id,
            buffers: c.map(function(x) {
              return x[0];
            }),
            from: lo,
            to: hi,
            message: "buffer lifetime conflict " + a.id + ", " + b.id + ": " + pyTuples(c)
          };
          interval.push(iv);
          if (!pairFirst) pairFirst = iv;
        }
      }
    }
    var versions = valueVersions(tasks, tl);
    versions.forEach(function(v) {
      tasks.forEach(function(x) {
        if (x.id === v.writer || v.readers.indexOf(x.id) >= 0) return;
        var writes = x.accesses.some(function(a2) {
          return a2.buffer === v.buffer && a2.mode.indexOf("w") >= 0;
        });
        if (!writes) return;
        var lo2 = Math.max(s(x.id), v.start), hi2 = Math.min(e(x.id), v.end);
        if (!(lo2 < hi2)) return;
        v.violated = true;
        lifetime.push({
          writer: x.id,
          buffer: v.buffer,
          tile: v.tile,
          version: v.writer,
          lastReader: v.lastReader,
          live: [v.start, v.end],
          write: [s(x.id), e(x.id)],
          from: lo2,
          to: hi2,
          message: x.id + " 쓰기 [" + s(x.id) + "," + e(x.id) + ")가 " + v.buffer + "의 tile " + v.tile + " 값 수명 [" + v.start + "," + v.end + ")과 겹침 (정의 " + v.writer + " → 마지막 사용 " + (v.lastReader || v.writer) + ")"
        });
      });
    });
    function res(list) {
      return { ok: list.length === 0, violations: list, first: list.length ? list[0].message : null };
    }
    var toyMsg = token.length ? token[0].message : pairFirst ? pairFirst.message : null;
    return {
      token: res(token),
      engine: res(engine),
      interval: res(interval),
      lifetime: res(lifetime),
      versions,
      toy: { ok: toyMsg === null, message: toyMsg },
      ok: !token.length && !engine.length && !interval.length && !lifetime.length
    };
  }
  var WEIGHTS = [[2, 1], [1, 3]];
  function inputTile(k) {
    return [[k + 1, -k - 2], [k + 3, k - 1]];
  }
  function matmul(x) {
    return [0, 1].map(function(i) {
      return [0, 1].map(function(j) {
        return x[i][0] * WEIGHTS[0][j] + x[i][1] * WEIGHTS[1][j];
      });
    });
  }
  function epilogue(x) {
    return x.map(function(row) {
      return row.map(function(v) {
        return Math.max(0, v + 1);
      });
    });
  }
  function referenceTiles(tiles) {
    var m = {};
    for (var k = 0; k < tiles; k++) m[k] = [[k + 1, 0], [3 * k + 6, 4 * k + 1]];
    return m;
  }
  function executeTiles(tasks, tl) {
    var startsAt = /* @__PURE__ */ new Map();
    var completions = /* @__PURE__ */ new Map();
    var timesSet = /* @__PURE__ */ new Set();
    tasks.forEach(function(t) {
      var st = tl.starts[t.id];
      if (!startsAt.has(st)) startsAt.set(st, []);
      startsAt.get(st).push(t);
      timesSet.add(st);
      timesSet.add(endOf(tl, t.id));
    });
    var times = Array.from(timesSet).sort(function(a, b) {
      return a - b;
    });
    var memory = {};
    var output = {};
    for (var n = 0; n < times.length; n++) {
      var now = times[n];
      (completions.get(now) || []).forEach(function(c) {
        if (c.task.kind === "S") output[c.task.tile] = c.value;
        else if (c.dest) memory[c.dest] = { tile: c.task.tile, value: c.value };
      });
      var list = startsAt.get(now) || [];
      for (var i = 0; i < list.length; i++) {
        var task = list[i], value, dest;
        if (task.kind === "L") {
          value = inputTile(task.tile);
          dest = task.accesses[0].buffer;
        } else {
          var source = task.accesses.filter(function(a) {
            return a.mode.indexOf("r") >= 0;
          })[0].buffer;
          if (!(source in memory) || memory[source].tile !== task.tile) {
            return {
              ok: false,
              task: task.id,
              buffer: source,
              time: now,
              output,
              found: source in memory ? memory[source].tile : null,
              message: task.id + ": stale/unavailable tile in " + source
            };
          }
          value = memory[source].value;
          if (task.kind === "T") value = matmul(value);
          else if (task.kind === "V") value = epilogue(value);
          var w = task.accesses.filter(function(a) {
            return a.mode.indexOf("w") >= 0;
          })[0];
          dest = w ? w.buffer : null;
        }
        var end = endOf(tl, task.id);
        if (!completions.has(end)) completions.set(end, []);
        completions.get(end).push({ task, dest, value });
      }
    }
    var tiles = tasks.reduce(function(m, t) {
      return Math.max(m, t.tile + 1);
    }, 0);
    var expected = referenceTiles(tiles);
    if (JSON.stringify(output) !== JSON.stringify(expected)) {
      return { ok: false, output, expected, message: "tile output mismatch" };
    }
    return { ok: true, output, expected, message: tiles + " tiles 일치" };
  }
  function lowerBoundII(o) {
    var cfg = o || {};
    var d = Object.assign({}, NOMINAL, cfg.durations || {});
    var occ = flag(cfg.shared, false) ? { DMA: d.L + d.S, TENSOR: d.T, VECTOR: d.V } : { LOAD: d.L, TENSOR: d.T, VECTOR: d.V, STORE: d.S };
    var best = "";
    Object.keys(occ).forEach(function(k) {
      if (!best || occ[k] > occ[best]) best = k;
    });
    return { value: occ[best], engine: best, perEngine: occ };
  }
  function gapScenario() {
    var tasks = tileTasks({ tiles: 2, buffers: 1, shared: false, reuse: false });
    var starts = { L0: 0, L1: 4, T0: 8, V0: 14, S0: 16, T1: 19, V1: 25, S1: 27 };
    return {
      tasks,
      timeline: timeline(starts, nominalDurations(tasks)),
      options: { tiles: 2, buffers: 1, shared: false, reuse: false }
    };
  }
  function engineOrder(shared) {
    return shared ? ["DMA", "TENSOR", "VECTOR"] : ["LOAD", "TENSOR", "VECTOR", "STORE"];
  }
  function simulateTiles(o) {
    var cfg = o || {};
    var opts = {
      tiles: def(cfg.tiles, 6),
      buffers: def(cfg.buffers, 2),
      shared: flag(cfg.shared, false),
      reuse: flag(cfg.reuse, true),
      mode: cfg.mode === "tokens" ? "tokens" : "static",
      jitter: flag(cfg.jitter, false),
      seed: def(cfg.seed, DEFAULT_SEED),
      durations: Object.assign({}, NOMINAL, cfg.durations || {}),
      policy: cfg.policy === "store-first" ? "store-first" : "source",
      scenario: cfg.scenario === "gap" ? "gap" : null,
      sample: cfg.sample === "table9-1" ? "table9-1" : "generated"
    };
    var tasks, tl, plan = null, actual;
    if (opts.scenario === "gap") {
      var g = gapScenario();
      tasks = g.tasks;
      tl = g.timeline;
      Object.assign(opts, g.options, { mode: "static", jitter: false, durations: Object.assign({}, NOMINAL) });
    } else {
      if (opts.sample === "table9-1") {
        if (opts.tiles > 6) throw new Error("Table 9.1 supports at most six tiles");
        opts.durations = Object.assign({}, NOMINAL);
      }
      tasks = tileTasks(opts);
      actual = opts.sample === "table9-1" ? table91Durations(tasks) : opts.jitter ? jitterDurations(tasks, opts.seed) : nominalDurations(tasks);
      if (opts.mode === "static") {
        plan = staticPlan(tasks, { policy: opts.policy });
        tl = timeline(plan.starts, actual);
      } else {
        tl = tokenSchedule(tasks, actual, { policy: opts.policy });
      }
    }
    var tStarts = tasks.filter(function(t) {
      return t.kind === "T";
    }).map(function(t) {
      return tl.starts[t.id];
    });
    var gaps = [];
    for (var i = 1; i < tStarts.length; i++) gaps.push(tStarts[i] - tStarts[i - 1]);
    return {
      options: opts,
      tasks,
      timeline: tl,
      plan,
      makespan: tl.makespan,
      checks: validateTimeline(tasks, tl),
      numeric: executeTiles(tasks, tl),
      lowerBound: lowerBoundII(opts),
      tensorStarts: tStarts,
      tensorGaps: gaps,
      steadyInterval: gaps.length ? gaps[gaps.length - 1] : null,
      engines: engineOrder(opts.shared)
    };
  }
  function formatTimeline(tasks, tl) {
    var lines = ["makespan=" + tl.makespan + " cycles"];
    tasks.slice().sort(function(a, b) {
      return tl.starts[a.id] - tl.starts[b.id] || cmpStr(a.id, b.id);
    }).forEach(function(t) {
      lines.push(t.id.padEnd(4) + " " + t.engine.padEnd(6) + " [" + String(tl.starts[t.id]).padStart(3) + "," + String(endOf(tl, t.id)).padStart(3) + ") after=" + (t.deps.join(",") || "-"));
    });
    return lines.join("\n");
  }
  function subjectParticle(n) {
    var d = Math.abs(n) % 10;
    return d === 2 || d === 4 || d === 5 || d === 9 ? "가" : "이";
  }
  function blockOps(blen) {
    return [{ op: "VLD", d: 0 }, { op: "PUSH", d: 1 }, { op: "MMA", d: 2 }, { op: "POP", d: blen - 2 }, { op: "VST", d: blen - 1 }];
  }
  function blockRun(n, B, blen, durs, fixedTB) {
    var blocks = [], loadEnd = 0, prevEnd = 0;
    for (var k = 0; k < n; k++) {
      var slotFree = k >= B ? blocks[k - B].end : 0;
      var ls = Math.max(loadEnd, slotFree), le = ls + durs[k];
      loadEnd = le;
      var tb = fixedTB ? fixedTB[k] : Math.max(le, prevEnd);
      var blk = {
        k,
        loadStart: ls,
        loadEnd: le,
        flag: le,
        slotFree,
        dma: durs[k],
        start: tb,
        end: tb + blen,
        stall: tb - prevEnd,
        violation: tb < le
      };
      blocks.push(blk);
      prevEnd = blk.end;
    }
    return blocks;
  }
  function blockFlag(o) {
    var cfg = o || {};
    var n = def(cfg.blocks, 6), B = def(cfg.buffers, 2), dma = def(cfg.dma, 5), jitter = def(cfg.jitter, 4);
    var seed = def(cfg.seed, DEFAULT_SEED), blen = def(cfg.blen, 6), mode = cfg.mode === "static" ? "static" : "flag";
    if (!(n >= 1) || !(B >= 1) || !(dma >= 1) || !(jitter >= 0) || !(blen >= 5)) throw new Error("blocks, buffers, dma >= 1, jitter >= 0, blen >= 5 required");
    var rng = mulberry32(seed), actual = [], nominal = [];
    for (var k = 0; k < n; k++) {
      nominal.push(dma);
      actual.push(dma + randInt(rng, 0, jitter));
    }
    var plan = blockRun(n, B, blen, nominal, null);
    var blocks = mode === "flag" ? blockRun(n, B, blen, actual, null) : blockRun(n, B, blen, actual, plan.map(function(b) {
      return b.start;
    }));
    var violations = [];
    blocks.forEach(function(b, i) {
      b.planned = plan[i].start;
      if (b.violation) {
        b.message = "블록 " + b.k + subjectParticle(b.k) + " 입력 준비 전 시작 (T_B=" + b.start + ", flag=" + b.flag + ")";
        violations.push(b.message);
      }
    });
    var makespan = blocks.reduce(function(m, b) {
      return Math.max(m, b.end, b.loadEnd);
    }, 0);
    var totalStall = blocks.reduce(function(m, b) {
      return m + b.stall;
    }, 0);
    return {
      mode,
      blocks,
      plan,
      makespan,
      totalStall,
      violations,
      ops: blockOps(blen),
      dmaDurations: actual,
      blen
    };
  }
  function runQueues(commands, depth) {
    if (!(depth >= 1)) throw new Error("queue depth must be positive");
    var ids = new Set(commands.map(function(c2) {
      return c2.id;
    }));
    if (ids.size !== commands.length || commands.some(function(c2) {
      return !(def(c2.duration, 1) >= 1) || !(c2.deps || []).every(function(d) {
        return ids.has(d);
      });
    })) throw new Error("invalid command stream");
    var engines = [];
    commands.forEach(function(c2) {
      if (engines.indexOf(c2.engine) < 0) engines.push(c2.engine);
    });
    var queues = /* @__PURE__ */ new Map();
    var running = /* @__PURE__ */ new Map();
    var done = /* @__PURE__ */ new Set();
    var trace = [];
    var snapshots = [];
    var pc = 0, now = 0, total = commands.length;
    function q(e) {
      if (!queues.has(e)) queues.set(e, []);
      return queues.get(e);
    }
    function deps(c2) {
      return c2.deps || [];
    }
    function snap() {
      var rq = {}, rr = {};
      engines.forEach(function(e) {
        rq[e] = (queues.get(e) || []).map(function(c2) {
          return c2.id;
        });
      });
      running.forEach(function(v, e) {
        rr[e] = { id: v.cmd.id, end: v.end };
      });
      snapshots.push({
        step: trace.length,
        line: trace.length ? trace[trace.length - 1] : null,
        now,
        pc,
        queues: rq,
        running: rr,
        done: Array.from(done).sort(cmpStr)
      });
    }
    function log(line) {
      trace.push(line);
      snap();
    }
    function result(status) {
      return {
        status,
        cycles: now,
        completed: Array.from(done).sort(cmpStr),
        trace,
        snapshots,
        engines,
        commands,
        depth
      };
    }
    snap();
    while (done.size < total) {
      Array.from(running.entries()).forEach(function(e) {
        if (e[1].end === now) {
          done.add(e[1].cmd.id);
          running.delete(e[0]);
          log(now + ": complete " + e[1].cmd.id);
        }
      });
      while (pc < total) {
        var c = commands[pc];
        if (q(c.engine).length >= depth) {
          log(now + ": producer blocked at " + c.id + ": " + c.engine + " FIFO full");
          break;
        }
        q(c.engine).push(c);
        pc += 1;
        log(now + ": enqueue " + c.id);
      }
      var started = false;
      queues.forEach(function(queue, engine) {
        if (!running.has(engine) && queue.length && deps(queue[0]).every(function(d) {
          return done.has(d);
        })) {
          var cmdItem = queue.shift();
          running.set(engine, { cmd: cmdItem, end: now + def(cmdItem.duration, 1) });
          log(now + ": start " + cmdItem.id);
          started = true;
        }
      });
      if (done.size === total) break;
      if (!running.size) {
        queues.forEach(function(queue, engine) {
          if (queue.length) {
            var waits = deps(queue[0]).filter(function(d) {
              return !done.has(d);
            });
            waits = Array.from(new Set(waits)).sort(cmpStr);
            log(now + ": " + engine + " head " + queue[0].id + " waits for " + pyList(waits));
          }
        });
        return result("deadlock");
      }
      if (started && pc < total) now += 1;
      else now = Math.min.apply(null, Array.from(running.values()).map(function(r) {
        return r.end;
      }));
    }
    return result("completed");
  }
  function cmd(id, engine, deps) {
    return { id, engine, deps: deps || [], duration: 1 };
  }
  var QUEUE_PRESETS = {
    admission: [cmd("A0", "A", ["B0"]), cmd("A1", "A"), cmd("B0", "B")],
    pipeline: [
      cmd("M0", "M"),
      cmd("M1", "M"),
      cmd("M2", "M"),
      cmd("M3", "M", ["V0"]),
      cmd("M4", "M", ["V1"]),
      cmd("M5", "M", ["V2"]),
      cmd("V0", "V", ["M0"]),
      cmd("V1", "V", ["M1"]),
      cmd("V2", "V", ["M2"])
    ]
  };
  function producerFirstOrder(commands) {
    var left = commands.slice(), out = [], emitted = /* @__PURE__ */ new Set();
    while (left.length) {
      var i = left.findIndex(function(c) {
        return (c.deps || []).every(function(d) {
          return emitted.has(d);
        });
      });
      if (i < 0) throw new Error("cyclic command dependencies");
      emitted.add(left[i].id);
      out.push(left.splice(i, 1)[0]);
    }
    return out;
  }
  function queuePreset(name, order) {
    var base = (QUEUE_PRESETS[name] || QUEUE_PRESETS.admission).map(function(c) {
      return { id: c.id, engine: c.engine, deps: c.deps.slice(), duration: c.duration };
    });
    if (order !== "producer-first") return base;
    if (!QUEUE_PRESETS[name] || name === "admission") return [base[2], base[0], base[1]];
    return producerFirstOrder(base);
  }
  return {
    NOMINAL,
    DEFAULT_SEED,
    mulberry32,
    randInt,
    tileTasks,
    tokenSchedule,
    staticPlan,
    jitterDurations,
    validateTimeline,
    valueVersions,
    executeTiles,
    referenceTiles,
    lowerBoundII,
    gapScenario,
    simulateTiles,
    formatTimeline,
    engineOrder,
    blockFlag,
    blockOps,
    runQueues,
    QUEUE_PRESETS,
    producerFirstOrder,
    queuePreset
  };
});
