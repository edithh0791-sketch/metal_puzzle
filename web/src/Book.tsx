import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  BookOpen,
  Check,
  ChevronFirst,
  ChevronLast,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Copy,
  FlipVertical2,
  ListTree,
  RotateCcw,
  Search,
  SquareArrowOutUpRight,
} from "lucide-react";
import { Tool, Modal, CopyText } from "./Tools";
import { Board } from "./Board";
import { side } from "./Pieces";
import {
  frames,
  makePosition,
  moveText,
  numberMove,
  type Frame,
  type Item,
} from "./model";

type WDL = [number, number, number];
type Row = [string, number, ...(WDL | null)[]];
type Atlas = {
  lines: [string, string, string, string][];
  pools: string[];
  positions: Record<string, [number[], Row[]]>;
  studies?: Record<string, [number[], Row[]]>;
};
const atlas: Atlas = JSON.parse(document.getElementById("atlas")!.textContent!);
const key = (frame: Frame) => frame.fen.split(" ").slice(0, 4).join(" ");
const norm = (t: string) =>
  t
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\d+\.+/g, "")
    .replace(/[\s'’\-]/g, "");
const alias: Record<string, string> = {
  sicilian: "시실리안 시칠리안",
  najdorf: "나이도프 나이돌프",
  dragon: "드래곤",
  french: "프렌치",
  "caro-kann": "카로칸",
  italian: "이탈리안",
  giuoco: "지우코 주오코",
  spanish: "스패니시",
  "ruy lopez": "루이 로페즈 뤼 로페스",
  scotch: "스카치",
  "king's gambit": "킹스 갬빗",
  "queen's gambit": "퀸스 갬빗",
  "king's indian": "킹스 인디언",
  "nimzo-indian": "님조 인디언",
  english: "잉글리시 잉글리쉬",
  slav: "슬라브 슬라브 디펜스",
  dutch: "더치",
  petrov: "페트로프 러시안",
  scandinavian: "스칸디나비안",
  pirc: "피르츠 피어츠",
  london: "런던",
  catalan: "카탈란",
  vienna: "비엔나",
  alekhine: "알레킨",
  rét: "레티",
  grünfeld: "그륀펠트",
  "four knights": "포 나이츠",
  bird: "버드",
  philidor: "필리도르",
  benoni: "베노니",
  gambit: "갬빗",
  defense: "디펜스",
  attack: "어택",
};
const searchable = atlas.lines.map(([eco, name, uci, san]) => {
  const ko = Object.entries(alias)
    .filter(([e]) => name.toLowerCase().includes(e))
    .map(([, s]) => s);
  return norm([eco, name, san, uci, ...ko].join(" "));
});
function safePath(encoded: string) {
  if (!encoded) return [];
  try {
    const result = encoded.split("-");
    if (
      result.length > 100 ||
      result.some((m) => !/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(m))
    )
      return [];
    makePosition(result);
    return result;
  } catch {
    return [];
  }
}
const total = (score: WDL | null | undefined) =>
  score ? score[0] + score[1] + score[2] : 0;
const wdl = (r: Row, pool: number) => r[pool + 2] as WDL | null;

function Proposal({
  positions,
  index,
  close,
  example,
}: {
  positions: Frame[];
  index: number;
  close: () => void;
  example?: () => void;
}) {
  const current = positions[index];
  const before = index ? positions[index - 1] : null;
  const parent =
    before && (atlas.positions[key(before)] || atlas.studies?.[key(before)]);
  const move = current.last?.lan;
  const row = parent?.[1].find((r) => r[0] === move);
  const title = current.last
    ? numberMove(index - 1, current.last.san)
    : "내 수 검토";
  const groups = atlas.pools.map((name, i) => ({
    name,
    n: (parent?.[1] || []).reduce((t, r) => t + total(wdl(r, i)), 0),
    hits: row ? total(wdl(row, i)) : 0,
  }));
  const returned = Boolean(atlas.positions[key(current)]);
  const eligible = index >= 9 && index <= 31;
  const verdict = groups.some((g) => g.hits)
    ? "이 수는 아래 표본에 이미 있습니다."
    : returned
      ? "이 수를 두면 사전에 있는 국면이 됩니다."
      : !parent
        ? "직전 국면의 통계가 이 파일에 없습니다."
        : !groups.some((g) => g.n >= 300)
          ? "직전 국면에서 다음 수가 기록된 대국이 어느 집단에서도 300판에 이르지 못했습니다."
          : "표시된 집단에서 이 수를 찾지 못했습니다. 더 넓은 선례 조사와 엔진 검증이 필요합니다.";
  // Use only legal moves emitted by chess.js, never raw URL parameters or pasted text.
  const history = positions.slice(1, index).map((f) => f.last!.lan);
  const command =
    "python -m metal_puzzle lab propose --moves " +
    history.join(" ") +
    " --candidate " +
    move;
  return (
    <Modal
      title={index ? title + " 검토" : title}
      close={close}
      extra="proposal"
    >
      {!index && (
        <p>
          체스판에서 오프닝을 두세요. 마지막에 둔 수가 기보에 얼마나 자주
          등장하는지 살펴볼 수 있습니다.
        </p>
      )}
      {index > 0 && (
        <>
          <p>
            <b>{verdict}</b>
          </p>
          {parent && (
            <>
              <table>
                <thead>
                  <tr>
                    <th>기보 표본</th>
                    <th>이 수</th>
                    <th>직전 국면</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map((g) => (
                    <tr key={g.name}>
                      <td>{g.name}</td>
                      <td>{g.hits.toLocaleString("ko")}</td>
                      <td>{g.n.toLocaleString("ko")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="muted">
                직전 국면에 도달하고 다음 수를 둔 대국만 셉니다. 국면이 같으면
                다른 순서로 도달한 대국도 포함됩니다.
              </p>
            </>
          )}
        </>
      )}
      {eligible ? (
        <>
          <h3>추가 검증</h3>
          <p>
            분석 데이터를 준비한 프로젝트 폴더에서 실행하세요. 선례와 수순
            전이를 확인하고 조건을 충족하면 Stockfish로 계산합니다.
          </p>
          <CopyText name="검증 명령" text={command} />
          <p className="muted">
            이 화면에서는 명령을 실행하거나 수순을 전송하지 않습니다.
          </p>
        </>
      ) : (
        <>
          <h3>신수 후보를 만들려면</h3>
          <p>
            백과 흑이 각각 네 수 이상 둔 뒤 5번째 수부터 백의 16번째 수까지
            검토할 수 있습니다. 원하는 시점에서 ‘내 수 검토’를 열면 엔진 검증
            명령이 표시됩니다.
          </p>
          {example && (
            <button className="text-btn" onClick={example}>
              연구판 예시 불러오기 <ChevronRight size={15} />
            </button>
          )}
        </>
      )}
    </Modal>
  );
}

type BookProps = {
  path: string;
  coords: boolean;
  legal: boolean;
  beep: () => void;
  items: Item[];
};
export function Book({ path, coords, legal, beep, items }: BookProps) {
  const [seq, play] = useState(() => safePath(path));
  const [index, setIndex] = useState(seq.length);
  const [pool, choose] = useState(atlas.pools.length - 1);
  const [query, search] = useState("");
  const [flipped, flip] = useState(false);
  const [visible, setVisible] = useState(16);
  const [copied, copy] = useState(false);
  const [proposal, showProposal] = useState(false);
  const example = items.find((i) => i.kind === "opening");
  const [copyFailed, showFen] = useState(false);
  const positions = useMemo(() => frames(seq), [seq]);
  const frame = positions[index],
    epd = key(frame),
    board = frame.board;
  const entry = atlas.positions[epd] || atlas.studies?.[epd];
  const exact = entry?.[0][0];
  const label = exact === undefined ? "" : atlas.lines[exact][1];
  const links = useMemo(
    () =>
      items.filter(
        (i) => i.kind === "opening" && key(frames(i.history).at(-1)!) === epd,
      ),
    [items, epd],
  );
  const rows = (entry?.[1] || [])
    .map((r) => ({
      move: r[0],
      dest: r[1],
      counts: wdl(r, pool),
      n: total(wdl(r, pool)),
    }))
    .sort((a, b) => b.n - a.n || a.move.localeCompare(b.move));
  const n = rows.reduce((t, r) => t + r.n, 0);
  const results = useMemo(() => {
    const q = norm(query);
    return atlas.lines
      .map((line, i) => ({ line, id: i }))
      .filter(({ id }) => searchable[id].includes(q));
  }, [query]);
  function seek(ply: number) {
    setIndex(Math.max(0, Math.min(seq.length, ply)));
    showFen(false);
    copy(false);
  }
  function replace(next: string[]) {
    play(next);
    setIndex(next.length);
    showFen(false);
    copy(false);
    window.scrollTo(0, 0);
  }
  function add(m: string) {
    play([...seq.slice(0, index), m]);
    setIndex(index + 1);
    showFen(false);
    copy(false);
    beep();
  }
  useEffect(() => {
    function handle(e: KeyboardEvent) {
      const el = e.target as HTMLElement;
      if (
        el.closest(".board,input,select,dialog") ||
        document.querySelector("dialog[open]") ||
        e.altKey ||
        e.ctrlKey ||
        e.metaKey
      )
        return;
      if (e.key === "ArrowLeft") seek(index - 1);
      if (e.key === "ArrowRight") seek(index + 1);
      if (e.key.toLowerCase() === "f") flip((v) => !v);
    }
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  });
  const heading =
    label ||
    (!index
      ? "시작 위치"
      : atlas.studies?.[epd]
        ? "연구 국면"
        : entry
          ? "이론 수순"
          : "자유 탐색");
  return (
    <>
      <div className="compact-title">
        <span>오프닝 사전</span>
        <b>{side(board.turn())} 차례</b>
      </div>
      <section className="practice atlas">
        <div className="board-side">
          <Board
            board={board}
            flipped={flipped}
            last={frame.last}
            canPlay={!board.isGameOver()}
            onPlay={add}
            coords={coords}
            showLegal={legal}
            label="오프닝 탐색 체스판"
          />
          <div className="playback">
            <Tool
              label="보드 뒤집기 (F)"
              icon={FlipVertical2}
              action={() => flip(!flipped)}
            />
            <div className="flex arrows">
              <Tool
                label="처음 위치"
                icon={ChevronFirst}
                disabled={!index}
                action={() => seek(0)}
              />
              <Tool
                label="이전 수"
                icon={ChevronLeft}
                disabled={!index}
                action={() => seek(index - 1)}
              />
              <strong>
                {index} / {seq.length}
              </strong>
              <Tool
                label="다음 수"
                icon={ChevronRight}
                disabled={index === seq.length}
                action={() => seek(index + 1)}
              />
              <Tool
                label="마지막 위치"
                icon={ChevronLast}
                disabled={index === seq.length}
                action={() => seek(seq.length)}
              />
            </div>
            <Tool
              label="수순 초기화"
              icon={RotateCcw}
              disabled={!seq.length}
              action={() => replace([])}
            />
          </div>
        </div>
        <article className="detail">
          <div className="detail-top">
            <div className="section-tag">
              <BookOpen size={16} />
              오프닝 사전{" "}
              {exact !== undefined && <b>{atlas.lines[exact][0]}</b>}
            </div>
            <div className="flex proposal-menu">
              <button className="text-btn" onClick={() => showProposal(true)}>
                내 수 검토
              </button>
              <Tool
                label={copied ? "복사됨" : "현재 위치 FEN 복사"}
                icon={copied ? Check : Copy}
                action={async () => {
                  try {
                    await navigator.clipboard.writeText(frame.fen);
                    copy(true);
                    window.setTimeout(() => copy(false), 1500);
                  } catch {
                    showFen(true);
                  }
                }}
              />
            </div>
          </div>
          {proposal && (
            <Proposal
              positions={positions}
              index={index}
              close={() => showProposal(false)}
              example={
                example?.kind === "opening"
                  ? () => replace([...example.history, example.move])
                  : undefined
              }
            />
          )}
          {copyFailed && (
            <textarea
              aria-label="현재 체스판 FEN"
              readOnly
              value={frame.fen}
              onFocus={(e) => e.target.select()}
            />
          )}
          <h1>{heading}</h1>
          <div className="path-strip">
            {seq.length ? (
              positions.slice(1).map((p, i) => (
                <button
                  key={i}
                  aria-current={index === i + 1}
                  onClick={() => seek(i + 1)}
                >
                  {i % 2 ? p.last!.san : numberMove(i, p.last!.san)}
                </button>
              ))
            ) : (
              <p>기물을 움직이거나 아래에서 오프닝을 검색하세요.</p>
            )}
          </div>
          {links.map((i) => (
            <a className="link-study" href={"#opening/" + i.id} key={i.id}>
              <SquareArrowOutUpRight size={15} /> 연구 카드 · {i.title}
            </a>
          ))}
          <label className="select book-select">
            <ListTree size={17} />
            <select
              value={pool}
              onChange={(e) => choose(+e.target.value)}
              aria-label="기보 표본 선택"
            >
              {atlas.pools.map((label, i) => (
                <option key={label} value={i}>
                  {label}
                </option>
              ))}
            </select>
            <ChevronDown size={16} />
          </label>
          <div className="frequency-head">
            <b>{side(board.turn())}의 다음 수</b>
            <strong>
              {entry ? n.toLocaleString("ko") + "판" : "사전 밖 국면"}
            </strong>
          </div>
          <div className="freq-list">
            {rows.map(({ move, n: count, counts, dest }) => (
              <button
                key={move}
                className="frequency"
                onClick={() => add(move)}
                title={dest >= 0 ? "사전 수순" : "표본에서만 관측"}
              >
                <b>
                  {moveText(board, move)}
                  {dest >= 0 && <span aria-label="사전 수순" />}
                </b>
                <span>{count.toLocaleString("ko")}</span>
                <div>
                  {counts && (
                    <>
                      <div className="bar">
                        {counts.map((value, k) => (
                          <div
                            key={k}
                            style={{ width: (value / count) * 100 + "%" }}
                          />
                        ))}
                      </div>
                      <small>
                        {counts.map((t) => t.toLocaleString("ko")).join(" · ")}
                      </small>
                    </>
                  )}
                </div>
                <span>{n ? ((100 * count) / n).toFixed(1) + "%" : "—"}</span>
              </button>
            ))}
            {!rows.length && (
              <div className="out-of-book">
                <p>
                  {entry
                    ? "이 자료에서는 다음 수가 관측되지 않았습니다."
                    : "이 국면은 사전의 수순을 벗어나 통계가 없습니다. 기물을 움직여 계속 탐색할 수 있습니다."}
                </p>
                {index > 0 && (
                  <button className="text-btn" onClick={() => seek(index - 1)}>
                    <ArrowLeft size={16} />한 수 전으로
                  </button>
                )}
              </div>
            )}
          </div>
          <div className="legend">
            <span>사전 수순</span>막대와 숫자는 백승 · 무 · 흑승 순입니다.
          </div>
        </article>
      </section>
      <section className="gallery lookup" id="lookup">
        <div className="gallery-head">
          <h2>
            수순 찾기<span>{results.length.toLocaleString("ko")}</span>
          </h2>
          <label className="search">
            <Search size={17} />
            <input
              type="search"
              placeholder="이름, ECO 또는 수순 검색"
              aria-label="오프닝 사전 검색"
              value={query}
              onChange={(e) => {
                search(e.target.value);
                setVisible(16);
              }}
            />
          </label>
        </div>
        {results.length ? (
          <div className="results">
            {results
              .slice(0, visible)
              .map(({ line: [eco, name, uci, san], id }) => (
                <button key={id} onClick={() => replace(uci.split(" "))}>
                  <b>{eco}</b>
                  <div>
                    <strong>{name}</strong>
                    <p>{san}</p>
                  </div>
                  <ChevronRight size={18} />
                </button>
              ))}
          </div>
        ) : (
          <div className="empty">
            <Search />
            <h3>일치하는 오프닝이 없습니다</h3>
            <button className="text-btn" onClick={() => search("")}>
              검색 초기화
            </button>
          </div>
        )}
        {visible < results.length && (
          <button
            className="secondary more"
            onClick={() => setVisible((n) => n + 32)}
          >
            더 보기 <ChevronDown />
          </button>
        )}
      </section>
    </>
  );
}
