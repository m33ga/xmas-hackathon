import { createPortal } from "react-dom";
import { createRoot } from "react-dom/client";
import { useState, useEffect, useMemo, useRef } from "react";
import {
  ArrowUpRight,
  Search,
  UserRound,
  ChevronRight,
  Plus,
  Trash2,
  FileText,
  PenLine,
  Check,
  X,
  Clock,
  TriangleAlert,
  GitBranch,
  LogOut,
  Info,
  RefreshCw,
  KeyRound,
} from "lucide-react";
import { client, encode, list, provisionPath } from "./api.js";
import { Dropdown } from "./dropdown.jsx";
import { demoResponse } from "./demo.js";
import {
  actName,
  formatDate,
  formatDateTime,
  provisionLabel,
  provisionParts,
  riskBand,
  wordDiff,
} from "./format.js";
import "./style.css";

const today = () =>
  new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Chisinau" });
const link = (view, id = "", arg = "") =>
  "#" + [view, encode(id), encode(arg)].join("/");
const status = {
  queued: "În așteptare",
  running: "În analiză",
  failed: "Analiză eșuată",
  done: "Analizat",
  reviewable: "Pregătit pentru analiză",
  not_reviewable: "Nu poate fi analizat automat",
};
const statusLabel = (value) => status[value] || value || "";
const plural = (count, one, many) => count + " " + (count === 1 ? one : many);
let api;

// The wheat ear: OpenLex's mark (src/identity, drawn by generate.py), painted by CSS.
function Mark() {
  return <span className="mark" aria-hidden="true" />;
}

function Load({ path, children, optional = false, fallback }) {
  const [state, set] = useState({});
  const [retry, again] = useState(0);
  useEffect(() => {
    let active = true;
    // A retry keeps the current content on screen until the new answer arrives.
    set((previous) => (previous.path === path ? previous : {}));
    api
      .readWithSource(path)
      .then(({ data, source, exportedAt }) => {
        if (active) set({ data, path, source, exportedAt });
      })
      .catch((error) => {
        if (active) set({ error, path });
      });
    return () => {
      active = false;
    };
  }, [path, retry]);
  if (state.path !== path)
    return (
      <p role="status" className="loading">
        Se încarcă…
      </p>
    );
  if (state.error && fallback)
    return fallback(state.error, () => again((n) => n + 1));
  if (state.error)
    return optional ? (
      <small className="mute">{state.error.message}</small>
    ) : (
      <div role="alert" className="banner bad">
        <TriangleAlert size={18} aria-hidden="true" />
        <div>
          <b>{state.error.message}</b>
          <button
            type="button"
            className="lnk"
            onClick={() => again(retry + 1)}
          >
            Reîncearcă
          </button>
        </div>
      </div>
    );
  if (state.data == null)
    return (
      <div role="alert" className="banner bad">
        <TriangleAlert size={18} aria-hidden="true" />
        <div>
          <b>Date indisponibile.</b>
          <button
            type="button"
            className="lnk"
            onClick={() => again(retry + 1)}
          >
            Reîncearcă
          </button>
        </div>
      </div>
    );
  return (
    <>
      {!DEMO && state.source === "snapshot" && (
        <p className="source-note" role="status">
          <Info size={16} aria-hidden="true" />
          Export static{state.exportedAt ? " · " + state.exportedAt : ""}
          <span>API-ul nu răspunde. Se afișează ultima copie publicată.</span>
        </p>
      )}
      {children(state.data, () => again((n) => n + 1), {
        source: state.source,
        exportedAt: state.exportedAt,
      })}
    </>
  );
}

function Cite({ value, date, label: shown }) {
  if (typeof value !== "string" || !value.trim()) return null;
  const [id, version] = value.split("@");
  const label = shown || provisionLabel(id);
  if (!version && !date)
    return (
      <span
        className="cite citation-unavailable"
        title={value + " · data versiunii nu este disponibilă"}
      >
        {label}
      </span>
    );
  return (
    <a className="cite" href={link("law", id, version || date)} title={value}>
      {label}
      {version && <small>versiunea din {formatDate(version)}</small>}
      <ArrowUpRight size={14} aria-hidden="true" />
    </a>
  );
}

function PageHead({ crumb, title, lead, children }) {
  return (
    <div className="pagehead">
      {crumb && <div className="crumb">{crumb}</div>}
      <h1>{title}</h1>
      {lead && <p className="lead">{lead}</p>}
      {children}
    </div>
  );
}

function RiskFlag({ score, count, reviewStatus, hasReview }) {
  if (score == null)
    return (
      <span className="flag f-none">
        {reviewStatus
          ? statusLabel(reviewStatus)
          : hasReview
            ? "Analize în dosar"
            : "Fără analiză"}
      </span>
    );
  return (
    <span className={"flag risk-tag f-" + riskBand(score)}>
      Risc {score}/100
      {Number.isInteger(count) && (
        <small> · {plural(count, "constatare", "constatări")}</small>
      )}
    </span>
  );
}

function Register({ view, id, initialTerm }) {
  const bills = view === "bills",
    page = Number(id) || 1;
  const [term, set] = useState(initialTerm);
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState("source");
  const [workflow, setWorkflow] = useState("");
  const hasReview = (item) => Boolean(item.review);
  return (
    <div className="wrap page">
      <PageHead
        title={bills ? "Proiecte de lege" : "Propuneri publice"}
        lead={
          bills
            ? "Proiectele înregistrate în Parlament. Fiecare trece prin analiza automată a efectelor asupra legilor în vigoare, apoi prin comisie și plen."
            : "Modificări scrise de membri direct peste textul în vigoare. Fiecare revizie primește o analiză automată."
        }
      />
      <div className="register-context">
        <nav className="tabs register-switch" aria-label="Tipul dosarelor">
          <a href="#bills" aria-current={bills ? "page" : undefined}>
            Proiecte parlamentare
          </a>
          <a href="#proposals" aria-current={!bills ? "page" : undefined}>
            Propuneri publice
          </a>
        </nav>
        <a className="btn pri" href="#edit">
          <Plus size={18} aria-hidden="true" /> Propunere nouă
        </a>
      </div>
      <Load path={"/" + view + "?page=" + page}>
        {(data) => {
          const items = list(data);
          const workflows = [
            ...new Set(items.map((item) => item.status).filter(Boolean)),
          ];
          const filters = [
            ["all", "Toate", items.length],
            ["reviewed", "Cu analiză", items.filter(hasReview).length],
            [
              "unreviewed",
              "Fără analiză",
              items.filter((item) => !hasReview(item)).length,
            ],
          ];
          const rows = items.filter(
            (item) =>
              (!workflow || item.status === workflow) &&
              (filter === "all" ||
                (filter === "reviewed" ? hasReview(item) : !hasReview(item))) &&
              [
                item.id,
                item.responsible_committee,
                item.registered_on,
                item.title,
                item.registration_number,
                item.author?.name,
                item.author?.id,
              ]
                .join(" ")
                .toLocaleLowerCase("ro")
                .includes(term.toLocaleLowerCase("ro")),
          );
          if (sort === "title")
            rows.sort((a, b) =>
              (a.title || "").localeCompare(b.title || "", "ro"),
            );
          if (sort === "risk")
            rows.sort(
              (a, b) =>
                (b.review?.risk_score ?? -1) - (a.review?.risk_score ?? -1),
            );
          const pages = Math.max(
            1,
            Math.ceil((data.total || 0) / (data.page_size || 1)),
          );
          return (
            <>
              <div className="listhead register-toolbar">
                <div
                  className="seg register-filters"
                  role="group"
                  aria-label="Filtru analiză"
                >
                  {filters.map(([key, label, count]) => (
                    <button
                      key={key}
                      type="button"
                      className="pillbtn"
                      aria-pressed={filter === key}
                      onClick={() => setFilter(key)}
                    >
                      {label} <span className="cnt">{count}</span>
                    </button>
                  ))}
                </div>
                <div className="register-tools">
                  <label className="search filter">
                    <Search size={18} aria-hidden="true" />
                    <input
                      type="search"
                      placeholder="Caută în registru"
                      aria-label="Filtrează pagina"
                      value={term}
                      onChange={(e) => set(e.target.value)}
                    />
                  </label>
                  <label className="sort-label">
                    <span className="sr-only">Sortează</span>
                    <Dropdown
                      value={sort}
                      onChange={(e) => setSort(e.target.value)}
                    >
                      <option value="source">Ordinea registrului</option>
                      <option value="title">Titlu A-Z</option>
                      <option value="risk">Risc descrescător</option>
                    </Dropdown>
                  </label>
                  {workflows.length > 0 && (
                    <label className="sort-label">
                      <span className="sr-only">Stadiu</span>
                      <Dropdown
                        aria-label="Stadiu"
                        value={workflow}
                        onChange={(e) => setWorkflow(e.target.value)}
                      >
                        <option value="">Toate stadiile</option>
                        {workflows.map((value) => (
                          <option key={value} value={value}>
                            {statusLabel(value)}
                          </option>
                        ))}
                      </Dropdown>
                    </label>
                  )}
                </div>
              </div>
              <p className="results-count" role="status">
                {plural(rows.length, "rezultat", "rezultate")} pe această pagină
                · pagina {page} din {pages}
                {data.total != null && " · " + data.total + " în total"}
              </p>
              <section
                className="list register"
                aria-label={
                  bills ? "Proiecte parlamentare" : "Propuneri publice"
                }
              >
                {rows.map((item) => {
                  const review = item.review;
                  const Icon = bills ? FileText : PenLine;
                  return (
                    <a
                      className="pr entry register-entry"
                      key={item.id}
                      href={link(bills ? "bill" : "proposal", item.id)}
                    >
                      <Icon
                        size={20}
                        className={"ic " + (review ? "ic-on" : "")}
                        aria-hidden="true"
                      />
                      <div className="entry-main">
                        <h2 className="t">
                          {item.title || "Titlu indisponibil"}
                        </h2>
                        <div className="sub">
                          {bills && item.registration_number != null && (
                            <span>Nr. {item.registration_number}</span>
                          )}
                          {!bills && item.revision != null && (
                            <span>Revizia {item.revision}</span>
                          )}
                          {bills && item.kind && <span>{item.kind}</span>}
                          {bills && item.registered_on && (
                            <span>{formatDate(item.registered_on)}</span>
                          )}
                          {!bills && (item.author?.name || item.author?.id) && (
                            <span>
                              {item.author?.name ||
                                "ID autor: " + item.author.id}
                            </span>
                          )}
                          {!bills && item.created_at && (
                            <span>{formatDate(item.created_at)}</span>
                          )}
                          {item.responsible_committee && (
                            <span>{item.responsible_committee}</span>
                          )}
                        </div>
                      </div>
                      <div className="right">
                        <RiskFlag
                          score={review?.risk_score}
                          count={review?.findings_count ?? review?.findings}
                          reviewStatus={review?.status}
                          hasReview={hasReview(item)}
                        />
                        {(bills || item.status) && (
                          <span className="entry-status">
                            {statusLabel(item.status) || "Stadiu nespecificat"}
                          </span>
                        )}
                        <ChevronRight
                          size={18}
                          className="entry-arrow"
                          aria-hidden="true"
                        />
                      </div>
                    </a>
                  );
                })}
                {!rows.length && (
                  <div className="empty-state">
                    <h2>Niciun rezultat</h2>
                    <p>
                      {items.length
                        ? "Încearcă alt termen sau alt filtru."
                        : "Registrul nu conține înregistrări pe această pagină."}
                    </p>
                    {items.length > 0 && (
                      <button
                        type="button"
                        className="btn"
                        onClick={() => {
                          set("");
                          setFilter("all");
                          setWorkflow("");
                        }}
                      >
                        Resetează filtrele
                      </button>
                    )}
                  </div>
                )}
              </section>
              {(page > 1 || data.page * data.page_size < data.total) && (
                <nav className="pagination" aria-label="Pagini">
                  {page > 1 && (
                    <a className="btn" href={link(view, page - 1)}>
                      ← Pagina precedentă
                    </a>
                  )}
                  {data.page * data.page_size < data.total && (
                    <a className="btn" href={link(view, page + 1)}>
                      Pagina următoare →
                    </a>
                  )}
                </nav>
              )}
            </>
          );
        }}
      </Load>
    </div>
  );
}

