import type { Color, PieceSymbol } from "chess.js";

export const names = {
  p: "폰",
  n: "나이트",
  b: "비숍",
  r: "룩",
  q: "퀸",
  k: "킹",
};
export const side = (color: Color) => (color === "w" ? "백" : "흑");

function Shape({ piece, dark }: { piece: PieceSymbol; dark: boolean }) {
  const ink = "#171e21";
  const paper = "#fffef4";
  const inlay = dark ? "#f6f5e9" : ink;
  const body = dark ? "#20272b" : paper;
  const band = (width = 50) => (
    <>
      <path
        d={`M${50 - width / 2} 72 H${50 + width / 2} Q${54 + width / 2} 72 ${55 + width / 2} 78 L${59 + width / 2} 86 Q${60 + width / 2} 90 ${56 + width / 2} 90 H${44 - width / 2} Q${40 - width / 2} 90 ${41 - width / 2} 86 L${45 - width / 2} 78 Q${46 - width / 2} 72 ${50 - width / 2} 72 Z`}
      />
      <path
        d={`M${50 - width / 2} 78 h${width}`}
        stroke={inlay}
        strokeWidth="2.7"
      />
    </>
  );
  const shape = {
    p: (
      <>
        <path d="M25 76 C25 68 38 66 39 53 C28 47 31 35 39 30 A14 14 0 1 1 61 30 C69 35 72 47 61 53 C62 66 75 68 75 76Z" />
        <path
          d="M39 53 Q50 56 61 53"
          fill="none"
          stroke={inlay}
          strokeWidth="2.8"
        />
        {band(44)}
      </>
    ),
    n: (
      <>
        <path d="M22 75 C24 62 35 59 43 46 L31 48 C23 50 25 58 17 56 L10 49 Q9 46 14 41 L28 23 L27 12 L37 15 Q41 10 48 8 L50 15 C75 18 85 47 79 76Z" />
        <path
          d="M32 25 L37 19 M31 33 L36 31 M16 46 L18 44 M43 46 Q48 42 49 37"
          stroke={inlay}
          strokeWidth="3.6"
          fill="none"
        />
        <path
          d="M53 23 C65 26 74 46 70 66 M54 45 C54 56 36 59 34 68"
          stroke={inlay}
          strokeWidth="3"
          fill="none"
        />
        <path d="M39 20 L46 13" stroke={ink} fill="none" />
        {band(56)}
      </>
    ),
    b: (
      <>
        <circle cx="50" cy="14" r="7" />
        <path d="M34 68 C39 61 38 59 33 54 C22 42 32 30 50 18 C68 30 78 42 67 54 Q60 61 66 68Z" />
        <path
          d="M44 31 L57 46 M34 55 Q50 50 66 55"
          stroke={inlay}
          strokeWidth="4"
          fill="none"
        />
        <path d="M31 65 Q50 61 69 65 L74 74 H26Z" />
        {band(53)}
      </>
    ),
    r: (
      <>
        <path d="M20 15 H33 V26 H43 V15 H57 V26 H67 V15 H80 V37 L70 45 V66 L77 76 H23 L30 66 V45 L20 37Z" />
        <path
          d="M24 36 H76 M32 45 H68 M32 65 H68"
          stroke={inlay}
          strokeWidth="3"
          fill="none"
        />
        {band(54)}
      </>
    ),
    q: (
      <>
        <path d="M26 62 L12 29 L33 50 L29 18 L44 44 L50 14 L56 44 L71 18 L67 50 L88 29 L74 62 Q71 67 75 76 H25 Q29 67 26 62Z" />
        <path
          d="M26 57 Q50 51 74 57 M28 64 Q50 59 72 64"
          stroke={inlay}
          strokeWidth="3.2"
          fill="none"
        />
        {[
          [12, 28],
          [29, 18],
          [50, 12],
          [71, 18],
          [88, 28],
        ].map(([x, y]) => (
          <circle key={x} cx={x} cy={y} r="5.8" />
        ))}
        {band(53)}
      </>
    ),
    k: (
      <>
        <path d="M50 7 V26 M40 15 H60" strokeWidth="6" />
        <path d="M37 44 Q33 30 50 24 Q67 30 63 44 L50 63Z" />
        <path d="M25 72 C25 61 8 53 12 39 Q18 21 39 36 Q47 42 50 55 Q53 42 61 36 Q82 21 88 39 C92 53 75 61 75 72 L75 76 H25Z" />
        <path
          d="M26 60 Q50 51 74 60 M28 66 Q50 59 72 66"
          stroke={inlay}
          strokeWidth="3.1"
          fill="none"
        />
        {dark && (
          <path
            d="M19 39 Q29 26 46 52 M81 39 Q71 26 54 52 M42 32 Q50 26 58 32"
            stroke={inlay}
            strokeWidth="2.7"
            fill="none"
          />
        )}
        {band(53)}
      </>
    ),
  };
  return (
    <g
      stroke={ink}
      strokeWidth={4}
      fill={body}
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      {shape[piece]}
    </g>
  );
}

export function Symbols() {
  return (
    <svg width="0" height="0" className="symbols" aria-hidden>
      <defs>
        {(["w", "b"] as Color[]).flatMap((c) =>
          (Object.keys(names) as PieceSymbol[]).map((p) => (
            <symbol key={c + p} id={"piece-" + c + p} viewBox="0 0 100 100">
              <Shape piece={p} dark={c === "b"} />
            </symbol>
          )),
        )}
      </defs>
    </svg>
  );
}

export function Piece({
  id,
  className = "",
}: {
  id: string;
  className?: string;
}) {
  return (
    <svg viewBox="0 0 100 100" className={"piece " + className} aria-hidden>
      <use href={"#piece-" + id} />
    </svg>
  );
}

export function Brand() {
  return (
    <svg
      viewBox="0 0 44 44"
      aria-hidden
      width="39"
      height="39"
      fill="currentColor"
    >
      <path d="M11 40h28l-2.8-5H13.5L11 40Zm-5-13-4-5L14 8l1-6 7 4C33 6 41 15 39 32h-9c2-9-1-16-7-19 4 5 5 13 3 19H15c.9-3.5 3.5-7 5-12L8.3 27H6Z" />
      <path fill="var(--brand-eye)" d="m13 15 5-2-1 3-4 .5z" />
    </svg>
  );
}
