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
} from "lucide-react";
import { client, encode, list, provisionPath } from "./api.js";
import { Hero, Watermark, PhotoCredits, Tree } from "./editorial.jsx";
import { demoResponse } from "./demo.js";
import "./style.css";

const today = () =>
  new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Chisinau" });
const link = (view, id = "", arg = "") =>
  "#" + [view, encode(id), encode(arg)].join("/");
const labels = {
  bills: "Proiecte de lege",
  proposals: "Propuneri",
  search: "Căutare",
};
const status = {
  queued: "În așteptare",
  running: "În analiză",
  failed: "Analiză eșuată",
  done: "Analizat",
  reviewable: "Pregătit pentru analiză",
  not_reviewable: "Nu poate fi analizat automat",
};
const statusLabel = (value) => status[value] || value || "";
function Load({ path, children, optional = false, fallback }) {
  const [state, set] = useState({});
  const [retry, again] = useState(0);
  useEffect(() => {
    let active = true;
    set({});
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
  if (state.path !== path) return <p role="status">Se încarcă…</p>;
  if (state.error && fallback)
    return fallback(state.error, () => again((n) => n + 1));
  if (state.error)
    return optional ? (
      <small>{state.error.message}</small>
    ) : (
      <p role="alert">
        {state.error.message}{" "}
        <button onClick={() => again(retry + 1)}>Reîncearcă</button>
      </p>
    );
  if (state.data == null)
    return (
      <p role="alert">
        Date indisponibile.{" "}
        <button onClick={() => again(retry + 1)}>Reîncearcă</button>
      </p>
    );
  return (
    <>
      {!DEMO && state.source === "snapshot" && (
        <p className="source-note" role="status">
          Export static{state.exportedAt ? " · " + state.exportedAt : ""}
        </p>
      )}
      {children(state.data, () => again((n) => n + 1), {
        source: state.source,
        exportedAt: state.exportedAt,
      })}
    </>
  );
}
let api;
function Cite({ value, date }) {
  if (typeof value !== "string" || !value.trim()) return null;
  const [id, version] = value.split("@");
  if (!version && !date)
    return (
      <span
        className="citation-unavailable"
        title="Data versiunii nu este disponibilă"
      >
        {value}
      </span>
    );
  return (
    <a className="cite" href={link("law", id, version || date)}>
      {value}
      <ArrowUpRight size={14} />
    </a>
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
  const formatDate = (value) =>
    /^\d{4}-\d{2}-\d{2}$/.test(value || "")
      ? new Date(value + "T12:00:00").toLocaleDateString("ro-MD", {
          day: "numeric",
          month: "short",
          year: "numeric",
        })
      : value || null;
  return (
    <>
      <Hero />
      <div className="content-shell register-shell">
        <Watermark />
        <div className="register-context">
          <div className="register-switch" aria-label="Tipul dosarelor">
            <a href="#bills" aria-current={bills ? "page" : undefined}>
              Proiecte parlamentare
            </a>
            <a href="#proposals" aria-current={!bills ? "page" : undefined}>
              Propuneri publice
            </a>
          </div>
          {!bills && (
            <a className="primary" href="#edit">
              <Plus size={16} /> Propunere nouă
            </a>
          )}
        </div>
        <Load path={"/" + view + "?page=" + page}>
          {(data) => {
            const items = list(data);
            const workflows = [
              ...new Set(items.map((item) => item.status).filter(Boolean)),
            ];
            const filters = [
              ["all", "Toate", items.length],
              ["reviewed", "Cu solicitări", items.filter(hasReview).length],
              [
                "unreviewed",
                "Fără solicitări",
                items.filter((item) => !hasReview(item)).length,
              ],
            ];
            const rows = items.filter(
              (item) =>
                (!workflow || item.status === workflow) &&
                (filter === "all" ||
                  (filter === "reviewed"
                    ? hasReview(item)
                    : !hasReview(item))) &&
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
            return (
              <>
                <div className="register-toolbar">
                  <div className="register-filters" aria-label="Filtru analiză">
                    {filters.map(([key, label, count]) => (
                      <button
                        key={key}
                        type="button"
                        aria-pressed={filter === key}
                        onClick={() => setFilter(key)}
                      >
                        {label} <span>{count}</span>
                      </button>
                    ))}
                  </div>
                  <div className="register-tools">
                    <label className="filter">
                      <Search size={17} />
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
                      <select
                        value={sort}
                        onChange={(e) => setSort(e.target.value)}
                      >
                        <option value="source">Ordinea registrului</option>
                        <option value="title">Titlu A-Z</option>
                        <option value="risk">Risc descrescător</option>
                      </select>
                    </label>
                    {workflows.length > 0 && (
                      <label className="sort-label">
                        <span className="sr-only">Stadiu</span>
                        <select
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
                        </select>
                      </label>
                    )}
                  </div>
                </div>
                <section
                  className="register"
                  aria-label={
                    bills ? "Proiecte parlamentare" : "Propuneri publice"
                  }
                >
                  <p className="results-count" role="status">
                    {rows.length} {rows.length === 1 ? "rezultat" : "rezultate"}{" "}
                    · Pagina {page}
                  </p>
                  {rows.length > 0 && (
                    <div className="register-columns" aria-hidden="true">
                      <span>Nr. / Rev.</span>
                      <span>Proiect</span>
                      <span>Analiză</span>
                      <span>Stadiu</span>
                    </div>
                  )}
                  {rows.map((item) => {
                    const review = item.review;
                    const count = review?.findings_count ?? review?.findings;
                    const risk = review?.risk_score;
                    return (
                      <a
                        className="entry register-entry"
                        key={item.id}
                        href={link(bills ? "bill" : "proposal", item.id)}
                      >
                        <span className="entry-number">
                          {bills && item.registration_number != null
                            ? "Nr. " + item.registration_number
                            : item.revision != null
                              ? "Rev. " + item.revision
                              : ""}
                        </span>
                        <div className="entry-main">
                          <h2>{item.title || "Titlu indisponibil"}</h2>
                          <small>
                            {[
                              bills
                                ? formatDate(item.registered_on)
                                : item.author?.name ||
                                  (item.author?.id
                                    ? "ID autor: " + item.author.id
                                    : ""),
                              item.responsible_committee,
                            ]
                              .filter(Boolean)
                              .join(" · ") || "Detalii în dosar"}
                          </small>
                        </div>
                        <span
                          className={"tag " + (risk != null ? "risk-tag" : "")}
                        >
                          {risk != null
                            ? "Risc " + risk + "/100"
                            : review?.status
                              ? statusLabel(review.status)
                              : hasReview(item)
                                ? "Analize în dosar"
                                : "Fără analiză"}
                          {Number.isInteger(count) && (
                            <small>
                              {" "}
                              · {count}{" "}
                              {count === 1 ? "constatare" : "constatări"}
                            </small>
                          )}
                        </span>
                        <span className="entry-status">
                          {statusLabel(item.status) || "Nespecificat"}
                        </span>
                        <ChevronRight size={19} className="entry-arrow" />
                      </a>
                    );
                  })}
                  {!rows.length && (
                    <div className="empty-state">
                      <h2>Niciun rezultat</h2>
                      <p>
                        {items.length
                          ? "Încearcă alt termen sau filtru."
                          : "Registrul nu conține înregistrări pe această pagină."}
                      </p>
                      {items.length > 0 && (
                        <button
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
                <div className="row pagination">
                  {page > 1 && (
                    <a href={link(view, page - 1)}>← Pagina precedentă</a>
                  )}
                  {data.page * data.page_size < data.total && (
                    <a href={link(view, page + 1)}>Pagina următoare →</a>
                  )}
                </div>
              </>
            );
          }}
        </Load>
        <PhotoCredits />
      </div>
    </>
  );
}
function SearchPage({ id, arg }) {
  const [date, mode] = (arg || today() + "|text").split("|");
  return (
    <>
      <Hero laws />
      <div className="content-shell search-shell">
        <Watermark />
        <form
          className="row"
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
            Cuvinte sau articol
            <input required name="term" defaultValue={id} />
          </label>
          <label>
            În vigoare la
            <input name="date" type="date" required defaultValue={date} />
          </label>
          <label>
            Mod
            <select name="mode" defaultValue={mode}>
              <option value="text">Text</option>
              <option value="semantic" disabled={!API_ORIGIN}>
                Semantic
              </option>
            </select>
          </label>
          <button className="primary">
            <Search />
            Caută
          </button>
        </form>
        {id && (
          <Load
            path={
              "/search?q=" + encode(id) + "&mode=" + mode + "&as_of=" + date
            }
          >
            {(data) =>
              list(data).length ? (
                list(data).map((hit) => (
                  <section key={hit.version || hit.id}>
                    <Cite value={hit.version || hit.id} date={date} />
                    {hit.heading && <h2>{hit.heading}</h2>}
                    <p>{hit.snippet}</p>
                  </section>
                ))
              ) : (
                <p>Niciun articol găsit.</p>
              )
            }
          </Load>
        )}
        <PhotoCredits />
      </div>
    </>
  );
}
function Law({ id, arg }) {
  const [largeText, setLargeText] = useState(false);
  const path = provisionPath(id),
    date = arg || today();
  return (
    <>
      <a className="back-link" href="#search">
        ← Registrul legilor
      </a>
      <div className="law-date">
        <label>
          În vigoare la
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
          aria-pressed={largeText}
          onClick={() => setLargeText(!largeText)}
        >
          Text mărit
        </button>
      </div>
      <Load path={path + "?as_of=" + date}>
        {(v) => (
          <>
            <div className="detail-heading">
              <div className="detail-kicker">Registrul legislației</div>
              <h1>{v.heading || id}</h1>
              <div className="detail-meta">
                <span>{v.act || "Act nespecificat"}</span>
                <span>{v.version || id}</span>
              </div>
            </div>
            <section
              className={largeText ? "law-text law-text-large" : "law-text"}
            >
              <small>
                {v.valid_from
                  ? "Din " + v.valid_from
                  : "Data versiunii nespecificată"}
                {v.valid_to ? " · Până la " + v.valid_to : ""}
                {v.amended_by ? " · Modificat prin " + v.amended_by : ""}
              </small>
              <p>
                {v.text === ""
                  ? "Abrogat"
                  : typeof v.text === "string"
                    ? v.text
                    : "Text indisponibil."}
              </p>
              {v.truncated && (
                <p className="source-note">
                  Textul afișat este trunchiat de sursă.
                </p>
              )}
              {Array.isArray(v.children) && v.children.length > 0 && (
                <div>
                  <h2>Subdiviziuni</h2>
                  {v.children.map((c) => (
                    <Cite key={c} value={c} date={date} />
                  ))}
                </div>
              )}
              <a className="primary" href={link("edit", id, date)}>
                Propune o modificare
              </a>
            </section>
          </>
        )}
      </Load>
      <h2>Istoricul versiunilor</h2>
      <Load path={path + "/history"}>
        {(data) => <VersionHistory versions={list(data)} id={id} date={date} />}
      </Load>
    </>
  );
}
function VersionHistory({ versions, id, date }) {
  const dated = versions
    .filter((version) => version.valid_from)
    .sort((a, b) => a.valid_from.localeCompare(b.valid_from));
  const active = dated.findLastIndex(
    (version) =>
      version.valid_from <= date &&
      (!version.valid_to || date < version.valid_to),
  );
  const [preview, setPreview] = useState(Math.max(0, active));
  if (!dated.length) return <p>Istoricul nu este disponibil.</p>;
  const selected = dated[preview] || dated[0];
  return (
    <div className="version-history">
      {dated.length > 1 && (
        <div className="version-picker">
          <label>
            Navighează între versiuni
            <input
              type="range"
              min={0}
              max={dated.length - 1}
              value={preview}
              aria-valuetext={selected.valid_from}
              onChange={(event) => setPreview(Number(event.target.value))}
            />
          </label>
          <a className="primary" href={link("law", id, selected.valid_from)}>
            Deschide versiunea din {selected.valid_from}
          </a>
        </div>
      )}
      {dated.map((version, index) => (
        <a
          className="entry"
          key={version.version || version.valid_from}
          aria-current={index === active ? "date" : undefined}
          href={link("law", id, version.valid_from)}
        >
          {version.valid_from} · {version.valid_to || "prezent"}{" "}
          {version.amended_by}
          <ChevronRight />
        </a>
      ))}
    </div>
  );
}
const severities = { high: "Ridicat", medium: "Mediu", low: "Scăzut" };
const findingSource = { check: "Regulă", model: "Model" };
const uniqueReferences = (values) => [
  ...new Set(
    values.filter((value) => typeof value === "string" && value.trim()),
  ),
];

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
              {record.heading && <h4>{record.heading}</h4>}
              {record.text ? (
                <blockquote>{record.text}</blockquote>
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
  const references = uniqueReferences([
    finding.target,
    ...(Array.isArray(finding.citations) ? finding.citations : []),
  ]);
  return (
    <div className="evidence">
      {references.map((value) => (
        <Cite value={value} date={baseDate} key={value} />
      ))}
      <details
        className="finding-evidence"
        onToggle={(event) => setOpen(event.currentTarget.open)}
      >
        <summary>
          Dovezi juridice{references.length > 0 && " · " + references.length}
        </summary>
        {open &&
          (references.length ? (
            references.map((value) => (
              <Evidence value={value} date={baseDate} key={value} />
            ))
          ) : (
            <p>Analiza nu a furnizat referințe.</p>
          ))}
      </details>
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
      <h2>Dispoziții afectate</h2>
      {!references.length ? (
        <p>Analiza nu a raportat dispoziții afectate.</p>
      ) : (
        <>
          <p>
            Modelul sau regulile au identificat aceste dispoziții, grupate după
            act.
          </p>
          <div className="impact-root">
            <Tree /> Revizia analizată
          </div>
          <ul
            className="impact-list impact-graph"
            aria-label="Dispoziții raportate, grupate după act"
          >
            {[...branches].map(([act, provisions]) => (
              <li key={act}>
                <details open={branches.size === 1}>
                  <summary>
                    {act} · {provisions.length}
                  </summary>
                  <ul>
                    {provisions.map((value) => (
                      <li key={value}>
                        <Cite value={value} date={baseDate} />
                        <button
                          type="button"
                          className="impact-evidence-button"
                          aria-pressed={selected === value}
                          aria-label={"Vezi dovada pentru " + value}
                          onClick={() =>
                            setSelected(selected === value ? "" : value)
                          }
                        >
                          Dovezi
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
              aria-label="Dovadă pentru dispoziția afectată"
            >
              <Evidence value={selected} date={baseDate} />
            </div>
          )}
        </>
      )}
    </section>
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
      <section className="detail-card">
        <Impact result={result} baseDate={baseDate} />
      </section>
    );
  return (
    <section className="detail-card review-card">
      <small>
        Analiză · Revizia {revision || "nespecificată"}
        {Number(latest) > Number(revision) && " · Revizie anterioară"}
        {r.superseded && " · Analiză înlocuită"}
      </small>
      <h2>
        {Array.isArray(result.findings)
          ? "Constatări juridice"
          : status[r.status] || "Analiză indisponibilă"}
      </h2>
      {Array.isArray(result.findings) && (
        <dl className="severity-overview">
          {Object.entries(severities).map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>
                {result.findings.filter((item) => item.severity === key).length}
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
            scăzută.
          </p>
        </details>
      )}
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
            ["Finalizat", result.finished_at],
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
      {baseDate ? (
        <p className="muted">Text de referință: {baseDate}</p>
      ) : (
        <p className="muted">
          Data textului de referință nu este disponibilă. Referințele fără
          versiune nu sunt legate de legislația curentă.
        </p>
      )}
      {["queued", "running"].includes(r.status) && (
        <button type="button" onClick={retry}>
          Actualizează
        </button>
      )}
      {Array.isArray(result.findings) &&
        result.findings.map((f, i) => (
          <article className="finding" key={i}>
            <div className="finding-meta">
              <strong className={f.severity}>
                {severities[f.severity] || "Severitate neraportată"}
              </strong>
              <span>{findingSource[f.source] || "Sursă nespecificată"}</span>
            </div>
            <h3>{f.title}</h3>
            <p>{f.explanation}</p>
            <FindingEvidence finding={f} baseDate={baseDate} />
          </article>
        ))}
      {result.findings?.length === 0 && <p>Nu au fost raportate constatări.</p>}
      {!Array.isArray(result.findings) &&
        !["queued", "running"].includes(r.status) && (
          <p>Constatările nu sunt disponibile.</p>
        )}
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
      <Impact result={result} baseDate={baseDate} />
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
function Changes({ set }) {
  const [stacked, setStacked] = useState(false);
  const operations = set.ops || [];
  return (
    <>
      <h2>Modificări</h2>
      {operations.length > 0 && (
        <div className="comparison-controls">
          <button
            type="button"
            aria-pressed={stacked}
            onClick={() => setStacked(!stacked)}
          >
            Compară pe verticală
          </button>
          {operations.length > 1 && (
            <label>
              Sari la modificare
              <select
                defaultValue=""
                onChange={(event) => {
                  const target = document.getElementById(
                    "change-" + event.target.value,
                  );
                  if (target) target.focus();
                  event.target.value = "";
                }}
              >
                <option value="">Alege dispoziția</option>
                {operations.map((op, i) => (
                  <option key={i} value={i}>
                    {i + 1}. {op.target}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}
      {operations.map((op, i) => (
        <section key={i} id={"change-" + i} tabIndex={-1}>
          {op.op === "insert" ? (
            <span className="new-unit">Dispoziție propusă · {op.target}</span>
          ) : (
            <Cite value={op.target} date={set.base_date} />
          )}
          <div className={stacked ? "columns comparison-stacked" : "columns"}>
            <div>
              <small>Text la {set.base_date}</small>
              {op.op === "insert" ? (
                <p>Unitate nouă</p>
              ) : (
                <Load
                  optional
                  path={provisionPath(op.target) + "?as_of=" + set.base_date}
                >
                  {(v) => (
                    <>
                      <p>
                        {v.text === ""
                          ? "Abrogat"
                          : v.text || "Text indisponibil."}
                      </p>
                      {v.truncated && (
                        <small>Fragment trunchiat de sursă.</small>
                      )}
                    </>
                  )}
                </Load>
              )}
            </div>
            <div>
              <small>
                {
                  {
                    repeal: "Abrogare",
                    insert: "Adăugare",
                    replace: "Text propus",
                    delete_words: "Fragment de eliminat",
                    append_words: "Fragment de adăugat",
                    substitute: "Fragmente de substituit",
                  }[op.op]
                }
              </small>
              <p>
                {op.find && <del>{op.find} </del>}
                {op.text || (op.op === "repeal" ? "Se abrogă." : "")}
              </p>
              {op.position && (
                <span>
                  {op.position.after ? "După " : "Înainte de "}
                  <Cite
                    value={op.position.after || op.position.before}
                    date={set.base_date}
                  />
                </span>
              )}
            </div>
          </div>
          {(op.source || op.confidence) && (
            <details className="op-source">
              <summary>Proveniența instrucțiunii</summary>
              {op.confidence && (
                <p className={op.confidence === "model" ? "medium" : "muted"}>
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
        </section>
      ))}
      {!set.ops?.length && <p>Nu există modificări structurate.</p>}
      {set.unparsed?.map((item, i) => (
        <p key={i}>
          Instrucțiune neinterpretată: {item.quote} ({item.reason})
        </p>
      ))}
    </>
  );
}
const detailTabs = [
  "Prezentare",
  "Modificări",
  "Verificări automate",
  "Impact legislativ",
];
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
  return (
    <>
      <div className="detail-heading">
        <div className="detail-kicker">
          {bill ? "Dosar parlamentar" : "Propunere publică"}
          {record.registration_number && " · Nr. " + record.registration_number}
        </div>
        <h1>{set.title || record.title || "Dosar legislativ"}</h1>
        <div className="detail-meta">
          {bill ? (
            <span>
              {statusLabel(record.status) || "Stadiu nepublicat"} ·{" "}
              {record.responsible_committee || "Comisie nespecificată"}
            </span>
          ) : (
            <span>
              {record.author?.name
                ? "Autor · " + record.author.name
                : record.author?.id || latest.origin?.author
                  ? "ID autor · " + (record.author?.id || latest.origin.author)
                  : "Autor nespecificat"}
            </span>
          )}
          {set.base_date && <span>Data de referință · {set.base_date}</span>}
        </div>
      </div>
      <div className="revision-bar">
        <div>
          <small>Dosarul legislativ</small>
          <strong>Revizia {rev ?? "indisponibilă"}</strong>
          {rev < latest.revision && (
            <span className="tag">Revizie anterioară</span>
          )}
        </div>
        <div className="revision-actions">
          {latest.revision > 0 && (
            <label>
              Revizie{" "}
              <select
                aria-label="Selectează revizia"
                value={rev}
                onChange={(e) =>
                  (location.hash = link(view, id, e.target.value))
                }
              >
                {Array.from({ length: latest.revision }, (_, i) => (
                  <option key={i} value={i + 1}>
                    {i + 1}
                  </option>
                ))}
              </select>
            </label>
          )}
          {rev === latest.revision && Array.isArray(latest.ops) && (
            <a className="primary" href={link(bill ? "copy" : "revise", id)}>
              {bill ? "Pornește de la proiect" : "Creează o revizie"}
            </a>
          )}
        </div>
      </div>
      <div
        className="detail-tabs"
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
          </button>
        ))}
      </div>
      <div className="detail-layout">
        <div
          id="detail-panel"
          role="tabpanel"
          aria-labelledby={"detail-tab-" + tab}
          tabIndex={0}
        >
          {tab === 0 && (
            <>
              <section className="detail-card">
                <h2>Obiectul propunerii</h2>
                <p>
                  {set.purpose ||
                    "Scopul nu este precizat în datele disponibile."}
                </p>
                {Array.isArray(set.ops) ? (
                  <p>
                    {set.ops.length}{" "}
                    {set.ops.length === 1
                      ? "modificare structurată"
                      : "modificări structurate"}
                    {set.unparsed?.length
                      ? " · " +
                        set.unparsed.length +
                        " instrucțiuni neinterpretate"
                      : ""}
                  </p>
                ) : (
                  <p>
                    Modificările sunt în curs de procesare sau indisponibile.
                  </p>
                )}
              </section>
              {bill && (
                <section className="detail-card">
                  <h2>Documente</h2>
                  {record.documents?.length ? (
                    record.documents.map((doc) => (
                      <article key={doc.id}>
                        <h3>{doc.title}</h3>
                        <p>
                          {doc.kind && doc.kind + " · "}
                          {doc.has_text
                            ? "Text înregistrat, neafișat în registru."
                            : "Text indisponibil."}
                        </p>
                      </article>
                    ))
                  ) : (
                    <p>Niciun document disponibil.</p>
                  )}
                </section>
              )}
              <section className="detail-card">
                <h2>Formularea amendamentului</h2>
                <button
                  type="button"
                  aria-expanded={show}
                  disabled={!set.id || !Array.isArray(set.ops)}
                  onClick={() => toggle(!show)}
                >
                  {show ? "Ascunde formularea" : "Formularea amendamentului"}
                </button>
                {show && (
                  <Load
                    path={
                      "/change-sets/" +
                      encode(set.id) +
                      "/render?revision=" +
                      rev
                    }
                  >
                    {(r) => (
                      <p>
                        {typeof r === "string"
                          ? r
                          : r.text || r.wording || "Formulare indisponibilă."}
                      </p>
                    )}
                  </Load>
                )}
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
              <h2>Analize ale reviziei {rev}</h2>
              {reviewError && (
                <div role="alert">
                  {reviewError.message}{" "}
                  <button type="button" onClick={retryReviews}>
                    Reîncearcă
                  </button>
                </div>
              )}
              {!reviewError && !current.length && (
                <section className="detail-card">
                  <p>Nicio analiză disponibilă pentru această revizie.</p>
                </section>
              )}
              {current.map((r) => (
                <a
                  key={r.review_id}
                  className="entry review-entry"
                  href={link("review", r.review_id, latest.revision)}
                >
                  <span>
                    Revizia {rev} · {status[r.status] || "Analiză disponibilă"}{" "}
                    <small>
                      {r.superseded
                        ? "Analiză înlocuită"
                        : "Deschide analiza separat"}
                    </small>
                  </span>
                  <ChevronRight />
                </a>
              ))}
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
                  {prior.map((r) => (
                    <a
                      className="entry review-entry"
                      key={r.review_id}
                      href={link("review", r.review_id, latest.revision)}
                    >
                      Analiză anterioară · Revizia {r.revision}
                      <ChevronRight />
                    </a>
                  ))}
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
              <section className="detail-card">
                <h2>Dispoziții afectate</h2>
                <p>
                  {reviewError?.message ||
                    "Impactul nu este disponibil până la efectuarea unei analize pentru această revizie."}
                </p>
              </section>
            ))}
        </div>
        <aside className="detail-summary" aria-label="Sinteza dosarului">
          <h2>Sinteză</h2>
          <dl>
            <div>
              <dt>Revizia consultată</dt>
              <dd>{rev ?? "Nespecificată"}</dd>
            </div>
            <div>
              <dt>Analiză</dt>
              <dd>
                {current.length
                  ? status[matchingReview?.status || selectedReview?.status] ||
                    "Disponibilă"
                  : "Indisponibilă"}
              </dd>
            </div>
            {set.status && (
              <div>
                <dt>Pregătire</dt>
                <dd>{statusLabel(set.status)}</dd>
              </div>
            )}
            <div>
              <dt>Scor de risc</dt>
              <dd>
                {currentRisk != null
                  ? currentRisk + "/100"
                  : current.length && !matchingReview
                    ? "Consultați analiza"
                    : "Neraportat"}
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
              <dt>Modificări</dt>
              <dd>
                {Array.isArray(set.ops) ? set.ops.length : "Nespecificat"}
              </dd>
            </div>
          </dl>
          <section className="human-review">
            <h3>Examinare umană</h3>
            <p className="muted">
              Analiza asistată nu înlocuiește evaluarea juridică sau decizia
              Parlamentului.
            </p>
          </section>
        </aside>
      </div>
    </>
  );
}
function Details({ view, id, arg }) {
  const bill = view === "bill";
  return (
    <>
      <a className="back-link" href={bill ? "#bills" : "#proposals"}>
        ← {bill ? labels.bills : labels.proposals}
      </a>
      <Load path={(bill ? "/bills/" : "/change-sets/") + encode(id)}>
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
              />
            );
            return latest.id && latest.revision ? (
              <Load
                path={"/change-sets/" + encode(latest.id) + "/reviews"}
                fallback={(error, retry) => renderDetails([], error, retry)}
              >
                {(data) => renderDetails(list(data))}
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
    </>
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
              position: op.position,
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
  if (
    source?.unparsed?.length ||
    source?.ops?.some((op) => !["replace", "insert", "repeal"].includes(op.op))
  )
    return (
      <p>
        Proiectul conține instrucțiuni care necesită transcriere manuală.{" "}
        <a href="#edit">Deschide editorul gol</a>
      </p>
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
    <>
      <h1>{revise ? "Revizie nouă" : "Propunere nouă"}</h1>
      <form onSubmit={publish}>
        <fieldset disabled={busy || reading}>
          <label>
            Titlu
            <input
              required
              value={draft.title}
              onChange={(e) => update({ title: e.target.value })}
            />
          </label>
          {!revise && !source && (
            <div className="draft-import">
              <label>
                Importă textul unei modificări
                <input
                  type="file"
                  accept=".txt,text/plain"
                  onChange={importText}
                />
              </label>
              <p>
                Fișier .txt în format UTF-8. După import, indică dispoziția
                vizată și verifică textul.
              </p>
              {fileName && <p role="status">Text importat din {fileName}.</p>}
              {fileError && <p role="alert">{fileError}</p>}
            </div>
          )}
          <label>
            Scop (opțional)
            <textarea
              value={draft.purpose}
              onChange={(e) => update({ purpose: e.target.value })}
            />
          </label>
          <label>
            Data de referință
            <input
              type="date"
              required
              value={draft.base_date}
              onChange={(e) => update({ base_date: e.target.value })}
            />
          </label>
          {draft.edits.map((edit, i) => {
            const change = (patch) =>
              update({
                edits: draft.edits.map((item, j) =>
                  i === j ? { ...item, ...patch } : item,
                ),
              });
            const side =
              edit.position?.before !== undefined ? "before" : "after";
            return (
              <section key={i}>
                <div className="row">
                  <label>
                    Acțiune
                    <select
                      value={edit.action}
                      onChange={(e) => change({ action: e.target.value })}
                    >
                      <option value="edit">Modificare</option>
                      <option value="insert">Adăugare</option>
                      <option value="repeal">Abrogare</option>
                    </select>
                  </label>
                  <label className="grow">
                    ID dispoziție
                    <input
                      required
                      pattern={String.raw`md/[a-z0-9\-]+/[a-z0-9\/\-]+`}
                      placeholder="md/cp/art-326/alin-1"
                      value={edit.target}
                      onChange={(e) => change({ target: e.target.value })}
                    />
                  </label>
                  {draft.edits.length > 1 && (
                    <button
                      type="button"
                      aria-label="Elimină modificarea"
                      onClick={() =>
                        update({ edits: draft.edits.filter((_, j) => j !== i) })
                      }
                    >
                      <Trash2 />
                    </button>
                  )}
                </div>
                {edit.action === "insert" && (
                  <div className="row">
                    <select
                      aria-label="Poziție"
                      value={side}
                      onChange={(e) =>
                        change({
                          position: {
                            [e.target.value]: edit.position?.[side] || "",
                          },
                        })
                      }
                    >
                      <option value="after">După</option>
                      <option value="before">Înainte de</option>
                    </select>
                    <label>
                      Dispoziție de referință
                      <input
                        required
                        pattern={String.raw`md/[a-z0-9\-]+/[a-z0-9\/\-]+`}
                        value={edit.position?.[side] || ""}
                        onChange={(e) =>
                          change({ position: { [side]: e.target.value } })
                        }
                      />
                    </label>
                  </div>
                )}
                {edit.action !== "repeal" && (
                  <label>
                    Text propus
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
            onClick={() => update({ edits: [...draft.edits, blank()] })}
          >
            <Plus />
            Adaugă modificare
          </button>
          <p>
            Proiectul rămâne în această filă până la publicare. După publicare,
            textul și autorul sunt publice.
          </p>
          {!API_ORIGIN ? (
            <p>Publicarea este indisponibilă în modul static.</p>
          ) : (
            !token && (
              <a href={link("login", location.hash)}>
                Introduceți tokenul pentru publicare
              </a>
            )
          )}
          {error && (
            <div role="alert">
              <p>{error.message}</p>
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
                      <strong>{rejection.target}</strong>
                      <p>
                        {[rejection.kind, rejection.reason]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                      {rejection.current_version && (
                        <p>Versiunea actuală: {rejection.current_version}</p>
                      )}
                      {rejection.current_text && (
                        <blockquote>{rejection.current_text}</blockquote>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <button className="primary" disabled={!API_ORIGIN || !token || busy}>
            {busy ? "Se trimite…" : "Publică și solicită analiza"}
          </button>
        </fieldset>
      </form>
    </>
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
        className="member-link command-trigger"
        aria-label="Căutare globală"
        title="Căutare · Ctrl/⌘ K"
        onClick={open}
      >
        <Search size={18} />
      </button>
      {createPortal(
        <dialog
          className="command-dialog"
          ref={dialog}
          aria-labelledby="command-title"
          onClose={() => trigger.current.focus()}
        >
          <div className="command-heading">
            <h2 id="command-title">Căutare globală</h2>
            <button type="button" onClick={() => dialog.current.close()}>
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
              Termen sau număr
              <input ref={term} type="search" required />
            </label>
            <label>
              Registru
              <select name="scope">
                <option value="search">Legislație</option>
                <option value="bills">
                  Proiecte parlamentare · prima pagină
                </option>
              </select>
            </label>
            <button className="primary">Caută</button>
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
      <summary>Sistem</summary>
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
        return (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setToken(e.target.elements.token.value.trim());
              location.hash = /^#(?:edit|copy|revise)(?:\/|$)/.test(id)
                ? id
                : "#proposals";
            }}
          >
            <h1>Acces membri</h1>
            {API_ORIGIN ? (
              <>
                <p>
                  Tokenul se verifică la publicare și se păstrează doar în
                  memoria paginii.
                </p>
                <label>
                  Token personal
                  <input
                    name="token"
                    required
                    type="password"
                    autoComplete="off"
                  />
                </label>
                <button className="primary">Continuă</button>
              </>
            ) : (
              <p>Conectarea necesită un API activ.</p>
            )}
          </form>
        );
      case "bill":
      case "proposal":
        return <Details {...route} />;
      case "law":
        return <Law {...route} />;
      case "review":
        return (
          <>
            <a href="#proposals">Propuneri</a>
            <h1>Analiză legislativă</h1>
            <Review id={id} latest={arg} />
          </>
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
  const active = ["search", "law"].includes(view) ? "laws" : "proposals";
  const fullBleed = ["", "bills", "proposals", "search"].includes(view);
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
      <header>
        <div className="bar">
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
          <a
            className="brand"
            href="#bills"
            aria-label="Coliziune, pagina principală"
          >
            <Tree />
            COLIZIUNE
          </a>
          <div className="header-right">
            <CommandSearch />
            <a className="header-create" href="#edit" aria-label="Proiect nou">
              <Plus size={16} />
              <span>Proiect nou</span>
            </a>
            <SystemStatus />
            {token ? (
              <button
                className="member-link"
                type="button"
                onClick={() => setToken("")}
              >
                Ieșire
              </button>
            ) : (
              <a
                className="member-link"
                href="#login"
                aria-label="Acces membri"
                title="Acces membri"
              >
                <UserRound size={18} />
              </a>
            )}
          </div>
        </div>
      </header>
      <main id="main-content" tabIndex={-1}>
        {DEMO && (
          <div className="demo-notice">
            Exemple de test · Fără valoare juridică
          </div>
        )}
        <div
          className={fullBleed ? "full-bleed" : "content-shell inner-screen"}
          key={hash}
        >
          {screen()}
        </div>
      </main>
    </>
  );
}

createRoot(document.getElementById("root")).render(<App />);
