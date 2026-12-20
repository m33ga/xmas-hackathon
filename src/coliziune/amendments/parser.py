"""Amendment parser (contract 3): amending wording to operations, by rules only.

Each clause is matched against the standard formulas of Moldovan amending laws. A clause that matches
none of them, or that matches but cannot be resolved to provision ids, goes to `unparsed` with a reason.
Nothing is guessed.
"""

import re
from dataclasses import dataclass

from coliziune.amendments.structure import Point, split_articles
from coliziune.amendments.units import (
    SUPERSCRIPTS,
    UnitRef,
    apply_refs,
    find_act,
    find_unit_refs,
    previous_sibling,
    unknown_code,
    written,
)
from coliziune.contracts import AmendmentOp, AmendmentSource, ParseResult, Position, Unparsed
from coliziune.contracts.ids import ProvisionId, Unit, UnitKind


@dataclass(frozen=True, slots=True)
class ParseContext:
    """What the text does not say itself.

    `source_act` is the amending act (or `proiect-{year}-{number}` for a bill). `act` is the act amended
    when the text does not name one, for example a single instruction quoted out of its law.
    """

    source_act: str
    act: str | None = None


class _Unparsable(Exception):
    """A clause that no rule can turn into operations; the message is the reason."""


_WS_RE = re.compile(r"\s+")
_NORMALISE = str.maketrans({"ş": "ș", "ţ": "ț", "Ş": "Ș", "Ţ": "Ț", "«": "„", "»": "”", "“": "”"})
_WRONG_OPENING_QUOTE_RE = re.compile(r"(:\s*)”(?=[^\s.,;:”])|(?<=\s)”(?=[\w(])")
_DOUBLE_COMMA_QUOTE_RE = re.compile(r",,(?=\S)")
_QUOTE_BOUNDARY_RE = re.compile(r"”\s*[.;,]?\s*„")
"""New text opened with a closing quote after a colon (`următorul text: ”Este ...”`), seen in drafts."""

_PUBLICATION_RE = re.compile(r"\((?:[^()]|\([^()]*\))*Monitorul\s+Oficial(?:[^()]|\([^()]*\))*\)", re.I)
_LATER_CHANGES_RE = re.compile(r",?\s*cu\s+modificările(?:\s+și\s+completările)?\s+ulterioare\s*,?", re.I)
_ACT_NAME_RE = re.compile(r"\s+din\s+(?:Codul|Legea|Legii)\b.*?(?=,|\s+(?:se|va)\s)", re.I | re.S)
_AMENDS_RE = re.compile(
    r"\bse\s+(?:modifică|completează)(?:\s+și\s+se\s+completează)?\s*,?\s*după\s+cum", re.I
)

