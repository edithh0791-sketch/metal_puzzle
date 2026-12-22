import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Bookmark,
  Library,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Download,
  Printer,
  Eye,
  FileDown,
  ListFilter,
  Puzzle,
  Search,
  Settings2,
  Volume2,
  VolumeX,
} from "lucide-react";
import { Brand, Symbols, side } from "./Pieces";
import { Thumbnail } from "./Board";
import { Book } from "./Book";
import { Booklet } from "./Booklet";
import { Practice } from "./Practice";
import { Tool, Modal, ResearchPanel, useStored, download } from "./Tools";
import {
  makePosition,
  moveText,
  numberMove,
  type Collection,
  type Item,
  type Log,
  type Route,
  type Attempt,
} from "./model";

const data: Collection = JSON.parse(
  document.getElementById("collection")!.textContent!,
);
const tabs = [
  { kind: "puzzle", label: "퍼즐", icon: Puzzle },
  { kind: "opening", label: "오프닝", icon: BookOpen },
  { kind: "book", label: "사전", icon: Library },
  { kind: "saved", label: "보관함", icon: Bookmark },
] as const;
const positions = new Map(
  data.items.map((item) => {
    const b = makePosition(item.history);
    const subtitle =
      item.kind === "puzzle"
        ? side(item.side) + " 차례 · " + item.decisions.length + "회 선택"
        : item.eco +
          " · " +
          numberMove(item.history.length, moveText(b, item.move));
    return [item.id, { subtitle, fen: b.fen() }];
  }),
);
const byKind = (kind: Route["kind"]) =>
  data.items.filter((i) => i.kind === kind);
function route(): Route {
  const [kind, id] = location.hash.slice(1).split("/");
  if (kind === "book") return { kind, id: id || "" };
  if (kind === "saved") return { kind: "saved", id: "" };
  const family = kind === "opening" ? "opening" : "puzzle";
  const list = byKind(family);
  return { kind: family, id: list.find((i) => i.id === id)?.id || list[0].id };
}
function to(item: Item) {
  return "#" + item.kind + "/" + item.id;
}

