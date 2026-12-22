import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import type { Chess, Square, PieceSymbol, Color, Move } from "chess.js";
import { Check, X } from "lucide-react";
import { names, side, Piece } from "./Pieces";
import { squares, validSquares } from "./model";

export function Thumbnail({
  fen,
  flipped = false,
  last,
}: {
  fen: string;
  flipped?: boolean;
  last?: Move;
}) {
  const pieces = fen
    .split(" ")[0]
    .replaceAll("/", "")
    .replace(/[1-8]/g, (x) => " ".repeat(+x))
    .split("");
  if (flipped) pieces.reverse();
  const cells = last ? squares(flipped) : [];
  return (
    <div className="thumbnail" aria-hidden>
      {pieces.map((v, i) => (
        <span
          key={i}
          className={
            (((i % 8) + Math.floor(i / 8)) % 2 ? "dark" : "light") +
            (last && (cells[i] === last.from || cells[i] === last.to)
              ? " last"
              : "")
          }
        >
          {v !== " " && (
            <Piece id={(v === v.toLowerCase() ? "b" : "w") + v.toLowerCase()} />
          )}
        </span>
      ))}
    </div>
  );
}

type BoardProps = {
  board: Chess;
  last?: Move;
  flipped: boolean;
  canPlay: boolean;
  onPlay: (uci: string) => void;
  hint?: string;
  result?: { type: "ok" | "error"; square: string };
  coords: boolean;
  showLegal: boolean;
  label: string;
};
type Drag = {
  square: Square;
  x: number;
  y: number;
  mouseX: number;
  mouseY: number;
  id: string;
  active: boolean;
};
const promotionPieces: PieceSymbol[] = ["q", "r", "b", "n"];

function squareHere(x: number, y: number, board: HTMLElement, cells: Square[]) {
  const r = board.getBoundingClientRect();
  const col = Math.floor((8 * (x - r.left)) / r.width),
    row = Math.floor((8 * (y - r.top)) / r.height);
  if (col < 0 || col > 7 || row < 0 || row > 7) return undefined;
  return cells[row * 8 + col];
}

