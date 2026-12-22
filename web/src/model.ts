import { Chess, type Color, type Square, type Move } from "chess.js";

export type Score = {
  cp: number | null;
  mate: number | null;
  depth: number;
  nodes: number;
  pv: string[];
  wdl: number[];
};
export type Base = {
  id: string;
  kind: "puzzle" | "opening";
  number: number;
  title: string;
  side: Color;
  history: string[];
  eco: string;
  opening: string;
  pgn: string;
  depth: number;
};
export type Decision = {
  move: string;
  answer: Score;
  reply?: string;
  alternatives: Record<string, Score>;
  defenses: Record<string, Score>;
  freeDefense?: Score | null;
  bait: string;
  legal: number;
  gap: number;
  screened: number;
  reason: string;
  hint: string;
  refutation?: string;
};
export type MateTree = { [move: string]: MateTree };
export type SampleSize = {
  count: number;
  missing: number;
  interval: null | [number, number];
};
export type Support = {
  move: string;
  games: number;
  score: number;
  players: SampleSize;
  events: SampleSize | null;
};
export type Puzzle = Base & {
  kind: "puzzle";
  split?: { path: string[]; shallow: number; checks: [Score, Score] } | null;
  game: string;
  conversion: string | null;
  sensitivity?: {
    path: Score[];
    missed: boolean;
    free: Score;
    answerRank: number;
    baitRank: number;
    samples: { budget: number; correct: Score; lure: Score }[];
    context: { uci: string; ply: number; loss: number; baseline: number }[];
    fork?: {
      free: Score;
      changed: Score;
      original: Score;
      loss: number;
      baseline: number;
    } | null;
  };
  profile?: {
    values: number[];
    samples: { source: string; n: number; bands: number[][] }[];
  };
  finish: string[];
  originalPuzzle: string;
  originalMove: string;
  originalSetup: boolean;
  otherSetup: string[];
  comparedTurns: number;
  legalCount: number;
  branchLoss: number | null;
  mate?: { leaves: number; bound: number; tree: MateTree };
  unrestricted: Score;
  excluded: Score;
  lead: { last: Score; instead: Score | null; difference: number | null };
  branch?: { ply: number; original: string; move: string };
  decisions: Decision[];
  curve: Score[];
  lure: Score[];
  themes: string[];
  closest: {
    id: string;
    shared: number;
    fen: string;
    moves: string[];
    placement: number;
    relations: number;
    path: number;
    themes: number;
    horizontal: boolean;
  }[];
};
export type Opening = Base & {
  kind: "opening";
  move: string;
  summary: string;
  plan: string;
  main: Score;
  tested: Score;
  comparison?: {
    source: string;
    fixed: Score;
    free: Score;
    control: Score;
    popular: Score;
    defense: Score;
    loss: number;
  };
  repeat?: {
    best: Score;
    fixed: Score;
    defense: Score;
    loss: number;
    natural: { score: Score; cue: string }[];
    danger: { score: Score; move: string; cue: string } | null;
  };
  loss: number;
  losses: number[];
  replies: {
    uci: string;
    line: string[];
    note: string;
    score: Score;
    tactical: boolean;
    inspected: number;
    route?: null | { ply: number; source: string; history: string[] };
    reentry: null | {
      ply: number;
      theory: boolean;
      extra: boolean;
      samples: [string, number][];
    };
  }[];
  stats: {
    source: string;
    support?: Support;
    groups: [string, number, number][];
    count: number;
    n: number;
    last: string | null;
    upper: number | null;
    lines: { move: string; w: number; d: number; b: number }[];
  }[];
  merges: number | null;
};
export type Item = Puzzle | Opening;
export type Collection = {
  items: Item[];
  date: string;
  version: string;
  engine: string;
  games: number;
  puzzles: number;
  named: number;
  sources: { label: string; count: number; url: string; note: string }[];
};
export type Attempt = {
  status: "tried" | "solved" | "seen";
  seconds: number;
  mistakes: number;
  hints: number;
};
export type Log = Record<string, Attempt>;
export type Line = {
  label: string;
  prefix: string[];
  moves: string[];
  comment?: string;
};
export type Frame = { board: Chess; last?: Move; fen: string };
export type Route = {
  kind: "puzzle" | "opening" | "book" | "saved";
  id: string;
};

