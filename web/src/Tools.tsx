import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Check, Copy, Download, X, type LucideIcon } from "lucide-react";
import type { Item, Collection } from "./model";

export function Tool({
  icon: Icon,
  label,
  action,
  disabled,
  pressed,
  extra,
}: {
  icon: LucideIcon;
  label: string;
  action: () => void;
  disabled?: boolean;
  pressed?: boolean;
  extra?: string;
}) {
  return (
    <button
      className={"tool " + (extra || "")}
      aria-label={label}
      title={label}
      onClick={action}
      aria-pressed={pressed}
      disabled={disabled}
    >
      <Icon size={19} strokeWidth={1.8} />
    </button>
  );
}

export function Modal({
  title,
  close,
  children,
  extra = "",
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  extra?: string;
}) {
  const el = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = el.current!;
    d.showModal();
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      d.close();
      document.body.style.overflow = old;
    };
  }, []);
  return (
    <dialog
      ref={el}
      className={extra}
      aria-labelledby={id}
      onClick={(e) => {
        if (e.target === el.current) close();
      }}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="modal-box">
        <div className="modal-head">
          <h2 id={id}>{title}</h2>
          <Tool label="닫기" action={close} icon={X} />
        </div>
        <div className="modal-main">{children}</div>
      </div>
    </dialog>
  );
}

export function download(content: string, name: string, type: string) {
  const url = URL.createObjectURL(
    new Blob([content], { type: type + ";charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function CopyText({
  name,
  text,
  file,
}: {
  name: string;
  text: string;
  file?: string;
}) {
  const [copied, setCopied] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const copy = async () => {
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      ref.current?.select();
      ok = document.execCommand("copy");
    }
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }
  };
  return (
    <div className="copy-block">
      <div className="flex between">
        <strong>{name}</strong>
        <div className="flex">
          {file && (
            <Tool
              label={name + " 저장"}
              icon={Download}
              action={() => download(text, file, "application/x-chess-pgn")}
            />
          )}
          <button className="text-btn" onClick={copy}>
            {copied ? <Check size={15} /> : <Copy size={15} />}
            {copied ? "복사됨" : "복사"}
          </button>
        </div>
      </div>
      <textarea
        readOnly
        aria-label={name}
        ref={ref}
        value={text}
        rows={file ? 7 : 2}
        onFocus={(e) => e.target.select()}
      />
    </div>
  );
}

export function ExportPanel({
  item,
  fen,
  unlock,
}: {
  item: Item;
  fen: string;
  unlock: boolean;
}) {
  return (
    <>
      <CopyText name="현재 위치 FEN" text={fen} />
      {unlock ? (
        <CopyText
          name="분석 기보 PGN"
          file={item.id + ".pgn"}
          text={item.pgn}
        />
      ) : (
        <p className="muted">
          해답이 포함된 기보는 퍼즐을 풀거나 해답을 열면 저장할 수 있습니다.
        </p>
      )}
    </>
  );
}

export function ResearchPanel({ data }: { data: Collection }) {
  return (
    <>
      <p>
        {data.date} 기준으로 {data.games.toLocaleString("ko-KR")}판의 실전
        기보에서 통계를 집계하고 {data.engine}로 후보를 분석했습니다. 분석은
        미리 계산해 두어 인터넷 연결 없이 볼 수 있습니다.
      </p>
      <p>
        오프닝의 ‘0회’는 조사한 자료에 그 수와 도착 국면이 없었다는 뜻입니다.
        다른 기보에서 선례가 나올 수 있습니다. 출처별 표본이 겹칠 수 있어 관측
        횟수와 승률은 따로 표시합니다.
      </p>
      <div className="source-list">
        {data.sources.map((s) => (
          <section key={s.label}>
            <div className="flex between">
              <a href={s.url} target="_blank" rel="noreferrer">
                {s.label} ↗
              </a>
              <strong>{s.count.toLocaleString("ko-KR")}</strong>
            </div>
            <p>{s.note}</p>
          </section>
        ))}
      </div>
      <h3>평가를 읽는 법</h3>
      <p>
        점수는 해당 수를 찾는 쪽 기준입니다. 양수는 유리함을, M은 엔진이 찾은
        메이트 수순을 뜻합니다. 깊이는 엔진의 탐색 단계이며 사람이 읽어야 할
        실제 수나 난이도와 다릅니다.
      </p>
      <p>
        반전 퍼즐은 얕은 탐색 두 구간에서 나빠 보인 수가 깊은 탐색에서 유일한
        승리 후보로 남은 문제입니다. 사람 대상 난이도는 아직 측정하지
        않았습니다.
      </p>
      <p>
        해설은 기물의 움직임과 분석 수순을 이용한 규칙으로 작성했습니다. LLM
        연결은 꺼져 있으며 향후 Codex CLI에서 허용할 모델은 Astra 6.3입니다.
      </p>
      <h3>출처와 저장</h3>
      <p className="muted">
        중계 대회 통계는{" "}
        <a
          href="https://database.lichess.org/#broadcasts"
          target="_blank"
          rel="noreferrer"
        >
          Lichess 중계 아카이브
        </a>
        와 중계 기여자의 기보를 Kingfisher Elite v4에서 가져와 국면별로 다시
        계산했습니다. 이 통계에는{" "}
        <a
          href="https://creativecommons.org/licenses/by-sa/4.0/"
          target="_blank"
          rel="noreferrer"
        >
          CC BY-SA 4.0
        </a>
        이 적용됩니다.
      </p>
      <p className="muted">
        풀이 기록과 저장한 항목은 이 기기의 브라우저에만 보관합니다. 브라우저가
        로컬 저장을 차단하면 창을 닫을 때 사라질 수 있습니다.
      </p>
    </>
  );
}

export function useStored<T>(key: string, start: T) {
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem("metal." + key) || "null");
      // Older builds may have stored a different shape on the same origin.
      if (!saved || typeof saved !== "object") return start;
      if (Array.isArray(start))
        return Array.isArray(saved) && saved.every((t) => typeof t === "string")
          ? (saved as T)
          : start;
      if (Array.isArray(saved)) return start;
      if (key === "view")
        return Object.fromEntries(
          Object.entries(start as object).map(([k, v]) => [
            k,
            typeof saved[k] === typeof v ? saved[k] : v,
          ]),
        ) as T;
      if (key === "progress")
        return Object.fromEntries(
          Object.entries(saved).filter(
            ([, row]) =>
              row &&
              typeof row === "object" &&
              "status" in row &&
              ["solved", "tried", "seen"].includes(String(row.status)),
          ),
        ) as T;
      return saved as T;
    } catch {
      return start;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem("metal." + key, JSON.stringify(value));
    } catch {
      /* Private browsing. */
    }
  }, [key, value]);
  return [value, setValue] as const;
}
