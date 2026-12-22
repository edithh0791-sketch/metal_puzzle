import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Chess } from "chess.js";
import {
  duration,
  frames,
  makePosition,
  moveText,
  notation,
  numberMove,
  score,
  signed,
  solution,
  squares,
  turnLine,
  ucimove,
  userMove,
  validSquares,
  mateLines,
  rehearsal,
  type Collection,
} from "../src/model.ts";

const collection: Collection = JSON.parse(
  readFileSync(process.env.COLLECTION || "../studio/collection.json", "utf8"),
);
const atlas = JSON.parse(
  readFileSync(process.env.ATLAS || "../studio/openings.json", "utf8"),
);
const epd = (b: Chess) => b.fen().split(" ").slice(0, 4).join(" ");

test("board orientation, clocks and score perspective", () => {
  assert.deepEqual(squares(true), squares(false).reverse());
  assert.equal(squares(false)[0], "a8");
  assert.equal(new Set(squares(true)).size, 64);
  assert.equal(numberMove(53, "Qxf2+"), "27... Qxf2+");
  assert.equal(numberMove(0, "e4"), "1. e4");
  assert.equal(duration(183), "03:03");
  assert.equal(signed(-432), "−4.32");
  const s = {
    cp: null,
    mate: -3,
    depth: 30,
    nodes: 500,
    pv: [],
    wdl: [0, 0, 1000],
  };
  assert.equal(score(s, true), "M3");
  assert.equal(score(s), "−M3");
  assert.equal(score({ ...s, cp: 101, mate: null }, true), "−1.01");
});

test("replaying, formatting and branching preserve the original position", () => {
  const path = [
    "e2e4",
    "e7e5",
    "g1f3",
    "b8c6",
    "f1b5",
    "a7a6",
    "b5a4",
    "g8f6",
    "e1g1",
  ];
  const timeline = frames(path);
  assert.equal(timeline.length, 10);
  assert.equal(timeline[9].last?.san, "O-O");
  assert.equal(timeline[8].board.get("e1")?.type, "k");
  assert.equal(timeline[9].board.get("f1")?.type, "r");
  assert.equal(
    notation(path),
    "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O",
  );
  assert.equal(
    turnLine(timeline[1].board, path.slice(1), 3),
    "1... e5 2. Nf3 Nc6",
  );
  assert.equal(moveText(timeline[1].board, "c7c5"), "c5");
  assert.equal(timeline[1].board.fen(), timeline[1].fen);
  assert.throws(() => makePosition(["a2a5"]));
});

test("underpromotion and en passant survive board interaction", () => {
  const p = new Chess("4k3/P7/8/8/8/8/8/4K3 w - - 0 1");
  assert.equal(userMove(ucimove(p, "a7a8n")), "a7a8n");
  assert.equal(p.get("a8")?.type, "n");
  const ep = makePosition(["e2e4", "a7a6", "e4e5", "d7d5"]);
  assert(validSquares(ep, "e5").includes("d6"));
  assert.equal(ucimove(ep, "e5d6").san, "exd6");
  assert.equal(ep.get("d5"), undefined);
});

