import { createRoot } from "react-dom/client";
import { useState, useEffect, useMemo } from "react";
import {
  TreeDeciduous,
  ArrowUpRight,
  Search,
  UserRound,
  ChevronRight,
  Plus,
  Trash2,
  LibraryBig,
} from "lucide-react";
import { client, encode, list, provisionPath } from "./api.js";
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
};
function Load({ path, children, optional = false }) {
  const [state, set] = useState({});
  const [retry, again] = useState(0);
  useEffect(() => {
    let active = true;
    set({});
    api
      .read(path)
      .then((data) => {
        if (active) set({ data, path });
      })
      .catch((error) => {
        if (active) set({ error, path });
      });
    return () => {
      active = false;
    };
  }, [path, retry]);
  if (state.path !== path) return <p role="status">Se încarcă…</p>;
  if (state.error)
    return optional ? (
      <small>Indisponibil</small>
    ) : (
      <p role="alert">
        {state.error.message}{" "}
        <button onClick={() => again(retry + 1)}>Reîncearcă</button>
      </p>
    );
  return children(state.data);
}
let api;
function Cite({ value, date }) {
  const [id, version] = value.split("@");
  return (
    <a className="cite" href={link("law", id, version || date || today())}>
      {value}
      <ArrowUpRight size={14} />
    </a>
  );
}
function Register({ view, id }) {
  const bills = view === "bills",
    page = Number(id) || 1;
  const [term, set] = useState("");
  return (
    <>
      <div className="row">
        <h1>{labels[view]}</h1>
        {!bills && (
          <a className="primary" href="#edit">
            <Plus />
            Propunere nouă
          </a>
        )}
      </div>
      <label className="filter">
        <Search />
        <input
          type="search"
          placeholder="Filtrează pagina după titlu sau număr"
          aria-label="Filtrează pagina"
          value={term}
          onChange={(e) => set(e.target.value)}
        />
      </label>
      <Load path={"/" + view + "?page=" + page}>
        {(data) => {
          const rows = list(data).filter((item) =>
            [item.title, item.registration_number]
              .join(" ")
              .toLocaleLowerCase("ro")
              .includes(term.toLocaleLowerCase("ro")),
          );
          return (
            <>
              <section className="register">
                <div className="row">
                  <strong>
                    {bills ? "Dosar parlamentar" : "Propunere publică"}
                  </strong>
                  <small>{rows.length} rezultate</small>
                </div>
                {rows.map((item) => (
                  <a
                    className="entry"
                    key={item.id}
                    href={link(bills ? "bill" : "proposal", item.id)}
                  >
                    <span>
                      <small>
                        {bills
                          ? "Nr. " +
                            item.registration_number +
                            " · " +
                            item.registered_on
                          : (item.author_name ||
                              item.author ||
                              item.origin?.author) +
                            " · Revizia " +
                            item.revision}
                      </small>
                      <h2>{item.title}</h2>
                    </span>
                    <span className="tag">
                      {item.status ||
                        status[item.latest_review?.status] ||
                        "Publicată"}
                    </span>
                    <span>
                      {item.latest_review?.risk_score != null
                        ? "Risc " + item.latest_review.risk_score + "/100"
                        : ""}
                    </span>
                    <ChevronRight />
                  </a>
                ))}
                {!rows.length && <p>Niciun rezultat.</p>}
              </section>
              <div className="row">
                {page > 1 && (
                  <a href={link(view, page - 1)}>Pagina precedentă</a>
                )}
                {(data.has_next || data.next_page || data.pages > page) && (
                  <a href={link(view, page + 1)}>Pagina următoare</a>
                )}
              </div>
            </>
          );
        }}
      </Load>
    </>
  );
}
function SearchPage({ id, arg }) {
  const [date, mode] = (arg || today() + "|text").split("|");
  return (
    <>
      <h1>Caută în legislație</h1>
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
          path={"/search?q=" + encode(id) + "&mode=" + mode + "&as_of=" + date}
        >
          {(data) =>
            list(data).length ? (
              list(data).map((hit) => (
                <section key={hit.version || hit.id}>
                  <Cite value={hit.version || hit.id} date={date} />
                  <h2>{hit.heading}</h2>
                  <p>{hit.snippet}</p>
                </section>
              ))
            ) : (
              <p>Niciun articol găsit.</p>
            )
          }
        </Load>
      )}
    </>
  );
}
function Law({ id, arg }) {
  const path = provisionPath(id);
  const date = arg || today();
  return (
    <>
      <a href="#search">← Căutare</a>
      <h1>{id}</h1>
      <label>
        În vigoare la
        <input
          type="date"
          value={date}
          onChange={(e) => {
            if (e.target.value) location.hash = link("law", id, e.target.value);
          }}
        />
      </label>
      <section>
        <Load path={path + "?as_of=" + date}>
          {(v) => (
            <>
              <h2>{v.heading}</h2>
              <small>
                Din {v.valid_from} {v.amended_by}
              </small>
              <p>{v.text || "Abrogat"}</p>
              {v.children?.map((c) => (
                <Cite key={c} value={c} date={date} />
              ))}
              <a href={link("edit", id, date)}>Propune o modificare</a>
            </>
          )}
        </Load>
      </section>
      <h2>Istoricul versiunilor</h2>
      <Load path={path + "/history"}>
        {(versions) =>
          versions.map((v) => (
            <a
              className="entry"
              key={v.valid_from}
              href={link("law", id, v.valid_from)}
            >
              {v.valid_from} · {v.valid_to || "prezent"} {v.amended_by}
              <ChevronRight />
            </a>
          ))
        }
      </Load>
    </>
  );
}
function Review({ id, latest }) {
  return (
    <Load path={"/reviews/" + encode(id)}>
      {(r) => {
        const result = r.result || r;
        return (
          <section>
            <small>
              Analiză · Revizia {result.revision || r.revision}{" "}
              {Number(latest) > (result.revision || r.revision) &&
                "· Revizie anterioară"}
            </small>
            <h2>
              {result.risk_score != null
                ? "Risc " + result.risk_score + "/100"
                : status[r.status]}
            </h2>
            <p>
              {result.model} · {result.mode}
            </p>
            {["queued", "running"].includes(r.status) && (
              <button onClick={() => location.reload()}>Actualizează</button>
            )}
            {result.findings?.map((f, i) => (
              <article key={i}>
                <strong className={f.severity}>
                  {
                    { high: "Ridicat", medium: "Mediu", low: "Scăzut" }[
                      f.severity
                    ]
                  }
                </strong>{" "}
                · {f.source === "check" ? "Regulă" : "Model"}
                <h3>{f.title}</h3>
                <p>{f.explanation}</p>
                <Cite value={f.target} />
                {f.citations.map((c) => (
                  <Cite value={c} key={c} />
                ))}
              </article>
            ))}
            {result.findings?.length === 0 && (
              <p>Nu au fost raportate constatări.</p>
            )}
          </section>
        );
      }}
    </Load>
  );
}
function Changes({ set }) {
  return (
    <>
      <h2>Modificări</h2>
      {set.ops.map((op, i) => (
        <section key={i}>
          <Cite value={op.target} date={set.base_date} />
          <div className="columns">
            <div>
              <small>Text la {set.base_date}</small>
              {op.op === "insert" ? (
                <p>Unitate nouă</p>
              ) : (
                <Load
                  optional
                  path={provisionPath(op.target) + "?as_of=" + set.base_date}
                >
                  {(v) => <p>{v.text}</p>}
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
                    delete_words: "Se elimină",
                    append_words: "Se adaugă",
                    substitute: "Substituire",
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
        </section>
      ))}
      {!set.ops.length && <p>Nu există modificări structurate.</p>}
      {set.unparsed?.map((item, i) => (
        <p key={i}>
          Instrucțiune neinterpretată: {item.quote} ({item.reason})
        </p>
      ))}
    </>
  );
}
function Details({ view, id, arg }) {
  const [show, toggle] = useState(false);
  const bill = view === "bill";
  return (
    <>
      <a href={bill ? "#bills" : "#proposals"}>
        ← {bill ? labels.bills : labels.proposals}
      </a>
      <Load path={(bill ? "/bills/" : "/change-sets/") + encode(id)}>
        {(record) => {
          const latest = record.change_set || record;
          const rev = Number(arg) || latest.revision;
          function content(set) {
            const reviews =
              set.reviews ||
              latest.reviews ||
              record.reviews ||
              [set.latest_review || record.latest_review].filter(Boolean);
            const current = reviews.filter((r) => Number(r.revision) === rev);
            return (
              <>
                <div className="row">
                  <label>
                    Revizie
                    <select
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
                  {rev < latest.revision && <strong>Revizie anterioară</strong>}
                  {rev === latest.revision && (
                    <a href={link(bill ? "copy" : "revise", id)}>
                      {bill ? "Pornește de la proiect" : "Creează o revizie"}
                    </a>
                  )}
                </div>
                <p>{set.purpose}</p>
                <Changes set={set} />
                <h2>Analize</h2>
                {current.map((r) => (
                  <a
                    className="entry"
                    key={r.review_id || r.id}
                    href={link("review", r.review_id || r.id, latest.revision)}
                  >
                    Revizia {rev} · {status[r.status] || "Vezi analiza"}
                    <ChevronRight />
                  </a>
                ))}
                {!current.length && (
                  <p>Nicio analiză disponibilă pentru această revizie.</p>
                )}
                {reviews
                  .filter((r) => r.revision < rev)
                  .map((r) => (
                    <a
                      className="entry"
                      key={r.review_id || r.id}
                      href={link(
                        "review",
                        r.review_id || r.id,
                        latest.revision,
                      )}
                    >
                      Analiză anterioară · Revizia {r.revision}
                    </a>
                  ))}
                <button onClick={() => toggle(!show)}>
                  Formularea amendamentului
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
                      <section>
                        <p>{typeof r === "string" ? r : r.text || r.wording}</p>
                      </section>
                    )}
                  </Load>
                )}
              </>
            );
          }
          return (
            <>
              <h1>{record.title}</h1>
              {bill ? (
                <>
                  <p>
                    {record.status} ·{" "}
                    {record.responsible_committee || "Comisie nespecificată"}
                  </p>
                  {record.documents?.map((doc) => (
                    <article key={doc.id}>
                      {/^https?:\/\//.test(doc.url) ? (
                        <a href={doc.url}>{doc.title}</a>
                      ) : (
                        <details>
                          <summary>{doc.title}</summary>
                          {doc.text || "Document indisponibil"}
                        </details>
                      )}
                    </article>
                  ))}
                </>
              ) : (
                <p>Autor · {record.author_name || latest.origin?.author}</p>
              )}
              {!latest.ops ? (
                <p>În curs de procesare</p>
              ) : rev === latest.revision ? (
                content(latest)
              ) : (
                <Load
                  path={
                    "/change-sets/" + encode(latest.id) + "?revision=" + rev
                  }
                >
                  {content}
                </Load>
              )}
            </>
          );
        }}
      </Load>
    </>
  );
}
const blank = () => ({ action: "edit", target: "", text: "" });
function Editor({ id, arg, view, source, token }) {
  const revise = view === "revise";
  const key = "draft:" + view + ":" + id + ":" + (source?.revision || arg);
  const [draft, setDraft] = useState(
    () =>
      JSON.parse(sessionStorage.getItem(key) || "null") || {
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
  function update(patch) {
    const next = { ...draft, ...patch };
    sessionStorage.setItem(key, JSON.stringify(next));
    setDraft(next);
  }
  if (
    source?.unparsed?.length ||
    source?.ops.some((op) => !["replace", "insert", "repeal"].includes(op.op))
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
      return setError("Completați titlul și textele.");
    setBusy(true);
    try {
      const result = await api.submit(
        revise ? id : null,
        { ...draft, edits },
        token,
      );
      sessionStorage.removeItem(key);
      location.hash = link(
        "proposal",
        revise ? id : result.id,
        result.revision,
      );
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }
  return (
    <>
      <h1>{revise ? "Revizie nouă" : "Propunere nouă"}</h1>
      <form onSubmit={publish}>
        <fieldset disabled={busy}>
          <label>
            Titlu
            <input
              required
              value={draft.title}
              onChange={(e) => update({ title: e.target.value })}
            />
          </label>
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
                      pattern="md/[a-z0-9\-]+/[a-z0-9/\-]+"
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
            !token && <a href="#login">Introduceți tokenul pentru publicare</a>
          )}
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={!API_ORIGIN || !token || busy}>
            {busy ? "Se trimite…" : "Publică și solicită analiza"}
          </button>
        </fieldset>
      </form>
    </>
  );
}
function App() {
  const [hash, setHash] = useState(location.hash);
  const [token, setToken] = useState("");
  const [offline, setOffline] = useState("");
  api = useMemo(
    () =>
      client(
        API_ORIGIN,
        (date) => setOffline(date || "Export static"),
        DEMO ? async () => ({ ok: true, json: async () => SAMPLE }) : fetch,
      ),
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
  let parts;
  try {
    parts = hash.slice(1).split("/").map(decodeURIComponent);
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
              location.hash = "#proposals";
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
          <Register id={id} view={view === "proposals" ? view : "bills"} />
        );
    }
  }
  const active =
    {
      proposal: "proposals",
      edit: "proposals",
      revise: "proposals",
      law: "search",
      bill: "bills",
    }[view] ||
    view ||
    "bills";
  return (
    <>
      <header>
        <div className="bar">
          <a className="brand" href="#bills">
            <TreeDeciduous />
            Coliziune<span>.md</span>
          </a>
          <nav>
            {Object.entries(labels).map(([key, title]) => (
              <a
                key={key}
                aria-current={active === key ? "page" : undefined}
                href={"#" + key}
              >
                {title}
              </a>
            ))}
          </nav>
          {token ? (
            <button onClick={() => setToken("")}>Ieșire</button>
          ) : (
            <a href="#login">
              <UserRound />
              Acces membri
            </a>
          )}
        </div>
      </header>
      <main>
        <div className="row meta">
          <small>
            <LibraryBig /> Republica Moldova
          </small>
          <span role="status">
            {DEMO
              ? "Exemple de test · Fără valoare juridică"
              : offline
                ? "Export static · " + offline
                : API_ORIGIN
                  ? ""
                  : "Mod static"}
          </span>
        </div>
        <div key={hash}>{screen()}</div>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
