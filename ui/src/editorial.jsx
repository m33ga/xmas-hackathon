import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import chamber from "./photos/chamber.jpg";
import facade from "./photos/facade.jpg";
import architecture from "./photos/architecture.jpg";

export const photographs = [
  {
    name: "Ședința plenară",
    source:
      "https://commons.wikimedia.org/wiki/File:28.03.2024_%C8%98edin%C8%9Ba_plenar%C4%83_a_Parlamentului_Parlamentului_Republicii_Moldova_-_53615347152.jpg",
    credit: "Parlamentul Republicii Moldova",
    license: "CC0",
    licenseUrl: "https://creativecommons.org/publicdomain/zero/1.0/",
    asset: chamber,
    position: "center 46%",
  },
  {
    name: "Parlamentul, Chișinău",
    source:
      "https://commons.wikimedia.org/wiki/File:Parliament_Building_in_Chi%C8%99in%C4%83u.jpg",
    credit: "Pudelek",
    license: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    asset: facade,
    position: "center 46%",
  },
  {
    name: "Arhitectura Parlamentului",
    source:
      "https://commons.wikimedia.org/wiki/File:Moldova_parliament_rear_view.JPG",
    credit: "Dsmntl",
    license: "CC BY 3.0",
    licenseUrl: "https://creativecommons.org/licenses/by/3.0/",
    asset: architecture,
    position: "center 44%",
  },
];

const sprigs = [
  [73, 93, 65, 0.87],
  [145, 179, 140, 0.6],
  [202, 197, 23, 0.8],
  [196, 266, 35, 0.79],
  [107, 348, 106, 0.91],
  [51, 397, 95, 0.6],
  [26, 175, 8, 0.57],
  [22, 424, 150, 0.57],
  [42, 283, 9, 0.69],
  [121, 287, 23, 0.71],
];
function Sprig({ x, y, r, s }) {
  return (
    <path
      transform={`translate(${x} ${y}) rotate(${r}) scale(${s})`}
      d="M0 0Q-2 -17 0 -31M0 -10Q-19 -11 -23 -28Q-5 -26 0 -10M0 -10Q19 -11 23 -28Q5 -26 0 -10M0 -29Q-12 -44 0 -58Q12 -44 0 -29Z"
    />
  );
}
export function Tree({ className = "" }) {
  return (
    <svg
      className={className}
      viewBox="-250 0 500 468"
      fill="none"
      stroke="currentColor"
      strokeWidth="3.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M0 375V71" strokeWidth="6" />
      <Sprig x={0} y={79} r={0} s={1.13} />
      {[1, -1].map((side) => (
        <g key={side} transform={`scale(${side} 1)`}>
          <path d="M0 377 C10 318 126 338 163 254 C194 184 116 173 115 221 C114 248 149 244 141 223 M0 349 C9 298 81 306 92 258 C98 227 60 227 63 250 Q66 263 76 255 M0 290 C0 219 67 206 83 173 C113 110 34 111 43 150 Q50 170 63 153 M0 243 Q3 199 26 175 M0 185 C0 131 30 92 73 93 M95 158 Q136 153 145 179 M173 232 Q197 219 202 197 M123 304 Q183 305 196 266 M0 375 C43 379 52 340 107 348 M0 375 Q6 399 51 397 M0 375 Q-2 410 22 424" />
          {sprigs.map(([x, y, r, s]) => (
            <Sprig key={x} x={x} y={y} r={r} s={s} />
          ))}
          {[
            [46, 112, 4],
            [123, 122, 5],
            [185, 322, 5],
          ].map(([cx, cy, r]) => (
            <circle key={cx} cx={cx} cy={cy} r={r} />
          ))}
        </g>
      ))}
    </svg>
  );
}
export function Watermark() {
  const ref = useRef(null);
  useEffect(() => {
    const motion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    let frame;
    const move = () => {
      if (frame != null) return;
      frame = window.requestAnimationFrame(() => {
        frame = undefined;
        if (ref.current)
          if (motion?.matches) {
            ref.current.style.transform = "";
            ref.current.style.removeProperty("--tree-visibility");
          } else {
            const range = Math.max(window.innerHeight, 1);
            const progress = Math.min(window.scrollY / range, 1);
            ref.current.style.transform = `translateY(${progress * 80}px) scale(${1 + progress * 0.12})`;
            ref.current.style.setProperty(
              "--tree-visibility",
              String(1 - progress),
            );
          }
      });
    };
    if (!window.requestAnimationFrame) return;
    window.addEventListener("scroll", move, { passive: true });
    motion?.addEventListener?.("change", move);
    return () => {
      window.removeEventListener("scroll", move);
      motion?.removeEventListener?.("change", move);
      if (frame != null) window.cancelAnimationFrame(frame);
    };
  }, []);
  return (
    <div className="watermark" ref={ref} aria-hidden="true">
      <Tree />
    </div>
  );
}
export function Hero({ laws = false }) {
  const [index, setIndex] = useState(laws ? 1 : 0);
  const [failed, setFailed] = useState({});
  const photo = photographs[index];
  const move = (n) =>
    setIndex((i) => (i + n + photographs.length) % photographs.length);
  return (
    <div
      className="hero"
      aria-label="Fotografii ale Parlamentului"
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault();
          move(e.key === "ArrowLeft" ? -1 : 1);
        }
      }}
    >
      {!failed[index] && (
        <img
          key={index}
          className="hero-image"
          src={photo.asset}
          alt=""
          style={{ objectPosition: photo.position }}
          onError={() => setFailed((old) => ({ ...old, [index]: true }))}
        />
      )}
      <div className="hero-shade" />
      <Tree className="hero-tree" />
      <div className="hero-body">
        <span className="eyebrow">Parlamentul Republicii Moldova</span>
        <h1>
          {laws ? (
            <>
              Registrul <em>legilor</em>
            </>
          ) : (
            <>
              Propuneri <em>legislative</em>
            </>
          )}
        </h1>
        {!laws && (
          <a className="hero-action primary" href="#edit">
            Analizează un proiect
          </a>
        )}
        <div className="hero-footer">
          <div className="hero-controls">
            <button
              type="button"
              onClick={() => move(-1)}
              aria-label="Fotografia precedentă"
            >
              <ArrowLeft />
            </button>
            <button
              type="button"
              onClick={() => move(1)}
              aria-label="Fotografia următoare"
            >
              <ArrowRight />
            </button>
            <span className="hero-count" aria-live="polite">
              <span className="sr-only">
                {failed[index] ? "Fotografie indisponibilă: " : ""}
                {photo.name}.{" "}
              </span>
              {String(index + 1).padStart(2, "0")} /{" "}
              {String(photographs.length).padStart(2, "0")}
            </span>
            <span className="hero-progress" aria-hidden="true">
              <i
                style={{
                  width: `${((index + 1) / photographs.length) * 100}%`,
                }}
              />
            </span>
          </div>
          <a
            className="hero-caption"
            href={photo.source}
            target="_blank"
            rel="noreferrer"
          >
            {failed[index] ? "Fotografie indisponibilă · " : ""}
            {photo.name}
          </a>
        </div>
      </div>
    </div>
  );
}
export function PhotoCredits() {
  return (
    <details className="photo-credits">
      <summary>Credite foto</summary>
      <p>
        Fotografii Wikimedia Commons, afișate cu decupare și tonuri ajustate.
      </p>
      <ul>
        {photographs.map((p) => (
          <li key={p.source}>
            <a href={p.source}>{p.credit}</a> ·{" "}
            <a href={p.licenseUrl}>{p.license}</a>
          </li>
        ))}
      </ul>
    </details>
  );
}
