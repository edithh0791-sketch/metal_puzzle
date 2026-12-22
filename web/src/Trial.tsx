import { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  FileCheck2,
  ShieldCheck,
} from "lucide-react";
import { Board } from "./Board";
import { Brand, Symbols, side } from "./Pieces";
import { download } from "./Tools";
import { duration, frames, makePosition, moveText, numberMove } from "./model";

type Group = "A" | "B" | "C";
type Item = {
  history: string[];
  line: string[];
  example: string;
  comments: string[];
};
type Booklet = { group: Group; order: string[] };
type Data = {
  trial: string;
  times: { A: number; B: number; C: null };
  items: Record<string, Item>;
  booklets: Record<string, Booklet>;
};
type Row = Record<string, unknown>;
const form: Data = JSON.parse(document.getElementById("trial")!.textContent!);
const names = { A: "첫인상 평가", B: "독립 풀이", C: "해설 검수" };
const guides = {
  A: "한 수를 8초 동안 살펴보고 첫인상을 골라 주세요. 다음 화면에서 확신도와 판단 이유를 남길 수 있습니다.",
  B: "도움 없이 3분 동안 승리 수순을 찾으세요. 맞히면 상대가 응수합니다. 제한 시간 안에는 다시 시도할 수 있습니다.",
  C: "수순과 해설을 살펴보고 국면의 자연스러움, 정답의 의외성, 해설의 명료함을 평가해 주세요.",
};
const opinions = [
  ["good", "좋은 수"],
  ["unsure", "판단하기 어려움"],
  ["mistake", "작은 실수"],
  ["blunder", "큰 실수"],
];

function Welcome({ start }: { start: (n: number) => void }) {
  const [code, setCode] = useState("");
  const n = Number(code);
  const book = form.booklets[String(n)];
  const [agreed, accept] = useState(false);
  return (
    <section className="study-pane center-pane">
      <span className="trial-kicker">
        <ShieldCheck size={18} /> 익명 시범 평가
      </span>
      <h1>체스 한 수를 어떻게 읽으시나요?</h1>
      <p>
        배정받은 번호로 평가를 시작하세요. 이름과 계정은 필요하지 않습니다. 같은
        번호는 한 번만 사용해 주세요.
      </p>
      <label className="trial-input">
        참여 번호
        <input
          type="number"
          min={1}
          max={62}
          inputMode="numeric"
          value={code}
          autoComplete="off"
          placeholder="1–62"
          onChange={(e) => setCode(e.target.value)}
        />
      </label>
      {book ? (
        <div className="brief">
          <strong>
            {names[book.group]} · {book.order.length}문항
          </strong>
          <p>{guides[book.group]}</p>
        </div>
      ) : (
        code && <p role="alert">1에서 62 사이의 번호를 입력하세요.</p>
      )}
      <p className="muted">
        수와 소요 시간, 선택한 평가와 의견만 기록합니다. 응답은 자동 전송되지
        않습니다. 끝에서 파일로 직접 저장할 수 있습니다. 도중에 창을 닫으면 모두
        사라집니다.
      </p>
      <label className="trial-check">
        <input
          type="checkbox"
          checked={agreed}
          onChange={(e) => accept(e.target.checked)}
        />
        평가 목적과 기록 항목을 확인하고 자발적으로 참여합니다.
      </label>
      <button
        className="primary"
        disabled={!book || !agreed}
        onClick={() => start(n)}
      >
        준비하기 <ArrowRight />
      </button>
    </section>
  );
}

function Scale({
  name,
  title,
  left,
  right,
}: {
  name: string;
  title: string;
  left: string;
  right: string;
}) {
  return (
    <fieldset className="trial-scale">
      <legend>{title}</legend>
      <div>
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n}>
            <input type="radio" name={name} required value={n} />
            <span>{n}</span>
          </label>
        ))}
      </div>
      <div className="range-ends">
        <small>{left}</small>
        <small>{right}</small>
      </div>
    </fieldset>
  );
}

