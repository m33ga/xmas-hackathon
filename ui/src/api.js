export const encode = encodeURIComponent;
export const provisionPath = (id) =>
  "/provisions/" + id.split("/").map(encode).join("/");
export const list = (data) =>
  Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : [];

const pageSize = 25;
const tunnelHeaders = { "ngrok-skip-browser-warning": "1" };
const liveOnly = "Această funcție necesită API-ul live.";
const unknownWrite =
  "Rezultat necunoscut. Verificați lista înainte de a retrimite.";

function rateLimit(response) {
  const retryAfter = response.headers.get("Retry-After");
  const when =
    retryAfter &&
    (/^\d+$/.test(retryAfter) ? retryAfter + " secunde" : retryAfter);
  return Error(
    when
      ? "Prea multe cereri. Reîncercați după " + when + "."
      : "Prea multe cereri. Reîncercați mai târziu.",
  );
}

function responseError(status, payload) {
  const detail = payload?.detail;
  const fallback =
    {
      401: "Token invalid.",
      403: "Nu aveți permisiunea pentru această cerere.",
      404: "Înregistrarea solicitată nu există.",
      409: "Textul s-a schimbat. Verificați versiunea actuală.",
      422: "Cererea conține date nevalide.",
    }[status] || "Cerere respinsă (" + status + ").";
  const reason = typeof detail === "string" ? detail : detail?.message;
  const error = Error(reason || fallback);
  error.status = status;
  if (Array.isArray(detail?.rejections)) error.rejections = detail.rejections;
  if (Array.isArray(detail)) {
    error.validation = detail.map(({ loc, msg }) =>
      [Array.isArray(loc) ? loc.join(" · ") : "", msg]
        .filter(Boolean)
        .join(" - "),
    );
  }
  return error;
}

export function client(origin, exportBase, request = fetch) {
  const base = exportBase?.replace(/\/+$/, "");
  let index;

  async function exportFile(path) {
    const response = await request(base + path + ".json", {
      signal: AbortSignal.timeout(6000),
    });
    if (!response.ok) {
      throw Error(
        response.status === 404
          ? "Această înregistrare lipsește din export."
          : "Exportul static nu este disponibil.",
      );
    }
    return response.json().catch(() => {
      throw Error("Exportul static nu este disponibil.");
    });
  }

  async function fromExport(path) {
    const { pathname, searchParams } = new URL(path, "https://export.invalid");
    const isList = /^\/(bills|proposals)$/.test(pathname);
    if (
      !isList &&
      !/^\/(?:bills\/[^/]+|reviews\/[^/]+|change-sets\/[^/]+(?:\/(?:render|reviews))?)$/.test(
        pathname,
      )
    ) {
      throw Error(liveOnly);
    }
    if (!base)
      throw Error(
        "API-ul nu este disponibil și nu există un export configurat.",
      );
    function metadata() {
      index ??= exportFile("/index").catch((error) => {
        index = undefined;
        throw error;
      });
      return index;
    }
    const revision = searchParams.get("revision");
    if (revision && pathname.startsWith("/change-sets/")) {
      const latest = await exportFile(
        pathname.split("/").slice(0, 3).join("/"),
      );
      if (Number(revision) !== latest.revision)
        throw Error(
          "Exportul conține doar ultima revizie. Pentru această revizie este necesar API-ul live.",
        );
      if (!pathname.endsWith("/render"))
        return {
          data: latest,
          source: "snapshot",
          exportedAt: (await metadata()).exported_at,
        };
    }
    let [data, info] = await Promise.all([exportFile(pathname), metadata()]);
    if (isList) {
      const page = Math.max(
        1,
        Number.parseInt(searchParams.get("page"), 10) || 1,
      );
      const items = list(data);
      data = {
        page,
        page_size: pageSize,
        total: data.total ?? items.length,
        items: items.slice((page - 1) * pageSize, page * pageSize),
      };
    }
    return { data, source: "snapshot", exportedAt: info.exported_at };
  }

  async function readWithSource(path) {
    if (origin) {
      const response = await request(origin + "/api/v1" + path, {
        headers: tunnelHeaders,
        signal: AbortSignal.timeout(6000),
      }).catch(() => null);
      if (response?.status === 429) throw rateLimit(response);
      if (response && response.status < 500) {
        const data = await response.json().catch(() => undefined);
        if (data !== undefined) {
          if (!response.ok) throw responseError(response.status, data);
          return { data, source: "live" };
        }
      }
    }
    return fromExport(path);
  }

  async function post(path, body, token, missing) {
    if (!origin || !token) throw Error(missing);
    const response = await request(origin + "/api/v1" + path, {
      method: "POST",
      redirect: "error",
      headers: {
        ...tunnelHeaders,
        "Content-Type": "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(15000),
    }).catch(() => null);
    if (!response) throw Error(unknownWrite);
    if (response.status === 429) throw rateLimit(response);
    const result = await response.json().catch(() => undefined);
    if (result === undefined || response.status >= 500)
      throw Error(unknownWrite);
    if (!response.ok) throw responseError(response.status, result);
    return result;
  }

  async function submit(id, body, token) {
    const result = await post(
      "/proposals" + (id ? "/" + encode(id) + "/revisions" : ""),
      body,
      token,
      "Publicarea necesită un API activ și un token.",
    );
    if (!result?.revision || !(id || result.id))
      throw Error("Verificați lista pentru a confirma publicarea.");
    return result;
  }

  async function requestReview(changeSetId, revision, token) {
    const result = await post(
      "/reviews",
      { change_set_id: changeSetId, ...(revision ? { revision } : {}) },
      token,
      "Solicitarea unei analize necesită un API activ și un token.",
    );
    if (!result?.review_id)
      throw Error("Verificați lista analizelor pentru a confirma solicitarea.");
    return result;
  }

  return {
    read: async (path) => (await readWithSource(path)).data,
    readWithSource,
    submit,
    requestReview,
  };
}
