"""The corpus (WS1, docs/data-pipeline.md): from extracted issue text to versioned provisions.

Stages: segment issues into acts, parse acts into provisions (contract 1 ids), normalise, link
references, consolidate (replay amending acts with `coliziune.amendments`), index (chunks, full-text
vectors, bge-m3 embeddings). Writes the `act`, `provision`, `provision_version`, `reference`,
`amendment` and `chunk` tables (contract 2).
"""