function Feedback({
  group,
  entry,
  finish,
}: {
  group: Group;
  entry: Row;
  finish: (r: Row) => void;
}) {
  const impression = group === "A";
  return (
    <form
      className="trial-form"
      onSubmit={(e) => {
        e.preventDefault();
        const values = new FormData(e.currentTarget);
        const ratings = impression
          ? {
              confidence:
                entry.judgment === "timeout"
                  ? null
                  : Number(values.get("confidence")),
            }
          : {
              natural: Number(values.get("natural")),
              surprise: Number(values.get("surprise")),
              clarity: Number(values.get("clarity")),
              error: values.has("error"),
            };
        finish({
          ...entry,
          ...ratings,
          known: values.get("known") === "yes",
          note: String(values.get("note") || ""),
        });
      }}
    >
      {impression ? (
        entry.judgment === "timeout" ? (
          <h2>8초가 지났습니다</h2>
        ) : (
          <>
            <h2>{opinions.find((v) => v[0] === entry.judgment)?.[1]}</h2>
            <Scale
              name="confidence"
              title="판단에 얼마나 확신이 있나요?"
              left="확신이 없음"
              right="매우 확신함"
            />
          </>
        )
      ) : (
        <>
          <Scale
            name="natural"
            title="국면이 얼마나 자연스러운가요?"
            left="어색함"
            right="자연스러움"
          />
          <Scale
            name="surprise"
            title="첫 수가 얼마나 의외였나요?"
            left="예상함"
            right="전혀 예상 못함"
          />
          <Scale
            name="clarity"
            title="해설로 이유를 이해했나요?"
            left="불명확함"
            right="명확함"
          />
          <label className="trial-check">
            <input type="checkbox" name="error" />
            수순이나 설명에 오류가 의심됩니다.
          </label>
        </>
      )}
      <fieldset className="recognition">
        <legend>이전에 본 문제인가요?</legend>
        <label>
          <input type="radio" required name="known" value="no" />
          아니요
        </label>
        <label>
          <input type="radio" required name="known" value="yes" />예
        </label>
      </fieldset>
      <label className="trial-input">
        {impression ? "판단 이유" : "검토 의견"} · 선택
        <textarea
          name="note"
          maxLength={400}
          placeholder="개인정보를 적지 마세요."
        />
      </label>
      <button type="submit" className="primary">
        응답 기록 <Check />
      </button>
    </form>
  );
}

function Review({ item }: { item: Item }) {
  const board = useMemo(
    () => frames([...item.history, ...item.line]).slice(item.history.length),
    [item],
  );
  const [ply, set] = useState(1);
  const active = board[ply];
  return (
    <div className="trial-view">
      <Board
        board={active.board}
        last={active.last}
        coords
        showLegal={false}
        flipped={board[0].board.turn() === "b"}
        canPlay={false}
        onPlay={() => {}}
        label="해설 체스판"
      />
      <div className="trial-play">
        <button
          className="tool"
          aria-label="이전 수"
          disabled={!ply}
          onClick={() => set(ply - 1)}
        >
          <ChevronLeft />
        </button>
        <span>
          {ply
            ? numberMove(item.history.length + ply - 1, active.last!.san)
            : "시작 위치"}
        </span>
        <button
          className="tool"
          aria-label="다음 수"
          disabled={ply === item.line.length}
          onClick={() => set(ply + 1)}
        >
          <ChevronRight />
        </button>
      </div>
      <div className="review-seq">
        {item.line.map((_, i) => (
          <button
            key={i}
            aria-pressed={i === ply - 1}
            onClick={() => set(i + 1)}
          >
            {numberMove(item.history.length + i, board[i + 1].last!.san)}
          </button>
        ))}
      </div>
      <p>
        {ply === 0
          ? "화살표를 눌러 정답 수순을 확인하세요."
          : item.comments[Math.floor((ply - 1) / 2)]}
      </p>
    </div>
  );
}