export function Board({
  board,
  last,
  flipped,
  canPlay,
  onPlay,
  hint,
  result,
  coords,
  showLegal,
  label,
}: BoardProps) {
  const [selected, setSelected] = useState<Square | null>(null);
  const [promotion, setPromotion] = useState<string | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [focus, setFocus] = useState(0);
  const grid = useRef<HTMLDivElement>(null);
  const cells = squares(flipped);
  const legal = validSquares(board, selected);
  useEffect(() => {
    setSelected(null);
    setDrag(null);
    setPromotion(null);
  }, [board, flipped, canPlay, hint]);
  const turn = board.turn();
  const checked = board.inCheck();
  function act(sq: Square) {
    if (!canPlay || promotion) return;
    if (selected && legal.includes(sq)) {
      const uci = selected + sq;
      const promotes =
        board.get(selected)?.type === "p" && (sq[1] === "1" || sq[1] === "8");
      setSelected(null);
      if (promotes) setPromotion(uci);
      else onPlay(uci);
    } else {
      setSelected(board.get(sq)?.color === turn && selected !== sq ? sq : null);
    }
  }
  function start(e: PointerEvent<HTMLDivElement>) {
    if (!canPlay || promotion || e.button !== 0 || !e.isPrimary) return;
    const square = squareHere(e.clientX, e.clientY, e.currentTarget, cells);
    if (!square) return;
    const p = board.get(square);
    if (p?.color !== turn) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag({
      square,
      x: e.clientX,
      y: e.clientY,
      mouseX: e.clientX,
      mouseY: e.clientY,
      id: p.color + p.type,
      active: false,
    });
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    if (!drag || !e.isPrimary) return;
    const active =
      drag.active || Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 5;
    if (active) setSelected(drag.square);
    setDrag({ ...drag, mouseX: e.clientX, mouseY: e.clientY, active });
  }
  function end(e: PointerEvent<HTMLDivElement>) {
    if (!canPlay || e.button !== 0 || !e.isPrimary || promotion) return;
    const to = squareHere(e.clientX, e.clientY, e.currentTarget, cells);
    if (drag?.active && (!to || to === drag.square)) setSelected(null);
    else if (to) act(to);
    setDrag(null);
  }
  function keyboard(e: KeyboardEvent<HTMLButtonElement>, i: number) {
    if (!canPlay) return;
    if (e.key === "Escape") {
      setSelected(null);
      setPromotion(null);
      return;
    }
    const by: Record<string, number> = {
      ArrowRight: 1,
      ArrowLeft: -1,
      ArrowUp: -8,
      ArrowDown: 8,
    };
    if (e.key in by) {
      e.preventDefault();
      e.stopPropagation();
      // Rook-like navigation never wraps to an unrelated rank or file.
      const next = i + by[e.key];
      if (
        next < 0 ||
        next > 63 ||
        (Math.abs(by[e.key]) === 1 && i >> 3 !== next >> 3)
      )
        return;
      setFocus(next);
      grid.current?.querySelectorAll("button")[next]?.focus();
    }
  }
  return (
    <div className="board-wrap">
      <div
        className={"board " + (canPlay ? "playable" : "")}
        role="group"
        ref={grid}
        aria-label={label}
        onPointerDown={start}
        onPointerMove={move}
        onPointerUp={end}
        onPointerCancel={() => {
          setDrag(null);
          setSelected(null);
        }}
        onContextMenu={(e) => e.preventDefault()}
      >
        {cells.map((sq, i) => {
          const p = board.get(sq),
            dark = ((i % 8) + Math.floor(i / 8)) % 2;
          const cls = [
            "square",
            dark ? "dark" : "light",
            p?.color === turn && "friendly",
            (last?.from === sq || last?.to === sq) && "last",
            sq === selected && "selected",
            checked && p?.type === "k" && p?.color === turn && "check",
            hint?.includes(sq) && "hinted",
            result?.square === sq && result.type,
            showLegal && legal.includes(sq) && (p ? "takes" : "legal"),
          ]
            .filter(Boolean)
            .join(" ");
          return (
            <button
              key={sq}
              className={cls}
              aria-label={
                sq +
                (p ? " " + side(p.color) + " " + names[p.type] : " 빈칸") +
                (checked && p?.type === "k" && p.color === turn
                  ? " 체크"
                  : "") +
                (showLegal && legal.includes(sq) ? " 이동 가능" : "")
              }
              aria-pressed={
                canPlay && p?.color === turn ? sq === selected : undefined
              }
              onFocus={() => setFocus(i)}
              tabIndex={canPlay && focus === i ? 0 : -1}
              data-square={sq}
              aria-disabled={!canPlay}
              onKeyDown={(e) => keyboard(e, i)}
              onClick={(e) => {
                if (e.detail === 0) act(sq);
              }}
            >
              {coords && i % 8 === 0 && <span className="rank">{sq[1]}</span>}
              {coords && i >= 56 && <span className="file">{sq[0]}</span>}
              {p && (
                <Piece
                  id={p.color + p.type}
                  className={
                    drag?.active && drag.square === sq ? "lifting" : ""
                  }
                />
              )}
              {result?.square === sq && (
                <span className="square-mark">
                  {result.type === "ok" ? <Check /> : <X />}
                </span>
              )}
            </button>
          );
        })}
        {drag?.active && (
          <span
            className="dragging"
            style={
              {
                left: drag.mouseX,
                top: drag.mouseY,
                width: (grid.current?.clientWidth || 480) / 8,
              } as CSSProperties
            }
          >
            <Piece id={drag.id} />
          </span>
        )}
      </div>
      {promotion && (
        <Promotion
          color={turn}
          onSelect={(p) => {
            const dest = p ? promotion.slice(2, 4) : promotion.slice(0, 2);
            grid.current
              ?.querySelector<HTMLButtonElement>('[data-square="' + dest + '"]')
              ?.focus({ preventScroll: true });
            if (p) onPlay(promotion + p);
            setPromotion(null);
          }}
        />
      )}
    </div>
  );
}
function Promotion({
  color,
  onSelect,
}: {
  color: Color;
  onSelect: (piece?: PieceSymbol) => void;
}) {
  return (
    <div
      className="promotion"
      role="dialog"
      aria-modal="true"
      aria-label="승격 기물 선택"
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Escape") {
          e.preventDefault();
          onSelect();
          return;
        }
        if (
          e.key === "Tab" ||
          e.key === "ArrowLeft" ||
          e.key === "ArrowRight"
        ) {
          e.preventDefault();
          const choices = Array.from(
            e.currentTarget.querySelectorAll("button"),
          );
          const i = choices.indexOf(e.target as HTMLButtonElement);
          const delta =
            e.key === "ArrowLeft" || (e.key === "Tab" && e.shiftKey) ? -1 : 1;
          choices[(i + delta + choices.length) % choices.length]?.focus();
        }
      }}
    >
      <div>
        {promotionPieces.map((p) => (
          <button
            autoFocus={p === promotionPieces[0]}
            key={p}
            aria-label={names[p]}
            onClick={() => onSelect(p)}
          >
            <Piece id={color + p} />
          </button>
        ))}
        <button onClick={() => onSelect()} aria-label="취소">
          <X />
        </button>
      </div>
    </div>
  );
}