test("all published prompts, answers, refutations and defensive variations are playable", () => {
  assert(collection.items.length);
  for (const item of collection.items) {
    const board = makePosition(item.history);
    assert.equal(board.turn(), item.side);
    assert(item.pgn.includes(item.id));
    if (item.kind === "puzzle") {
      const line = solution(item);
      assert.equal(line.length, item.decisions.length * 2 - 1);
      assert.equal(item.curve.length, item.lure.length);
      assert.equal(item.curve.at(-1)?.depth, item.lure.at(-1)?.depth);
      assert(item.depth >= 30);
      if (item.sensitivity?.path) {
        const { path, missed, free } = item.sensitivity;
        assert.deepEqual(
          path.map((s) => s.depth),
          [8, 9, 10, 11, 12, 13, 14],
        );
        assert.deepEqual(path[2], free);
        assert.equal(
          path.every((s) => s.pv[0] !== line[0]),
          missed,
        );
        for (const sample of path) turnLine(board, sample.pv, sample.pv.length);
      }
      if (item.split) {
        const check = item.split;
        const shallow = item.curve.slice(3, 6).sort((a, b) => a.cp! - b.cp!)[1];
        assert.equal(check.shallow, shallow.depth);
        const base = makePosition([...item.history, ...check.path]);
        assert.notEqual(check.checks[0].pv[0], check.checks[1].pv[0]);
        for (const [i, s] of check.checks.entries()) {
          const ref = i === 0 ? shallow : item.curve.at(-1)!;
          assert.deepEqual(ref.pv.slice(0, check.path.length), check.path);
          assert.equal(s.pv[0], ref.pv[check.path.length]);
          assert(s.depth >= 24);
          assert(s.mate != null || s.nodes >= 5000000);
          turnLine(base, s.pv, s.pv.length);
        }
      }
      if (item.branch) {
        const { ply, original, move } = item.branch;
        assert.equal(move, item.history[ply]);
        const other = [...item.history];
        other[ply] = original;
        assert.notEqual(makePosition(other).fen(), board.fen());
        const fork = item.sensitivity?.fork;
        if (fork) {
          const start = makePosition(item.history.slice(0, ply));
          assert.equal(fork.original.pv[0], original);
          assert.equal(fork.changed.pv[0], move);
          for (const check of [fork.free, fork.original, fork.changed]) {
            turnLine(start, check.pv, check.pv.length);
            assert(
              check.depth >= 24 &&
                (check.nodes >= 5000000 || check.mate != null),
            );
          }
        }
      }
      for (const s of [
        ...item.curve,
        ...item.lure,
        item.unrestricted,
        item.excluded,
      ]) {
        assert(s.pv.length);
        turnLine(board, s.pv, s.pv.length);
      }
      if (item.mate) {
        const paths = mateLines(item.mate.tree);
        assert.equal(paths.length, item.mate.leaves);
        for (const line of paths) {
          const b = new Chess(board.fen());
          for (const uci of line) ucimove(b, uci);
          assert(b.isCheckmate());
          assert(line.length <= item.mate.bound * 2 - 1);
        }
      }
      const previous = makePosition(item.history.slice(0, -1));
      assert.equal(item.lead.last.pv[0], item.history.at(-1));
      turnLine(previous, item.lead.last.pv, 50);
      if (item.lead.instead) {
        assert.notEqual(item.lead.instead.pv[0], item.lead.last.pv[0]);
        turnLine(previous, item.lead.instead.pv, 50);
      } else assert.equal(previous.moves().length, 1);
      for (const [i, d] of item.decisions.entries()) {
        const options = board.moves({ verbose: true }).map(userMove).sort();
        assert.deepEqual(
          [d.move, ...Object.keys(d.alternatives)].sort(),
          options,
        );
        assert.equal(options.length, d.legal);
        assert(d.alternatives[d.bait]);
        for (const [m, record] of Object.entries(d.alternatives)) {
          assert.equal(record.pv[0], m);
          turnLine(board, record.pv, 50);
        }
        ucimove(board, d.move);
        if (d.freeDefense) {
          assert.deepEqual(
            Object.keys(d.defenses).sort(),
            board.moves({ verbose: true }).map(userMove).sort(),
          );
          assert.equal(Object.keys(d.defenses).length, d.screened);
          assert(d.freeDefense.depth >= 26);
          turnLine(board, d.freeDefense.pv, 50);
          for (const s of Object.values(d.defenses)) {
            assert(s.depth >= 24 && (s.nodes >= 5000000 || s.mate));
          }
        }
        for (const [m, record] of Object.entries(d.defenses)) {
          assert.equal(record.pv[0], m);
          turnLine(board, record.pv, 50);
        }
        if (i < item.decisions.length - 1) ucimove(board, d.reply!);
      }
      turnLine(board, item.finish, 50);
      for (const s of item.closest) turnLine(new Chess(s.fen), s.moves, 50);
    } else {
      assert(item.stats.every((s) => s.n === 0));
      assert(Math.max(...item.stats.map((s) => s.count)) >= 300);
      assert(item.losses.every((n) => n <= 0.030000001));
      assert(item.replies.length >= 3);
      turnLine(board, item.main.pv, 50);
      assert.equal(item.tested.pv[0], item.move);
      if (item.repeat) {
        assert(item.repeat.loss <= 0.030000001);
        for (const s of [item.repeat.fixed, item.repeat.best])
          turnLine(board, s.pv, 50);
        assert.equal(item.repeat.fixed.pv[0], item.move);
      }
      if (item.comparison) {
        const c = item.comparison;
        const frequent = item.stats.reduce((a, b) =>
          a.count >= b.count ? a : b,
        );
        assert.equal(c.popular.pv[0], frequent.lines[0].move);
        assert.equal(c.source, frequent.source);
        assert.equal(c.fixed.pv[0], item.move);
        assert.equal(c.control.pv[0], c.free.pv[0]);
        assert(c.loss <= 0.030000001);
        for (const r of [c.free, c.control, c.fixed, c.popular]) {
          assert(r.depth >= 30 && r.nodes >= 20000000);
          turnLine(board, r.pv, 50);
        }
      }
      for (const [i, reply] of item.replies.entries()) {
        if (reply.route) {
          const path = [
            ...item.history,
            item.move,
            ...reply.line.slice(0, reply.route.ply),
          ];
          assert(reply.route.ply > 0 && reply.route.ply <= 6);
          assert.notDeepEqual(path, reply.route.history);
          assert.equal(
            epd(makePosition(path)),
            epd(makePosition(reply.route.history)),
          );
        }
        const line = rehearsal(item, i);
        assert(line.length >= 3 && line.length <= 7 && line.length % 2 === 1);
        assert.equal(line[0], item.move);
        assert.equal(line[1], reply.uci);
        assert.notEqual(
          makePosition([...item.history, ...line]).turn(),
          item.side,
        );
      }
      ucimove(board, item.move);
      if (item.comparison) turnLine(board, item.comparison.defense.pv, 50);
      if (item.repeat) {
        for (const s of [
          item.repeat.defense,
          ...item.repeat.natural.map((row) => row.score),
        ])
          turnLine(board, s.pv, 50);
        const error = item.repeat.danger;
        if (error)
          turnLine(
            board,
            [item.replies[0].uci, error.move, ...error.score.pv],
            50,
          );
      }
      for (const r of item.replies) {
        assert.equal(r.line[0], r.uci);
        turnLine(board, r.line, 50);
        turnLine(board, r.score.pv, 50);
      }
    }
  }
});

test("all 3865 lines resolve to the correct dictionary position in chess.js", () => {
  assert.equal(atlas.lines.length, 3865);
  assert.equal(new Set(atlas.lines.map((l: string[]) => l[0])).size, 500);
  assert.equal(Object.keys(atlas.positions).length, 7983);
  const keys = Object.keys(atlas.positions);
  for (const [i, line] of atlas.lines.entries()) {
    const b = new Chess();
    for (const u of line[2].split(" ")) {
      const rows = atlas.positions[epd(b)][1];
      const edge = rows.find((r: string[]) => r[0] === u);
      ucimove(b, u);
      assert.equal(keys[edge[1]], epd(b));
    }
    assert(atlas.positions[epd(b)][0].includes(i));
  }
});
