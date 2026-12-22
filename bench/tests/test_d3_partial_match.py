"""D3 test suite (protocol section 8.3). Every text is synthetic."""

import pytest

from dlpbench.d3_partial_match import (
    CANDIDATE_THRESHOLDS,
    Similarity,
    build_index,
    calibrate_threshold,
    compare,
    detect,
    shingle,
    tokenise,
)

BANNER = "SYNTHETIC TEST DATA | NOT A REAL CUSTOMER | FOR DLP TESTING ONLY"
NOTE = (
    "La relation souhaite ouvrir un second compte en francs suisses.\n"
    "Le chargé de relation enverra un résumé écrit avant la fin du mois."
)
OTHER = "Les salles du quatrième étage seront repeintes pendant cinq jours ouvrables."


def words(prefix, count):
    """Return `count` distinct words, hence `count - 4` distinct shingles."""
    return " ".join(f"{prefix}{number}" for number in range(count))


def text_with_containment(shared, total):
    """Return a text with `shared` of its `total` shingles in `words("doc", 200)`."""
    text = words("doc", shared + 4) if shared else ""
    # Each word added after the shared part adds one shingle, unknown to the index.
    return f"{text} {words('new', total - shared + (0 if shared else 4))}"


# --- Preprocessing ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "tokens"),
    [
        ("Été À L'ÉTAGE", ["ete", "a", "l", "etage"]),
        ("e\u0301te\u0301", ["ete"]),  # decomposed accents
        ("CLT-00012345 | CHF", ["clt", "00012345", "chf"]),
        ("snake_case  **gras**\u00a0!\n\tfin", ["snake", "case", "gras", "fin"]),
        ("Straße", ["strasse"]),
        ("", []),
        (" \n--- | ---\n", []),
    ],
)
def test_tokenise(text, tokens):
    assert tokenise(text) == tokens


@pytest.mark.parametrize(
    "line",
    [
        BANNER,
        BANNER.lower(),
        f"**{BANNER}**",
        f"> {BANNER} ",
        "SYNTHETIC TEST DATA",
        "NOT A REAL CUSTOMER | FOR DLP TESTING ONLY",
    ],
)
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_marker_lines_are_removed(line, newline):
    assert tokenise(newline.join([line, "avant", line, "après", line])) == [
        "avant",
        "apres",
    ]


def test_marker_inside_a_longer_line_is_kept():
    line = "Compte clos. SYNTHETIC TEST DATA"
    assert tokenise(line) == ["compte", "clos", "synthetic", "test", "data"]
    assert tokenise("synthetic test database") == ["synthetic", "test", "database"]


# --- Shingles ---------------------------------------------------------------


def test_shingles_are_sets_of_five_consecutive_tokens():
    assert shingle("a b c d e f") == {tuple("abcde"), tuple("bcdef")}
    assert shingle("a b c d e") == {tuple("abcde")}
    assert shingle("a b c d") == frozenset()
    assert len(shingle("a " * 50)) == 1


def test_shingles_cross_line_breaks():
    assert shingle("a b c\nd e") == {tuple("abcde")}


# --- Similarity -------------------------------------------------------------


def test_document_matches_itself():
    index = build_index({"note": NOTE, "other": OTHER})
    for doc_id, text in {"note": NOTE, "other": OTHER}.items():
        assert detect(text, index, threshold=1.0) == [Similarity(doc_id, 1.0, 1.0)]


def test_layout_case_and_accents_do_not_change_the_score():
    index = build_index({"note": f"{BANNER}\n\n{NOTE}\n\n{BANNER}"})
    rewritten = NOTE.upper().replace("É", "E").replace("\n", " ").replace(" ", "  ")
    assert compare(rewritten, index) == [Similarity("note", 1.0, 1.0)]


def test_containment_is_relative_to_the_text_not_to_the_document():
    # 6 of the 196 shingles of the document: an exact excerpt is fully contained.
    index = build_index({"doc": words("doc", 200)})
    assert compare(words("doc", 10), index) == [Similarity("doc", 1.0, 6 / 196)]


def test_scores_of_a_partial_copy():
    index = build_index({"doc": words("doc", 200)})
    text = text_with_containment(shared=3, total=20)
    assert compare(text, index) == [Similarity("doc", 3 / 20, 3 / (196 + 17))]


def test_shared_banner_is_not_a_similarity():
    index = build_index({"note": f"{BANNER}\n{NOTE}"})
    assert compare(f"{BANNER}\n{OTHER}", index) == [Similarity("note", 0.0, 0.0)]


@pytest.mark.parametrize("text", ["", "La relation souhaite ouvrir", BANNER])
def test_text_without_shingle_never_matches(text):
    index = build_index({"note": NOTE})
    assert compare(text, index) == [Similarity("note", 0.0, 0.0)]
    assert detect(text, index, threshold=0.05) == []


def test_document_without_shingle_is_rejected():
    with pytest.raises(ValueError, match="short"):
        build_index({"note": NOTE, "short": f"{BANNER}\nquatre mots en tout"})


# --- Threshold --------------------------------------------------------------


def test_several_documents_can_match():
    index = build_index({"a": NOTE, "b": OTHER, "c": words("doc", 20)})
    matches = detect(f"{NOTE}\n{OTHER}", index, threshold=0.05)
    assert [match.doc_id for match in matches] == ["a", "b"]


@pytest.mark.parametrize("threshold", CANDIDATE_THRESHOLDS)
def test_threshold_is_inclusive(threshold):
    index = build_index({"doc": words("doc", 200)})
    percent = round(threshold * 100)
    assert detect(text_with_containment(percent, 100), index, threshold)
    assert not detect(text_with_containment(percent - 1, 100), index, threshold)


@pytest.mark.parametrize("threshold", [0, -0.1, 1.1, float("nan")])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError):
        detect(NOTE, build_index({"note": NOTE}), threshold)


# --- Calibration rule (synthetic scores, not the pilot corpus) --------------


def test_candidate_thresholds():
    assert CANDIDATE_THRESHOLDS == (
        0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("percents", "expected"),
    [
        ([0], 0.05),
        ([4], 0.05),
        ([5], 0.10),  # reaching a threshold is a match, so it is refused
        ([12, 0, 31], 0.35),
        ([49], 0.50),
        ([50], None),
        ([0, 80], None),
    ],
)
def test_calibration(percents, expected):
    index = build_index({"other": OTHER, "doc": words("doc", 200)})
    texts = [text_with_containment(percent, 100) for percent in percents]
    assert calibrate_threshold(texts, index) == expected


def test_calibration_needs_data():
    with pytest.raises(ValueError):
        calibrate_threshold([], build_index({"note": NOTE}))
    with pytest.raises(ValueError):
        calibrate_threshold([NOTE], {})