function SearchPage({ id, arg }) {
  const [date, mode] = (arg || today() + "|text").split("|");
  return (
    <div className="wrap page">
      <PageHead
        title="Legi"
        lead="Textul legilor așa cum era în vigoare la o anumită dată. Fiecare alineat are istoricul lui: ce s-a schimbat, când și prin ce lege."
      />
      <form
        className="box searchform"
        onSubmit={(e) => {
          e.preventDefault();
          const f = e.target.elements;
          location.hash = link(
            "search",
            f.term.value.trim(),
            f.date.value + "|" + f.mode.value,
          );
        }}
      >
        <label className="grow">
          <span className="fl">Cuvinte sau articol</span>
          <input
            className="inp"
            required
            name="term"
            defaultValue={id}
            placeholder="de exemplu: corupere pasivă"
          />
        </label>
        <label>
          <span className="fl">În vigoare la</span>
          <input
            className="inp"
            name="date"
            type="date"
            required
            defaultValue={date}
          />
        </label>
        <label>
          <span className="fl">Mod</span>
          <Dropdown className="inp" name="mode" defaultValue={mode}>
            <option value="text">Text</option>
            <option value="semantic" disabled={!API_ORIGIN}>
              Semantic
            </option>
          </Dropdown>
        </label>
        <button className="btn pri primary">
          <Search size={18} aria-hidden="true" />
          Caută
        </button>
      </form>
      {id && (
        <Load
          path={"/search?q=" + encode(id) + "&mode=" + mode + "&as_of=" + date}
        >
          {(data) =>
            list(data).length ? (
              <>
                <p className="results-count" role="status">
                  {plural(
                    list(data).length,
                    "alineat găsit",
                    "alineate găsite",
                  )}{" "}
                  în textul în vigoare la {formatDate(date)}
                </p>
                <div className="list hits">
                  {list(data).map((hit) => (
                    <section className="hit" key={hit.version || hit.id}>
                      <Cite value={hit.version || hit.id} date={date} />
                      {hit.heading && <h2>{hit.heading}</h2>}
                      <p>{hit.snippet}</p>
                    </section>
                  ))}
                </div>
              </>
            ) : (
              <div className="list">
                <div className="empty-state">
                  <h2>Niciun articol găsit</h2>
                  <p>Încearcă alte cuvinte sau altă dată.</p>
                </div>
              </div>
            )
          }
        </Load>
      )}
    </div>
  );
}