_CONTENT_RE = re.compile(r"(?:următorul|următoarea)\s+(?:cuprins|conținut|redacție)\s*:", re.I)
_VERB_RE = re.compile(
    r"\b(?:va\s+avea|vor\s+avea|se\s+(?:completează|introduce|adaugă|abrogă|substituie|substitute|înlocuiesc|înlocuiește"
    r"|exclud|exclude|modifică))\b",
    re.I,
)
_QUOTED_RE = re.compile(r"„[^„”]*”")
_PARTIAL_RE = re.compile(
    r"\b(dispoziția|partea\s+introductivă|enunț(?:ul)?|fraz[ăa]|tez[ăa]|propoziți(?:a|e)|sancțiunea\s+va)\b",
    re.I,
)
_SENTENCE_ADDED = r"următoarea\s+propoziție|următoarea\s+frază|următorul\s+enunț"
"""A sentence added at the end of a unit: `Alineatul se completează cu următoarea propoziție: „...”`."""
_WHAT = r"(?:cuvintele|cuvântul|textul|sintagma|cifra|cifrele|numărul|numerele)"
_WITH = (
    r"(?:(?:cuvintele|cuvântul|textul|sintagma|cifra|cifrele|următorul\s+text|următoarele\s+cuvinte)"
    r"\s*:?\s*)?"
)
_SUBSTITUTE_RE = re.compile(
    rf"{_WHAT}\s+„(?P<find>[^„”]+)”\s*,?\s*se\s+(?:substituie|substitute|înlocuiesc|înlocuiește)\s+cu\s+{_WITH}„(?P<text>.*)”",
    re.I | re.S,
)
_PAIR_RE = re.compile(
    rf"{_WHAT}\s+„(?P<find>[^„”]+)”\s*,?\s*"
    rf"(?:se\s+(?:substituie|substitute|înlocuiesc|înlocuiește)\s+cu|[\u2013\u2014-]\s*cu)\s+"
    rf"{_WITH}„(?P<text>[^„”]*)”",
    re.I | re.S,
)
"""One substitution of a chain: `textul „A” se substituie cu textul „B”`, or after `iar`, with a dash:
`textul „C” - cu textul „D”`."""
_INSERT_WORDS_RE = re.compile(
    rf"după\s+{_WHAT}\s+„(?P<find>[^„”]+)”\s*,?\s*se\s+(?:completează\s+cu|introduce)\s+{_WITH}„(?P<text>.*)”",
    re.I | re.S,
)
_DELETE_WORDS_RE = re.compile(rf"{_WHAT}\s+„(?P<find>[^„”]+)”\s*,?\s*se\s+(?:exclud|exclude|abrogă)\b", re.I)
_APPEND_RE = re.compile(
    r"se\s+completează\s+(?:în\s+final\s+)?cu\s+"
    rf"(?:următorul\s+text|următoarele\s+cuvinte|cuvintele|cuvântul|textul|{_SENTENCE_ADDED})\s*:?\s*„(?P<text>.*)”",
    re.I | re.S,
)
_REPEAL_RE = re.compile(r"\bse\s+abrog[ăa]\b", re.I)
_INSERT_RE = re.compile(r"\bse\s+(?:completează|introduce|adaugă)\b(?:\s+cu\b)?", re.I)
_NEW_UNIT_RE = re.compile(r"\b(?:un|o)\s+(alineat|articol|literă|punct)\s+nou[ăa]?\b", re.I)
_NEW_UNIT_KIND: dict[str, UnitKind] = {"alineat": "alin", "articol": "art", "literă": "lit", "punct": "pct"}
_ANCHOR_RE = re.compile(r"\b(după|înainte\s+de)\s+(?=articolul|alineatul|litera|punctul|art\.|alin\.)", re.I)

_HEADING_RE = re.compile(rf"^Articolul\s+\d+[{SUPERSCRIPTS}]*\.")
_PARAGRAPH_RE = re.compile(
    rf"^(?:\(\d+[{SUPERSCRIPTS}]*\)|[a-z][{SUPERSCRIPTS}]*\)|\d+[{SUPERSCRIPTS}]*\)|Articolul\s+\d|se\s+pedeps)"
)


def parse(text: str, context: ParseContext) -> ParseResult:
    """Parse amending text (a whole law or bill, one article, or one instruction) into operations."""
    text = _DOUBLE_COMMA_QUOTE_RE.sub("„", text.translate(_NORMALISE))
    text = _WRONG_OPENING_QUOTE_RE.sub(lambda m: (m[1] or "") + "„", text)
    ops: list[AmendmentOp] = []
    unparsed: list[Unparsed] = []
    for article in split_articles(text):
        act = find_act(_strip_publication(article.intro)) or context.act
        if article.roman is None and context.act is None:
            continue  # a whole text without `Art. I` or `Articol unic` is not an amending law
        if article.intro and not _AMENDS_RE.search(article.intro) and not _VERB_RE.search(article.intro):
            continue  # entry into force, final provisions
        has_points = any(" pct. " in point.unit for point in article.points)
        article_scope = _article_scope(article.intro, act) if act and has_points else None
        for point in article.points:
            point_ops, point_unparsed = _parse_point(point, act, article.intro, article_scope, context)
            ops.extend(point_ops)
            unparsed.extend(point_unparsed)
    return ParseResult(ops=ops, unparsed=unparsed)


