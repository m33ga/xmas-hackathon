export const encode = encodeURIComponent;
export const provisionPath = (id) =>
  "/provisions/" + id.split("/").map(encode).join("/");
export const list = (data) =>
  Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : [];
export function fromSnapshot(snapshot, path) {
  const url = new URL(path, "https://local.invalid");
  const routes = snapshot?.routes || {};
  if (url.pathname === "/search" && url.searchParams.get("mode") === "semantic")
    throw Error(
      "Căutarea semantică necesită un API activ. Alegeți căutarea Text pentru exportul static.",
    );
  if (Object.hasOwn(routes, path)) return routes[path];
  if (url.pathname === "/search") {
    const q = url.searchParams.get("q").toLocaleLowerCase("ro");
    const date = url.searchParams.get("as_of");
    return Object.entries(routes)
      .filter(([key]) => key.endsWith("/history"))
      .flatMap(([, versions]) =>
        versions
          .filter(
            (v) =>
              v.valid_from <= date &&
              (!v.valid_to || date < v.valid_to) &&
              [v.version, v.text, v.heading]
                .join(" ")
                .toLocaleLowerCase("ro")
                .includes(q),
          )
          .map((v) => ({ ...v, id: v.version.split("@")[0], snippet: v.text })),
      );
  }
  if (
    url.pathname.startsWith("/provisions/") &&
    url.searchParams.has("as_of")
  ) {
    const date = url.searchParams.get("as_of");
    const v = routes[url.pathname + "/history"]?.find(
      (v) => v.valid_from <= date && (!v.valid_to || date < v.valid_to),
    );
    if (v) return v;
  }
  throw Error("Această înregistrare lipsește din export.");
}
export function client(origin, offline, request = fetch) {
  let cached;
  async function readWithSource(path) {
    if (origin) {
      try {
        const res = await request(origin + "/api/v1" + path, {
          headers: { "ngrok-skip-browser-warning": "1" },
          signal: AbortSignal.timeout(6000),
        });
        if (res.ok) {
          const data = await res.json();
          offline(null);
          return { data, source: "live" };
        }
        if (res.status < 500)
          throw Object.assign(Error("Cerere respinsă (" + res.status + ")."), {
            http: true,
          });
      } catch (e) {
        if (e.http) throw e;
      }
    }
    cached ??= request("./snapshot.json")
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .catch(() => {
        cached = null;
        throw Error(
          "Nu există un export disponibil. Verificați conexiunea sau configurația API.",
        );
      });
    const snapshot = await cached;
    offline(snapshot.exported_at);
    return {
      data: fromSnapshot(snapshot, path),
      source: "snapshot",
      exportedAt: snapshot.exported_at,
    };
  }
  async function submit(id, body, token) {
    if (!origin || !token)
      throw Error("Publicarea necesită un API activ și un token.");
    let response;
    try {
      response = await request(
        origin +
          "/api/v1/proposals" +
          (id ? "/" + encode(id) + "/revisions" : ""),
        {
          method: "POST",
          redirect: "error",
          headers: {
            "ngrok-skip-browser-warning": "1",
            "Content-Type": "application/json",
            Authorization: "Bearer " + token,
          },
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(15000),
        },
      );
    } catch {
      throw Error(
        "Rezultat necunoscut. Verificați lista înainte de a retrimite.",
      );
    }
    const result = await response.json().catch(() => null);
    if (!response.ok)
      throw Error(
        ({
          401: "Token invalid.",
          403: "Nu aveți permisiunea de a publica.",
          409: "Textul s-a schimbat. Verificați versiunea actuală.",
        }[response.status] || "Cerere respinsă.") +
          " " +
          (result?.current_text || result?.detail?.current_text || ""),
      );
    if (!result?.revision || !(id || result.id))
      throw Error("Verificați lista pentru a confirma publicarea.");
    return result;
  }
  return {
    read: async (path) => (await readWithSource(path)).data,
    readWithSource,
    submit,
  };
}
