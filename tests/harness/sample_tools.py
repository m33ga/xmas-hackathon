# ruff: noqa: E501  (test data: provision texts are kept on one line)
"""A tiny MCP server with the two search tools of contract 5, over a handful of real Criminal Code provisions.

Only for testing the harness before the real tool server (workstream 3) exists. Run it alone with
`uv run python tests/harness/sample_tools.py` (stdio) or `... sample_tools.py --http 8765` (streamable HTTP).
"""

import sys

from mcp.server.mcpserver import MCPServer

BASE = "2009-04-14"
PROVISIONS = [
    (
        "md/cp/art-16/alin-3",
        "Clasificarea infracțiunilor",
        "Infracțiuni mai puțin grave se consideră faptele pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen de până la 5 ani inclusiv.",
    ),
    (
        "md/cp/art-16/alin-4",
        "Clasificarea infracțiunilor",
        "Infracțiuni grave se consideră faptele pentru care legea penală prevede pedeapsa maximă cu închisoare pe un termen de până la 12 ani inclusiv.",
    ),
    (
        "md/cp/art-60/alin-1",
        "Prescripția tragerii la răspundere penală",
        "Persoana se liberează de răspundere penală dacă de la data săvârșirii infracțiunii au expirat următoarele termene: c) 5 ani de la săvârșirea unei infracțiuni mai puțin grave; d) 15 ani de la săvârșirea unei infracțiuni grave.",
    ),
    (
        "md/cp/art-324/alin-1",
        "Coruperea pasivă",
        "Pretinderea, acceptarea sau primirea, personal sau prin mijlocitor, de către o persoană publică de bunuri, servicii, privilegii sau avantaje sub orice formă, ce nu i se cuvin, se pedepsesc cu închisoare de la 3 la 7 ani.",
    ),
    (
        "md/cp/art-326/alin-1",
        "Traficul de influență",
        "Pretinderea, acceptarea sau primirea de către o persoană care are influență asupra unei persoane publice se pedepsește cu închisoare de până la 6 ani.",
    ),
    (
        "md/cp/art-325/alin-1",
        "Coruperea activă",
        "Promisiunea, oferirea sau darea unei persoane publice de bunuri, servicii, privilegii sau avantaje se pedepsește cu închisoare de până la 6 ani.",
    ),
]

server = MCPServer("sample-tools")


def _words(text: str) -> set[str]:
    return {w.strip(".,;:()«»").lower() for w in text.split() if len(w) > 3}


def _trigrams(text: str) -> set[str]:
    flat = " ".join(text.lower().split())
    return {flat[i : i + 3] for i in range(len(flat) - 2)}


def _hits(query: str, score) -> list[dict]:
    ranked = sorted(PROVISIONS, key=lambda p: score(query, f"{p[0]} {p[1]} {p[2]}"), reverse=True)
    return [
        {
            "id": pid,
            "version": f"{pid}@{BASE}",
            "heading": heading,
            "snippet": text,
            "score": round(score(query, f"{pid} {heading} {text}"), 4),
        }
        for pid, heading, text in ranked
    ]


@server.tool()
def search_text(query: str, as_of: str | None = None, act: str | None = None, limit: int = 10) -> list[dict]:
    """Full-text search (word overlap stands in for Postgres here)."""
    return _hits(query, lambda q, t: len(_words(q) & _words(t)))[:limit]


@server.tool()
def search_semantic(
    query: str, as_of: str | None = None, act: str | None = None, limit: int = 10
) -> list[dict]:
    """Semantic search (character trigram overlap stands in for embeddings here)."""
    return _hits(query, lambda q, t: len(_trigrams(q) & _trigrams(t)) / (1 + len(_trigrams(t))))[:limit]


if __name__ == "__main__":
    if "--http" in sys.argv:
        server.run("streamable-http", port=int(sys.argv[sys.argv.index("--http") + 1]))
    else:
        server.run("stdio")