def _parse_point(
    point: Point, act: str | None, intro: str, article_scope: ProvisionId | None, context: ParseContext
) -> tuple[list[AmendmentOp], list[Unparsed]]:
    """The operations of one point. Any clause that cannot be read, for whatever reason, goes to unparsed."""
    ops: list[AmendmentOp] = []
    unparsed: list[Unparsed] = []
    scope = article_scope
    header = ""
    broken_header: str | None = None
    for index, clause in enumerate(point.clauses):
        quote = _one_line(f"{header} {clause}" if header else clause)
        if broken_header is not None:
            unparsed.append(Unparsed(quote=quote, reason=f"heading of the point not read: {broken_header}"))
            continue
        try:
            clause_act = find_act(_strip_publication(_instruction(clause))) or act
            if index == 0 and not _VERB_RE.search(clause):
                if len(point.clauses) == 1:
                    raise _Unparsable("no known formula")  # a point with no verb at all, e.g. a typo
                header = clause
                try:
                    scope = _header_scope(clause, clause_act, article_scope) if clause_act else None
                except ValueError as error:
                    broken_header = str(error)  # the clauses below must not fall back to another scope
                continue
            if clause_act is None:
                name = unknown_code(clause) or unknown_code(intro)
                raise _Unparsable(
                    f"act not in the act codes table: {name}" if name else "amended act not named"
                )
            if index == 0:
                scope = _point_scope(clause, clause_act) or article_scope
            source = AmendmentSource(act=context.source_act, unit=point.unit, quote=quote)
            ops.extend(_clause_ops(clause, clause_act, scope, source))
        except (_Unparsable, ValueError) as error:
            unparsed.append(Unparsed(quote=quote, reason=str(error)))
    return ops, unparsed


def _clause_ops(
    clause: str, act: str, scope: ProvisionId | None, source: AmendmentSource
) -> list[AmendmentOp]:
    content_match = _CONTENT_RE.search(clause)
    instruction = _one_line(_strip_act_name(clause[: content_match.start()] if content_match else clause))
    unquoted = re.sub(_SENTENCE_ADDED, "", _QUOTED_RE.sub("„”", instruction), flags=re.I)
    if re.search(r"\bdenumirea\b", unquoted, re.I):
        raise _Unparsable("heading change: contract 3 has no operation for a heading")
    if partial := _PARTIAL_RE.search(unquoted):
        raise _Unparsable(f"change to part of a unit ({partial[1]}): contract 3 has no operation for it")
    if content_match:
        content = _content(clause[content_match.end() :])
        if _INSERT_RE.search(instruction):
            return _insert_ops(instruction, content, act, scope, source)
        if re.search(r"\bva\s+avea\b|\bvor\s+avea\b", instruction, re.I):
            targets = _targets(_verb_prefix(instruction), act, scope)
            if len(targets) == 1:
                return [_op(targets[0], "replace", source, text=content)]
            return _plural_replace(targets, content, source)
        raise _Unparsable("new text given, but no known formula")
    return _word_ops(instruction, act, scope, source)


def _word_ops(
    instruction: str, act: str, scope: ProvisionId | None, source: AmendmentSource
) -> list[AmendmentOp]:
    if (chained := _chained_substitutions(instruction, act, scope, source)) is not None:
        return chained
    if match := _SUBSTITUTE_RE.search(instruction):
        if "„" in match["text"] or "”" in match["text"]:
            # the new text swallowed other quotes: several changes in one sentence, in a form not read yet
            raise _Unparsable("several changes in one sentence")
        targets = _targets(instruction[: match.start()], act, scope)
        return [_op(t, "substitute", source, find=match["find"], text=_words(match["text"])) for t in targets]
    if match := _INSERT_WORDS_RE.search(instruction):
        targets = _targets(instruction[: match.start()], act, scope)
        joined = _join_words(match["find"], match["text"])
        return [_op(t, "substitute", source, find=match["find"], text=joined) for t in targets]
    if match := _DELETE_WORDS_RE.search(instruction):
        targets = _targets(instruction[: match.start()], act, scope)
        return [_op(t, "delete_words", source, find=match["find"]) for t in targets]
    if match := _APPEND_RE.search(instruction):
        targets = _targets(instruction[: match.start()], act, scope)
        return [_op(t, "append_words", source, text=_words(match["text"])) for t in targets]
    if match := _REPEAL_RE.search(instruction):
        targets = _targets(instruction[: match.start()], act, scope)
        return [_op(t, "repeal", source) for t in targets]
    raise _Unparsable("no known formula")


