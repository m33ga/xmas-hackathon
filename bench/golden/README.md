# Smoke cases

`smoke.jsonl` contains five development-only cases derived from the already committed 2009 Criminal Code fixture and existing manual change sets. Regenerate from the repository root with `uv run python -m coliziune.bench.smoke`. No model creates legal text or assigns labels; numerical substitutions preserve the rest of the historical provision, and expectations follow the frozen graph and art. 16/60 thresholds. The negative control only asserts that there is no category change, not that the amendment is legally harmless.

The five cases are smoke tests, not a held-out evaluation or assertions about the current law. `checked_by` remains null until a person checks each case. Do not treat smoke scoring as model performance. `coliziune bench run --golden bench/golden/smoke.jsonl --split all --corpus tests/fixtures/corpus/cp-sample.sql` starts an in-memory tool server with the case change sets (`coliziune tools serve --benchmark FILE`), so the harness can `run_checks` them; expected answers never reach the tool server.

`uv run pytest tests/bench` verifies exact regeneration and the scoring, including a false alarm control. Scoring (`coliziune.bench.scoring`) matches findings on kind and target for the kinds a case labels; a correct empty prediction scores 1 for precision/recall, a false alarm on an empty expectation scores 0 for precision. Without a corpus to ask, `invalid_citations` is the grounding rejection count; the benchmark runner also checks every citation against the corpus.

# Main set

`main.jsonl` (70 cases on the committed corpus snapshot `bench/corpus/cp.sql`) and its dev/test split `main.split.tsv` come from `coliziune bench build-golden`; see docs/evaluation.md.
