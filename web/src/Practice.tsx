import { useState, useEffect, useRef, useMemo, type ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bookmark,
  Check,
  CircleCheck,
  Clock3,
  Copy,
  Eye,
  FlipVertical2,
  Lightbulb,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
  ChevronFirst,
  ChevronLast,
  ChartNoAxesCombined,
  ListOrdered,
  Swords,
  Telescope,
  X,
} from "lucide-react";
import {
  type Item,
  type Line,
  type Attempt,
  type Puzzle,
  type Opening,
  moveText,
  numberMove,
  frames,
  solution,
  duration,
  makePosition,
  score,
  turnLine,
} from "./model";
import { OpeningDrill } from "./OpeningDrill";
import { Piece, side } from "./Pieces";
import { Board } from "./Board";
import { Tool, Modal, ExportPanel } from "./Tools";
import { PuzzleReport, OpeningReport } from "./Report";

type Props = {
  item: Item;
  siblings: Item[];
  saved: boolean;
  bookmark: () => void;
  navigate: (item: Item) => void;
  log: (a: Attempt) => void;
  coords: boolean;
  legal: boolean;
  beep: (success?: boolean) => void;
};
function MoveTable({
  steps,
  origin,
  cursor,
  seek,
  extra,
}: {
  steps: string[];
  origin: number;
  cursor: number;
  seek: (index: number) => void;
  extra?: ReactNode;
}) {
  const games = useMemo(() => frames(steps), [steps]);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = panel.current!;
    const selected = box.querySelector<HTMLButtonElement>(
      "[aria-current=true]",
    );
    if (!selected) {
      box.scrollTop = 0;
      return;
    }
    if (
      selected.offsetTop + selected.offsetHeight >=
        box.scrollTop + box.clientHeight ||
      selected.offsetTop < box.scrollTop
    ) {
      box.scrollTop =
        selected.offsetTop + selected.offsetHeight - box.clientHeight;
    }
  }, [cursor, games]);
  return (
    <div className="notation-box">
      <div className="notation-head">
        <div>
          <ListOrdered size={17} />
          수순
        </div>
        {extra}
      </div>
      <div className="move-list" ref={panel}>
        {Array.from({ length: Math.ceil(steps.length / 2) }, (_, i) => (
          <div className="move-row" key={i}>
            <span>{i + 1}.</span>
            {[2 * i + 1, 2 * i + 2].map((ply) => {
              const move = games[ply]?.last;
              return move ? (
                <button
                  key={ply}
                  onClick={() => seek(ply)}
                  aria-current={cursor === ply}
                  aria-label={numberMove(ply - 1, move.san)}
                >
                  <Piece id={move.color + move.piece} />
                  {move.san}
                  {ply > origin && <i aria-label="연구 수순" />}
                </button>
              ) : (
                <span key={ply}>···</span>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

function OpeningTab({
  item,
  line,
  change,
  more,
  train,
}: {
  train: () => void;
  item: Opening;
  line: number;
  change: (i: number) => void;
  more: () => void;
}) {
  const b = useMemo(() => makePosition([...item.history, item.move]), [item]);
  const cohort = item.stats.reduce((a, b) => (a.count >= b.count ? a : b));
  return (
    <>
      <div className="opening-fact">
        <div title={cohort.source}>
          <b>
            {cohort.n} / {cohort.count.toLocaleString()}
          </b>
          <small>최대 표본 관측</small>
        </div>
        <div>
          <b>
            {score(item.comparison?.fixed ?? item.repeat?.fixed ?? item.tested)}
          </b>
          <small>{side(item.side)} 기준 평가</small>
        </div>
        <div>
          <b>
            {(
              (item.comparison?.loss ?? item.repeat?.loss ?? item.loss) * 100
            ).toFixed(2)}
            %p
          </b>
          <small>기대 득점 차이</small>
        </div>
      </div>
      <div className="notation-head">
        <div>
          <Swords size={16} />
          상대의 응수
        </div>
        <div className="learn-actions">
          <button onClick={train} className="text-btn">
            직접 두기
          </button>
          <span className="separator" />
          <button onClick={more} className="text-btn">
            통계 보기 <ChevronRight size={14} />
          </button>
        </div>
      </div>
      <div className="response-tabs">
        {item.replies.map((r, i) => (
          <button
            key={r.uci}
            onClick={() => change(i)}
            aria-pressed={i === line}
          >
            {moveText(b, r.uci)}
            {i === 0 && <small>주 방어</small>}
          </button>
        ))}
      </div>
      <p className="response-note">{item.replies[line].note}</p>
    </>
  );
}

function PuzzleIntro({
  item,
  attempt,
  wrong,
  selected,
  active,
  done,
  reveal,
  showWrong,
}: {
  item: Puzzle;
  attempt: Attempt;
  wrong: string;
  selected: number;
  active: boolean;
  done: boolean;
  reveal: boolean;
  showWrong: () => void;
}) {
  const b = useMemo(
    () =>
      makePosition([...item.history, ...solution(item).slice(0, 2 * selected)]),
    [item, selected],
  );
  const last = useMemo(() => frames(item.history).at(-1)!.last!, [item]);
  const text =
    wrong && !done
      ? "다른 수를 찾아보세요"
      : done
        ? reveal
          ? "해답 수순"
          : "정답입니다!"
        : !active
          ? "수순을 살펴보는 중"
          : selected > 0
            ? "다음 수를 찾아보세요"
            : side(item.side) + "이 둘 차례";
  const state = done
    ? reveal
      ? "reading"
      : "solved"
    : wrong
      ? "mistake"
      : selected
        ? "solved"
        : "";
  return (
    <div className={"turn-state " + state} role="status" aria-live="polite">
      <div className="king-medal">
        {done || wrong ? (
          wrong ? (
            <X />
          ) : reveal ? (
            <Eye />
          ) : (
            <Check />
          )
        ) : (
          <Piece id={item.side + "k"} />
        )}
      </div>
      <div>
        <strong>{text}</strong>
        {wrong ? (
          <p>
            <b>{moveText(b, wrong)}</b>로는 승기를 놓칩니다.{" "}
            <button className="text-btn" onClick={showWrong}>
              반박 보기
            </button>
          </p>
        ) : done ? (
          <p>
            {reveal
              ? item.themes.join(" · ")
              : duration(attempt.seconds) +
                " · 힌트 " +
                attempt.hints +
                "회 · 오답 " +
                attempt.mistakes +
                "회"}
          </p>
        ) : !active ? (
          <p>현재 위치로 돌아와 이어서 풀어보세요.</p>
        ) : selected > 0 ? (
          <p>상대의 방어를 뚫고 승기를 이어가세요.</p>
        ) : (
          <p>
            상대의 마지막 수{" "}
            <b>{numberMove(item.history.length - 1, last.san)}</b>
          </p>
        )}
      </div>
      {!done && (
        <div className="timer" aria-label="풀이 시간">
          <Clock3 size={16} />
          {duration(attempt.seconds)}
        </div>
      )}
    </div>
  );
}

export function Practice(props: Props) {
  const [training, train] = useState<number | null>(null);
  const [variation, choose] = useState(0);
  if (props.item.kind === "opening" && training !== null) {
    return (
      <OpeningDrill
        key={training}
        item={props.item}
        reply={training}
        coords={props.coords}
        legal={props.legal}
        beep={props.beep}
        select={train}
        close={() => {
          choose(training);
          train(null);
        }}
      />
    );
  }
  return <Study {...props} train={train} variation={variation} />;
}

function Study({
  item,
  siblings,
  saved,
  bookmark,
  navigate,
  log,
  coords,
  legal,
  beep,
  train,
  variation,
}: Props & { variation: number; train: (i: number) => void }) {
  const puz = item.kind === "puzzle" ? item : null;
  const opening = item.kind === "opening" ? item : null;
  const start = item.history.length;
  const [flipped, setFlipped] = useState(item.side === "b");
  const [full, setFull] = useState(false);
  const [auto, setAuto] = useState(false);
  const [reply, setReply] = useState(variation);
  const [custom, setCustom] = useState<Line | null>(null);
  const [index, setIndex] = useState(start + (opening ? 1 : 0));
  const [played, setPlayed] = useState(0);
  const [reveal, setReveal] = useState(false);
  const [hints, setHints] = useState(0);
  const [wrong, setWrong] = useState("");
  const [wrongSquare, setWrongSquare] = useState("");
  const [modal, setModal] = useState<"report" | "export" | "reveal" | "">("");
  const [attempt, setAttempt] = useState<Attempt>({
    status: "tried",
    hints: 0,
    mistakes: 0,
    seconds: 0,
  });
  const [phase, setPhase] = useState(0);
  const all = useMemo(() => (puz ? solution(puz) : []), [puz]);
  const done = !!puz && (reveal || played === all.length);
  const pending = !!puz && !done && played % 2 === 1;
  const selected = Math.floor(played / 2);
  const current =
    puz?.decisions[Math.min(selected, (puz?.decisions.length ?? 1) - 1)];
  const steps = useMemo(() => {
    if (custom) return [...custom.prefix, ...custom.moves];
    if (opening)
      return [...item.history, opening.move, ...opening.replies[reply].line];
    return [
      ...item.history,
      ...(done ? [...all, ...(puz?.finish || [])] : all.slice(0, played)),
    ];
  }, [custom, item, opening, reply, all, done, played, puz]);
  const positions = useMemo(() => frames(steps), [steps]);
  const frame = positions[Math.min(index, positions.length - 1)];
  const active = index === start + played && !custom;
  const canPlay = !!puz && !done && !pending && active && !modal;
  const indexInList = siblings.findIndex((i) => i.id === item.id);
  const next = (inc: number) =>
    navigate(siblings[(indexInList + inc + siblings.length) % siblings.length]);
  const focus = useRef<HTMLDivElement>(null);
  const hintText =
    current && hints > 0
      ? hints === 1
        ? current.hint
        : hints === 2
          ? current.move.slice(0, 2) + " 칸의 기물을 살펴보세요."
          : current.move.slice(0, 2) +
            " → " +
            current.move.slice(2, 4) +
            " 수를 검토해 보세요."
      : "";
  function seek(to: number) {
    if (pending) return;
    setAuto(false);
    setWrongSquare("");
    setIndex(Math.max(0, Math.min(steps.length, to)));
  }
  function back() {
    setAuto(false);
    setCustom(null);
    setIndex(start + (opening ? 1 : done ? all.length : played));
  }
  function reset() {
    setAuto(false);
    setCustom(null);
    setIndex(start);
    setPlayed(0);
    setHints(0);
    setWrong("");
    setWrongSquare("");
    setPhase(0);
    setReveal(false);
    setAttempt({ status: "tried", mistakes: 0, hints: 0, seconds: 0 });
  }
  function vary(line: Line) {
    setModal("");
    setCustom(line);
    setIndex(line.prefix.length + 1);
    setAuto(false);
  }
  function play(uci: string) {
    if (!canPlay || !current) return;
    if (uci === current.move) {
      const solved = played + 1 === all.length;
      setPlayed(played + 1);
      setIndex(index + 1);
      setWrong("");
      setHints(0);
      setWrongSquare("");
      beep(solved);
      if (solved) log({ ...attempt, status: "solved" });
    } else {
      setWrong(uci);
      setWrongSquare(uci.slice(2, 4));
      setPhase((p) => p + 1);
      const latest = { ...attempt, mistakes: attempt.mistakes + 1 };
      setAttempt(latest);
      log(latest);
    }
  }
  function showWrong() {
    if (current && wrong)
      vary({
        label: "오답 반박",
        prefix: [...item.history, ...all.slice(0, played)],
        moves: current.alternatives[wrong].pv.slice(0, 8),
      });
  }
  function onReveal() {
    setModal("");
    setReveal(true);
    setWrong("");
    setWrongSquare("");
    setHints(0);
    setIndex(start);
    setAuto(true);
    log({ ...attempt, status: "seen" });
  }
  useEffect(() => {
    if (!pending) return;
    const id = window.setTimeout(() => {
      setPlayed((p) => p + 1);
      setIndex((i) => i + 1);
      beep();
    }, 580);
    return () => window.clearTimeout(id);
  }, [pending, played]);
  useEffect(() => {
    if (!canPlay) return;
    const id = window.setInterval(() => {
      if (
        document.visibilityState === "visible" &&
        !document.querySelector("dialog[open]")
      )
        setAttempt((a) => ({ ...a, seconds: a.seconds + 1 }));
    }, 1000);
    return () => window.clearInterval(id);
  }, [canPlay]);
  useEffect(() => {
    if (!wrongSquare) return;
    const id = window.setTimeout(() => setWrongSquare(""), 850);
    return () => window.clearTimeout(id);
  }, [phase, wrongSquare]);
  useEffect(() => {
    if (!auto || modal) return;
    if (index >= steps.length) {
      setAuto(false);
      return;
    }
    const id = window.setTimeout(() => {
      setIndex((i) => i + 1);
      beep();
    }, 840);
    return () => window.clearTimeout(id);
  }, [auto, modal, index, steps]);
  useEffect(() => {
    function handle(e: KeyboardEvent) {
      if (
        document.querySelector("dialog[open]") ||
        (e.target as HTMLElement)?.closest("input,select,textarea") ||
        modal ||
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        e.defaultPrevented
      )
        return;
      if (e.key === "ArrowLeft") seek(index - 1);
      if (e.key === "ArrowRight") seek(index + 1);
      if (e.key.toLowerCase() === "f") setFlipped((f) => !f);
      if (e.key === "Escape" && full) setFull(false);
    }
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  });
  useEffect(() => {
    if (full) {
      document.body.classList.add("focus");
      focus.current?.focus();
    }
    return () => document.body.classList.remove("focus");
  }, [full]);
  const movePanel = (
    <MoveTable
      steps={steps}
      cursor={index}
      seek={seek}
      origin={start}
      extra={
        custom ? (
          <button className="text-btn" onClick={back}>
            <ArrowLeft size={15} /> 돌아가기
          </button>
        ) : !done && puz && !active ? (
          <button className="text-btn" onClick={back}>
            현재 위치로
          </button>
        ) : (
          <Tool
            icon={Copy}
            label="FEN · PGN 내보내기"
            action={() => setModal("export")}
          />
        )
      }
    />
  );
  const hintAction = () => {
    if (!canPlay) return;
    setHints((h) => h + 1);
    setWrong("");
    setWrongSquare("");
    const a = { ...attempt, hints: attempt.hints + 1 };
    setAttempt(a);
    log(a);
  };
  const answerSection =
    puz && done ? (
      <div className="insight">
        <b>
          <CircleCheck size={17} />
          {puz.themes[0]}
        </b>
        <p>{puz.decisions[0].reason}</p>
        {puz.finish.length > 0 && (
          <button
            className="text-btn tail-play"
            onClick={() => {
              setIndex(start + all.length);
              setAuto(true);
            }}
          >
            <Play size={14} />
            이후 수순 재생
          </button>
        )}
        <button className="text-btn" onClick={() => setModal("report")}>
          <ChartNoAxesCombined size={15} />
          깊이별 분석과 다른 수 보기 <ChevronRight size={15} />
        </button>
      </div>
    ) : null;
  return (
    <section
      className={"practice " + (full ? "maximized" : "")}
      tabIndex={-1}
      ref={focus}
    >
      <div className="board-side">
        <Board
          board={frame.board}
          last={frame.last}
          flipped={flipped}
          coords={coords}
          showLegal={legal}
          label={side(frame.board.turn()) + " 차례 체스판"}
          canPlay={canPlay}
          onPlay={play}
          hint={
            canPlay && hints >= 2
              ? current?.move.slice(0, hints === 2 ? 2 : 4)
              : undefined
          }
          result={
            wrongSquare && active
              ? { type: "error", square: wrongSquare }
              : puz && active && played > 0 && !reveal && played % 2
                ? { type: "ok", square: frame.last!.to }
                : undefined
          }
        />
        <div className="playback">
          <Tool
            label="보드 뒤집기 (F)"
            action={() => setFlipped((f) => !f)}
            icon={FlipVertical2}
          />
          <div className="flex arrows">
            <Tool
              label="처음 위치"
              icon={ChevronFirst}
              action={() => seek(0)}
              disabled={pending || !index}
            />
            <Tool
              label="이전 수"
              icon={ChevronLeft}
              action={() => seek(index - 1)}
              disabled={pending || !index}
            />
            <Tool
              label={auto ? "일시 정지" : "자동 재생"}
              action={() => {
                if (!auto && index === steps.length)
                  setIndex(
                    custom
                      ? custom.prefix.length
                      : done || opening
                        ? start
                        : Math.max(start - 8, 0),
                  );
                setAuto(!auto);
              }}
              icon={auto ? Pause : Play}
              extra="play"
              disabled={pending}
            />
            <Tool
              label="다음 수"
              icon={ChevronRight}
              action={() => seek(index + 1)}
              disabled={pending || index === steps.length}
            />
            <Tool
              label="마지막 위치"
              icon={ChevronLast}
              action={() => seek(steps.length)}
              disabled={pending || index === steps.length}
            />
          </div>
          <Tool
            label={full ? "확대 닫기" : "보드 확대"}
            icon={full ? Minimize2 : Maximize2}
            action={() => setFull((v) => !v)}
          />
        </div>
      </div>
      <article
        className={
          "detail " + (done ? "complete" : "") + (opening ? " theory" : "")
        }
      >
        <div className="detail-top">
          <div className="section-tag">
            {puz ? "반전 퍼즐" : "오프닝 연구"}
            <span className="slash">/</span>
            <b>{String(item.number).padStart(2, "0")}</b>
            <span>of {String(siblings.length).padStart(2, "0")}</span>
          </div>
          <div className="flex">
            <Tool
              icon={Bookmark}
              label={saved ? "저장 해제" : "저장하기"}
              action={bookmark}
              pressed={saved}
              extra="bookmark"
            />
            <span className="separator" />
            <Tool
              icon={ChevronLeft}
              label={puz ? "이전 퍼즐" : "이전 오프닝"}
              action={() => next(-1)}
            />
            <Tool
              icon={ChevronRight}
              label={puz ? "다음 퍼즐로" : "다음 오프닝으로"}
              action={() => next(1)}
            />
          </div>
        </div>
        <div className={"detail-title" + (custom ? " is-variation" : "")}>
          <h1>{custom ? custom.label : item.title}</h1>
          <p>
            {custom
              ? "화살표로 수순을 따라가며 변화를 확인하세요."
              : opening
                ? opening.summary
                : done
                  ? "정답을 다시 살펴보거나 분석 기록을 열어보세요."
                  : "상대의 마지막 수에 맞설 유일한 승리 수를 찾으세요."}
          </p>
        </div>
        {custom ? (
          <div className="custom-zone">
            <span className="eyebrow">수순 검토</span>
            <p>{turnLine(makePosition(custom.prefix), custom.moves, 10)}</p>
          </div>
        ) : null}
        {puz && !custom && (
          <PuzzleIntro
            item={puz}
            wrong={wrong}
            showWrong={showWrong}
            selected={selected}
            active={active || pending}
            done={done}
            reveal={reveal}
            attempt={attempt}
          />
        )}
        {opening && !custom && (
          <OpeningTab
            item={opening}
            line={reply}
            train={() => train(reply)}
            more={() => setModal("report")}
            change={(n) => {
              setReply(n);
              setIndex(start + 2);
              setAuto(false);
            }}
          />
        )}
        {!custom && puz && hints > 0 && !done && (
          <div role="status" className="hint">
            <Lightbulb size={17} />
            {hintText}
          </div>
        )}
        {!custom && answerSection}
        {movePanel}
        <div className="actions">
          {custom ? (
            <button className="primary" onClick={back}>
              <ArrowLeft />
              돌아가기
            </button>
          ) : puz ? (
            done ? (
              <>
                <button className="secondary" onClick={reset}>
                  <RefreshCw />
                  다시 풀기
                </button>
                <button className="primary" onClick={() => next(1)}>
                  다음 퍼즐 <ArrowRight />
                </button>
              </>
            ) : !active ? (
              <button className="primary" onClick={back}>
                <RotateCcw />
                현재 위치로
              </button>
            ) : (
              <>
                <button
                  className="secondary"
                  disabled={!canPlay || hints >= 3}
                  onClick={hintAction}
                >
                  <Lightbulb />
                  힌트 {hints > 0 ? hints + "/3" : "보기"}
                </button>
                <button
                  className="primary"
                  disabled={!canPlay}
                  onClick={() => setModal("reveal")}
                >
                  <Eye />
                  해답 보기
                </button>
              </>
            )
          ) : (
            <>
              <button
                className="secondary"
                onClick={() => {
                  setIndex(start);
                  setAuto(true);
                }}
              >
                <Play />
                변화 재생
              </button>
              <button className="primary" onClick={() => setModal("report")}>
                <Telescope />
                분석 보기
              </button>
            </>
          )}
        </div>
      </article>
      {modal === "export" && (
        <Modal title="기보 내보내기" close={() => setModal("")}>
          <ExportPanel item={item} fen={frame.fen} unlock={done || !!opening} />
        </Modal>
      )}
      {modal === "reveal" && (
        <Modal title="해답을 볼까요?" close={() => setModal("")}>
          <p>
            정답과 상대의 방어를 순서대로 재생합니다. 이 문제는 해답을 본 퍼즐로
            기록됩니다.
          </p>
          <div className="actions">
            <button className="secondary" onClick={() => setModal("")}>
              계속 풀기
            </button>
            <button className="primary" onClick={onReveal}>
              해답 재생
            </button>
          </div>
        </Modal>
      )}
      {modal === "report" && (
        <Modal
          title={puz ? "퍼즐 분석" : "오프닝 분석"}
          close={() => setModal("")}
        >
          {puz ? (
            <PuzzleReport
              item={puz}
              showPrevious={(moves, label) =>
                vary({ prefix: item.history.slice(0, -1), moves, label })
              }
              showLine={(step, moves, label) =>
                vary({
                  prefix: [...item.history, ...all.slice(0, 2 * step)],
                  moves,
                  label,
                })
              }
            />
          ) : (
            opening && (
              <OpeningReport
                item={opening}
                showLine={(moves, label) =>
                  vary({ prefix: item.history, moves, label })
                }
              />
            )
          )}
        </Modal>
      )}
    </section>
  );
}
