import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Eye,
  FlipVertical2,
  Lightbulb,
  ListOrdered,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import { Board } from "./Board";
import { Piece, side } from "./Pieces";
import { Tool } from "./Tools";
import {
  type Opening,
  frames,
  makePosition,
  moveText,
  turnLine,
  rehearsal,
} from "./model";

type DrillProps = {
  item: Opening;
  reply: number;
  coords: boolean;
  legal: boolean;
  beep: (success?: boolean) => void;
  close: () => void;
  select: (n: number) => void;
};

export function OpeningDrill({
  item,
  reply,
  coords,
  legal,
  beep,
  close,
  select,
}: DrillProps) {
  const [flipped, flip] = useState(item.side === "b");
  const [played, setPlayed] = useState(0);
  const [hints, hint] = useState(0);
  const [missed, miss] = useState("");
  const [helped, help] = useState(0);
  const line = useMemo(() => rehearsal(item, reply), [item, reply]);
  const positions = useMemo(
    () => frames([...item.history, ...line]),
    [item, line],
  );
  const start = item.history.length;
  const frame = positions[start + played];
  const done = played === line.length;
  const pending = !done && played % 2 === 1;
  const active = !pending && !done;
  const choice = line[played];
  const count = (line.length + 1) / 2;
  const i = Math.ceil(played / 2);
  const their = moveText(positions[start + 1].board, item.replies[reply].uci);
  const trap = item.repeat?.danger;
  const example =
    played === 2 && reply === 0 && trap && missed === trap.move ? trap : null;
  const note = done
    ? item.replies[reply].note
    : pending
      ? "상대가 선택한 응수로 이어갑니다."
      : missed
        ? example
          ? turnLine(frame.board, [example.move, ...example.score.pv], 5) +
            " 수순으로 상대가 반격합니다."
          : moveText(frame.board, missed) +
            " 수는 연습 수순과 다릅니다. 다른 수의 강약은 채점하지 않습니다."
        : played === 0
          ? "연구 카드에서 본 제안 수를 두세요."
          : "상대의 " + frame.last!.san + " 다음에 둘 수를 기억해 보세요.";

  useEffect(() => {
    const originalTitle = document.title;
    document.title = "오프닝 연습 · " + item.eco + " · Metal Puzzle";
    window.scrollTo(0, 0);
    return () => {
      document.title = originalTitle;
    };
  }, [item]);
  useEffect(() => {
    if (!pending) return;
    const timer = window.setTimeout(() => {
      setPlayed((v) => v + 1);
      beep();
    }, 550);
    return () => window.clearTimeout(timer);
  }, [pending, played]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (
        e.defaultPrevented ||
        e.ctrlKey ||
        e.altKey ||
        e.metaKey ||
        document.querySelector("dialog[open]") ||
        (e.target as HTMLElement)?.closest("input,select,textarea")
      )
        return;
      if (e.key.toLowerCase() === "f") flip((v) => !v);
      if (e.key === "Escape" && !(e.target as HTMLElement)?.closest(".board"))
        close();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  function play(uci: string) {
    if (!active) return;
    if (uci !== choice) {
      miss(uci);
      return;
    }
    if (hints) help((n) => n + 1);
    miss("");
    hint(0);
    setPlayed((v) => v + 1);
    beep(played + 1 === line.length);
  }
  function restart() {
    setPlayed(0);
    hint(0);
    miss("");
    help(0);
  }
  return (
    <section className="practice drill">
      <div className="board-side">
        <Board
          board={frame.board}
          last={frame.last}
          flipped={flipped}
          coords={coords}
          showLegal={legal}
          canPlay={active}
          label={side(frame.board.turn()) + " 차례 연습판"}
          onPlay={play}
          hint={
            active && hints ? choice.slice(0, hints === 1 ? 2 : 4) : undefined
          }
        />
        <div className="playback">
          <Tool
            label="보드 뒤집기 (F)"
            icon={FlipVertical2}
            action={() => flip((v) => !v)}
          />
          <span className="drill-meter" aria-label="완료한 내 수">
            {Array.from({ length: count }, (_, n) => (
              <i key={n} className={n < i ? "on" : ""} />
            ))}{" "}
            {i} / {count}
          </span>
          <Tool label="연습 처음부터" icon={RotateCcw} action={restart} />
        </div>
      </div>
      <article className="detail">
        <div className="detail-top">
          <div className="section-tag">
            오프닝 연습 <span className="slash">/</span> {item.eco}
          </div>
          <button className="text-btn" onClick={close}>
            <ArrowLeft size={16} />
            연구 카드로
          </button>
        </div>
        <div className="detail-title">
          <h1>
            {done
              ? "수순을 완성했습니다"
              : side(item.side) + "의 수순을 재현하세요"}
          </h1>
          <p>
            상대가 {their} 수로 응수하는 변화입니다. 내 수 {count}개를 차례로
            둡니다.
          </p>
        </div>
        <div
          className={
            "turn-state " + (done ? "solved" : missed ? "different" : "")
          }
          role="status"
          aria-live="polite"
        >
          <div className="king-medal">
            {done ? <Check /> : <Piece id={item.side + "k"} />}
          </div>
          <div>
            <strong>
              {done
                ? "연습 완료 · 힌트 사용 " + helped + "수"
                : pending
                  ? "상대 차례"
                  : missed
                    ? "다시 떠올려 보세요"
                    : side(item.side) + "이 둘 차례"}
            </strong>
            <p>{note}</p>
          </div>
        </div>
        {hints > 0 && active && (
          <p className="hint" role="status">
            <Lightbulb size={16} />
            {hints === 1
              ? choice.slice(0, 2) + " 칸의 기물을 움직여 보세요."
              : choice.slice(0, 2) +
                " → " +
                choice.slice(2, 4) +
                "　" +
                moveText(frame.board, choice)}
          </p>
        )}
        <div className="drill-sequence">
          <div className="notation-head">
            <div>
              <ListOrdered size={16} />
              내가 둔 변화
            </div>
          </div>
          <p>
            {played > 0
              ? turnLine(
                  makePosition(item.history),
                  line.slice(0, played),
                  line.length,
                )
              : "첫 수를 두면 여기에 수순이 기록됩니다."}
          </p>
        </div>
        <div className="drill-history">
          <b>시작 위치까지</b>
          <p>
            {turnLine(positions[0].board, item.history, item.history.length)}
          </p>
        </div>
        <div className="actions">
          {done ? (
            <>
              <button className="secondary" onClick={restart}>
                <RefreshCw />
                다시 연습
              </button>
              <button
                className="primary"
                onClick={() => select((reply + 1) % item.replies.length)}
              >
                다음 응수 연습 <ArrowRight />
              </button>
            </>
          ) : (
            <>
              <button
                className="secondary"
                onClick={() => {
                  hint((h) => h + 1);
                  miss("");
                }}
                disabled={!active || hints >= 2}
              >
                <Lightbulb />
                힌트 {hints ? hints + "/2" : "보기"}
              </button>
              <button className="primary" onClick={close}>
                <Eye />
                수순 확인
              </button>
            </>
          )}
        </div>
      </article>
    </section>
  );
}
