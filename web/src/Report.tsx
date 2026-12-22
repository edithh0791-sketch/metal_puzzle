import { useMemo, useState } from "react";
import { Chess } from "chess.js";
import { ArrowUpRight, ChevronRight, GitBranch, Lightbulb } from "lucide-react";
import { Thumbnail } from "./Board";
import { Compare, OpeningCompare, ForkCompare } from "./Compare";
import { side } from "./Pieces";
import {
  ucimove,
  makePosition,
  mateLines,
  type SampleSize,
  numberMove,
  moveText,
  score,
  signed,
  solution,
  turnLine,
  type Puzzle,
  type Opening,
  type Score,
} from "./model";

function median(curve: Score[], from: number) {
  const values = curve
    .slice(from, from + 3)
    .map((s) => s.cp!)
    .sort((a, b) => a - b);
  return signed(values[1]);
}

function ScoreChart({ item }: { item: Puzzle }) {
  const { curve, lure } = item;
  const b = useMemo(() => makePosition(item.history), [item]);
  const [selected, select] = useState(curve.length - 1);
  const points = [...curve, ...lure];
  const cap = Math.max(300, ...points.map((s) => Math.abs(s.cp ?? 0)));
  const x = (i: number) => 32 + i * (396 / (curve.length - 1));
  const space = x(1) - x(0);
  const y = (s: Score) =>
    108 - 76 * ((s.cp ?? (s.mate! > 0 ? cap : -cap)) / cap);
  return (
    <>
      <div className="chart">
        <div className="chart-row">
          <b>깊이 {curve[selected].depth}</b>
          <span>
            {moveText(b, item.decisions[0].move)}{" "}
            <b>{score(curve[selected])}</b>
          </span>
          <span>
            {moveText(b, item.decisions[0].bait)} <b>{score(lure[selected])}</b>
          </span>
        </div>
        <svg
          viewBox="0 0 460 224"
          role="img"
          aria-label="탐색 깊이별 정답과 유혹수 평가"
        >
          {[32, 70, 108, 146, 184].map((v) => (
            <path
              key={v}
              d={"M18 " + v + " H443"}
              stroke="currentColor"
              opacity={v === 108 ? 0.5 : 0.12}
              strokeDasharray={v === 108 ? "6 4" : ""}
            />
          ))}
          <text x="6" y="112">
            0
          </text>
          <path
            d={"M" + x(selected) + " 18 V192"}
            stroke="currentColor"
            opacity=".2"
          />
          {[lure, curve].map((seq, k) => (
            <g key={k} style={{ color: k ? "var(--accent)" : "var(--copper)" }}>
              <polyline
                points={seq.map((s, i) => x(i) + "," + y(s)).join(" ")}
                fill="none"
                stroke="currentColor"
                strokeWidth={k ? 3 : 2.2}
                strokeLinejoin="round"
              />
              {seq.map((s, i) => (
                <circle
                  key={i}
                  cx={x(i)}
                  cy={y(s)}
                  r={i === selected ? 6 : 4}
                  fill="currentColor"
                  stroke="var(--panel)"
                  strokeWidth={1.5}
                />
              ))}
            </g>
          ))}
          {curve.map((s, i) => (
            <g
              key={s.depth}
              onMouseEnter={() => select(i)}
              onClick={() => select(i)}
              style={{ cursor: "pointer" }}
            >
              {(i % 2 === 0 || i === curve.length - 1) && (
                <text x={x(i)} y={211} textAnchor="middle">
                  {s.depth}
                </text>
              )}
              <rect
                x={x(i) - space / 2}
                width={space}
                y={12}
                height={207}
                fill="transparent"
              />
            </g>
          ))}
        </svg>
        <input
          type="range"
          aria-label="분석 깊이"
          aria-valuetext={"깊이 " + curve[selected].depth}
          min={0}
          max={curve.length - 1}
          value={selected}
          onChange={(e) => select(+e.target.value)}
        />
      </div>
      <p className="muted plot-caption">
        가로축은 측정한 깊이 순서입니다. 초록은 정답, 주황은 유혹수입니다. M은
        메이트 예측으로 그래프 끝에 표시합니다.
      </p>
      <table className="medians">
        <caption>첫 수를 고정한 {side(item.side)} 기준 평가</caption>
        <thead>
          <tr>
            <th>수</th>
            <th>5–7 중앙값</th>
            <th>8–10 중앙값</th>
            <th>깊이 {curve.at(-1)!.depth}</th>
          </tr>
        </thead>
        <tbody>
          {[curve, lure].map((seq, i) => (
            <tr key={i}>
              <th>
                {moveText(
                  b,
                  i ? item.decisions[0].bait : item.decisions[0].move,
                )}
              </th>
              <td>{median(seq, 0)}</td>
              <td>{median(seq, 3)}</td>
              <td>{score(seq.at(-1)!)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {item.mate && (
        <p className="muted">
          모든 합법 방어를 따라간 {item.mate.leaves}개 수순이 {item.mate.bound}
          수 안에 체크메이트로 끝납니다. 풀이에서는 승리 수가 하나로 확인된
          지점까지만 채점합니다.
        </p>
      )}
    </>
  );
}

function Certificate({
  item,
  show,
}: {
  item: Puzzle;
  show: (line: string[]) => void;
}) {
  const b = useMemo(() => makePosition(item.history), [item]);
  const paths = useMemo(
    () => (item.mate ? mateLines(item.mate.tree) : []),
    [item],
  );
  const [n, more] = useState(6);
  if (!item.mate) return null;
  return (
    <details className="disclosure mate-lines">
      <summary>방어별 메이트 수순 {paths.length}개 재생</summary>
      <p className="muted">
        상대의 합법 응수를 모두 포함한 한 가지 승리 전략입니다. 더 빠른 메이트가
        있을 수 있습니다.
      </p>
      {paths.slice(0, n).map((line, i) => (
        <button key={i} className="variation" onClick={() => show(line)}>
          <div>
            <b>
              수순 {i + 1}　{(line.length + 1) / 2}수 메이트
            </b>
            <p>{turnLine(b, line, line.length)}</p>
          </div>
          <ChevronRight size={18} />
        </button>
      ))}
      {n < paths.length && (
        <button className="text-btn" onClick={() => more(n + 6)}>
          수순 더 보기
        </button>
      )}
    </details>
  );
}

function SearchConditions({
  item,
  show,
}: {
  item: Puzzle;
  show: (moves: string[], depth?: number) => void;
}) {
  const conditions = item.sensitivity;
  const root = useMemo(() => makePosition(item.history), [item]);
  if (!conditions) return null;
  const { free, answerRank, baitRank, samples } = conditions;
  const d = item.decisions[0];
  return (
    <details className="disclosure conditions">
      <summary>첫 수를 고정하지 않으면 어떻게 될까요?</summary>
      <p>
        깊이 10에서 모든 합법수를 한 줄씩 나열한 결과, {d.legal}개 중 정답은{" "}
        {answerRank}위, 유혹수는 {baitRank}위였습니다. 여러 후보를 함께 읽는
        방식은 한 수를 고정했을 때와 계산량이 다릅니다.
      </p>
      <button className="variation" onClick={() => show(free.pv)}>
        <div>
          <b>
            자유 탐색 1위　{moveText(root, free.pv[0])}　{score(free)}
          </b>
          <p>{turnLine(root, free.pv, 6)}</p>
        </div>
        <ChevronRight size={18} />
      </button>
      <p className="muted">
        한 줄만 찾는 자유 탐색은{" "}
        {free.pv[0] === d.move
          ? "이미 정답을 선택했습니다."
          : "다른 첫 수를 선택했습니다."}{" "}
        이 순위로 사람이 정답을 찾을 확률을 추정할 수는 없습니다.
      </p>
      {conditions.path && (
        <>
          <div className="free-path" aria-label="자유 탐색 깊이별 첫 수">
            {conditions.path.map((s) => (
              <button
                key={s.depth}
                className={s.pv[0] === d.move ? "matched" : ""}
                onClick={() => show(s.pv, s.depth)}
              >
                <small>깊이 {s.depth}</small>
                <strong>{moveText(root, s.pv[0])}</strong>
                <span>{score(s)}</span>
              </button>
            ))}
          </div>
          <p className="muted">
            {conditions.missed
              ? "깊이 8부터 14까지 자유 탐색에서 한 번도 정답을 첫 수로 고르지 못했습니다."
              : "초록색은 자유 탐색이 정답을 고른 깊이입니다."}{" "}
            각 칸을 눌러 해당 수순을 확인하세요.
          </p>
        </>
      )}
      <table className="medians">
        <caption>첫 수를 고정하고 탐색량을 맞춘 결과</caption>
        <thead>
          <tr>
            <th>최소 노드</th>
            <th>{moveText(root, d.move)}</th>
            <th>{moveText(root, d.bait)}</th>
          </tr>
        </thead>
        <tbody>
          {samples.map(({ budget, correct, lure }) => (
            <tr key={budget}>
              <th>{budget.toLocaleString("ko-KR")}</th>
              <td>
                {score(correct)} · 깊이 {correct.depth}
              </td>
              <td>
                {score(lure)} · 깊이 {lure.depth}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">
        각 노드 수에 도달한 뒤 처음 끝난 깊이의 평가입니다. 메이트가 먼저 나오면
        그 시점의 평가를 씁니다.
      </p>
    </details>
  );
}

function PositionProfile({ item }: { item: Puzzle }) {
  const [selected, set] = useState(0);
  const profile = item.profile;
  const sample = profile?.samples[selected];
  if (!profile || !sample) return null;
  const fields = ["남은 기물", "폰", "기물 점수 차", "상대 킹 주변 공격 칸"];
  const rowText = (i: number, x: number) =>
    i === 2 && x > 0 ? "+" + x : String(x);
  return (
    <details className="disclosure profiles">
      <summary>같은 차례의 실전 국면과 비교</summary>
      <select
        aria-label="비교할 실전 표본"
        value={selected}
        onChange={(e) => set(+e.target.value)}
      >
        {profile.samples.map((s, i) => (
          <option value={i} key={s.source}>
            {s.source}
          </option>
        ))}
      </select>
      <p className="muted">
        표본 2,500판 중 {Math.floor(item.history.length / 2) + 1}수째{" "}
        {side(item.side)} 차례까지 이어진 {sample.n.toLocaleString("ko-KR")}판과
        비교합니다.
      </p>
      <table className="medians">
        <thead>
          <tr>
            <th>항목</th>
            <th>문제</th>
            <th>중앙값</th>
            <th>10–90%</th>
          </tr>
        </thead>
        <tbody>
          {sample.bands.map(([low, mid, high], i) => (
            <tr key={i}>
              <th>{fields[i]}</th>
              <td>{rowText(i, profile.values[i])}</td>
              <td>{rowText(i, mid)}</td>
              <td>
                {rowText(i, low)} ~ {rowText(i, high)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">
        남은 기물 수에는 양쪽 킹과 폰도 포함합니다. 점수 차는 {side(item.side)}
        의 기물 가치에서 상대의 가치를 뺀 값입니다. 폰 1점, 나이트와 비숍 3점,
        룩 5점, 퀸 9점으로 계산합니다.
      </p>
      <p className="muted">
        마지막 행은 {side(item.side)}이 공격하는 상대 킹의 인접 칸 수입니다.
        수비 기물이나 핀의 영향은 따로 평가하지 않습니다. 이 표는 실전에서 같은
        수가 나올 확률을 알려주지는 않습니다.
      </p>
    </details>
  );
}

function PreviousTurn({
  item,
  show,
}: {
  item: Puzzle;
  show: (line: string[], name: string) => void;
}) {
  const b = useMemo(() => makePosition(item.history.slice(0, -1)), [item]);
  const { last, instead, difference } = item.lead;
  const who = side(b.turn());
  const description =
    typeof difference !== "number"
      ? "합법수가 하나뿐이었습니다."
      : Math.abs(difference) < 0.005
        ? "두 탐색에서 기대 득점 차이가 0.5%p 미만이었습니다."
        : (difference > 0
            ? "다른 수를 선택했을 때"
            : "문제 직전 수를 뒀을 때") +
          " " +
          who +
          "의 기대 득점이 " +
          (Math.abs(difference) * 100).toFixed(1) +
          "%p 더 높았습니다.";
  return (
    <details className="disclosure previous-turn">
      <summary>문제 직전 {who}의 선택을 비교하기</summary>
      <p className="muted">
        문제 시작 한 수 전으로 돌아가 직전 수를 고정하거나 제외하고 깊이 24
        이상에서 읽었습니다. 이 표의 평가는 {who}의 관점입니다.
      </p>
      <p>{description}</p>
      {[last, instead].map(
        (s, i) =>
          s && (
            <button
              className="variation"
              key={i}
              onClick={() => show(s.pv, i ? "직전 수의 대안" : "문제 직전 수")}
            >
              <div>
                <b>
                  {i ? "다른 선택" : "직전 수"}　{moveText(b, s.pv[0])}　
                  {score(s)} · 깊이 {s.depth}
                </b>
                <p>{turnLine(b, s.pv, 7)}</p>
              </div>
              <ChevronRight size={18} />
            </button>
          ),
      )}
    </details>
  );
}

function Sources({ item }: { item: Puzzle }) {
  const fork = item.branch;
  const b = useMemo(
    () => makePosition(item.history.slice(0, fork?.ply ?? item.history.length)),
    [item],
  );
  return (
    <>
      <h3>출처와 유사작</h3>
      {fork ? (
        <p>
          실전의 <b>{numberMove(fork.ply, moveText(b, fork.original))}</b> 대신{" "}
          <b>{moveText(b, fork.move)}</b>부터 갈라진 창작 문제입니다. 시작
          위치부터 전 수순의 합법성을 확인했습니다.
        </p>
      ) : (
        <p>
          실제 대국에서 {moveText(b, item.originalMove)} 수를{" "}
          {item.originalMove === item.decisions[0].move ? "찾은" : "선택한"}{" "}
          국면입니다.
          {item.originalSetup
            ? " 같은 게임의 기존 퍼즐은 여기서 실전 수를 둔 뒤, 반대편의 수를 묻습니다."
            : ""}
        </p>
      )}
      {fork && item.branchLoss != null && (
        <p className="muted">
          분기 수를 처음 깊이 18에서 확인했습니다. 그때의 최선수와 비교한 기대
          득점 손실은 {(100 * item.branchLoss).toFixed(1)}%p입니다.
        </p>
      )}
      <ForkCompare item={item} />
      {fork && item.sensitivity && item.sensitivity.context.length > 0 && (
        <details className="disclosure">
          <summary>분기 이후에 원 수순이 자연스러웠는지 확인하기</summary>
          <p className="muted">
            바꾼 수와 문제 직전 수 사이에 둔 같은 수의 기대 득점 손실을
            비교했습니다. 원 대국과 창작 수순에서 각각 최소 깊이{" "}
            {item.sensitivity.fork ? 24 : 16}의 자유 탐색을 기준으로 삼았습니다.
          </p>
          <table className="medians">
            <thead>
              <tr>
                <th>이어 쓴 수</th>
                <th>원 대국</th>
                <th>창작 수순</th>
              </tr>
            </thead>
            <tbody>
              {item.sensitivity.context.map(({ ply, uci, loss, baseline }) => (
                <tr key={ply}>
                  <th>
                    {numberMove(
                      ply,
                      moveText(makePosition(item.history.slice(0, ply)), uci),
                    )}
                  </th>
                  <td>{(100 * baseline).toFixed(1)}%p</td>
                  <td>{(100 * loss).toFixed(1)}%p</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      <PositionProfile item={item} />
      <div className="source-links">
        <a
          className="external"
          href={
            "https://lichess.org/" +
            item.game +
            "#" +
            (fork?.ply ?? item.history.length)
          }
          target="_blank"
          rel="noreferrer"
        >
          원 대국 {item.game}
          <ArrowUpRight size={15} />
        </a>
        <a
          className="external"
          href={"https://lichess.org/training/" + item.originalPuzzle}
          target="_blank"
          rel="noreferrer"
        >
          같은 대국의 기존 퍼즐
          <ArrowUpRight size={15} />
        </a>
      </div>
      <p className="muted">
        기존 퍼즐의 풀이자 차례 {item.comparedTurns?.toLocaleString("ko-KR")}개
        국면과 이 문제의 {item.decisions.length}개 선택 지점을 대조했습니다.
        색을 바꿔 상하 반사한 경우까지 같은 국면은 없었습니다.
      </p>
      <details className="disclosure">
        <summary>유사작 {item.closest.length}개 비교</summary>
        <p className="muted">
          첫 번째 선택에 기물 배치가 가까운 100개를 추려 풀이자가 백이 되도록
          정렬했습니다. 유사도는 기물 배치 45%, 공격·방어 관계 18%, 수순 22%,
          전술 형태 15%를 합산한 참고값입니다.
        </p>
        {item.closest.map((v) => (
          <div className="neighbor" key={v.id}>
            <Thumbnail fen={v.fen} />
            <div>
              <strong>
                유사도 {v.shared} / 100 {v.horizontal && "· 좌우 반사"}
              </strong>
              <p>{turnLine(new Chess(v.fen), v.moves, 4)}</p>
              {v.id.startsWith("local/") ? (
                <small>테마 표본 · {v.id.split("/")[1]}</small>
              ) : (
                <a
                  href={"https://lichess.org/training/" + v.id}
                  target="_blank"
                  rel="noreferrer"
                >
                  기존 퍼즐 {v.id} ↗
                </a>
              )}
            </div>
          </div>
        ))}
      </details>
    </>
  );
}
const strength = (s: Score) =>
  s.cp ?? Math.sign(s.mate!) * (100000 - Math.abs(s.mate!));
export function PuzzleReport({
  item,
  showLine,
  showPrevious,
}: {
  item: Puzzle;
  showPrevious: (moves: string[], name: string) => void;
  showLine: (step: number, moves: string[], name: string) => void;
}) {
  const [index, setIndex] = useState(0);
  const d = item.decisions[index];
  const prefix = solution(item).slice(0, index * 2);
  const b = useMemo(
    () => makePosition([...item.history, ...prefix]),
    [item, index],
  );
  const alternative = d.alternatives[d.bait];
  const line = [...solution(item).slice(index * 2), ...item.finish];
  return (
    <>
      <div className="tags">
        {item.themes.map((s) => (
          <span key={s}>{s}</span>
        ))}
      </div>
      <h3>깊이에 따라 달라진 첫 수의 평가</h3>
      <ScoreChart item={item} />
      <Compare
        item={item}
        showLine={(moves, name) => showLine(0, moves, name)}
      />
      <SearchConditions
        item={item}
        show={(moves, depth = 10) =>
          showLine(0, moves, "깊이 " + depth + " 자유 탐색")
        }
      />
      <Certificate
        item={item}
        show={(moves) => showLine(0, moves, "메이트 검증 수순")}
      />
      <details className="disclosure root-proof">
        <summary>정답을 제외한 재검증 결과</summary>
        <p>
          모든 수를 허용하면 깊이 {item.unrestricted.depth}에서{" "}
          {moveText(makePosition(item.history), item.unrestricted.pv[0])} 수가{" "}
          {score(item.unrestricted)}로 1위입니다. 이 수를 금지하고 다시 읽은
          결과입니다.
        </p>
        <button
          className="variation"
          onClick={() => showLine(0, item.excluded.pv, "정답 제외 탐색")}
        >
          <div>
            <b>
              깊이 {item.excluded.depth}　{score(item.excluded)}
            </b>
            <p>{turnLine(makePosition(item.history), item.excluded.pv, 8)}</p>
          </div>
          <ChevronRight size={18} />
        </button>
      </details>
      <div className="answer-switch">
        {item.decisions.map((_, i) => (
          <button
            className={i === index ? "on" : ""}
            aria-pressed={i === index}
            key={i}
            onClick={() => setIndex(i)}
          >
            {i + 1}번째 수
          </button>
        ))}
      </div>
      <h3>
        {numberMove(item.history.length + prefix.length, moveText(b, d.move))}
      </h3>
      <p>{d.reason}</p>
      {index === 0 && item.conversion && <p>{item.conversion}</p>}
      <p className="muted">
        합법수 {d.legal}개를 개별 검사했습니다. 정답의 최종 탐색 깊이는{" "}
        {d.answer.depth}, 탐색량은 {d.answer.nodes.toLocaleString("ko-KR")}
        노드입니다. 두 검증 예산에서 차선과의 최소 기대 득점 차이는{" "}
        {(d.gap * 100).toFixed(1)}%p입니다.
      </p>
      {[
        { s: d.answer, name: "정답 수순", moves: line },
        {
          s: alternative,
          name: index ? "대안 반박" : "유혹수 반박",
          moves: alternative.pv,
        },
      ].map(({ s, name, moves }) => (
        <button
          className="variation"
          key={name}
          onClick={() => showLine(index, moves, name)}
        >
          <div>
            <b>
              {name}　{score(s)}
            </b>
            <p>{turnLine(b, moves)}</p>
          </div>
          <ChevronRight size={18} />
        </button>
      ))}
      {d.refutation && <p className="muted">{d.refutation}</p>}
      <details key={index} className="disclosure alternatives">
        <summary>다른 합법수 {d.legal - 1}개 확인</summary>
        <div className="alts">
          {Object.values(d.alternatives)
            .sort((a, c) => strength(c) - strength(a))
            .map((s) => (
              <button
                key={s.pv[0]}
                onClick={() => showLine(index, s.pv, "대안 수순")}
              >
                <strong>{moveText(b, s.pv[0])}</strong>
                <span>{score(s)}</span>
              </button>
            ))}
        </div>
      </details>
      {d.freeDefense && (
        <Defenses
          key={"defense" + index}
          d={d}
          b={b}
          show={(moves, label) => showLine(index, moves, label)}
        />
      )}
      <div className="divider" />
      <PreviousTurn item={item} show={showPrevious} />
      <Sources item={item} />
    </>
  );
}
function Defenses({
  d,
  b,
  show,
}: {
  d: Puzzle["decisions"][number];
  b: Chess;
  show: (moves: string[], label: string) => void;
}) {
  const after = new Chess(b.fen());
  const move = d.move;
  const free = d.freeDefense!;
  ucimove(after, move);
  const same = free.pv[0] === d.reply;
  return (
    <>
      <h3>상대의 방어 {d.screened}개</h3>
      <p className="muted">
        모든 합법 응수를 한 수씩 고정해 깊이 24 이상, 500만 노드 이상에서
        검사했습니다. 도중에 메이트가 확인되면 더 적은 노드에서 마칠 수
        있습니다. 평가는 풀이자 관점입니다.
      </p>
      <button
        className="variation"
        onClick={() => show([move, ...free.pv], "방어 자유 탐색")}
      >
        <div>
          <b>
            방어 자유 탐색　{score(free, true)} · 깊이 {free.depth}
          </b>
          <p>{turnLine(b, [move, ...free.pv], 8)}</p>
        </div>
        <ChevronRight size={18} />
      </button>
      {!same && (
        <p className="muted">
          연습에서는 {moveText(after, d.reply!)} 수를 사용했습니다. 더 깊은
          탐색은 {moveText(after, free.pv[0])} 수를 먼저 골랐습니다. 두 방어
          모두 확인했습니다.
        </p>
      )}
      <details className="disclosure all-defenses">
        <summary>응수별 분석 보기</summary>
        <div className="alts">
          {Object.values(d.defenses)
            .sort((a, c) => strength(c) - strength(a))
            .map((s) => (
              <button
                key={s.pv[0]}
                onClick={() => show([move, ...s.pv], "상대의 방어")}
              >
                <strong>{moveText(after, s.pv[0])}</strong>
                <span>{score(s, true)}</span>
              </button>
            ))}
        </div>
      </details>
    </>
  );
}

function resampling(s: SampleSize, label: string) {
  return (
    <p className="muted">
      {label} {s.count.toLocaleString("ko-KR")}개 그룹
      {s.interval
        ? " · 95% 구간 " +
          s.interval.map((n) => (n * 100).toFixed(1) + "%").join(" – ")
        : s.missing
          ? " · 식별 정보 부족"
          : " · 그룹이 10개 미만이라 구간 생략"}
    </p>
  );
}
const speed: Record<string, string> = {
  ultrabullet: "울트라불릿",
  bullet: "불릿",
  blitz: "블리츠",
  rapid: "래피드",
  classical: "클래시컬",
  otb: "대회",
  unknown: "미상",
};
function Cohort({ row, b }: { row: Opening["stats"][number]; b: Chess }) {
  if (!row.count) return null;
  const first = row.lines[0],
    common = moveText(b, first.move),
    s = row.support;
  return (
    <details className="disclosure history-groups">
      <summary>최다 선택 {common} · 세부 통계</summary>
      {row.last && <p className="muted">이 국면의 마지막 관측일　{row.last}</p>}
      {s && (
        <>
          <p>
            {common} 수를 둔 쪽의 실전 득점률은 {(s.score * 100).toFixed(1)}
            %입니다. {s.games.toLocaleString("ko-KR")}판에서 무승부를 반 점으로
            계산했습니다.
          </p>
          {resampling(s.players, "이 수를 둔 선수")}
          {s.events && resampling(s.events, "연도별 대회")}
          <p className="muted">
            같은 선수나 대회의 반복 출현을 고려해 그룹 단위로 1,000회
            재표집했습니다.
          </p>
        </>
      )}
      <table className="medians">
        <thead>
          <tr>
            <th>연도 · 시간제 · 평균 레이팅</th>
            <th>{common}</th>
            <th>전체</th>
          </tr>
        </thead>
        <tbody>
          {row.groups.map(([key, n, m]) => {
            const [year, clock, elo] = key.split("/");
            return (
              <tr key={key}>
                <th>
                  {year} · {speed[clock] || clock} ·{" "}
                  {elo === "unknown" ? "미상" : elo}
                </th>
                <td>{m}</td>
                <td>{n}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </details>
  );
}

function GameOrder({
  item,
  reply,
}: {
  item: Opening;
  reply: Opening["replies"][number];
}) {
  const route = reply.route;
  if (!route) return null;
  const proposed = [
    ...item.history,
    item.move,
    ...reply.line.slice(0, route.ply),
  ];
  const actual = route.history;
  let n = 0;
  while (proposed[n] && proposed[n] === actual[n]) n++;
  const before = makePosition(proposed.slice(0, n));
  return (
    <section className="route-proof">
      <h3>
        {moveText(makePosition([...item.history, item.move]), reply.uci)} 응수와
        같은 국면의 실전 기보
      </h3>
      <p className="muted">
        제안 수에서 {route.ply}반수 후 {route.source}의 대국과 만납니다. 수순이
        처음 달라진 곳부터 표시합니다. 각 줄을 선택하면 사전에서 처음부터 따라갈
        수 있습니다.
      </p>
      {[proposed, actual].map((path, i) => (
        <a key={i} href={"#book/" + path.join("-")}>
          <strong>{i ? "실전" : "제안"}</strong>
          <span>{turnLine(before, path.slice(n), path.length)}</span>
          <ChevronRight size={16} />
        </a>
      ))}
    </section>
  );
}

export function OpeningReport({
  item,
  showLine,
}: {
  item: Opening;
  showLine: (moves: string[], title: string) => void;
}) {
  const b = makePosition(item.history);
  const after = makePosition([...item.history, item.move]);
  return (
    <>
      <div className="tags">
        <span>조사 범위 내 신수 후보</span>
        <span>{item.eco}</span>
      </div>
      <h3>{item.opening}</h3>
      <p>
        {item.summary} {item.plan}
      </p>
      <a className="external" href={"#book/" + item.history.join("-")}>
        이 위치를 사전에서 보기 <ArrowUpRight size={16} />
      </a>
      <OpeningCompare item={item} showLine={showLine} />
      <p className="muted">
        최선수 대비 엔진 기대 득점 손실은 100만·500만 노드 기준에서 각각{" "}
        {item.losses.map((n) => (n * 100).toFixed(2) + "%p").join(", ")}입니다.
        실제 승률은 관측된 대국이 없어 알 수 없습니다.
      </p>
      {[
        { title: "제안 수순", s: item.tested },
        { title: "엔진 최선 수순", s: item.main },
      ].map(({ title, s }) => (
        <button
          className="variation"
          key={title}
          onClick={() => showLine(s.pv.slice(0, 10), title)}
        >
          <div>
            <b>
              {title}　{score(s)} · 깊이 {s.depth}
            </b>
            <p>{turnLine(b, s.pv, 7)}</p>
          </div>
          <ChevronRight size={18} />
        </button>
      ))}
      <p>
        <GitBranch size={15} />{" "}
        {item.merges == null
          ? "주 방어 수순은 " +
            item.replies[0].inspected +
            "반수 안에 사전 국면으로 돌아가지 않았습니다."
          : item.merges + "반수 후 기존 이론에 합류합니다."}
      </p>
      <details className="disclosure reentries">
        <summary>각 응수가 알려진 국면으로 돌아가는지 확인</summary>
        <p className="muted">
          제안 수 이후에 연습하는 각 변화를 최대 6반수까지 대조했습니다. 다른
          수순을 거쳐 같은 국면에 이르면 처음 만나는 지점을 표시합니다.
        </p>
        {item.replies.map((r) => {
          const hit = r.reentry;
          const path = r.line.slice(0, hit?.ply ?? r.inspected);
          return (
            <button
              className="variation"
              key={r.uci}
              onClick={() =>
                showLine([item.move, ...path], "연습 수순의 합류 지점")
              }
            >
              <div>
                <b>
                  {moveText(after, r.uci)}　
                  {hit
                    ? hit.ply + "반수 뒤 합류"
                    : r.inspected + "반수 동안 합류 없음"}
                </b>
                <p>{turnLine(after, path, 6)}</p>
                {hit && (
                  <p>
                    {[
                      hit.theory ? "오프닝 사전" : "",
                      ...hit.samples.map(([s, n]) => s + " " + n + "판"),
                      hit.extra || (!hit.theory && !hit.samples.length)
                        ? "보조 자료"
                        : "",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                )}
              </div>
              <ChevronRight size={18} />
            </button>
          );
        })}
        {item.replies.map((r) => (
          <GameOrder key={r.uci} item={item} reply={r} />
        ))}
      </details>
      <h3>방어별 강제 탐색</h3>
      {item.replies.map((r, i) => (
        <button
          className="variation"
          key={r.uci}
          onClick={() => showLine([item.move, ...r.score.pv], "방어 분석")}
        >
          <div>
            <b>
              {moveText(after, r.uci)}　{score(r.score, true)} ·{" "}
              {i === 0 ? "주 방어" : r.tactical ? "전술 대응" : "대안 방어"}
            </b>
            <p>{r.note}</p>
          </div>
          <ChevronRight size={18} />
        </button>
      ))}
      <PracticeLines item={item} showLine={showLine} />
      {item.stats.map((s) => (
        <section key={s.source} className="stats">
          <h3>{s.source}</h3>
          <p>
            {s.count
              ? s.count.toLocaleString("ko-KR") +
                "판 중 " +
                moveText(b, item.move) +
                " 선택 " +
                s.n +
                "판"
              : "같은 국면이 없는 표본입니다."}
          </p>
          {s.lines.map((m) => {
            const total = m.w + m.d + m.b;
            return (
              <div className="frequency" key={m.move}>
                <strong>{moveText(b, m.move)}</strong>
                <span>{total}판</span>
                <div>
                  <div
                    className="bar"
                    title={"백승 " + m.w + " · 무 " + m.d + " · 흑승 " + m.b}
                  >
                    <div style={{ width: (m.w / total) * 100 + "%" }} />
                    <div style={{ width: (m.d / total) * 100 + "%" }} />
                    <div style={{ width: (m.b / total) * 100 + "%" }} />
                  </div>
                  <small>
                    {m.w} · {m.d} · {m.b}
                  </small>
                </div>
                <span>{((100 * total) / s.count).toFixed(1)}%</span>
              </div>
            );
          })}
          {s.upper !== null && (
            <p className="muted">
              선택률의 95% 단측 상한 {(s.upper * 100).toFixed(2)}% · 독립 시행
              가정
            </p>
          )}
          <Cohort row={s} b={b} />
        </section>
      ))}
      <p className="muted">
        <Lightbulb size={14} /> 막대는 왼쪽부터 백승·무승부·흑승입니다. 오른쪽은
        수 선택률입니다. 조사한 표본에서만 비교했으며 세계 최초 여부는
        미확인입니다.
      </p>
    </>
  );
}

function PracticeLines({
  item,
  showLine,
}: {
  item: Opening;
  showLine: (moves: string[], title: string) => void;
}) {
  const extra = item.repeat;
  if (!extra) return null;
  const b = makePosition(item.history);
  const after = makePosition([...item.history, item.move]);
  const primary = item.replies[0].uci;
  const beforeError = makePosition([...item.history, item.move, primary]);
  const danger = extra.danger;
  return (
    <>
      <h3>탐색량을 늘려 다시 확인</h3>
      <p>
        1,000만 노드 이상에서 제안 수의 평가는 {score(extra.fixed)}, 기준수와의
        기대 득점 차이는 {(extra.loss * 100).toFixed(2)}%p입니다.
      </p>
      {[
        { title: "제안 수 고정", s: extra.fixed },
        { title: "자유 탐색", s: extra.best },
      ].map((line) => (
        <button
          className="variation"
          key={line.title}
          onClick={() => showLine(line.s.pv, line.title)}
        >
          <div>
            <b>
              {line.title}　{score(line.s)} · 깊이 {line.s.depth}
            </b>
            <p>{turnLine(b, line.s.pv, 8)}</p>
          </div>
          <ChevronRight size={18} />
        </button>
      ))}
      <button
        className="variation"
        onClick={() =>
          showLine([item.move, ...extra.defense.pv], "추가 방어 탐색")
        }
      >
        <div>
          <b>
            상대의 응수　{score(extra.defense, true)} · 깊이{" "}
            {extra.defense.depth}
          </b>
          <p>{turnLine(after, extra.defense.pv, 8)}</p>
        </div>
        <ChevronRight size={18} />
      </button>
      {extra.natural.length > 0 && (
        <details className="disclosure">
          <summary>직접 연습할 응수 {extra.natural.length}개</summary>
          <p className="muted">
            체크나 전개 등 구체적인 의도가 보이는 수를 깊이 8에서 고른 뒤 한
            수씩 고정해 확인했습니다. 사람의 선택 빈도는 알 수 없습니다.
          </p>
          {extra.natural.map((n) => (
            <button
              className="variation"
              key={n.score.pv[0]}
              onClick={() => showLine([item.move, ...n.score.pv], "실전 연습")}
            >
              <div>
                <b>
                  {moveText(after, n.score.pv[0])} · {n.cue}　
                  {score(n.score, true)}
                </b>
                <p>{turnLine(after, n.score.pv, 7)}</p>
              </div>
              <ChevronRight size={18} />
            </button>
          ))}
        </details>
      )}
      {danger && (
        <>
          <h3>주 방어에서 주의할 수</h3>
          <p>
            {moveText(after, primary)} 뒤에 {moveText(beforeError, danger.move)}{" "}
            수를 두면 상대가{" "}
            {moveText(
              makePosition([...item.history, item.move, primary, danger.move]),
              danger.score.pv[0],
            )}{" "}
            수로 응수할 수 있습니다.
          </p>
          <button
            className="variation"
            onClick={() =>
              showLine(
                [item.move, primary, danger.move, ...danger.score.pv],
                "주의할 수와 반박",
              )
            }
          >
            <div>
              <b>
                반박 수순　{score(danger.score, true)} · 깊이{" "}
                {danger.score.depth}
              </b>
              <p>
                {turnLine(
                  b,
                  [item.move, primary, danger.move, ...danger.score.pv],
                  9,
                )}
              </p>
            </div>
            <ChevronRight size={18} />
          </button>
        </>
      )}
    </>
  );
}