let sound: AudioContext | undefined;
function playSound(success = false) {
  try {
    sound ??= new AudioContext();
    if (sound.state === "suspended") void sound.resume();
    for (const [i, freq] of (success ? [660, 880] : [260]).entries()) {
      const note = sound.createOscillator(),
        env = sound.createGain(),
        start = sound.currentTime + i * 0.095;
      note.type = "sine";
      note.frequency.value = freq;
      env.gain.setValueAtTime(0.0001, start);
      env.gain.exponentialRampToValueAtTime(0.1, start + 0.006);
      env.gain.exponentialRampToValueAtTime(
        0.0001,
        start + (success ? 0.2 : 0.075),
      );
      note.connect(env).connect(sound.destination);
      note.start(start);
      note.stop(start + 0.24);
    }
  } catch {
    /* Unsupported audio is optional. */
  }
}
function Setting({
  title,
  active,
  action,
}: {
  title: string;
  active: boolean;
  action: () => void;
}) {
  return (
    <button
      className="setting"
      role="switch"
      aria-checked={active}
      onClick={action}
    >
      <span>{title}</span>
      <span className="switch" />
    </button>
  );
}
type GalleryProps = {
  location: Route;
  saved: string[];
  log: Log;
  bookmark: (item: Item) => void;
  navigate: (item: Item) => void;
};
function Gallery({
  location: here,
  saved,
  log,
  bookmark,
  navigate,
}: GalleryProps) {
  const library = here.kind === "saved";
  const puzzle = here.kind === "puzzle";
  const [filter, setFilter] = useState(library ? "saved" : "all");
  const [search, query] = useState("");
  const items = library ? data.items : byKind(here.kind);
  const searchKey = search.trim().toLowerCase();
  const filters = library
    ? {
        saved: "저장한 항목",
        solved: "푼 퍼즐",
        seen: "해답 확인",
        tried: "도전 중",
      }
    : puzzle
      ? {
          all: "모든 퍼즐",
          unseen: "미완료",
          solved: "풀이 완료",
          w: "백 차례",
          b: "흑 차례",
          composed: "창작 분기",
          real: "실전 발굴",
          missed: "늦게 찾은 수",
        }
      : {
          all: "모든 오프닝",
          w: "백의 아이디어",
          b: "흑의 아이디어",
          saved: "저장한 항목",
        };
  const matches = items.filter((i) => {
    const done = log[i.id]?.status;
    return (
      (filter === "all" ||
        filter === i.side ||
        filter === done ||
        (filter === "saved" && saved.includes(i.id)) ||
        (filter === "unseen" && done !== "solved") ||
        (filter === "missed" && i.kind === "puzzle" && i.sensitivity?.missed) ||
        (i.kind === "puzzle" && filter === (i.branch ? "composed" : "real"))) &&
      [
        i.title,
        i.eco,
        i.opening,
        positions.get(i.id)!.subtitle,
        ...(i.kind === "puzzle" ? i.themes : []),
        String(i.number).padStart(2, "0"),
      ].some((k) => k.toLowerCase().includes(searchKey))
    );
  });
  const label = library ? "보관함" : puzzle ? "퍼즐 모음" : "오프닝 모음";
  return (
    <section className={"gallery" + (library ? " library" : "")}>
      <div className="gallery-head">
        <h2>
          {label}
          <span>{matches.length}</span>
        </h2>
        <div className="controls">
          <label className="search">
            <Search size={16} />
            <input
              type="search"
              onChange={(e) => query(e.target.value)}
              value={search}
              aria-label="제목 또는 오프닝 검색"
              placeholder="제목 또는 오프닝 검색"
            />
          </label>
          <label className="select">
            <ListFilter size={17} />
            <select
              aria-label={label + " 필터"}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              {Object.entries(filters).map(([s, v]) => (
                <option value={s} key={s}>
                  {v}
                </option>
              ))}
            </select>
            <ChevronDown size={15} />
          </label>
        </div>
      </div>
      {filter === "missed" && (
        <p className="muted">
          첫 수를 고정하지 않고 깊이 8부터 14까지 계산했을 때 엔진이 한 번도
          정답을 고르지 못한 문제입니다.
        </p>
      )}
      {library && (
        <p className="muted">
          이 브라우저에서 저장한 항목과 풀이 기록을 확인하세요.
        </p>
      )}
      {matches.length ? (
        <div className="catalog">
          {matches.map((item) => {
            const preview = positions.get(item.id)!;
            const active = item.id === here.id;
            const status = log[item.id]?.status;
            const pinned = saved.includes(item.id);
            return (
              <div
                key={item.id}
                className={"card " + (active ? "current" : "")}
              >
                <button
                  className="card-content"
                  onClick={() => navigate(item)}
                  aria-current={active}
                  aria-label={item.title}
                >
                  <Thumbnail fen={preview.fen} flipped={item.side === "b"} />
                  <div className="card-meta">
                    <div className="card-top">
                      {item.kind === "puzzle" ? "퍼즐" : "오프닝"}{" "}
                      {String(item.number).padStart(2, "0")}
                      {item.kind === "puzzle" && (
                        <span className="origin">
                          {item.branch ? "창작 분기" : "실전 발굴"}
                        </span>
                      )}
                      {status === "solved" ? (
                        <CheckCircle2 size={15} aria-label="풀이 완료" />
                      ) : status === "seen" ? (
                        <Eye size={15} aria-label="해답 확인" />
                      ) : null}
                    </div>
                    <strong>{item.title}</strong>
                    <div>{preview.subtitle}</div>
                  </div>
                </button>
                <Tool
                  icon={Bookmark}
                  pressed={pinned}
                  action={() => bookmark(item)}
                  label={item.title + (pinned ? " 저장 해제" : " 저장")}
                  extra="bookmark"
                />
              </div>
            );
          })}
        </div>
      ) : (
        <div className="empty">
          {library && filter === "saved" && !searchKey ? (
            <>
              <Bookmark />
              <h3>저장한 항목이 없습니다</h3>
              <p>다시 보고 싶은 퍼즐이나 오프닝에서 북마크를 누르세요.</p>
              <button
                className="secondary"
                onClick={() => navigate(data.items[0])}
              >
                퍼즐 둘러보기 <ChevronRight />
              </button>
            </>
          ) : (
            <>
              <Search />
              <h3>해당하는 항목이 없습니다</h3>
              <button
                className="text-btn"
                onClick={() => {
                  query("");
                  setFilter(library ? "saved" : "all");
                }}
              >
                검색과 필터 초기화
              </button>
            </>
          )}
        </div>
      )}
    </section>
  );
}