export const ucimove = (board: Chess, m: string): Move =>
  board.move({
    from: m.slice(0, 2),
    to: m.slice(2, 4),
    promotion: m.slice(4) || undefined,
  });
export function makePosition(history: string[]) {
  const board = new Chess();
  for (const u of history) ucimove(board, u);
  return board;
}
export function frames(history: string[]): Frame[] {
  const board = new Chess();
  const list: Frame[] = [{ board: new Chess(), fen: board.fen() }];
  for (const u of history) {
    const last = ucimove(board, u);
    list.push({ board: new Chess(board.fen()), fen: board.fen(), last });
  }
  return list;
}
export function moveText(board: Chess, uci: string) {
  return ucimove(new Chess(board.fen()), uci).san;
}
export function numberMove(index: number, san: string) {
  return Math.floor(index / 2 + 1) + (index % 2 ? "... " : ". ") + san;
}
export const turnLine = (base: Chess, moves: string[], max = 5) => {
  const b = new Chess(base.fen());
  const seq = [];
  for (const [i, move] of moves.slice(0, max).entries()) {
    const tick =
      b.turn() === "w"
        ? b.moveNumber() + ". "
        : i === 0
          ? b.moveNumber() + "... "
          : "";
    seq.push(tick + ucimove(b, move).san);
  }
  return seq.join(" ");
};
export function notation(moves: string[]) {
  const b = new Chess();
  for (const move of moves) ucimove(b, move);
  return b
    .pgn({ newline: " " })
    .replace(/\[.*?\]/g, "")
    .trim()
    .replace(/\s*\*$/, "");
}
export function signed(cp: number) {
  return (cp > 0 ? "+" : cp < 0 ? "−" : "") + (Math.abs(cp) / 100).toFixed(2);
}
export function score(s: Score, reverse = false) {
  const sign = reverse ? -1 : 1;
  if (s.mate != null)
    return (s.mate * sign < 0 ? "−" : "") + "M" + Math.abs(s.mate);
  return signed((s.cp ?? 0) * sign);
}
export function sizeText(x: number) {
  return x >= 1000000
    ? (x / 1000000).toFixed(1) + "M"
    : x.toLocaleString("ko-KR");
}
export function duration(s: number) {
  return [Math.floor(s / 60), s % 60]
    .map((v) => String(v).padStart(2, "0"))
    .join(":");
}
export function userMove(m: Move) {
  return m.from + m.to + (m.promotion || "");
}
export const solution = (p: Puzzle) =>
  p.decisions.flatMap((s, i) =>
    s.reply && i < p.decisions.length - 1 ? [s.move, s.reply] : [s.move],
  );
export function validSquares(board: Chess, origin: Square | null) {
  return origin
    ? board.moves({ square: origin, verbose: true }).map((move) => move.to)
    : [];
}
export function squares(flipped: boolean): Square[] {
  const keys = Array.from(
    { length: 64 },
    (_, i) => ("abcdefgh"[i % 8] + (8 - Math.floor(i / 8))) as Square,
  );
  return flipped ? keys.reverse() : keys;
}

export function mateLines(node: MateTree): string[][] {
  const entries = Object.entries(node);
  if (!entries.length) return [[]];
  return entries.flatMap(([m, child]) =>
    mateLines(child).map((suffix) => [m, ...suffix]),
  );
}

// Retain complete pairs of reply and continuation. The final ply belongs
// to the reader, even when a stored principal variation is very short.
export function rehearsal(item: Opening, reply: number) {
  const moves = item.replies[reply].line;
  return [
    item.move,
    ...moves.slice(0, Math.min(6, moves.length - (moves.length % 2))),
  ];
}
