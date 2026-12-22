import { useEffect, useState, type ReactNode } from "react";
import { Printer, ArrowLeft } from "lucide-react";
import { Brand, Symbols, side } from "./Pieces";
import { Thumbnail } from "./Board";
import {
  makePosition,
  moveText,
  notation,
  numberMove,
  score,
  signed,
  solution,
  turnLine,
  ucimove,
  type Puzzle,
  type Opening,
  type Collection,
  type Score,
} from "./model";

function pad(i: number) {
  return String(i).padStart(2, "0");
}

function Diagram({
  moves,
  label,
  black,
}: {
  moves: string[];
  label: string;
  black: boolean;
}) {
  const b = makePosition(moves.slice(0, -1));
  const m = ucimove(b, moves.at(-1)!);
  return (
    <figure className="paper-board" role="img" aria-label={label}>
      <div className="paper-ranks">
        {(black ? "12345678" : "87654321").split("").map((r) => (
          <span key={r}>{r}</span>
        ))}
      </div>
      <Thumbnail fen={b.fen()} flipped={black} last={m} />
      <div className="paper-files">
        {(black ? "hgfedcba" : "abcdefgh").split("").map((f) => (
          <span key={f}>{f}</span>
        ))}
      </div>
    </figure>
  );
}

function Cover({
  first,
  sections,
  data,
}: {
  first: Puzzle;
  sections: [string, number, number][];
  data: Collection;
}) {
  return (
    <div className="print-cover">
      <div>
        <div className="paper-kicker">STOCKFISH 19　 /　 체스 연구 노트</div>
        <h1>첫눈에 보이지 않는 수</h1>
        <p>실전에서 찾은 반전 퍼즐과 오프닝 신수 후보</p>
      </div>
      <div className="cover-grid">
        <Diagram
          moves={first.history}
          label={"퍼즐 01 · " + first.title}
          black={first.side === "b"}
        />
        <div className="paper-index">
          <h2>차례</h2>
          {sections.map(([name, count, page]) => (
            <div key={name}>
              <strong>{name}</strong>
              <span>{count}개</span>
              <b>{pad(page)}</b>
            </div>
          ))}
          <p>
            표지의 국면은 첫 번째 문제입니다. {side(first.side)}의 관점에서 어떤
            수가 먼저 눈에 들어오나요?
          </p>
        </div>
      </div>
      <div className="paper-callout">
        <h3>이렇게 읽어 보세요</h3>
        <p>
          노란 칸은 직전에 움직인 기물의 출발지와 도착지입니다. 아래쪽 진영에서
          다음 수를 두세요. 기물을 잃어도 상대의 최선 방어 뒤에 무엇이 남는지
          끝까지 읽어 보세요.
        </p>
        <p>
          각 문제에 3분씩 도전한 뒤 해설을 펼쳐 보세요. 같은 폴더의
          index.html에서 직접 풀거나 두 수순을 나란히 재생할 수 있습니다.
        </p>
      </div>
      <div className="cover-facts">
        <span>{data.games.toLocaleString("ko-KR")}판의 실전 통계</span>
        <span>{data.named.toLocaleString("ko-KR")}개 오프닝 수순</span>
        <span>{data.puzzles.toLocaleString("ko-KR")}개 비교 국면</span>
      </div>
    </div>
  );
}

function Prompt({
  item,
  solutionPage,
}: {
  item: Puzzle;
  solutionPage: number;
}) {
  const b = makePosition(item.history.slice(0, -1));
  const previous = moveText(b, item.history.at(-1)!);
  return (
    <article className="print-prompt">
      <Diagram
        moves={item.history}
        label={item.title}
        black={item.side === "b"}
      />
      <div>
        <div className="paper-kicker">
          퍼즐 {pad(item.number)}　/　{item.eco}
        </div>
        <h2>{item.title}</h2>
        <div className="paper-turn">{side(item.side)}이 둘 차례</div>
        <p>
          직전 수　<b>{numberMove(item.history.length - 1, previous)}</b>
        </p>
        <p>승리를 이어 갈 수순을 적어 보세요.</p>
        <div className="write-lines">
          <div />
          <div />
          <div />
        </div>
        <small>해설은 {solutionPage}쪽에 있습니다.</small>
      </div>
    </article>
  );
}

function windowScore(s: Score[], i: number) {
  return signed(
    s
      .slice(i, i + 3)
      .map((x) => x.cp!)
      .sort((a, b) => a - b)[1],
  );
}

