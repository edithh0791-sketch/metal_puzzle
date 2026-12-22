import { useMemo, useState } from "react";
import {
  ChevronsRight,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
} from "lucide-react";
import { Chess } from "chess.js";
import { Thumbnail } from "./Board";
import { Tool } from "./Tools";
import {
  makePosition,
  ucimove,
  numberMove,
  score,
  type Puzzle,
  type Score,
  type Opening,
  moveText,
  turnLine,
} from "./model";

function replay(start: Chess, moves: string[]) {
  const board = new Chess(start.fen());
  return [
    { fen: board.fen(), last: undefined },
    ...moves.map((u) => {
      const last = ucimove(board, u);
      return { fen: board.fen(), last };
    }),
  ];
}

function variations(item: Puzzle | Opening, byDepth: boolean, origin: boolean) {
  if (
    origin &&
    item.kind === "puzzle" &&
    item.branch &&
    item.sensitivity?.fork
  ) {
    const { ply, original } = item.branch;
    const position = makePosition(item.history.slice(0, ply));
    const changed = item.history.slice(ply);
    const actual = [original, ...changed.slice(1)];
    const scores = item.sensitivity.fork;
    return {
      pair: [
        {
          s: scores.original,
          values: replay(position, actual),
          name: "원 대국",
        },
        {
          s: scores.changed,
          values: replay(position, changed),
          name: "창작 수순",
        },
      ],
      common: 0,
      start: ply,
      limit: changed.length,
    };
  }
  const board = makePosition(item.history);
  let lines: Score[];
  let labels: string[];
  if (item.kind === "opening") {
    const detail = item.comparison!;
    lines = [detail.fixed, detail.popular];
    labels = ["제안 수", "최다 선택"];
  } else {
    const deep = item.curve.at(-1)!;
    // Replay the actual search that produced the median of depths 8–10.
    const shallow = item.curve.slice(3, 6).sort((a, b) => a.cp! - b.cp!)[1];
    lines = byDepth ? [shallow, deep] : [deep, item.lure.at(-1)!];
    labels = byDepth ? lines.map((s) => "깊이 " + s.depth) : ["정답", "유혹수"];
  }
  const pair = lines.map((s, i) => ({
    s,
    values: replay(board, s.pv),
    name: labels[i],
  }));
  let common = 0;
  while (lines[0].pv[common] && lines[0].pv[common] === lines[1].pv[common])
    common++;
  return {
    pair,
    common,
    start: item.history.length,
    limit: Math.max(...lines.map((s) => s.pv.length)),
  };
}

function SynchronizedBoards({
  item,
  byDepth,
  origin = false,
}: {
  item: Puzzle | Opening;
  byDepth: boolean;
  origin?: boolean;
}) {
  const { pair, common, limit, start } = useMemo(
    () => variations(item, byDepth, origin),
    [item, byDepth, origin],
  );
  const [ply, set] = useState(Math.min(common + 1, limit));
  return (
    <div className="comparison">
      <div className="pair">
        {pair.map(({ s, name, values }) => {
          const step = Math.min(ply, values.length - 1);
          const current = values[step];
          return (
            <div key={name}>
              <div className="pair-label">
                <b>{name}</b>
                <strong>{score(s)}</strong>
              </div>
              <Thumbnail
                fen={current.fen}
                last={current.last}
                flipped={item.side === "b"}
              />
              <output>
                {current.last
                  ? numberMove(start + step - 1, current.last.san)
                  : "출발 국면"}
                {step < ply ? " · 끝" : ""}
              </output>
            </div>
          );
        })}
      </div>
      <div className="pair-controls">
        <Tool
          icon={ChevronsLeft}
          label="비교 시작 위치"
          disabled={ply === 0}
          action={() => set(0)}
        />
        <Tool
          icon={ChevronLeft}
          label="비교 한 수 전"
          disabled={ply === 0}
          action={() => set(ply - 1)}
        />
        <input
          type="range"
          aria-label="비교할 수순"
          min="0"
          max={limit}
          value={ply}
          onChange={(e) => set(+e.target.value)}
        />
        <Tool
          icon={ChevronRight}
          label="비교 한 수 후"
          disabled={ply === limit}
          action={() => set(ply + 1)}
        />
        <Tool
          icon={ChevronsRight}
          label="비교 마지막 위치"
          disabled={ply === limit}
          action={() => set(limit)}
        />
      </div>
      {origin ? (
        <p className="muted">
          점수는 수순이 갈라진 자리에서 {start % 2 === 0 ? "백" : "흑"}의 수를
          각각 고정한 평가입니다. 이후에는 두 판에서 같은 수를 이어 둡니다.
          마지막 위치에서 어느 기물의 자리가 달라졌는지 살펴보세요.
        </p>
      ) : (
        <p className="muted">
          {item.kind === "opening"
            ? "각 수를 고정하고 깊이 30과 2,000만 노드를 모두 충족한 첫 평가입니다."
            : byDepth
              ? "깊이 8–10 중 중앙값에 해당하는 탐색과 깊이 30의 수순입니다."
              : "두 첫 수를 각각 고정하고 깊이 30까지 읽은 수순입니다."}{" "}
          점수는 첫 수의 평가입니다. 최대 {item.kind === "opening" ? 10 : 12}
          반수까지 보여주며, 짧은 쪽은 마지막 위치에서 멈춥니다.
        </p>
      )}
    </div>
  );
}

