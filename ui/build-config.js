// Production deployments use HTTPS. Only an explicit local build permits loopback HTTP.
export function resolveApiOrigin(value, { demo = false, local = false } = {}) {
  if (demo && local) throw Error("Choose --demo or --local, not both");
  if (demo) return "";
  const origin = value || (local ? "http://127.0.0.1:8000" : "");
  if (!origin) return "";
  const url = new URL(origin);
  if (url.origin !== origin || url.username || url.password)
    throw Error("Expected an origin without a path, credentials or trailing slash");
  if (local) {
    if (url.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname))
      throw Error("Local API must use loopback HTTP");
  } else if (url.protocol !== "https:") {
    throw Error("Expected HTTPS origin");
  }
  return origin;
}