function Solution({ item }: { item: Puzzle }) {
  const b = makePosition(item.history);
  const path = solution(item);
  const first = item.decisions[0];
  const lure = first.alternatives[first.bait];
  const plies = [...item.history, ...path.slice(0, 2)];
  const name = moveText(b, first.move);
  const key = item.decisions[1];
  const finish = makePosition([...item.history, ...path]);
  return (
    <article className="print-solution">
      <div className="solution-head">
        <strong>
          해설 {pad(item.number)}　{item.title}
        </strong>
        <span>{item.themes.slice(0, 2).join(" · ")}</span>
      </div>
      <h2>{turnLine(b, path, path.length)}</h2>
      <div className="solution-layout">
        <div>
          <Diagram
            moves={plies}
            label="첫 방어 직후의 국면"
            black={item.side === "b"}
          />
          <small>첫 방어 직후 · {side(item.side)} 차례</small>
        </div>
        <div>
          <p>
            {first.reason} {key.reason}
          </p>
          {item.conversion && <p>{item.conversion}</p>}
          {item.finish.length > 0 && (
            <p>
              <b>그다음 수순 예시</b>　{turnLine(finish, item.finish, 6)}
            </p>
          )}
          <p>
            <b>다른 수를 두면</b>　{turnLine(b, lure.pv, 5)}　{score(lure)}
          </p>
          <div className="print-scores">
            <b>
              {name} 고정 · {side(item.side)} 기준
            </b>
            <span>깊이 5–7　{windowScore(item.curve, 0)}</span>
            <span>8–10　{windowScore(item.curve, 3)}</span>
            <span>
              {first.answer.depth}　{score(first.answer)}
            </span>
          </div>
        </div>
      </div>
      <div className="paper-source">
        <a
          href={
            "https://lichess.org/" +
            item.game +
            "#" +
            (item.branch?.ply ?? item.history.length)
          }
        >
          {item.branch ? "실전에서 바꾼 창작 수순" : "실전 국면"} · {item.game}{" "}
          ↗
        </a>
        <span>
          {item.decisions.length}회 선택 · 합법수 {item.legalCount}개 확인
        </span>
      </div>
    </article>
  );
}

function Theory({ item }: { item: Opening }) {
  const path = [...item.history, item.move];
  const board = makePosition(path);
  const main = item.replies[0];
  const repeat = item.repeat;
  const danger = repeat?.danger;
  const top = item.stats.reduce((a, b) => (a.count >= b.count ? a : b));
  const warning = danger ? [main.uci, danger.move, ...danger.score.pv] : null;
  const evaluated = item.comparison?.fixed ?? repeat?.fixed ?? item.tested;
  return (
    <article className="print-theory">
      <div>
        <div className="paper-kicker">
          오프닝 {pad(item.number)}　/　{item.eco}　/　{side(item.side)}의 제안
        </div>
        <h1>{item.title}</h1>
        <p className="opening-label">{item.opening}</p>
      </div>
      <div className="paper-opening">
        <Diagram
          moves={path}
          label={item.title + " 직후"}
          black={item.side === "b"}
        />
        <div>
          <h3>여기까지 온 수순</h3>
          <p className="print-moves">{notation(path)}</p>
          <p>{item.summary}</p>
          <div className="study-facts">
            <div>
              <span>{top.source}</span>
              <strong>0 / {top.count.toLocaleString("ko-KR")}</strong>
            </div>
            <div>
              <span>
                깊이 {evaluated.depth} · {side(item.side)} 기준
              </span>
              <strong>{score(evaluated)}</strong>
            </div>
            <div>
              <span>기대 득점 차이</span>
              <strong>
                {(
                  100 * (item.comparison?.loss ?? repeat?.loss ?? item.loss)
                ).toFixed(2)}
                %p
              </strong>
            </div>
          </div>
        </div>
      </div>
      <div className="study-lines">
        <h2>상대의 응수별 연습</h2>
        {item.replies.map((r, i) => (
          <div key={r.uci}>
            <div>
              <b>{moveText(board, r.uci)}</b>
              <small>
                {!i ? "주 방어" : r.tactical ? "전술 응수" : "다른 응수"}
              </small>
            </div>
            <div>
              <strong>{turnLine(board, r.line, 7)}</strong>
              <p>{r.note}</p>
            </div>
          </div>
        ))}
      </div>
      <div className="paper-callout">
        <h3>다음 수를 고르는 기준</h3>
        <p>{item.plan}</p>
        {warning && (
          <p>
            <b>조심할 수순</b>　{turnLine(board, warning, 6)}　{side(item.side)}{" "}
            기준 {score(danger!.score, true)}
          </p>
        )}
      </div>
    </article>
  );
}
function Sources({ data }: { data: Collection }) {
  return (
    <article className="printed-sources">
      <div>
        <div className="paper-kicker">RESEARCH NOTES</div>
        <h1>자료와 판정 기준</h1>
      </div>
      <div>
        <h3>퍼즐의 수와 점수</h3>
        <p>
          출제된 쪽의 관점에서 양수는 유리함을 뜻합니다. M은 엔진의 메이트
          예측입니다. 같은 수를 고정해 깊이 5–7과 8–10의 중앙값을 구했습니다. 각
          구간에서 −1.00 이하였고 다른 한 수보다 1.00 이상 낮았던 첫 수를
          골랐습니다.
        </p>
        <p>
          풀이자가 선택하는 매 단계에서 모든 합법수를 개별 검사하고, 첫 수를
          자유 탐색과 고정 탐색으로 깊이 30 이상에서 재확인했습니다. 제시한
          방어는 검증한 예시입니다. 이 결과만으로 사람이 느낄 난이도를 정하지
          않습니다.
        </p>
        <h3>오프닝의 신수 후보</h3>
        <p>
          한 표본에서 300판 이상 나온 위치에서 기존 수와 다른 수순을 거친 같은
          도착 국면을 걸렀습니다. 0회는 수록 자료에서 관측되지 않았다는
          뜻입니다. 기대 득점 차이는 Stockfish의 승·무·패 평가를 이용해 계산한
          기준수 대비 손실입니다.
        </p>
      </div>
      <div className="printed-links">
        <h3>출처별 규모</h3>
        {data.sources.map((row) => (
          <div key={row.label}>
            <a href={row.url}>{row.label} ↗</a>
            <span>{row.count.toLocaleString("ko-KR")}</span>
          </div>
        ))}
      </div>
      <div className="paper-callout">
        <p>
          대회 통계는 중계 기여자와 Lichess의{" "}
          <a href="https://database.lichess.org/#broadcasts">
            broadcast archive
          </a>
          를 Kingfisher Elite v4에서 가져와 재집계했습니다. 이 통계에는{" "}
          <a href="https://creativecommons.org/licenses/by-sa/4.0/">
            CC BY-SA 4.0
          </a>
          이 적용됩니다.
        </p>
        <p>
          그 밖의 자료별 범위와 배포 조건은 저장소의 docs/SOURCES.ko.md에
          정리했습니다. 엔진 분석과 주석 기보는 studio 폴더에 있습니다.
        </p>
      </div>
    </article>
  );
}