export function ForkCompare({ item }: { item: Puzzle }) {
  const fork = item.branch;
  const tests = item.sensitivity?.fork;
  if (!fork || !tests) return null;
  const position = makePosition(item.history.slice(0, fork.ply));
  return (
    <details className="disclosure fork-compare">
      <summary>원 대국과 창작 수순 나란히 보기</summary>
      <SynchronizedBoards item={item} byDepth={false} origin />
      <p className="muted">
        같은 자리에서 자유 탐색은 {moveText(position, tests.free.pv[0])} 수를
        골랐습니다. 세 평가 중 가장 높은 기대 득점과 비교하면 실전 수의 손실은{" "}
        {(100 * tests.baseline).toFixed(2)}%p, 창작 수의 손실은{" "}
        {(100 * tests.loss).toFixed(2)}%p입니다. 두 수를 각각 깊이{" "}
        {tests.original.depth}와 {tests.changed.depth}까지 읽었습니다.
      </p>
    </details>
  );
}

function Difference({
  item,
  showLine,
}: {
  item: Puzzle;
  showLine: (moves: string[], title: string) => void;
}) {
  const result = item.split;
  if (!result) return null;
  const origin = makePosition(item.history);
  const point = makePosition([...item.history, ...result.path]);
  const defender = point.turn() !== item.side;
  const who = item.side === "w" ? "백" : "흑";
  return (
    <section className="split">
      <h3>처음 갈라진 수를 다시 계산하면</h3>
      <p>
        <b>{turnLine(origin, result.path, result.path.length)}</b> 다음에{" "}
        {defender ? "수비하는 쪽의 응수" : "풀이자의 선택"}가 달라집니다. 이
        위치에서 두 수를 하나씩 고정해 다시 읽었습니다.
      </p>
      {result.checks.map((s, i) => {
        const title = numberMove(
          item.history.length + result.path.length,
          moveText(point, s.pv[0]),
        );
        return (
          <button
            key={i}
            onClick={() =>
              showLine([...result.path, ...s.pv], title + " 재검사")
            }
          >
            <span>깊이 {i === 0 ? result.shallow : 30}에서 둔 수</span>
            <b>{title}</b>
            <strong>{score(s, defender)}</strong>
            <ChevronRight size={16} />
          </button>
        );
      })}
      <p className="muted">
        두 평가 모두 풀이자({who}) 기준입니다. 위에서부터 깊이{" "}
        {result.checks[0].depth}, {result.checks[1].depth}로 재검사했습니다. 각
        줄을 누르면 해당 수 이후의 변화를 볼 수 있습니다.
      </p>
    </section>
  );
}

export function Compare({
  item,
  showLine,
}: {
  item: Puzzle;
  showLine: (moves: string[], title: string) => void;
}) {
  const [byDepth, set] = useState(false);
  return (
    <details className="disclosure compare">
      <summary>두 체스판에서 함께 따라가기</summary>
      <div className="answer-switch">
        <button
          aria-pressed={!byDepth}
          className={byDepth ? "" : "on"}
          onClick={() => set(false)}
        >
          정답과 유혹수
        </button>
        <button
          aria-pressed={byDepth}
          className={byDepth ? "on" : ""}
          onClick={() => set(true)}
        >
          얕은 탐색과 깊은 탐색
        </button>
      </div>
      <SynchronizedBoards key={String(byDepth)} item={item} byDepth={byDepth} />
      {byDepth && <Difference item={item} showLine={showLine} />}
    </details>
  );
}

export function OpeningCompare({
  item,
  showLine,
}: {
  item: Opening;
  showLine: (moves: string[], name: string) => void;
}) {
  const pair = item.comparison;
  if (!pair) return null;
  const b = makePosition(item.history);
  const main = moveText(b, pair.popular.pv[0]);
  const proposal = moveText(b, item.move);
  const after = makePosition([...item.history, item.move]);
  return (
    <>
      <h3>
        제안 수 {proposal} · 최다 선택 {main}
      </h3>
      <p className="muted">
        {pair.source} 표본의 최다 선택과 비교합니다. 엔진은 첫 수를 각각
        고정하고 최소 2,000만 노드까지 읽었습니다.
      </p>
      <details className="disclosure compare">
        <summary>두 수의 차이를 체스판으로 보기</summary>
        <SynchronizedBoards item={item} byDepth={false} />
        <p className="muted">
          최선수와 최다 선택 중 더 높은 기대 득점과 비교해 제안 수의 손실은{" "}
          {(pair.loss * 100).toFixed(2)}%p입니다. 제안 수의 기대 득점이 기준보다
          높으면 손실은 0입니다.
        </p>
        {[
          { s: pair.fixed, title: "제안 수 재검증" },
          { s: pair.popular, title: "실전 최다 선택" },
          { s: pair.free, title: "자유 탐색 재검증" },
        ].map(({ s, title }) => (
          <button
            className="variation"
            key={title}
            onClick={() => showLine(s.pv, title)}
          >
            <div>
              <b>
                {title}　{score(s)} · 깊이 {s.depth}
              </b>
              <p>{turnLine(b, s.pv, 7)}</p>
            </div>
          </button>
        ))}
        <button
          className="variation"
          onClick={() =>
            showLine([item.move, ...pair.defense.pv], "제안 수의 심층 방어")
          }
        >
          <div>
            <b>
              제안 수의 심층 방어　{score(pair.defense, true)} · 깊이{" "}
              {pair.defense.depth}
            </b>
            <p>{turnLine(after, pair.defense.pv, 7)}</p>
          </div>
        </button>
      </details>
    </>
  );
}