def _chained_substitutions(
    instruction: str, act: str, scope: ProvisionId | None, source: AmendmentSource
) -> list[AmendmentOp] | None:
    """Several substitutions in one sentence, None when there is only one.

    `în sancțiunea alineatului (1), textul „A” se substituie cu textul „B”, iar textul „C” - cu textul „D”;
    în sancțiunea alineatului (2), ...`: a part that names a unit moves to it (relative to the unit before),
    one that does not (`iar ...`) stays on the same unit. The substitutions of a sentence take effect
    together, on the text as it was: where one's new text holds another's words (`„1,0” cu „0,5”, iar
    „0,5” cu „0,3”`), that other one runs first.
    """
    pairs = list(_PAIR_RE.finditer(instruction))
    if len(pairs) < 2:
        return None
    if re.search(r"[^\s;.,]", instruction[pairs[-1].end() :]):
        raise _Unparsable("several changes in one sentence")
    planned: list[tuple[ProvisionId, str, str]] = []
    targets: list[ProvisionId] | None = None
    start = 0
    for pair in pairs:
        between = instruction[start : pair.start()]
        if targets is None:
            targets = _targets(between, act, scope)
        elif find_unit_refs(between):
            targets = _targets(between, act, targets[0])
        planned += [(target, pair["find"], _words(pair["text"])) for target in targets]
        start = pair.end()
    ordered: list[tuple[ProvisionId, str, str]] = []
    while planned:
        ready = next(
            (
                item
                for item in planned
                if not any(o is not item and o[0] == item[0] and o[1] in item[2] for o in planned)
            ),
            None,
        )
        if ready is None:
            raise _Unparsable("substitutions that swap texts")
        ordered.append(ready)
        planned.remove(ready)
    return [_op(target, "substitute", source, find=find, text=text) for target, find, text in ordered]


def _insert_ops(
    instruction: str, content: str, act: str, scope: ProvisionId | None, source: AmendmentSource
) -> list[AmendmentOp]:
    verb = _INSERT_RE.search(instruction)
    assert verb is not None
    before, after = instruction[: verb.start()], instruction[verb.end() :]
    anchor: ProvisionId | None = None
    next_unit: ProvisionId | None = None  # "înainte de": the first new unit goes before it
    if anchor_match := _ANCHOR_RE.search(before):
        parent_refs = find_unit_refs(before[: anchor_match.start()])
        outer = apply_refs(scope, act, parent_refs) if parent_refs else scope
        anchor_refs = find_unit_refs(before[anchor_match.end() :])
        named = apply_refs(outer if anchor_refs and anchor_refs[0].kind != "art" else None, act, anchor_refs)
        if anchor_match[1].lower() == "după":
            anchor = named
        else:
            next_unit = named
        parent = named.parent if named is not None else outer
    else:
        parent_refs = find_unit_refs(before)
        parent = apply_refs(scope, act, parent_refs) if parent_refs else scope
    kind, values = _new_units(after, content)
    if parent is not None and parent.leaf.kind == kind:
        parent = parent.parent  # "La articolul 284, se introduce alin. (2¹)" names the article, not a sibling
    texts = _split_units(_QUOTE_BOUNDARY_RE.sub("\n", content), kind, values)
    ops = []
    for index, (value, text) in enumerate(zip(values, texts, strict=True)):
        target = _unit_id(act, parent, kind, value)
        if next_unit is not None:
            ops.append(_op(target, "insert", source, text=text, position=Position(before=str(next_unit))))
            anchor, next_unit = target, None
            continue
        if index > 0 and previous_sibling(value) != values[index - 1]:
            # "alineatele (5¹) și (6³)": (6³) does not follow (5¹) but its own previous number; when that
            # unit is not in force, the replay places the new one among the siblings by its number.
            anchor = None
        if anchor is None:
            prev = previous_sibling(value)
            if prev is None:
                raise _Unparsable(f"cannot place {written(kind, value)}: it is the first unit of its kind")
            anchor = _unit_id(act, parent, kind, prev)
        ops.append(_op(target, "insert", source, text=text, position=Position(after=str(anchor))))
        anchor = target
    return ops