function App() {
  const [here, setHere] = useState(route);
  const current = data.items.find(
    (i) => i.id === here.id && i.kind === here.kind,
  );
  const [options, setOptions] = useStored("view", {
    dark: false,
    coords: true,
    legal: true,
    sound: false,
  });
  const [saved, setSaved] = useStored<string[]>("bookmarks", []);
  const [log, setLog] = useStored<Log>("progress", {});
  const [modal, open] = useState<"info" | "options" | "download" | "">("");
  const [recent, remember] = useState<Partial<Record<Item["kind"], string>>>(
    {},
  );
  useEffect(() => {
    function update() {
      setHere(route());
      open("");
      window.scrollTo(0, 0);
    }
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {
    if (current)
      remember((known) => ({ ...known, [current.kind]: current.id }));
    document.title =
      (current?.title ?? (here.kind === "book" ? "오프닝 사전" : "보관함")) +
      " · Metal Puzzle";
  }, [current, here.kind]);
  useEffect(() => {
    document.documentElement.dataset.theme = options.dark ? "dark" : "light";
  }, [options.dark]);
  function navigate(item: Item) {
    if (item.id !== here.id) location.hash = to(item);
    window.scrollTo(0, 0);
  }
  function bookmark(item: Item) {
    setSaved((list) =>
      list.includes(item.id)
        ? list.filter((id) => id !== item.id)
        : [...list, item.id],
    );
  }
  function record(item: Item, a: Attempt) {
    setLog((map) => {
      const old = map[item.id];
      if (
        (old?.status === "solved" && a.status !== "solved") ||
        (old?.status === "seen" && a.status === "tried")
      )
        return map;
      return { ...map, [item.id]: a };
    });
  }
  function change(key: keyof typeof options) {
    setOptions((old) => ({ ...old, [key]: !old[key] }));
    if (key === "sound" && !options.sound) playSound();
  }
  return (
    <>
      <Symbols />
      <header className="header">
        <div className="shell head-inner">
          <a href="#puzzle" className="brand">
            <Brand />
            Metal Puzzle
          </a>
          <nav aria-label="주 메뉴">
            {tabs.map(({ kind, label, icon: Icon }) => (
              <a
                key={kind}
                href={
                  "#" +
                  kind +
                  (kind !== "saved" && kind !== "book" && recent[kind]
                    ? "/" + recent[kind]
                    : "")
                }
                aria-current={here.kind === kind ? "page" : undefined}
              >
                <Icon size={18} strokeWidth={1.9} />
                {label}
              </a>
            ))}
          </nav>
          <div className="header-tools">
            <button
              className="engine"
              title="분석 엔진과 자료"
              onClick={() => open("info")}
            >
              <span />
              {data.engine}
            </button>
            <span className="separator" />
            <Tool
              label={options.sound ? "소리 끄기" : "소리 켜기"}
              icon={options.sound ? Volume2 : VolumeX}
              action={() => change("sound")}
            />
            <Tool
              label="화면 설정"
              icon={Settings2}
              action={() => open("options")}
            />
          </div>
        </div>
      </header>
      <main className="shell">
        {current && (
          <>
            <div className="compact-title">
              <span>{current.title}</span>
              <b>
                {current.kind === "puzzle"
                  ? side(current.side) + " 차례"
                  : current.eco}
              </b>
            </div>
            <Practice
              item={current}
              key={current.id}
              siblings={byKind(current.kind)}
              saved={saved.includes(current.id)}
              bookmark={() => bookmark(current)}
              navigate={navigate}
              coords={options.coords}
              legal={options.legal}
              log={(a) => record(current, a)}
              beep={(on) => {
                if (options.sound) playSound(on);
              }}
            />
          </>
        )}
        {here.kind === "book" ? (
          <Book
            path={here.id}
            key={here.id}
            items={data.items}
            coords={options.coords}
            legal={options.legal}
            beep={() => {
              if (options.sound) playSound();
            }}
          />
        ) : (
          <Gallery
            key={here.kind}
            location={here}
            saved={saved}
            bookmark={bookmark}
            log={log}
            navigate={navigate}
          />
        )}
      </main>
      <footer className="shell">
        <span>Metal Puzzle · {data.version}</span>
        <button onClick={() => open("info")}>
          <CircleHelp size={16} />
          자료와 분석 방법
        </button>
        <button onClick={() => open("download")}>
          <FileDown size={16} />
          전체 기보
        </button>
        <a className="print-link" target="_blank" rel="noopener" href="#print">
          <Printer size={16} />
          인쇄용 문제집
        </a>
      </footer>
      {modal === "info" && (
        <Modal title="자료와 분석 방법" close={() => open("")}>
          <ResearchPanel data={data} />
        </Modal>
      )}
      {modal === "options" && (
        <Modal title="화면 설정" close={() => open("")}>
          <Setting
            title="다크 모드"
            active={options.dark}
            action={() => change("dark")}
          />
          <Setting
            title="체스판 좌표 표시"
            active={options.coords}
            action={() => change("coords")}
          />
          <Setting
            title="이동할 수 있는 칸 표시"
            active={options.legal}
            action={() => change("legal")}
          />
          <Setting
            title="효과음"
            active={options.sound}
            action={() => change("sound")}
          />
          <h3>단축키</h3>
          <p>
            <kbd>←</kbd> <kbd>→</kbd> 수순 이동　<kbd>F</kbd> 보드 뒤집기　
            <kbd>Esc</kbd> 닫기
          </p>
          <p className="muted">
            체스판 위에서는 방향키로 칸을 옮기고 Enter로 기물을 선택하거나
            이동합니다.
          </p>
        </Modal>
      )}
      {modal === "download" && (
        <Modal title="전체 기보 저장" close={() => open("")}>
          <p>
            모든 퍼즐의 해답과 오프닝 변화를 포함한 주석 기보입니다. 체스 분석
            프로그램에서 PGN 파일을 여세요.
          </p>
          <div className="actions">
            <button
              className="primary"
              onClick={() => {
                download(
                  data.items.map((i) => i.pgn).join("\n\n") + "\n",
                  "metal-puzzle.pgn",
                  "application/x-chess-pgn",
                );
                open("");
              }}
            >
              <Download />
              PGN 저장
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
createRoot(document.getElementById("app")!).render(
  location.hash === "#print" ? <Booklet data={data} /> : <App />,
);