export function Booklet({ data }: { data: Collection }) {
  const [zoom, set] = useState(() =>
    Math.min(1, (window.innerWidth - 24) / 794),
  );
  useEffect(() => {
    const resize = () => set(Math.min(1, (window.innerWidth - 24) / 794));
    window.addEventListener("resize", resize);
    document.title = "첫눈에 보이지 않는 수 · Metal Puzzle";
    return () => window.removeEventListener("resize", resize);
  }, []);
  const puzzles = data.items.filter((s): s is Puzzle => s.kind === "puzzle");
  const openings = data.items.filter((s): s is Opening => s.kind === "opening");
  const length = Math.ceil(puzzles.length / 2);
  const end = 2 * length + openings.length + 2;
  const toc: [string, number, number][] = [
    ["반전 퍼즐", puzzles.length, 2],
    ["풀이와 해설", puzzles.length, length + 2],
    ["오프닝 연구", openings.length, length * 2 + 2],
  ];
  function sheet(page: number, section: string, body: ReactNode) {
    return (
      <section
        className="sheet"
        key={page}
        data-page={page}
        aria-label={section + " " + page + "쪽"}
      >
        <div className="paper-header">
          <strong>
            <Brand />
            Metal Puzzle
          </strong>
          <span>{section}</span>
          <b>{data.version}</b>
        </div>
        <div className="sheet-body">{body}</div>
        <div className="paper-footer">
          <span>
            {data.engine}　·　{data.date.replaceAll("-", ".")}
          </span>
          <b>
            {pad(page)}　/　{pad(end)}
          </b>
        </div>
      </section>
    );
  }
  return (
    <>
      <Symbols />
      <div className="paper-bar">
        <a href={location.href.split("#")[0]}>
          <ArrowLeft size={18} />
          체스판
        </a>
        <button className="text-btn" onClick={() => window.print()}>
          <Printer size={18} />
          인쇄 · PDF로 저장
        </button>
      </div>
      <main className="paper" style={{ zoom }}>
        {sheet(
          1,
          "체스 연구 노트",
          <Cover first={puzzles[0]} sections={toc} data={data} />,
        )}
        {Array.from({ length }, (_, i) =>
          sheet(
            i + 2,
            "반전 퍼즐",
            puzzles
              .slice(i * 2, i * 2 + 2)
              .map((p) => (
                <Prompt item={p} key={p.id} solutionPage={length + i + 2} />
              )),
          ),
        )}
        {Array.from({ length }, (_, i) =>
          sheet(
            length + i + 2,
            "풀이와 해설",
            puzzles
              .slice(i * 2, i * 2 + 2)
              .map((p) => <Solution item={p} key={p.id} />),
          ),
        )}
        {openings.map((item, i) =>
          sheet(2 * length + i + 2, "오프닝 연구", <Theory item={item} />),
        )}
        {sheet(end, "자료와 판정 기준", <Sources data={data} />)}
      </main>
    </>
  );
}