function Law({ id, arg }) {
  const [largeText, setLargeText] = useState(false);
  const path = provisionPath(id),
    date = arg || today();
  const { act, unit } = provisionParts(id);
  return (
    <div className="wrap page">
      <Load path={path + "?as_of=" + date}>
        {(v) => (
          <>
            <PageHead
              crumb={
                <>
                  <a className="back-link" href="#search">
                    Legi
                  </a>{" "}
                  / {act || v.act || "Act nespecificat"}
                </>
              }
              title={v.heading || unit || id}
            >
              <div className="meta">
                {v.heading && unit && <span>{unit}</span>}
                <span>
                  {v.valid_from
                    ? "În vigoare din " + formatDate(v.valid_from)
                    : "Data versiunii nespecificată"}
                  {v.valid_to ? " până la " + formatDate(v.valid_to) : ""}
                </span>
                {v.amended_by && <span>{amendedBy(v.amended_by)}</span>}
                <span
                  className="mute small"
                  title="Identificatorul dispoziției"
                >
                  {v.version || id}
                </span>
              </div>
            </PageHead>
            <div className="hist">
              <section className="box">
                <header>
                  <b>Textul la {formatDate(date)}</b>
                </header>
                <div className="in">
                  <div className="dateq law-date">
                    <label>
                      <span>În vigoare la data</span>
                      <input
                        type="date"
                        value={date}
                        onChange={(e) => {
                          if (e.target.value)
                            location.hash = link("law", id, e.target.value);
                        }}
                      />
                    </label>
                    <button
                      type="button"
                      className="pillbtn small-btn"
                      aria-pressed={largeText}
                      onClick={() => setLargeText(!largeText)}
                    >
                      Text mărit
                    </button>
                  </div>
                  <div
                    className={
                      largeText
                        ? "lawtext law-text law-text-large"
                        : "lawtext law-text"
                    }
                  >
                    <p>
                      {v.text === ""
                        ? "Abrogat."
                        : typeof v.text === "string"
                          ? v.text
                          : "Text indisponibil."}
                    </p>
                    {v.truncated && (
                      <p className="note">
                        Textul afișat este trunchiat de sursă.
                      </p>
                    )}
                  </div>
                  {Array.isArray(v.children) && v.children.length > 0 && (
                    <div className="children">
                      <h3>Subdiviziuni</h3>
                      <ul>
                        {v.children.map((c) => (
                          <li key={c}>
                            <Cite value={c} date={date} />
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div className="acts">
                    <a className="btn pri" href={link("edit", id, date)}>
                      <PenLine size={18} aria-hidden="true" />
                      Propune o modificare
                    </a>
                  </div>
                </div>
              </section>
              <section>
                <h2>Versiunile dispoziției</h2>
                <p className="mute">
                  Legea nu se rescrie: fiecare modificare adoptată creează o
                  versiune nouă, iar versiunile vechi rămân de citit.
                </p>
                <Load path={path + "/history"}>
                  {(data) => (
                    <VersionHistory versions={list(data)} id={id} date={date} />
                  )}
                </Load>
              </section>
            </div>
          </>
        )}
      </Load>
    </div>
  );
}

function VersionHistory({ versions, id, date }) {
  const dated = versions
    .filter((version) => version.valid_from)
    .sort((a, b) => b.valid_from.localeCompare(a.valid_from));
  if (!dated.length) return <p>Istoricul nu este disponibil.</p>;
  const active = dated.findIndex(
    (version) =>
      version.valid_from <= date &&
      (!version.valid_to || date < version.valid_to),
  );
  return (
    <ol className="vers version-history">
      {dated.map((version, index) => (
        <li
          key={version.version || version.valid_from}
          className={index === active ? "now" : ""}
        >
          <a
            className="entry"
            aria-current={index === active ? "date" : undefined}
            href={link("law", id, version.valid_from)}
          >
            <span className="d">
              {formatDate(version.valid_from)} -{" "}
              {version.valid_to ? formatDate(version.valid_to) : "prezent"}
            </span>
            {index === active && <span className="pill p-ok">Afișată</span>}
            <ChevronRight size={18} aria-hidden="true" />
          </a>
          <div className="k">
            {version.amended_by ? (
              <span>
                {version.amended_by.startsWith("registru-")
                  ? "Text consolidat din "
                  : "Modificat prin "}
                <b>{actName(version.amended_by)}</b>
              </span>
            ) : (
              <span>Textul inițial din corpus</span>
            )}
            {version.text === "" && <span>Abrogat</span>}
          </div>
        </li>
      ))}
    </ol>
  );
}

const severities = { high: "Ridicat", medium: "Mediu", low: "Scăzut" };
const findingSource = { check: "Verificare automată", model: "Model" };
// One reference per provision version: a bare id is left out when the same list cites a dated version
// of it (`art-134-25` and `art-134-25@2026-12-19` are the same article, shown once, with its date).
// Who wrote a version: `lege-2013-326` reads "Modificat prin Legea nr. 326/2013".
const amendedBy = (act) =>
  (act.startsWith("registru-") ? "Text consolidat din " : "Modificat prin ") +
  actName(act);

const uniqueReferences = (values) => {
  const references = [
    ...new Set(
      values.filter((value) => typeof value === "string" && value.trim()),
    ),
  ];
  const dated = new Set(
    references
      .filter((value) => value.includes("@"))
      .map((value) => value.split("@")[0]),
  );
  return references.filter((value) => value.includes("@") || !dated.has(value));
};

// A bill's stage in Parliament as a step: passed (adopted, promulgated, published), still under way,
// or stopped (withdrawn, rejected). A bill merged into another is left neutral.
const parliamentStep = (stage) =>
  ["Adoptat", "Promulgată", "Publicat"].includes(stage)
    ? "done"
    : ["Retras", "Respins"].includes(stage)
      ? "fail"
      : [
            "În examinare",
            "Prima lectură",
            "Lectura a doua",
            "Lectura a treia",
          ].includes(stage)
        ? "cur"
        : "";

function Evidence({ value, date }) {
  const [id, version] = value.split("@");
  const asOf = version || date;
  return (
    <section className="evidence-source">
      <Cite value={value} date={date} />
      {asOf ? (
        <Load path={provisionPath(id) + "?as_of=" + encode(asOf)} optional>
          {(record) => (
            <>
              {version && record.version && record.version !== value && (
                <p className="note citation-mismatch">
                  Versiunea citată nu există în corpus. Este afișată versiunea
                  în vigoare la acea dată, din {formatDate(record.valid_from)}.
                </p>
              )}
              {record.heading && <h4>{record.heading}</h4>}
              {record.text ? (
                <blockquote>{record.text}</blockquote>
              ) : record.text === "" ? (
                <p>
                  Abrogat: versiunea din {formatDate(record.valid_from || asOf)}{" "}
                  nu are text.
                </p>
              ) : (
                <p>Text indisponibil în răspuns.</p>
              )}
              {record.truncated && <small>Text trunchiat de sursă.</small>}
            </>
          )}
        </Load>
      ) : (
        <p>Data de referință este indisponibilă.</p>
      )}
    </section>
  );
}

function FindingEvidence({ finding, baseDate }) {
  const [open, setOpen] = useState(false);
  const citations = uniqueReferences(
    Array.isArray(finding.citations) ? finding.citations : [],
  );
  return (
    <div className="evidence">
      {typeof finding.target === "string" && finding.target && (
        <div className="refs finding-target">
          <span className="mute small">Prevederea vizată</span>
          <Cite value={finding.target} date={baseDate} />
        </div>
      )}
      {citations.length > 0 ? (
        <>
          <div className="refs finding-sources">
            <span className="mute small">Surse citate</span>
            {citations.map((value) => (
              <Cite value={value} date={baseDate} key={value} />
            ))}
          </div>
          <details
            className="finding-evidence"
            onToggle={(event) => setOpen(event.currentTarget.open)}
          >
            <summary>Textul surselor citate · {citations.length}</summary>
            {open &&
              citations.map((value) => (
                <Evidence value={value} date={baseDate} key={value} />
              ))}
          </details>
        </>
      ) : (
        <p className="unsourced">
          <span className="pill p-warn">Fără sursă</span>
          Constatarea nu citează nicio versiune a legii. Verificați-o înainte de
          a o folosi.
        </p>
      )}
    </div>
  );
}

function Impact({ result, baseDate }) {
  const [selected, setSelected] = useState("");
  const affected = result.affected;
  if (!Array.isArray(affected))
    return <p>Analiza nu include date despre dispozițiile afectate.</p>;
  const references = uniqueReferences(affected);
  const branches = Map.groupBy(references, (value) =>
    value.split("/").slice(0, 2).join("/"),
  );
  return (
    <section className="impact-workspace">
      <h3>Dispoziții afectate</h3>
      {!references.length ? (
        <p>Analiza nu a raportat dispoziții afectate.</p>
      ) : (
        <>
          <p className="mute">
            Modelul sau regulile au identificat aceste dispoziții, grupate după
            act.
          </p>
          <div className="impact-root">
            <GitBranch size={16} aria-hidden="true" /> Revizia analizată
          </div>
          <ul
            className="impact-list impact-graph"
            aria-label="Dispoziții raportate, grupate după act"
          >
            {[...branches].map(([act, provisions]) => (
              <li key={act}>
                <details open={branches.size === 1}>
                  <summary>
                    {provisionParts(act + "/x").act || act} ·{" "}
                    {provisions.length}
                  </summary>
                  <ul>
                    {provisions.map((value) => (
                      <li key={value}>
                        <Cite value={value} date={baseDate} />
                        <button
                          type="button"
                          className="lnk impact-evidence-button"
                          aria-pressed={selected === value}
                          aria-label={
                            "Vezi textul pentru " + provisionLabel(value)
                          }
                          onClick={() =>
                            setSelected(selected === value ? "" : value)
                          }
                        >
                          {selected === value
                            ? "Ascunde textul"
                            : "Vezi textul"}
                        </button>
                      </li>
                    ))}
                  </ul>
                </details>
              </li>
            ))}
          </ul>
          {references.includes(selected) && (
            <div
              className="impact-evidence"
              aria-label="Textul dispoziției afectate"
            >
              <Evidence value={selected} date={baseDate} />
            </div>
          )}
        </>
      )}
    </section>
  );
}

function Meter({ value, label }) {
  return (
    <div
      className="meter"
      role="img"
      aria-label={label + " " + value + " din 100"}
    >
      <i
        className={"band-" + riskBand(value)}
        style={{ width: Math.min(100, Math.max(0, value)) + "%" }}
      />
    </div>
  );
}

function ReviewResult({
  r,
  latest,
  impactOnly,
  baseDate,
  retry,
  onResult,
  sourceMeta,
}) {
  const result = r.result || r;
  const revision = result.revision || r.revision;
  useEffect(() => {
    onResult?.({
      revision,
      reviewId: r.review_id,
      risk_score: result.risk_score,
      status: r.status,
      source: sourceMeta?.source,
      exportedAt: sourceMeta?.exportedAt,
    });
  }, [r, onResult]);
  if (impactOnly)
    return (
      <section className="box detail-card">
        <div className="in">
          <Impact result={result} baseDate={baseDate} />
        </div>
      </section>
    );
  const findings = Array.isArray(result.findings) ? result.findings : null;
  const pending = ["queued", "running"].includes(r.status);
  return (
    <section className="box detail-card review-card">
      <header>
        <b>
          {findings
            ? "Constatări juridice"
            : status[r.status] || "Analiză indisponibilă"}
        </b>
        <span className="mute">Revizia {revision || "nespecificată"}</span>
        {Number(latest) > Number(revision) && (
          <span className="pill p-mute">Revizie anterioară</span>
        )}
        {r.superseded && <span className="pill p-mute">Analiză înlocuită</span>}
        {r.status === "failed" && <span className="pill p-bad">Eșuată</span>}
      </header>
      <div className="in">
        {result.risk_score != null && (
          <div className="score">
            <span className={"big band-" + riskBand(result.risk_score)}>
              {result.risk_score}
            </span>
            <span className="of">din 100 · scor de risc</span>
          </div>
        )}
        {result.risk_score != null && (
          <Meter value={result.risk_score} label="Scor de risc" />
        )}
        {findings && (
          <dl className="severity-overview">
            {Object.entries(severities).map(([key, label]) => (
              <div key={key} className={"sev-" + key}>
                <dt>{label}</dt>
                <dd>
                  {findings.filter((item) => item.severity === key).length}
                </dd>
              </div>
            ))}
          </dl>
        )}
        {result.risk_score != null && (
          <details className="score-method">
            <summary>Risc {result.risk_score}/100 · Metoda de calcul</summary>
            <p>
              Scor tehnic, plafonat la 100. Baza este de 6 puncte, cu 30 pentru
              fiecare constatare ridicată, 15 pentru una medie și 8 pentru una
              scăzută. Arată unde să te uiți; decizia rămâne la comisie și la
              plen.
            </p>
          </details>
        )}
        <p className="mute small base-note">
          {baseDate
            ? "Text de referință: " + formatDate(baseDate)
            : "Data textului de referință nu este disponibilă. Referințele fără versiune nu sunt legate de legislația curentă."}
        </p>
        {r.error && <p className="banner bad">{r.error}</p>}
        {pending && (
          <div className="banner info">
            <Clock size={18} aria-hidden="true" />
            <div>
              <b>
                Analiza este {r.status === "queued" ? "în coadă" : "în curs"}
              </b>
              <span>Revino peste câteva minute sau actualizează acum.</span>
              <div className="acts">
                <button type="button" className="btn" onClick={retry}>
                  <RefreshCw size={16} aria-hidden="true" />
                  Actualizează
                </button>
              </div>
            </div>
          </div>
        )}
        {findings && findings.length > 0 && (
          <ul className="items">
            {findings.map((f, i) => (
              <li className="finding" key={i}>
                <div className="finding-meta t">
                  <strong
                    className={
                      "flag " +
                      (f.severity || "") +
                      " f-sev-" +
                      (f.severity || "none")
                    }
                  >
                    {severities[f.severity] || "Severitate neraportată"}
                  </strong>
                  <span className="tag">
                    {findingSource[f.source] || "Sursă nespecificată"}
                  </span>
                </div>
                <h3>{f.title}</h3>
                <p>{f.explanation}</p>
                <FindingEvidence finding={f} baseDate={baseDate} />
              </li>
            ))}
          </ul>
        )}
        {findings?.length === 0 && (
          <p className="banner ok">Nu au fost raportate constatări.</p>
        )}
        {!findings && !pending && <p>Constatările nu sunt disponibile.</p>}
        {!pending && <Impact result={result} baseDate={baseDate} />}
        {result.grounding && (
          <section className="grounding">
            <h3>Fundamentarea analizei</h3>
            <dl>
              {[
                ["retrieved", "Extrase"],
                ["cited", "Citate"],
                ["rejected", "Respinse"],
                ["dropped", "Eliminate"],
              ]
                .filter(([key]) => result.grounding[key] != null)
                .map(([key, label]) => (
                  <div key={key}>
                    <dt>{label}</dt>
                    <dd>{result.grounding[key]}</dd>
                  </div>
                ))}
            </dl>
          </section>
        )}
        {!pending && (
          <details className="model-details">
            <summary>Model și execuție</summary>
            {DEMO && <p>Date de exemplu.</p>}
            <dl>
              {[
                ["Model", result.model],
                ["Mod", result.mode],
                [
                  "Echipament",
                  typeof result.hardware === "string" ? result.hardware : null,
                ],
                ["Durată (secunde)", result.usage?.seconds],
                ["Tokenuri de intrare", result.usage?.tokens_in],
                ["Tokenuri de ieșire", result.usage?.tokens_out],
                ["Apeluri de instrumente", result.usage?.tool_calls],
                ["Finalizat", formatDateTime(result.finished_at)],
              ]
                .filter(([, value]) => value != null && value !== "")
                .map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
            </dl>
          </details>
        )}
      </div>
    </section>
  );
}

function Review({ id, latest, impactOnly = false, baseDate, onResult }) {
  return (
    <Load path={"/reviews/" + encode(id)}>
      {(r, retry, sourceMeta) => {
        const result = r.result || r;
        const changeId = result.change_set_id || r.change_set_id;
        const revision = result.revision || r.revision;
        const render = (date) => (
          <ReviewResult
            r={r}
            latest={latest}
            impactOnly={impactOnly}
            baseDate={date}
            retry={retry}
            onResult={onResult}
            sourceMeta={sourceMeta}
          />
        );
        return baseDate || !changeId || !revision ? (
          render(baseDate)
        ) : (
          <Load
            path={"/change-sets/" + encode(changeId) + "?revision=" + revision}
            fallback={() => render(undefined)}
          >
            {(set) => render(set?.base_date)}
          </Load>
        );
      }}
    </Load>
  );
}

const opLabels = {
  repeal: "Abrogare",
  insert: "Adăugare",
  replace: "Text propus",
  delete_words: "Fragment de eliminat",
  append_words: "Fragment de adăugat",
  substitute: "Fragmente de substituit",
};

function DiffText({ parts, side }) {
  return parts
    .filter((part) => part.kind === "same" || part.kind === side)
    .map((part, i) =>
      part.kind === "same" ? (
        <span key={i}>{part.text}</span>
      ) : side === "del" ? (
        <del key={i}>{part.text}</del>
      ) : (
        <ins key={i}>{part.text}</ins>
      ),
    );
}

// Before and after of one operation, computed from the text in force at the base date.
function DiffRow({ op, before }) {
  const text = op.text || "";
  let after = null;
  if (op.op === "replace") after = text;
  if (op.op === "substitute" && before != null && op.find)
    after = before.split(op.find).join(text);
  if (op.op === "delete_words" && before != null && op.find)
    after = before
      .split(op.find)
      .join("")
      .replace(/\s{2,}/g, " ");
  if (op.op === "append_words" && before != null)
    after = before.replace(/\s*$/, " ") + text;
  const changed = before != null && after != null;
  const parts = changed ? wordDiff(before, after) : null;
  return (
    <tr>
      <td
        className={
          op.op === "insert"
            ? "empty bf"
            : op.op === "repeal"
              ? "gone bf"
              : "bf"
        }
        data-l="Înainte"
      >
        {op.op === "insert" ? (
          <span className="sr-only">Unitate nouă</span>
        ) : before == null ? (
          <span className="mute">Text indisponibil.</span>
        ) : op.op === "repeal" ? (
          <del>{before}</del>
        ) : parts ? (
          <DiffText parts={parts} side="del" />
        ) : (
          before
        )}
      </td>
      <td
        className={op.op === "repeal" ? "empty" : "new"}
        data-l={opLabels[op.op] || "După"}
      >
        {op.op === "repeal" ? (
          <span className="mute">Se abrogă.</span>
        ) : op.op === "insert" ? (
          <ins>{text}</ins>
        ) : parts ? (
          <DiffText parts={parts} side="ins" />
        ) : (
          <>
            {op.find && <del>{op.find} </del>}
            {text && <ins>{text}</ins>}
          </>
        )}
      </td>
    </tr>
  );
}

function DiffTable({ op, set, stacked, before }) {
  return (
    <table className={stacked ? "diff comparison-stacked" : "diff"}>
      <thead>
        <tr>
          <th scope="col">Text la {formatDate(set.base_date)}</th>
          <th scope="col">{opLabels[op.op] || "După"}</th>
        </tr>
      </thead>
      <tbody>
        <DiffRow op={op} before={before} />
      </tbody>
    </table>
  );
}

function Changes({ set }) {
  const [stacked, setStacked] = useState(false);
  const [allUnparsed, setAllUnparsed] = useState(false);
  const operations = set.ops || [];
  const kinds = Object.entries(
    Object.groupBy(operations, (op) => opLabels[op.op] || op.op),
  );
  return (
    <>
      <div className="diffmeta">
        <span>
          Revizia <b>{set.revision}</b> comparată cu textul în vigoare la{" "}
          <b>{formatDate(set.base_date)}</b>
        </span>
        {kinds.map(([label, ops]) => (
          <span key={label} className="tag">
            {ops.length} × {label.toLocaleLowerCase("ro")}
          </span>
        ))}
        {operations.length > 0 && (
          <span className="comparison-controls">
            <button
              type="button"
              className="pillbtn small-btn layout-toggle"
              aria-pressed={stacked}
              onClick={() => setStacked(!stacked)}
            >
              Compară pe verticală
            </button>
            {operations.length > 1 && (
              <label>
                <span className="sr-only">Sari la modificare</span>
                <Dropdown
                  className="inp small-inp"
                  value=""
                  onChange={(event) => {
                    const target = document.getElementById(
                      "change-" + event.target.value,
                    );
                    if (target) target.focus();
                  }}
                >
                  <option value="">Sari la modificare</option>
                  {operations.map((op, i) => (
                    <option key={i} value={i}>
                      {i + 1}. {provisionLabel(op.target)}
                    </option>
                  ))}
                </Dropdown>
              </label>
            )}
          </span>
        )}
      </div>
      {operations.map((op, i) => {
        const { act, unit } = provisionParts(op.target);
        return (
          <section key={i} id={"change-" + i} tabIndex={-1} className="box art">
            <header>
              <span className="law">{act}</span>
              <span className="an">
                {op.op === "insert" ? (
                  <span className="new-unit">{unit || op.target}</span>
                ) : (
                  <Cite value={op.target} date={set.base_date} label={unit} />
                )}
              </span>
              <span className="pill p-open">{opLabels[op.op] || op.op}</span>
            </header>
            {op.op === "insert" ? (
              <DiffTable op={op} set={set} stacked={stacked} />
            ) : (
              <Load
                optional
                path={provisionPath(op.target) + "?as_of=" + set.base_date}
                fallback={() => (
                  <DiffTable op={op} set={set} stacked={stacked} />
                )}
              >
                {(v) => (
                  <DiffTable
                    op={op}
                    set={set}
                    stacked={stacked}
                    before={typeof v.text === "string" ? v.text : null}
                  />
                )}
              </Load>
            )}
            {(op.position ||
              op.source ||
              (op.confidence && op.confidence !== "rule")) && (
              <div className="art-foot">
                {op.position && (
                  <p className="small">
                    {op.position.after
                      ? "Se adaugă după "
                      : "Se adaugă înainte de "}
                    <Cite
                      value={op.position.after || op.position.before}
                      date={set.base_date}
                    />
                  </p>
                )}
                {(op.source || (op.confidence && op.confidence !== "rule")) && (
                  <details className="op-source">
                    <summary>Proveniența instrucțiunii</summary>
                    {op.confidence && (
                      <p
                        className={
                          op.confidence === "model" ? "medium" : "mute"
                        }
                      >
                        {{
                          rule: "Formulă identificată prin regulă",
                          model:
                            "Interpretare asistată de model, necesită verificare",
                          unparsed: "Instrucțiune neinterpretată",
                        }[op.confidence] || op.confidence}
                      </p>
                    )}
                    {op.source && (
                      <>
                        <small>
                          {[op.source.act, op.source.unit]
                            .filter(Boolean)
                            .join(" · ")}
                        </small>
                        {op.source.quote && (
                          <blockquote>{op.source.quote}</blockquote>
                        )}
                      </>
                    )}
                  </details>
                )}
              </div>
            )}
          </section>
        );
      })}
      {!set.ops?.length && (
        <div className="box">
          <div className="in">Nu există modificări structurate.</div>
        </div>
      )}
      {set.unparsed?.length > 0 && (
        <section className="box unparsed">
          <header>
            <TriangleAlert size={18} aria-hidden="true" />
            <b>
              {plural(
                set.unparsed.length,
                "instrucțiune neinterpretată",
                "instrucțiuni neinterpretate",
              )}
            </b>
          </header>
          <div className="in">
            <p className="mute small">
              Fragmente din proiect pe care analizorul nu le-a putut transforma
              în modificări ale unui text în vigoare. Ele trebuie citite de un
              om.
            </p>
            <ol>
              {set.unparsed
                .slice(0, allUnparsed ? undefined : 5)
                .map((item, i) => (
                  <li key={i}>
                    <p className="quote">{item.quote}</p>
                    {item.reason && (
                      <span className="tag" title="Motivul tehnic">
                        {item.reason}
                      </span>
                    )}
                  </li>
                ))}
            </ol>
            {set.unparsed.length > 5 && (
              <button
                type="button"
                className="btn"
                aria-expanded={allUnparsed}
                onClick={() => setAllUnparsed(!allUnparsed)}
              >
                {allUnparsed
                  ? "Arată doar primele 5"
                  : "Arată toate cele " + set.unparsed.length}
              </button>
            )}
          </div>
        </section>
      )}
    </>
  );
}

function RequestReview({ set, rev, token, onDone }) {
  const [state, setState] = useState({});
  if (!API_ORIGIN || !set.id || set.status === "not_reviewable") return null;
  if (!token)
    return (
      <a className="btn" href={link("login", location.hash)}>
        Intră ca membru pentru a solicita o analiză
      </a>
    );
  return (
    <div className="request-review">
      <button
        type="button"
        className="btn"
        disabled={state.busy}
        onClick={async () => {
          setState({ busy: true });
          try {
            await api.requestReview(set.id, rev, token);
            setState({ done: true });
            onDone?.();
          } catch (error) {
            setState({ error });
          }
        }}
      >
        <RefreshCw size={16} aria-hidden="true" />
        {state.busy ? "Se trimite…" : "Solicită o analiză nouă"}
      </button>
      {state.done && (
        <p role="status" className="small ok-text">
          Analiza a fost adăugată în coadă.
        </p>
      )}
      {state.error && (
        <p role="alert" className="small bad-text">
          {state.error.message}
        </p>
      )}
    </div>
  );
}

const detailTabs = [
  "Prezentare",
  "Modificări",
  "Verificări automate",
  "Impact legislativ",
];

function MemberName({ id }) {
  const [name, setName] = useState(null);
  useEffect(() => {
    let active = true;
    if (API_ORIGIN && !DEMO)
      api
        .read("/members/" + encode(id))
        .then((member) => active && setName(member?.name || null))
        .catch(() => {});
    return () => {
      active = false;
    };
  }, [id]);
  return name || "ID autor " + id;
}

function Steps({ bill, record, set, rev, review, risk }) {
  const reviewState = !review
    ? set.status === "not_reviewable"
      ? ["", "Nu poate fi analizat automat"]
      : ["", "Nesolicitată pentru această revizie"]
    : review.status === "failed"
      ? ["fail", "Analiza a eșuat"]
      : ["queued", "running"].includes(review.status)
        ? ["cur", statusLabel(review.status)]
        : ["done", risk != null ? "Risc " + risk + " din 100" : "Analizat"];
  const steps = [
    [
      "done",
      bill ? "Înregistrat" : "Depusă",
      "Revizia " +
        (rev ?? "-") +
        (set.base_date ? " · text din " + formatDate(set.base_date) : ""),
    ],
    [reviewState[0], "Analiza automată", reviewState[1]],
    [
      bill ? parliamentStep(record.status) : "",
      bill ? "Stadiul în Parlament" : "Examinarea umană",
      bill
        ? statusLabel(record.status) || "Stadiu nepublicat"
        : "Decid comisia sesizată și plenul",
    ],
  ];
  return (
    <ol className="steps" aria-label="Parcursul dosarului">
      {steps.map(([state, title, sub], i) => (
        <li key={title} className={state}>
          <div className="dot" aria-hidden="true">
            {state === "done" ? (
              <Check size={18} />
            ) : state === "fail" ? (
              <X size={18} />
            ) : (
              <span>{i + 1}</span>
            )}
          </div>
          <b>{title}</b>
          <span>{sub}</span>
        </li>
      ))}
    </ol>
  );
}

function DetailContent({
  record,
  latest,
  set,
  view,
  id,
  rev,
  reviews,
  reviewError,
  retryReviews,
  token,
}) {
  const bill = view === "bill";
  const [tab, setTab] = useState(0);
  const [show, toggle] = useState(false);
  const [loadedReview, setLoadedReview] = useState(null);
  const current = reviews.filter(
    (review) => Number(review.revision) === Number(rev),
  );
  const prior = reviews.filter(
    (review) => Number(review.revision) < Number(rev),
  );
  const selectedReview = [...current].sort(
    (a, b) =>
      Number(Boolean(a.superseded)) - Number(Boolean(b.superseded)) ||
      (b.created_at || "").localeCompare(a.created_at || "") ||
      (b.finished_at || "").localeCompare(a.finished_at || ""),
  )[0];
  const reviewId = selectedReview?.review_id;
  const matchingReview =
    loadedReview?.reviewId === reviewId &&
    Number(loadedReview?.revision) === Number(rev)
      ? loadedReview
      : null;
  const currentRisk = matchingReview?.risk_score ?? selectedReview?.risk_score;
  const reviewStatus = matchingReview?.status || selectedReview?.status;
  const selectTab = (e, index) => {
    let next;
    if (e.key === "ArrowRight") next = (index + 1) % detailTabs.length;
    else if (e.key === "ArrowLeft")
      next = (index + detailTabs.length - 1) % detailTabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = detailTabs.length - 1;
    if (next == null) return;
    e.preventDefault();
    setTab(next);
    document.getElementById("detail-tab-" + next)?.focus();
  };
  const authorId = record.author?.id || latest.origin?.author;
  return (
    <>
      <div className="phead">
        <div className="crumb">
          <a className="back-link" href={bill ? "#bills" : "#proposals"}>
            {bill ? "Proiecte de lege" : "Propuneri publice"}
          </a>
          {" / "}
          {bill && record.registration_number
            ? "Nr. " + record.registration_number
            : "Revizia " + (rev ?? "-")}
        </div>
        <h1>{set.title || record.title || "Dosar legislativ"}</h1>
        <div className="meta detail-meta">
          <span className="pill p-open">
            {bill ? (
              <FileText size={14} aria-hidden="true" />
            ) : (
              <PenLine size={14} aria-hidden="true" />
            )}
            {bill ? "Proiect parlamentar" : "Propunere publică"}
          </span>
          {bill ? (
            <span>
              <b>{statusLabel(record.status) || "Stadiu nepublicat"}</b> ·{" "}
              {record.responsible_committee || "Comisie nespecificată"}
            </span>
          ) : (
            <span>
              Autor:{" "}
              <b>
                {record.author?.name ? (
                  record.author.name
                ) : authorId ? (
                  <MemberName id={authorId} />
                ) : (
                  "nespecificat"
                )}
              </b>
            </span>
          )}
          {bill && record.registered_on && (
            <span>Înregistrat la {formatDate(record.registered_on)}</span>
          )}
          {set.base_date && (
            <span>Data de referință: {formatDate(set.base_date)}</span>
          )}
        </div>
        <div className="revision-bar">
          <div className="revision-now">
            <span>Revizia consultată</span>
            <strong>
              {rev ?? "indisponibilă"}
              {latest.revision > 0 && <small> din {latest.revision}</small>}
            </strong>
            {rev < latest.revision && (
              <span className="pill p-warn">Revizie anterioară</span>
            )}
          </div>
          <div className="revision-actions">
            {latest.revision > 1 && (
              <label>
                <span className="sr-only">Selectează revizia</span>
                <Dropdown
                  className="inp small-inp"
                  aria-label="Selectează revizia"
                  value={rev}
                  onChange={(e) =>
                    (location.hash = link(view, id, e.target.value))
                  }
                >
                  {Array.from({ length: latest.revision }, (_, i) => (
                    <option key={i} value={i + 1}>
                      Revizia {i + 1}
                      {i + 1 === latest.revision ? " (ultima)" : ""}
                    </option>
                  ))}
                </Dropdown>
              </label>
            )}
            {rev === latest.revision && latest.ops?.length > 0 && (
              <a className="btn pri" href={link(bill ? "copy" : "revise", id)}>
                <PenLine size={16} aria-hidden="true" />
                {bill ? "Pornește de la proiect" : "Creează o revizie"}
              </a>
            )}
          </div>
        </div>
        <Steps
          bill={bill}
          record={record}
          set={set}
          rev={rev}
          review={current.length ? { status: reviewStatus } : null}
          risk={currentRisk}
        />
        <div
          className="tabs detail-tabs"
          role="tablist"
          aria-label="Secțiunile dosarului"
        >
          {detailTabs.map((title, i) => (
            <button
              key={title}
              id={"detail-tab-" + i}
              type="button"
              role="tab"
              aria-selected={tab === i}
              aria-controls="detail-panel"
              tabIndex={tab === i ? 0 : -1}
              onClick={() => setTab(i)}
              onKeyDown={(e) => selectTab(e, i)}
            >
              {title}
              {i === 1 && Array.isArray(set.ops) && (
                <span className="cnt">{set.ops.length}</span>
              )}
              {i === 2 && reviews.length > 0 && (
                <span className="cnt">{reviews.length}</span>
              )}
            </button>
          ))}
        </div>
      </div>
      <div className="two detail-layout">
        <div
          id="detail-panel"
          role="tabpanel"
          aria-labelledby={"detail-tab-" + tab}
          tabIndex={0}
          className="stack"
        >
          {tab === 0 && (
            <>
              <section className="box detail-card">
                <header>
                  <h2>Obiectul propunerii</h2>
                </header>
                <div className="in">
                  <p className="purpose">
                    {set.purpose ||
                      "Scopul nu este precizat în datele disponibile."}
                  </p>
                  {Array.isArray(set.ops) ? (
                    <p className="mute">
                      {plural(
                        set.ops.length,
                        "modificare structurată",
                        "modificări structurate",
                      )}
                      {set.unparsed?.length
                        ? " · " +
                          plural(
                            set.unparsed.length,
                            "instrucțiune neinterpretată",
                            "instrucțiuni neinterpretate",
                          )
                        : ""}
                    </p>
                  ) : (
                    <p className="mute">
                      Modificările sunt în curs de procesare sau indisponibile.
                    </p>
                  )}
                  {Array.isArray(set.ops) && set.ops.length > 0 && (
                    <>
                      <h3>Dispoziții vizate</h3>
                      <ul className="law-list">
                        {set.ops.map((op, i) => (
                          <li key={i}>
                            {op.op === "insert" ? (
                              <span>{provisionLabel(op.target)}</span>
                            ) : (
                              <Cite value={op.target} date={set.base_date} />
                            )}
                            <span
                              className={op.op === "repeal" ? "minus" : "plus"}
                            >
                              {opLabels[op.op] || op.op}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                </div>
              </section>
              {bill && (
                <section className="box detail-card">
                  <header>
                    <h2>Documente</h2>
                  </header>
                  <div className="in">
                    {record.documents?.length ? (
                      <ul className="law-list">
                        {record.documents.map((doc) => (
                          <li key={doc.id}>
                            <div>
                              <b>{doc.title}</b>
                              <span className="basebox">
                                {doc.has_text
                                  ? "Text înregistrat, neafișat în registru."
                                  : "Text indisponibil."}
                              </span>
                            </div>
                            {doc.kind && (
                              <span className="tag">{doc.kind}</span>
                            )}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p>Niciun document disponibil.</p>
                    )}
                  </div>
                </section>
              )}
              <section className="box detail-card">
                <header>
                  <h2>Formularea amendamentului</h2>
                  <button
                    type="button"
                    className="lnk push"
                    aria-expanded={show}
                    disabled={!set.id || !Array.isArray(set.ops)}
                    onClick={() => toggle(!show)}
                  >
                    {show ? "Ascunde formularea" : "Arată formularea oficială"}
                  </button>
                </header>
                <div className="in">
                  {show ? (
                    <Load
                      path={
                        "/change-sets/" +
                        encode(set.id) +
                        "/render?revision=" +
                        rev
                      }
                    >
                      {(r) => (
                        <p className="wording">
                          {typeof r === "string"
                            ? r
                            : r.text || r.wording || "Formulare indisponibilă."}
                        </p>
                      )}
                    </Load>
                  ) : (
                    <p className="mute">
                      Modificările scrise în forma în care apar într-o lege de
                      modificare.
                    </p>
                  )}
                </div>
              </section>
            </>
          )}
          {tab === 1 &&
            (Array.isArray(set.ops) ? (
              <Changes set={set} />
            ) : (
              <p>Modificările nu sunt disponibile pentru această revizie.</p>
            ))}
          {tab === 2 && (
            <>
              <div className="panel-head">
                <h2>Analize ale reviziei {rev}</h2>
                <RequestReview
                  set={set}
                  rev={rev}
                  token={token}
                  onDone={retryReviews}
                />
              </div>
              {reviewError && (
                <div role="alert" className="banner bad">
                  <TriangleAlert size={18} aria-hidden="true" />
                  <div>
                    <b>{reviewError.message}</b>
                    <button
                      type="button"
                      className="lnk"
                      onClick={retryReviews}
                    >
                      Reîncearcă
                    </button>
                  </div>
                </div>
              )}
              {!reviewError && !current.length && (
                <section className="box detail-card">
                  <div className="in">
                    <p>Nicio analiză disponibilă pentru această revizie.</p>
                  </div>
                </section>
              )}
              {current.length > 1 && (
                <div className="list runs">
                  {current.map((r) => (
                    <a
                      key={r.review_id}
                      className="entry review-entry"
                      href={link("review", r.review_id, latest.revision)}
                    >
                      <span>
                        Revizia {rev} ·{" "}
                        {status[r.status] || "Analiză disponibilă"}
                        {r.risk_score != null && " · risc " + r.risk_score}
                        <small>
                          {r.superseded
                            ? "Analiză înlocuită"
                            : "Deschide analiza separat"}
                        </small>
                      </span>
                      <ChevronRight size={18} aria-hidden="true" />
                    </a>
                  ))}
                </div>
              )}
              {reviewId && (
                <Review
                  id={reviewId}
                  latest={latest.revision}
                  baseDate={set.base_date}
                  onResult={setLoadedReview}
                />
              )}
              {prior.length > 0 && (
                <>
                  <h2>Analize anterioare</h2>
                  <div className="list runs">
                    {prior.map((r) => (
                      <a
                        className="entry review-entry"
                        key={r.review_id}
                        href={link("review", r.review_id, latest.revision)}
                      >
                        <span>
                          Analiză anterioară · Revizia {r.revision}
                          {r.risk_score != null && " · risc " + r.risk_score}
                          <small>{status[r.status] || ""}</small>
                        </span>
                        <ChevronRight size={18} aria-hidden="true" />
                      </a>
                    ))}
                  </div>
                </>
              )}
            </>
          )}
          {tab === 3 &&
            (reviewId ? (
              <Review
                id={reviewId}
                latest={latest.revision}
                baseDate={set.base_date}
                onResult={setLoadedReview}
                impactOnly
              />
            ) : (
              <section className="box detail-card">
                <header>
                  <h2>Dispoziții afectate</h2>
                </header>
                <div className="in">
                  <p>
                    {reviewError?.message ||
                      "Impactul nu este disponibil până la efectuarea unei analize pentru această revizie."}
                  </p>
                </div>
              </section>
            ))}
        </div>
        <aside className="side">
          <section
            className="box detail-summary"
            aria-label="Sinteza dosarului"
          >
            <header>
              <h2>Sinteză</h2>
            </header>
            <div className="in">
              <dl className="cond">
                <div>
                  <dt>Scor de risc</dt>
                  <dd>
                    {currentRisk != null ? (
                      <>
                        <span className={"num band-" + riskBand(currentRisk)}>
                          {currentRisk}/100
                        </span>
                        <Meter value={currentRisk} label="Scor de risc" />
                      </>
                    ) : ["queued", "running"].includes(reviewStatus) ? (
                      "Se calculează"
                    ) : current.length && !matchingReview ? (
                      "Consultați analiza"
                    ) : (
                      "Neraportat"
                    )}
                    {!DEMO && matchingReview?.source === "snapshot" && (
                      <small className="summary-source">
                        Export static
                        {matchingReview.exportedAt
                          ? " · " + matchingReview.exportedAt
                          : ""}
                      </small>
                    )}
                  </dd>
                </div>
                <div>
                  <dt>Analiză</dt>
                  <dd>
                    {current.length
                      ? status[reviewStatus] || "Disponibilă"
                      : "Indisponibilă"}
                  </dd>
                </div>
                <div>
                  <dt>Revizia consultată</dt>
                  <dd>{rev ?? "Nespecificată"}</dd>
                </div>
                {set.status && (
                  <div>
                    <dt>Pregătire</dt>
                    <dd>{statusLabel(set.status)}</dd>
                  </div>
                )}
                <div>
                  <dt>Modificări</dt>
                  <dd>
                    {Array.isArray(set.ops) ? set.ops.length : "Nespecificat"}
                  </dd>
                </div>
              </dl>
              <p className="note human-review">
                Analiza automată arată unde să te uiți. Nu înlocuiește evaluarea
                juridică și nici decizia Parlamentului.
              </p>
            </div>
          </section>
        </aside>
      </div>
    </>
  );
}

function Details({ view, id, arg, token }) {
  return (
    <div className="wrap page">
      <Load path={(view === "bill" ? "/bills/" : "/change-sets/") + encode(id)}>
        {(record) => {
          const latest = record.change_set || record;
          const rev = Number(arg) || latest.revision;
          const render = (set) => {
            const renderDetails = (reviews, reviewError, retryReviews) => (
              <DetailContent
                record={record}
                latest={latest}
                set={set}
                view={view}
                id={id}
                rev={rev}
                reviews={reviews}
                reviewError={reviewError}
                retryReviews={retryReviews}
                token={token}
              />
            );
            return latest.id && latest.revision ? (
              <Load
                path={"/change-sets/" + encode(latest.id) + "/reviews"}
                fallback={(error, retry) => renderDetails([], error, retry)}
              >
                {(data, retry) => renderDetails(list(data), null, retry)}
              </Load>
            ) : (
              renderDetails([])
            );
          };
          return rev === latest.revision || !latest.id ? (
            render(latest)
          ) : (
            <Load
              path={"/change-sets/" + encode(latest.id) + "?revision=" + rev}
            >
              {render}
            </Load>
          );
        }}
      </Load>
    </div>
  );
}

function restoreDraft(key) {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) || "null");
    return value &&
      Array.isArray(value.edits) &&
      typeof value.title === "string"
      ? value
      : null;
  } catch {
    return null;
  }
}
const blank = () => ({ action: "edit", target: "", text: "" });
const provisionPattern = String.raw`md/[a-z0-9\-]+/[a-z0-9\/\-]+`;

// Puts the text in force into the proposed text: on demand, or once by itself for the provision the
// editor was opened from, so a member edits the law's wording instead of typing it again.
function UseCurrentText({ text, autofill, onUse }) {
  useEffect(() => {
    if (autofill && text) onUse(text);
    // Only when this text first arrives, not on every render.
  }, [text]);
  return (
    <button
      type="button"
      className="btn use-current"
      onClick={() => onUse(text)}
    >
      Folosește textul în vigoare
    </button>
  );
}

function CurrentText({ target: typed, date, autofill = false, onUse }) {
  // Waits for typing to pause before asking for the text in force.
  const [target, setTarget] = useState(typed);
  useEffect(() => {
    const timer = setTimeout(() => setTarget(typed), 400);
    return () => clearTimeout(timer);
  }, [typed]);
  if (!new RegExp("^(?:" + provisionPattern + ")$", "v").test(target) || !date)
    return null;
  return (
    <Load
      optional
      path={provisionPath(target) + "?as_of=" + date}
      fallback={() => (
        <p className="curtxt mute">Dispoziția nu există la această dată.</p>
      )}
    >
      {(v) => (
        <div className="curtxt">
          <span className="fl">Textul în vigoare</span>
          {v.text === "" ? "Abrogat." : v.text || "Text indisponibil."}
          {onUse && v.text && (
            <UseCurrentText text={v.text} autofill={autofill} onUse={onUse} />
          )}
        </div>
      )}
    </Load>
  );
}

function Editor({ id, arg, view, source, token }) {
  const revise = view === "revise";
  const key = "draft:" + view + ":" + id + ":" + (source?.revision || arg);
  const [draft, setDraft] = useState(
    () =>
      restoreDraft(key) || {
        title: source?.title || "",
        purpose: source?.purpose || "",
        base_date: source?.base_date || arg || today(),
        from_bill: view === "copy" ? id : source?.origin?.from_bill || null,
        edits: source?.ops?.length
          ? source.ops.map((op) => ({
              action: op.op === "replace" ? "edit" : op.op,
              target: op.target,
              text: op.text || "",
              position:
                op.position?.before != null
                  ? { before: op.position.before }
                  : op.position?.after != null
                    ? { after: op.position.after }
                    : undefined,
            }))
          : [{ ...blank(), target: id && view === "edit" ? id : "" }],
      },
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [fileName, setFileName] = useState("");
  const [fileError, setFileError] = useState("");
  const [reading, setReading] = useState(false);
  async function importText(event) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    setFileError("");
    setReading(true);
    try {
      if (!file.name.toLowerCase().endsWith(".txt") || file.size > 256 * 1024)
        throw new Error("Alegeți un fișier .txt de cel mult 256 KB.");
      const text = new TextDecoder("utf-8", { fatal: true })
        .decode(await file.arrayBuffer())
        .trim();
      if (!text || text.includes("\0"))
        throw new Error("Fișierul nu conține text utilizabil.");
      const firstEdit = draft.edits[0];
      const emptyDraft =
        draft.edits.length === 1 &&
        firstEdit.action === "edit" &&
        !firstEdit.text;
      update({
        edits: emptyDraft
          ? [{ ...firstEdit, text }]
          : [...draft.edits, { ...blank(), text }],
      });
      setFileName(file.name);
    } catch (error) {
      setFileError(
        error instanceof TypeError
          ? "Fișierul trebuie să conțină text UTF-8."
          : error.message,
      );
    } finally {
      setReading(false);
    }
  }
  function update(patch) {
    const next = { ...draft, ...patch };
    try {
      sessionStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* Editing continues in memory. */
    }
    setDraft(next);
  }
  const head = (
    <PageHead
      crumb={
        <>
          <a href="#proposals">Propuneri publice</a> /{" "}
          {revise ? "Revizie nouă" : "Propunere nouă"}
        </>
      }
      title={revise ? "Revizie nouă" : "Propunere nouă"}
      lead="Scrii modificarea direct peste textul în vigoare. La publicare, propunerea primește o analiză automată, iar textul și autorul devin publice."
    />
  );
  if (
    source?.unparsed?.length ||
    source?.ops?.some((op) => !["replace", "insert", "repeal"].includes(op.op))
  )
    return (
      <div className="wrap page">
        {head}
        <div className="banner warn">
          <TriangleAlert size={18} aria-hidden="true" />
          <div>
            <b>
              Proiectul conține instrucțiuni care necesită transcriere manuală.
            </b>
            <a href="#edit">Deschide editorul gol</a>
          </div>
        </div>
      </div>
    );
  async function publish(e) {
    e.preventDefault();
    const edits = draft.edits.map(({ action, target, text, position }) => ({
      action,
      target,
      ...(action !== "repeal" ? { text } : {}),
      ...(action === "insert" ? { position } : {}),
    }));
    if (
      !draft.title.trim() ||
      edits.some((x) => x.action !== "repeal" && !x.text.trim())
    )
      return setError(new Error("Completați titlul și textele."));
    setBusy(true);
    try {
      const result = await api.submit(
        revise ? id : null,
        { ...draft, edits },
        token,
      );
      try {
        sessionStorage.removeItem(key);
      } catch {
        /* Draft was published. */
      }
      location.hash = link(
        "proposal",
        revise ? id : result.id,
        result.revision,
      );
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }
  return (
    <div className="wrap page">
      {head}
      <form onSubmit={publish} className="editor">
        <fieldset disabled={busy || reading}>
          <div className="two">
            <div className="stack">
              <section className="box">
                <header>
                  <b>1. Descrierea</b>
                </header>
                <div className="in">
                  <label className="fl" htmlFor="draft-title">
                    Titlu
                  </label>
                  <input
                    id="draft-title"
                    className="inp"
                    required
                    autoComplete="off"
                    value={draft.title}
                    onChange={(e) => update({ title: e.target.value })}
                  />
                  <label className="fl" htmlFor="draft-purpose">
                    Ce face și de ce (opțional)
                  </label>
                  <textarea
                    id="draft-purpose"
                    value={draft.purpose}
                    onChange={(e) => update({ purpose: e.target.value })}
                  />
                  <label className="fl" htmlFor="draft-date">
                    Textul în vigoare la data
                  </label>
                  <input
                    id="draft-date"
                    className="inp date-inp"
                    type="date"
                    required
                    value={draft.base_date}
                    onChange={(e) => update({ base_date: e.target.value })}
                  />
                </div>
              </section>
              <section className="box">
                <header>
                  <b>2. Modificările</b>
                  <span className="mute small">
                    {plural(draft.edits.length, "modificare", "modificări")}
                  </span>
                </header>
                <div className="in">
                  <p className="small mute intro">
                    O propunere poate modifica, adăuga sau abroga mai multe
                    alineate, din una sau mai multe legi. Toate trec împreună
                    prin analiză.
                  </p>
                  {!revise && !source && (
                    <div className="draft-import">
                      <label>
                        <span className="fl">
                          Importă textul unei modificări
                        </span>
                        <input
                          type="file"
                          accept=".txt,text/plain"
                          onChange={importText}
                        />
                      </label>
                      <p className="small mute">
                        Fișier .txt în format UTF-8. După import, indică
                        dispoziția vizată și verifică textul.
                      </p>
                      {fileName && (
                        <p role="status" className="small ok-text">
                          Text importat din {fileName}.
                        </p>
                      )}
                      {fileError && (
                        <p role="alert" className="small bad-text">
                          {fileError}
                        </p>
                      )}
                    </div>
                  )}
                  {draft.edits.map((edit, i) => {
                    const change = (patch) =>
                      update({
                        edits: draft.edits.map((item, j) =>
                          i === j ? { ...item, ...patch } : item,
                        ),
                      });
                    const side =
                      edit.position?.before != null ? "before" : "after";
                    return (
                      <section key={i} className="chg">
                        <div className="chg-h">
                          <b>Modificarea {i + 1}</b>
                          {draft.edits.length > 1 && (
                            <button
                              type="button"
                              className="lnk warn-text"
                              aria-label={"Elimină modificarea " + (i + 1)}
                              onClick={() =>
                                update({
                                  edits: draft.edits.filter((_, j) => j !== i),
                                })
                              }
                            >
                              <Trash2 size={16} aria-hidden="true" />
                              Elimină
                            </button>
                          )}
                        </div>
                        <div className="row">
                          <label>
                            <span className="fl">Acțiune</span>
                            <Dropdown
                              className="inp"
                              value={edit.action}
                              onChange={(e) =>
                                change({ action: e.target.value })
                              }
                            >
                              <option value="edit">Modificare</option>
                              <option value="insert">Adăugare</option>
                              <option value="repeal">Abrogare</option>
                            </Dropdown>
                          </label>
                          <label className="grow">
                            <span className="fl">
                              {edit.action === "insert"
                                ? "ID-ul noii dispoziții"
                                : "ID dispoziție"}
                            </span>
                            <input
                              className="inp mono"
                              required
                              pattern={provisionPattern}
                              placeholder="md/cp/art-326/alin-1"
                              value={edit.target}
                              onChange={(e) =>
                                change({ target: e.target.value })
                              }
                            />
                          </label>
                        </div>
                        {edit.target && (
                          <p className="small mute target-label">
                            {provisionLabel(edit.target)}
                          </p>
                        )}
                        {edit.action === "insert" && (
                          <div className="row">
                            <label>
                              <span className="fl">Poziție</span>
                              <Dropdown
                                className="inp"
                                aria-label="Poziție"
                                value={side}
                                onChange={(e) =>
                                  change({
                                    position: {
                                      [e.target.value]:
                                        edit.position?.[side] || "",
                                    },
                                  })
                                }
                              >
                                <option value="after">După</option>
                                <option value="before">Înainte de</option>
                              </Dropdown>
                            </label>
                            <label className="grow">
                              <span className="fl">
                                Dispoziție de referință
                              </span>
                              <input
                                className="inp mono"
                                required
                                pattern={provisionPattern}
                                value={edit.position?.[side] || ""}
                                onChange={(e) =>
                                  change({
                                    position: { [side]: e.target.value },
                                  })
                                }
                              />
                            </label>
                          </div>
                        )}
                        {edit.action !== "insert" && API_ORIGIN && (
                          <CurrentText
                            target={edit.target}
                            date={draft.base_date}
                            autofill={
                              edit.action === "edit" &&
                              view === "edit" &&
                              edit.target === id &&
                              !edit.text
                            }
                            onUse={
                              edit.action === "edit"
                                ? (text) => change({ text })
                                : undefined
                            }
                          />
                        )}
                        {edit.action !== "repeal" && (
                          <label>
                            <span className="fl">Text propus</span>
                            <textarea
                              required
                              value={edit.text}
                              onChange={(e) => change({ text: e.target.value })}
                            />
                          </label>
                        )}
                      </section>
                    );
                  })}
                  <button
                    type="button"
                    className="btn add-edit"
                    onClick={() => update({ edits: [...draft.edits, blank()] })}
                  >
                    <Plus size={18} aria-hidden="true" />
                    Adaugă modificare
                  </button>
                </div>
              </section>
            </div>
            <aside className="side">
              <section className="box">
                <header>
                  <b>Publicare</b>
                </header>
                <div className="in">
                  <ul className="cond next">
                    <li>
                      <Clock size={18} aria-hidden="true" />
                      <div>
                        Proiectul rămâne în această filă până la publicare.
                      </div>
                    </li>
                    <li>
                      <RefreshCw size={18} aria-hidden="true" />
                      <div>La publicare rulează analiza automată.</div>
                    </li>
                    <li>
                      <Info size={18} aria-hidden="true" />
                      <div>După publicare, textul și autorul sunt publice.</div>
                    </li>
                  </ul>
                  {!API_ORIGIN ? (
                    <p className="banner mu">
                      Publicarea este indisponibilă în modul static.
                    </p>
                  ) : (
                    !token && (
                      <a
                        className="btn token-link"
                        href={link("login", location.hash)}
                      >
                        <KeyRound size={16} aria-hidden="true" />
                        Introduceți tokenul pentru publicare
                      </a>
                    )
                  )}
                  {error && (
                    <div role="alert" className="banner bad errors">
                      <TriangleAlert size={18} aria-hidden="true" />
                      <div>
                        <b>{error.message}</b>
                        {error.validation?.length > 0 && (
                          <ul>
                            {error.validation.map((message, index) => (
                              <li key={index}>{message}</li>
                            ))}
                          </ul>
                        )}
                        {error.rejections?.length > 0 && (
                          <ul>
                            {error.rejections.map((rejection, index) => (
                              <li key={index}>
                                <strong>
                                  {provisionLabel(rejection.target)}
                                </strong>
                                <p>
                                  {[rejection.kind, rejection.reason]
                                    .filter(Boolean)
                                    .join(" · ")}
                                </p>
                                {rejection.current_version && (
                                  <p>
                                    Versiunea actuală:{" "}
                                    {rejection.current_version}
                                  </p>
                                )}
                                {rejection.current_text && (
                                  <blockquote>
                                    {rejection.current_text}
                                  </blockquote>
                                )}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  )}
                  <button
                    className="btn pri primary wide"
                    disabled={!API_ORIGIN || !token || busy}
                  >
                    {busy ? "Se trimite…" : "Publică și solicită analiza"}
                  </button>
                </div>
              </section>
            </aside>
          </div>
        </fieldset>
      </form>
    </div>
  );
}

function CommandSearch() {
  const dialog = useRef(null);
  const trigger = useRef(null);
  const term = useRef(null);
  function open() {
    if (!dialog.current.open) dialog.current.showModal();
    term.current.focus();
  }
  useEffect(() => {
    function onKey(event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        open();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <>
      <button
        type="button"
        ref={trigger}
        className="icon-btn command-trigger"
        aria-label="Căutare globală"
        title="Căutare · Ctrl/⌘ K"
        onClick={open}
      >
        <Search size={18} aria-hidden="true" />
      </button>
      {createPortal(
        <dialog
          className="command-dialog"
          ref={dialog}
          aria-labelledby="command-title"
          onClose={() => trigger.current.focus()}
        >
          <div className="command-heading">
            <h2 id="command-title">Căutare</h2>
            <button
              type="button"
              className="lnk"
              onClick={() => dialog.current.close()}
            >
              Închide
            </button>
          </div>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const query = term.current.value.trim();
              if (!query) return;
              const scope = event.currentTarget.elements.scope.value;
              location.hash =
                scope === "search"
                  ? link("search", query)
                  : "#bills?q=" + encode(query);
              dialog.current.close();
            }}
          >
            <label>
              <span className="fl">Termen sau număr</span>
              <input className="inp" ref={term} type="search" required />
            </label>
            <label>
              <span className="fl">Unde cauți</span>
              <Dropdown className="inp" name="scope">
                <option value="search">Textul legilor</option>
                <option value="bills">
                  Proiecte parlamentare · prima pagină
                </option>
              </Dropdown>
            </label>
            <button className="btn pri primary">Caută</button>
          </form>
        </dialog>,
        document.body,
      )}
    </>
  );
}

function SystemStatus() {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="system-status"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        <span
          className={
            "status-dot " + (DEMO ? "demo" : API_ORIGIN ? "live" : "static")
          }
          aria-hidden="true"
        />
        Sistem
      </summary>
      <div className="system-panel">
        <strong>Disponibilitatea sistemului</strong>
        {DEMO ? (
          <p>Mod demonstrativ · date de exemplu.</p>
        ) : !API_ORIGIN ? (
          <p>Export static · API neconfigurat.</p>
        ) : (
          open && (
            <Load
              path="/health"
              fallback={() => <p role="status">API indisponibil.</p>}
            >
              {(health) => (
                <dl>
                  {[
                    ["API", health.status],
                    ["Bază de date", health.db],
                    ["Serviciu model", health.model_endpoint],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>
                        {typeof value === "boolean"
                          ? value
                            ? "Disponibil"
                            : "Indisponibil"
                          : typeof value === "string" &&
                              /^[a-z_ -]+$/i.test(value)
                            ? value
                            : "Neraportat"}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
            </Load>
          )
        )}
      </div>
    </details>
  );
}

function Login({ id, setToken }) {
  return (
    <div className="wrap page narrow">
      <PageHead
        title="Acces membri"
        lead="Membrii pot depune propuneri, revizii și pot solicita analize. Accesul se face cu tokenul personal primit de la administrator."
      />
      <form
        className="box"
        onSubmit={(e) => {
          e.preventDefault();
          setToken(e.target.elements.token.value.trim());
          location.hash = /^#(?:edit|copy|revise|bill|proposal)(?:\/|$)/.test(
            id,
          )
            ? id
            : "#proposals";
        }}
      >
        <div className="in">
          {API_ORIGIN ? (
            <>
              <label className="fl" htmlFor="token">
                Token personal
              </label>
              <input
                id="token"
                className="inp"
                name="token"
                required
                type="password"
                autoComplete="off"
              />
              <p className="small mute">
                Tokenul se verifică la publicare și se păstrează doar în memoria
                paginii. La închiderea filei se pierde.
              </p>
              <button className="btn pri primary">Continuă</button>
            </>
          ) : (
            <p>Conectarea necesită un API activ.</p>
          )}
        </div>
      </form>
    </div>
  );
}

function App() {
  const [hash, setHash] = useState(location.hash);
  const [token, setToken] = useState("");
  api = useMemo(
    () =>
      DEMO
        ? client("https://demo.invalid", "", async (url) => {
            const path = url.slice("https://demo.invalid/api/v1".length);
            return demoResponse(SAMPLE, path);
          })
        : client(API_ORIGIN, EXPORT_BASE),
    [],
  );
  useEffect(() => {
    const navigate = () => {
      setHash(location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  const registerQuery = hash.startsWith("#bills?") ? hash.slice(7) : "";
  let parts;
  try {
    parts = (registerQuery ? "bills" : hash.slice(1))
      .split("/")
      .map(decodeURIComponent);
  } catch {
    parts = [];
  }
  const [view = "bills", id = "", arg = ""] = parts;
  const route = { view, id, arg, token };
  function screen() {
    switch (view) {
      case "login":
        return <Login id={id} setToken={setToken} />;
      case "bill":
      case "proposal":
        return <Details {...route} />;
      case "law":
        return <Law {...route} />;
      case "review":
        return (
          <div className="wrap page">
            <PageHead
              crumb={<a href="#proposals">Propuneri publice</a>}
              title="Analiză legislativă"
            />
            <Review id={id} latest={arg} />
          </div>
        );
      case "search":
        return <SearchPage {...route} />;
      case "edit":
        return <Editor {...route} />;
      case "copy":
      case "revise":
        return (
          <Load
            path={(view === "copy" ? "/bills/" : "/change-sets/") + encode(id)}
          >
            {(r) => <Editor {...route} source={r.change_set || r} />}
          </Load>
        );
      default:
        return (
          <Register
            id={id}
            view={view === "proposals" ? view : "bills"}
            initialTerm={new URLSearchParams(registerQuery).get("q") || ""}
          />
        );
    }
  }
  const active = ["search", "law"].includes(view)
    ? "laws"
    : view === "login"
      ? ""
      : "proposals";
  return (
    <>
      <a
        className="skip-link"
        href="#main-content"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("main-content").focus();
        }}
      >
        Mergi la conținut
      </a>
      <header className="top">
        <div className="wrap">
          <div className="bar">
            <a
              className="brand"
              href="#bills"
              aria-label="OpenLex, pagina principală"
            >
              <Mark />
              OpenLex
            </a>
            <nav aria-label="Navigare principală">
              <a
                href="#bills"
                aria-current={active === "proposals" ? "page" : undefined}
              >
                Propuneri
              </a>
              <a
                href="#search"
                aria-current={active === "laws" ? "page" : undefined}
              >
                Legi
              </a>
            </nav>
            <div className="header-right">
              <CommandSearch />
              <SystemStatus />
              {token ? (
                <button
                  className="icon-btn member-link"
                  type="button"
                  aria-label="Ieșire"
                  title="Ieșire"
                  onClick={() => setToken("")}
                >
                  <LogOut size={18} aria-hidden="true" />
                </button>
              ) : (
                <a
                  className="icon-btn member-link"
                  href="#login"
                  aria-label="Acces membri"
                  title="Acces membri"
                >
                  <UserRound size={18} aria-hidden="true" />
                </a>
              )}
            </div>
          </div>
        </div>
      </header>
      <main id="main-content" tabIndex={-1} key={hash}>
        {DEMO && (
          <div className="wrap">
            <p className="demo-notice banner warn">
              <Info size={18} aria-hidden="true" />
              Exemple de test · Fără valoare juridică
            </p>
          </div>
        )}
        {screen()}
      </main>
      <footer className="site-foot">
        <div className="foot-border" aria-hidden="true" />
        <div className="wrap foot">
          <span className="foot-mark" aria-hidden="true" />
          <p>
            OpenLex verifică proiectele de lege față de textul în vigoare.
            Datele provin din registrele publice ale Parlamentului și din
            Monitorul Oficial. Nu este un site oficial.
          </p>
          <a href="https://github.com/m33ga/xmas-hackathon">Cod sursă</a>
        </div>
      </footer>
    </>
  );
}

createRoot(document.getElementById("root")).render(<App />);