def _unit_id(act: str, parent: ProvisionId | None, kind: UnitKind, value: str) -> ProvisionId:
    return parent.child(kind, value) if parent else ProvisionId(act, (Unit(kind, value),))


def _new_units(after_verb: str, content: str) -> tuple[UnitKind, list[str]]:
    if new := _NEW_UNIT_RE.search(after_verb):
        kind = _NEW_UNIT_KIND[new[1].lower()]
        refs = find_unit_refs(_first_marker_as_ref(kind, content))
        if not refs:
            raise _Unparsable(f"new {new[1]} without a number in its text")
        return kind, list(refs[0].values)
    refs = find_unit_refs(after_verb)
    if len(refs) != 1:
        raise _Unparsable("cannot tell which units are inserted")
    return refs[0].kind, list(refs[0].values)


def _first_marker_as_ref(kind: UnitKind, content: str) -> str:
    patterns = {
        "alin": (rf"^\((\d+[{SUPERSCRIPTS}]*)\)", "alineatul ({})"),
        "art": (rf"^Articolul\s+(\d+[{SUPERSCRIPTS}]*)", "articolul {}"),
        "lit": (rf"^([a-z][{SUPERSCRIPTS}]*)\)", "litera {})"),
        "pct": (rf"^(\d+[{SUPERSCRIPTS}]*)\)", "punctul {})"),
    }
    pattern, template = patterns[kind]
    match = re.match(pattern, content)
    return template.format(match[1]) if match else ""


def _split_units(content: str, kind: UnitKind, values: list[str]) -> list[str]:
    """Cut the new text into one piece per inserted unit, at each unit's marker."""
    if len(values) == 1 and kind != "art" and not _PARAGRAPH_RE.match(content):
        return [f"{written(kind, values[0])} {content}"]  # the draft left out the unit's own marker
    starts: list[int] = []
    for value in values:
        marker = re.escape(written(kind, value))
        pattern = rf"^Articolul\s+{marker}\." if kind == "art" else rf"^{marker}"
        match = re.search(pattern, content, re.MULTILINE)
        if match is None or (starts and match.start() <= starts[-1]):
            raise _Unparsable(f"new text does not hold {written(kind, value)} where expected")
        starts.append(match.start())
    if starts[0] != 0:
        raise _Unparsable(f"new text does not start with {written(kind, values[0])}")
    ends = [*starts[1:], len(content)]
    return [content[s:e].strip() for s, e in zip(starts, ends, strict=True)]


def _plural_replace(targets: list[ProvisionId], content: str, source: AmendmentSource) -> list[AmendmentOp]:
    """`literele a) și b) vor avea următorul cuprins: „a) ...” „b) ...”`: new text cut at each marker."""
    parents = {t.parent for t in targets}
    kinds = {t.leaf.kind for t in targets}
    if len(parents) != 1 or len(kinds) != 1:
        raise _Unparsable("one unit expected, several named")
    kind = kinds.pop()
    joined = _QUOTE_BOUNDARY_RE.sub("\n", content)
    texts = _split_units(joined, kind, [t.leaf.value for t in targets])
    return [_op(t, "replace", source, text=text) for t, text in zip(targets, texts, strict=True)]


def _target(instruction: str, act: str, scope: ProvisionId | None) -> ProvisionId:
    targets = _targets(_verb_prefix(instruction), act, scope)
    if len(targets) != 1:
        raise _Unparsable("one unit expected, several named")
    return targets[0]