function Timed({
  item,
  group,
  finish,
}: {
  item: Item;
  group: "A" | "B";
  finish: (row: Row) => void;
}) {
  const impression = group === "A";
  const path = useMemo(
    () => frames([...item.history, ...item.line]).slice(item.history.length),
    [item],
  );
  const [ply, advance] = useState(0);
  const [wrong, miss] = useState("");
  const [ms, elapsed] = useState(0);
  const t0 = useRef(0),
    ended = useRef(false),
    moves = useRef<[string, number][]>([]);
  const limit = form.times[group];
  const now = () => Math.min(limit, Math.round(performance.now() - t0.current));
  function stop(value: string, t = now()) {
    if (ended.current) return;
    ended.current = true;
    const answer = t >= limit ? "timeout" : value;
    finish(
      impression
        ? { ms: t, judgment: answer }
        : { ms: t, end: answer, moves: moves.current },
    );
  }
  useEffect(() => {
    t0.current = performance.now();
    const timer = window.setInterval(() => {
      const t = now();
      elapsed(t);
      if (t >= limit) stop("timeout", limit);
    }, 50);
    return () => window.clearInterval(timer);
  }, []);
  function play(uci: string) {
    const t = now();
    if (t >= limit) {
      stop("timeout", limit);
      return;
    }
    if (ended.current) return;
    moves.current.push([uci, t]);
    if (uci !== item.line[ply]) {
      miss(uci.slice(2, 4));
      return;
    }
    if (ply + 1 === item.line.length) {
      stop("solved", t);
      return;
    }
    miss("");
    advance(ply + 2);
  }
  return (
    <div className="study-grid live-study">
      <div className="trial-view">
        <Board
          board={path[ply].board}
          last={path[ply].last}
          coords
          showLegal={false}
          flipped={path[0].board.turn() === "b"}
          canPlay={!impression}
          onPlay={play}
          hint={impression ? item.example.slice(0, 4) : undefined}
          result={wrong ? { type: "error", square: wrong } : undefined}
          label="평가 체스판"
        />
      </div>
      <section className="study-pane">
        <div className="study-clock">
          <Clock size={21} /> {duration(Math.ceil((limit - ms) / 1000))}
        </div>
        <progress aria-label="남은 시간" value={limit - ms} max={limit} />
        <h2>{side(path[0].board.turn())}이 둘 차례</h2>
        {impression ? (
          <>
            <h1>
              {numberMove(
                item.history.length,
                moveText(path[0].board, item.example),
              )}
            </h1>
            <p>이 수에 대한 첫인상을 선택하세요.</p>
            <div className="opinions">
              {opinions.map(([id, label]) => (
                <button className="secondary" key={id} onClick={() => stop(id)}>
                  {label}
                </button>
              ))}
            </div>
          </>
        ) : (
          <>
            <p role="status">
              {wrong
                ? "다른 수를 찾아보세요."
                : ply
                  ? "상대가 응수했습니다. 다음 수를 두세요."
                  : "승리할 수 있는 수를 직접 두세요."}
            </p>
            <button className="secondary" onClick={() => stop("skip")}>
              그만 풀고 해설 보기
            </button>
          </>
        )}
      </section>
    </div>
  );
}

function Problem({
  item,
  group,
  answer,
}: {
  item: Item;
  group: Group;
  answer: (row: Row) => void;
}) {
  const [ready, start] = useState(false);
  const [row, finish] = useState<Row | null>(null);
  const sideText = useMemo(
    () => side(makePosition(item.history).turn()),
    [item],
  );
  if (!ready)
    return (
      <section className="study-pane center-pane">
        <span className="trial-kicker">{names[group]}</span>
        <h1>{sideText}이 둘 차례입니다</h1>
        <p>{guides[group]}</p>
        <button className="primary" onClick={() => start(true)}>
          문항 시작 <ArrowRight />
        </button>
      </section>
    );
  if (!row && group !== "C")
    return (
      <Timed
        item={item}
        group={group}
        finish={(r) => {
          finish(r);
          window.scrollTo(0, 0);
        }}
      />
    );
  return (
    <div className={group === "A" ? "" : "study-grid"}>
      {group !== "A" && <Review item={item} />}
      <section className={"study-pane " + (group === "A" ? "center-pane" : "")}>
        {group === "B" && (
          <h2>
            {row?.end === "solved"
              ? "수순을 완성했습니다"
              : row?.end === "timeout"
                ? "3분이 지났습니다"
                : "해설 확인"}
          </h2>
        )}
        <Feedback group={group} entry={row || {}} finish={answer} />
      </section>
    </div>
  );
}

function Trial() {
  const [slot, start] = useState(0),
    [rows, save] = useState<Row[]>([]);
  const book = form.booklets[String(slot)];
  const current = book?.order[rows.length];
  const done = book && rows.length === book.order.length;
  const output = () =>
    download(
      JSON.stringify(
        { trial: form.trial, slot, group: book.group, rows },
        null,
        2,
      ),
      "metal-puzzle-" + String(slot).padStart(2, "0") + ".json",
      "application/json",
    );
  return (
    <>
      <Symbols />
      <header className="trial-header">
        <div className="head-inner">
          <div className="brand">
            <Brand />
            Metal Puzzle
          </div>
          {book && (
            <strong>
              {names[book.group]}　
              {Math.min(rows.length + 1, book.order.length)} /{" "}
              {book.order.length}
            </strong>
          )}
        </div>
      </header>
      <main className="trial">
        {!slot ? (
          <Welcome
            start={(n) => {
              start(n);
              window.scrollTo(0, 0);
            }}
          />
        ) : done ? (
          <section className="study-pane center-pane">
            <FileCheck2 size={36} />
            <h1>응답을 마쳤습니다</h1>
            <p>
              총 {rows.length}문항을 기록했습니다. 저장한 파일만 남으며 응답은
              전송되지 않습니다.
            </p>
            <button className="primary" onClick={output}>
              <Download />
              응답 파일 저장
            </button>
          </section>
        ) : (
          <Problem
            key={current}
            item={form.items[current]}
            group={book.group}
            answer={(r) => {
              save([...rows, { item: current, ...r }]);
              window.scrollTo(0, 0);
            }}
          />
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("app")!).render(<Trial />);
