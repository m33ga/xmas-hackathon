// The offline demo simulates live responses using labeled, synthetic fixtures.
export function demoResponse(sample, path) {
  const { pathname, searchParams } = new URL(path, "https://demo.invalid");
  const date = searchParams.get("as_of");
  const routes = sample.routes;
  const active = (v) =>
    v.valid_from <= date && (!v.valid_to || date < v.valid_to);
  let data = routes[path];
  if (data == null && pathname.startsWith("/provisions/") && date)
    data = routes[pathname + "/history"]?.find(active);
  if (
    data == null &&
    pathname === "/search" &&
    date &&
    searchParams.get("mode") === "text"
  ) {
    const query = (searchParams.get("q") || "").toLocaleLowerCase("ro");
    data = Object.entries(routes)
      .filter(
        ([key]) => key.startsWith("/provisions/") && key.endsWith("/history"),
      )
      .flatMap(([, versions]) =>
        versions
          .filter(
            (v) =>
              active(v) &&
              [v.version, v.heading, v.text]
                .join(" ")
                .toLocaleLowerCase("ro")
                .includes(query),
          )
          .map((v) => ({ ...v, id: v.version.split("@")[0], snippet: v.text })),
      );
  }
  return Response.json(data ?? { detail: "Date de exemplu indisponibile." }, {
    status: data == null ? 404 : 200,
  });
}