def _targets(prefix: str, act: str, scope: ProvisionId | None) -> list[ProvisionId]:
    """Units named before the verb, narrowed from the scope.

    A plural ('alineatele (2) și (3)') gives several targets.
    """
    refs = find_unit_refs(prefix)
    if not refs:
        if scope is None:
            raise _Unparsable("no unit named")
        return [scope]
    *head, last = refs
    base = apply_refs(scope, act, head) if head else scope
    targets = [
        apply_refs(base, act, [UnitRef(last.kind, (value,), last.start, last.end)]) for value in last.values
    ]
    return [t for t in targets if t is not None]


def _verb_prefix(instruction: str) -> str:
    verb = _VERB_RE.search(instruction)
    return instruction[: verb.start()] if verb else instruction


def _header_scope(header: str, act: str, base: ProvisionId | None) -> ProvisionId | None:
    """`La articolul 21:` or `La articolul 112 alineatul (1),` sets the scope of the clauses below it.

    Raises ValueError when the heading names units that cannot be a single scope (`alineatele (1) și (2)`).
    """
    refs = find_unit_refs(_QUOTED_RE.sub("„”", _strip_act_name(header)))
    return apply_refs(base, act, refs) if refs else base


def _article_scope(intro: str, act: str) -> ProvisionId | None:
    """Units named in an article's opening apply to all its points.

    `La articolul 37 din Legea nr. 9/2026 ..., alineatul (8) se modifică după cum urmează:` makes
    `alineatul (8)` of article 37 the scope of points such as `Alineatul se completează cu ...`.
    """
    verb = _AMENDS_RE.search(intro)
    head = _QUOTED_RE.sub("„”", _strip_act_name(intro[: verb.start()] if verb else intro))
    try:
        refs = find_unit_refs(head)
        if not refs or refs[0].kind != "art":
            return None
        return apply_refs(None, act, refs)
    except ValueError:
        return None


def _point_scope(clause: str, act: str) -> ProvisionId | None:
    """The article a point is about, from `La articolul X` or `Articolul X` at its start."""
    match = re.match(rf"(?:La\s+)?(?:articolul|art\.)\s+(\d+[{SUPERSCRIPTS}]*)", clause, re.I)
    if match is None:
        return None
    return apply_refs(None, act, find_unit_refs(match.group()))


def _op(
    target: ProvisionId,
    op: str,
    source: AmendmentSource,
    *,
    text: str | None = None,
    find: str | None = None,
    position: Position | None = None,
) -> AmendmentOp:
    return AmendmentOp(
        target=str(target),
        op=op,  # type: ignore[arg-type]
        text=text,
        find=_one_line(find) if find is not None else None,
        position=position,
        source=source,
        confidence="rule",
    )


def _content(raw: str) -> str:
    """New text after `următorul cuprins:`, without the quotes, with wrapped lines joined."""
    text = raw.strip()
    if text.startswith("„"):
        close = text.rfind("”")
        if close <= 0:
            raise _Unparsable("new text opens a quote that is never closed")
        text = text[1:close]
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    paragraphs: list[str] = []
    for line in lines:
        after_heading = (
            bool(paragraphs) and _HEADING_RE.match(paragraphs[-1]) is not None and line[:1].isupper()
        )
        wrapped = not _PARAGRAPH_RE.match(line) and not after_heading
        if paragraphs and wrapped and not paragraphs[-1].endswith(":"):
            paragraphs[-1] += " " + line
        else:
            paragraphs.append(line)
    return "\n".join(_WS_RE.sub(" ", p) for p in paragraphs)


def _words(text: str) -> str:
    """Words inside quotes: one line, and a leading space before punctuation dropped (`„ , descendență”`)."""
    return _one_line(text).lstrip()


def _join_words(find: str, added: str) -> str:
    words = _words(added)
    return _one_line(find) + (words if words[:1] in ",.;:)" else " " + words)


def _instruction(clause: str) -> str:
    match = _CONTENT_RE.search(clause)
    head = clause[: match.start()] if match else clause
    return head.split("„", 1)[0]


def _strip_publication(text: str) -> str:
    return _LATER_CHANGES_RE.sub(" ", _PUBLICATION_RE.sub(" ", text))


def _strip_act_name(text: str) -> str:
    return _ACT_NAME_RE.sub("", _strip_publication(text))


def _one_line(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()
