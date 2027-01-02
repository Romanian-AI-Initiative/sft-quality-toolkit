"""Deterministic, rule-based screening of Romanian text for person-name candidates.

A screen returns spans (kind, start, end, rule) into the original string and never edits it. Profile
``ro-person-v1`` uses a self-authored lexicon, contextual cues and surname suffixes. Character classes, case
and folding come from explicit tables in this module, not from the interpreter's Unicode database, so the
same text gives the same spans on every supported Python version. A candidate is not proof of personal data,
and the absence of candidates is not proof that there is none.
"""
from __future__ import annotations

from typing import NamedTuple

PROFILE = "ro-person-v1"
KIND = "PERSON"


class Span(NamedTuple):
    kind: str
    start: int
    end: int
    rule: str


def _rule(name: str) -> str:
    return f"{PROFILE}/{name}"


R_TITLE, R_KIN, R_GENITIVE = _rule("title-cue"), _rule("kin-cue"), _rule("genitive-cue")
R_INITIAL, R_GIVEN_SURNAME = _rule("initial-surname"), _rule("given-surname")
R_SURNAME_PAIR, R_GIVEN = _rule("surname-pair"), _rule("given-name")
RULES = frozenset({R_TITLE, R_KIN, R_GENITIVE, R_INITIAL, R_GIVEN_SURNAME, R_SURNAME_PAIR, R_GIVEN})

# --- Character classes and case: explicit Latin ranges only --------------------------------------------------

def _build_case() -> dict[int, int]:
    """Upper-case code point -> lower-case code point, for the letters this screen knows about."""
    pairs = {c: c + 32 for c in range(0x41, 0x5B)}
    pairs.update({c: c + 32 for c in range(0xC0, 0xDF) if c != 0xD7})
    pairs.update({c: c + 1 for c in range(0x100, 0x138, 2) if c != 0x130})
    pairs[0x130] = 0x69  # İ -> i
    pairs.update({c: c + 1 for c in range(0x139, 0x149, 2)})
    pairs.update({c: c + 1 for c in range(0x14A, 0x178, 2)})
    pairs[0x178] = 0xFF  # Ÿ -> ÿ
    pairs.update({c: c + 1 for c in range(0x179, 0x17F, 2)})
    pairs.update({c: c + 1 for c in (0x218, 0x21A)})  # Ș Ț (comma below)
    return pairs


_TO_LOWER = _build_case()
_UPPER = frozenset(_TO_LOWER)


def _is_letter(cp: int) -> bool:
    return (0x41 <= cp <= 0x5A or 0x61 <= cp <= 0x7A or (0xC0 <= cp <= 0xFF and cp not in (0xD7, 0xF7))
            or 0x100 <= cp <= 0x24F)


def _is_mark(cp: int) -> bool:
    return 0x300 <= cp <= 0x36F


def _is_upper(ch: str) -> bool:
    return ord(ch) in _UPPER


def _lower_char(ch: str) -> str:
    return chr(_TO_LOWER.get(ord(ch), ord(ch)))


# Lower-case letter -> base letter. Letters whose fold would need several characters (ß, æ, œ) keep their form.
_FOLD_GROUPS = {
    "a": "àáâãäåāăą", "c": "çćĉċč", "d": "ðďđ", "e": "èéêëēĕėęě", "g": "ĝğġģ", "h": "ĥħ", "i": "ìíîïĩīĭįı",
    "j": "ĵ", "k": "ķ", "l": "ĺļľŀł", "n": "ñńņň", "o": "òóôõöøōŏő", "r": "ŕŗř", "s": "śŝşšș", "t": "ţťŧț",
    "u": "ùúûüũūŭůűų", "w": "ŵ", "y": "ýÿŷ", "z": "źżž",
}
_FOLD = {ch: base for base, chars in _FOLD_GROUPS.items() for ch in chars}


def fold(text: str) -> str:
    """Lower-case, map cedilla to comma forms and strip diacritics; combining marks are dropped."""
    out = []
    for ch in text:
        if _is_mark(ord(ch)):
            continue
        low = _lower_char(ch)
        out.append(_FOLD.get(low, low))
    return "".join(out)


# --- Lexicon (self-authored; folded forms; see README for how it was built) ----------------------------------
# SURNAMES holds only common surnames without one of SURNAME_SUFFIXES: those are recognised by the suffix rule.

GIVEN_NAMES = frozenset("""
adela adelina adi adina adrian adriana alex alexandra alexandru alin alina amalia ana anca andra andrei andreea
angela angelica anica anton antonia aurel aurelia aurelian aurora avram beatrice bianca bogdan bogdana calin
camelia carmen catalin catalina cezar ciprian claudia claudiu codrin codruta constanta constantin corina corneliu
cornelia costel costica costin cristi cristian cristiana cristina dan dana daniel daniela darius david delia denisa
diana dinu doina dorel dorin dorina dragos dumitru ecaterina elena eliza emanuel emil emilia eugen eugenia fanel
felicia flavia florentina florian florica florin florina gabi gabriel gabriela geanina george georgeta georgiana
gheorghe gigel grigore horatiu ilie ileana ilinca ioan ioana ion ionel ionela ionut irina iulia iulian iuliana
ivan laura laurentiu lavinia lazar lenuta lia liana lidia liliana liviu lorena luca lucia lucian luminita madalin
madalina manuela marcel marcela marian mariana maria marin marina marius matei mihaela mihai mihail mioara mircea
mirela miruna monica nae natalia nelu nicoleta nicolae nicu nicusor nina octavian oana otilia ovidiu paraschiva
patricia paul paula paun petre petrica petru petrut radu raluca ramona razvan rebeca remus robert roberta rodica
roxana rares sabin sabina sandu sanda sebastian sergiu silvia silviu simona sorin sorina stefan stefania stelian
stela tamara teodor teodora tiberiu toma traian tudor tudora valentin valentina valeria valerica valeriu vasile
vasilica veronica victor victoria viorel viorica virgil virgilia vlad vladimir zoe zaharia
cosmin elisabeta emanuela florentin gelu iacob ionica iustin lucretia marcu mihnea narcisa raul relu severin
silvana smaranda stefana teofana timotei vasilisa virginia viorela august speranta roman
""".split())

SURNAMES = frozenset("""
albu andrei anghel apostol avram baciu badea balan barbu bejan bogdan bratu bucur buzatu calin catana cazacu
chiriac chirila ciobanu carstea cirstea cojocaru coman constantin cosma cozma craciun cristea damian diaconu dinca dinu
dobre draghici dragomir dragu dumitru duta ene filip florea gavrila gheorghe gheorghiu ghita grigore grosu ilie ion
ionita iordan irimia lazar lungu lupu manea manole marin matei mihai mihaila mihalcea militaru mitrea mocanu
moldovan moraru musat nastase neacsu neagu nedelcu negru nica nistor oprea pana paraschiv paun pavel petre pintilie
parvu pirvu pop popa preda radu rosu rusu sandu sava serban simion stan stanciu stefan stoian stoica surdu tanase toma
tudor tudose ursu vasile vasiliu vlad vlaicu voicu zaharia zamfir
""".split())

# Given names that are also, bare or articled, a month, a common noun or adjective of everyday Romanian, or the
# one-word name of a Romanian town. Every entry of GIVEN_NAMES was reviewed against this rule. Alone, or next to a
# word that is not surname-like, they are not reported.
AMBIGUOUS = frozenset("""
august aurora camelia constanta doina florica ion liana luminita marin marina mioara narcisa ovidiu paun raul
roman smaranda speranta stela victoria viorica
""".split())

SURNAME_SUFFIXES = ("escu", "eanu", "ianu", "ache", "oiu")

# --- Cues, blockers and stop words (closed word classes, folded) -------------------------------------------

ABBREVIATION_CUES = frozenset("dl dna d-l d-na dra dlui d-lui dnei d-nei dr prof ing av conf lect sf".split())
# Abbreviations (cues and blockers) whose period does not end a sentence.
PERIOD_ABBREVIATIONS = ABBREVIATION_CUES | frozenset("str bd sos".split())
# Abbreviations that are also ordinary words (sos = sauce, SOS, SF = sci-fi) keep their period in title case, `sf`
# also in lower case, and in capitals only when the next word is in capitals too.
_TITLE_CASE_ONLY = frozenset({"sos", "sf"})
# Office nouns used before a name and in forms of address (Doamna Director, Ministrul Sănătății): weak cues, the word
# after them must be a lexicon name or carry a surname suffix.
OFFICE_CUES = frozenset("""
presedinte presedintele director directorul directoare directoarea ministru ministrul profesor doctor judecator
primar primarul inspector comisar
""".split())
TITLE_CUES = ABBREVIATION_CUES - {"sf"} | OFFICE_CUES | frozenset("""
domnul domnului domnule doamna doamnei domnisoara domnisoarei doctorul doctorita profesorul profesoara inginerul
inginera avocatul avocata judecatorul judecatoarea preotul parintele maestrul
""".split())
KIN_CUES = frozenset("""
familia fratele fratelui sora surorii mama mamei tatal tatalui bunicul bunicului bunica bunicii unchiul unchiului
matusa matusii varul varului vara verisoara fiul fiului fiica fiicei sotul sotului sotia sotiei nepotul nepotului
nepoata nepoatei colegul colegului colega colegei vecinul vecinului vecina vecinei prietenul prietenului prietena
prietenei finul fina nasul nasa cumnatul cumnata
""".split())
GENITIVE_CUES = frozenset({"lui"})
CUE_WORDS = TITLE_CUES | KIN_CUES | GENITIVE_CUES | ABBREVIATION_CUES

BLOCKERS = frozenset("""
strada str aleea bulevardul bd calea soseaua piata splaiul intrarea cartierul stadionul sala colegiul liceul
scoala gimnaziul universitatea facultatea academia institutul spitalul clinica policlinica biblioteca muzeul
teatrul opera filarmonica parcul podul gara aeroportul portul comuna satul orasul municipiul judetul regiunea
firma compania societatea fundatia asociatia banca magazinul hotelul restaurantul editura revista ziarul
biserica manastirea catedrala capela premiul festivalul concursul trofeul bursa centrul complexul
sf sfantu sfantul sfanta sfintii sfantului sfintei sfintilor sanziene sos
""".split())
# Genitive forms of the blocker nouns (Școlii Tudor Albescu). Street, place and school names are written with a
# lower-case noun (capătul străzii Tudor Albescu), so these forms block in any case.
PLACE_BLOCKERS = frozenset("""
strazii aleii bulevardului caii soselei pietei splaiului intrarii cartierului parcului comunei satului orasului
municipiului judetului scolii liceului colegiului gimnaziului
""".split())
# The other genitive forms often end a phrase before a name (administratorul firmei Ion Popescu), so they block only
# when capitalised, in an all-caps sentence, or before a quote mark that opens the name (spitalului „Ion Popescu”).
OBLIQUE_BLOCKERS = frozenset("""
stadionului salii universitatii facultatii academiei institutului spitalului clinicii policlinicii bibliotecii
muzeului teatrului operei filarmonicii podului garii aeroportului portului regiunii firmei companiei societatii
fundatiei asociatiei bancii magazinului hotelului restaurantului editurii revistei ziarului bisericii manastirii
catedralei capelei premiului festivalului concursului trofeului bursei centrului complexului
""".split())
# Matched on the original token or its folded form (SRL, Srl, srl), except SA: only in upper case and outside
# all-caps sentences (written "sa", or in capitals, it is usually să). PFA is not a marker: the name of a PFA
# (persoană fizică autorizată) is the person's own name.
ORG_MARKERS = frozenset("SRL SA SNC SCA ONG".split())
_ORG_FOLDED = frozenset("srl snc sca ong".split())
FUNCTION_WORDS = frozenset("""
a al ai ale am ar are as au ca cu cum cand ce cei cel cele ci cine da dar de din dintre dupa e ea ei el ele
este eu fi fie fost in intre iar ii il isi la le li lor ma mai mi ne nici nu o or pe pentru prin sa sau se si
sunt sub ta te tu un una unei unor unui va vor voi
ieri azi astazi maine poimaine acum atunci aici acolo
luni marti miercuri joi vineri sambata duminica
ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie
""".split())
STOP_WORDS = BLOCKERS | PLACE_BLOCKERS | OBLIQUE_BLOCKERS | CUE_WORDS | _ORG_FOLDED | FUNCTION_WORDS | {"pfa"}

# Clitics and short auxiliaries written with a hyphen (l-a, i-am, s-a, întrebat-o): split into separate words.
_CLITICS = frozenset("a ai al am au ati i ii l le li m ma mi n ne o s sa se si t te ti v va".split())


def candidate_bases(folded: str) -> tuple[str, ...]:
    """Forms of one folded token that are looked up in the lexicon (Romanian inflection, documented in README)."""
    bases = [folded]
    for suffix in ("lui", "le", "e"):
        if folded.endswith(suffix) and len(folded) > len(suffix) + 1:
            bases.append(folded[: -len(suffix)])
    if folded.endswith("ei") and len(folded) > 3:
        bases += [folded[:-2] + "a", folded[:-2] + "ea", folded[:-2]]
    if folded.endswith("ai") and len(folded) > 3:
        bases.append(folded[:-2] + "a")
    return tuple(dict.fromkeys(bases))


def _in(words: frozenset[str], folded: str) -> bool:
    return any(b in words for b in candidate_bases(folded))


def in_lexicon(folded: str) -> bool:
    return _in(GIVEN_NAMES, folded) or _in(SURNAMES, folded)


# --- Tokens -----------------------------------------------------------------------------------------------------

class _Token(NamedTuple):
    start: int
    end: int
    text: str
    folded: str
    initial: bool
    sentence_start: bool
    gap: str  # the characters between the previous token and this one
    abbreviation: bool = False  # a listed abbreviation whose following period does not end the sentence


def _words(text: str) -> list[tuple[int, int]]:
    """Letter runs (with combining marks), joined by single hyphens; a linear scan."""
    out, i, n = [], 0, len(text)
    while i < n:
        if not (_is_letter(ord(text[i])) or _is_mark(ord(text[i]))):
            i += 1
            continue
        j = i
        while True:
            while j < n and (_is_letter(ord(text[j])) or _is_mark(ord(text[j]))):
                j += 1
            if j + 1 < n and text[j] == "-" and _is_letter(ord(text[j + 1])):
                j += 1
                continue
            break
        out.append((i, j))
        i = j
    return out


def _split_clitics(text: str, start: int, end: int) -> list[tuple[int, int]]:
    piece = text[start:end]
    if "-" not in piece or fold(piece) in CUE_WORDS:
        return [(start, end)]
    parts, pos = [], start
    for part in piece.split("-"):
        parts.append((pos, pos + len(part)))
        pos += len(part) + 1
    if any(fold(text[s:e]) in _CLITICS for s, e in parts):
        return parts
    return [(start, end)]


def _tokens(text: str) -> list[_Token]:
    raw: list[tuple[int, int]] = []
    for s, e in _words(text):
        raw.extend(_split_clitics(text, s, e))
    tokens: list[_Token] = []
    prev_end = 0
    for index, (s, e) in enumerate(raw):
        word = text[s:e]
        initial = e - s == 1 and _is_upper(word) and e < len(text) and text[e] == "."
        if initial:
            e += 1
        gap = text[prev_end:s]
        if not tokens:
            boundary = True
        else:
            prev = tokens[-1]
            stripped = gap
            if prev.abbreviation and gap.startswith("."):
                stripped = gap[1:]
            boundary = any(c in stripped for c in ".!?:\n\r")
        folded = fold(text[s:e].rstrip("."))
        following = text[raw[index + 1][0]:raw[index + 1][1]] if index + 1 < len(raw) else ""
        abbreviation = _period_abbreviation(word, folded, following)
        tokens.append(_Token(s, e, text[s:e], folded, initial, boundary, gap, abbreviation))
        prev_end = e
    return tokens


def _caps(word: str) -> bool:
    letters = [c for c in word if _is_letter(ord(c))]
    return bool(letters) and all(_is_upper(c) for c in letters)


def _period_abbreviation(word: str, folded: str, following: str) -> bool:
    """Whether a period after this word belongs to it. Words that are also ordinary words (sos = sauce, SOS, SF =
    sci-fi) qualify in title case, in lower case only for `sf`, and in capitals only when the next word is in
    capitals too."""
    if folded not in PERIOD_ABBREVIATIONS:
        return False
    if folded not in _TITLE_CASE_ONLY:
        return True
    if _caps(word):
        return len(following) > 1 and _caps(following)
    return _is_upper(word[0]) or folded == "sf"


_QUOTES = "\"'„”“«»"


def _adjacent(left: _Token, right: _Token, *, after_cue: bool = False, quotes: bool = False) -> bool:
    """Right directly follows left in the same sentence with only spaces between; optionally the period of an
    abbreviation cue, or quotation marks (between a blocker and the proper name it introduces)."""
    gap = right.gap
    if after_cue and left.abbreviation and gap.startswith("."):
        gap = gap[1:]
        if not gap:
            return False
    if quotes:
        gap = "".join(c for c in gap if c not in _QUOTES) or (" " if gap else "")
    return not right.sentence_start and gap != "" and gap.strip(" \t\u00a0\u202f") == ""


def _all_upper(token: _Token) -> bool:
    letters = [c for c in token.text if _is_letter(ord(c))]
    return len(letters) >= 2 and all(_is_upper(c) for c in letters)


def screen(text: str) -> list[Span]:
    """Return person-name candidate spans in ``text`` (profile ``ro-person-v1``), sorted by start."""
    toks = _tokens(text)
    n = len(toks)
    # A sentence written entirely in capitals: capitals carry no information there.
    caps_sentence = [False] * n
    i = 0
    while i < n:
        j = i + 1
        while j < n and not toks[j].sentence_start:
            j += 1
        # One-letter words (E, O, A, I-AM) count as upper case; at least one longer word must be all capitals.
        letters = [c for t in toks[i:j] for c in t.text if _is_letter(ord(c))]
        flag = bool(letters) and all(_is_upper(c) for c in letters) and any(_all_upper(t) for t in toks[i:j])
        for k in range(i, j):
            caps_sentence[k] = flag
        i = j

    def given(k: int) -> bool:
        return _given(toks[k].folded)

    def lexical(k: int) -> bool:
        return given(k) or _surnamish(toks[k].folded)

    def capital(k: int, *, after_cue: bool = False) -> bool:
        """A capitalised word that could be part of a name."""
        t = toks[k]
        if t.initial or t.folded in STOP_WORDS or not _is_upper(t.text[0]):
            return False
        if caps_sentence[k] or _all_upper(t):
            return after_cue or lexical(k)
        return True

    def blocker(k: int, *, marked: bool = False) -> bool:
        """A blocker word; a lower-case OBLIQUE_BLOCKERS form only when ``marked`` (a quote mark opens right at the name)."""
        t = toks[k]
        if t.folded in BLOCKERS or t.folded in PLACE_BLOCKERS:
            return True
        return t.folded in OBLIQUE_BLOCKERS and (marked or _is_upper(t.text[0]) or caps_sentence[k])

    def blocked(a: int, b: int) -> bool:
        """A blocker directly before the run (optionally with one capitalised word between, quotes allowed), or an
        organisation marker directly after it."""
        quoted = toks[a].gap[-1:] != "" and toks[a].gap[-1] in _QUOTES  # a quote mark right before the name
        if a >= 1 and blocker(a - 1, marked=quoted) and _adjacent(toks[a - 1], toks[a], after_cue=True, quotes=True):
            return True
        if a >= 2 and blocker(a - 2) and capital(a - 1) \
                and _adjacent(toks[a - 2], toks[a - 1], after_cue=True, quotes=True) \
                and _adjacent(toks[a - 1], toks[a], quotes=True):
            return True
        # An organisation marker directly after the run, or after one more capitalised word (Ion Popescu Construct SRL).
        for m in (b + 1, b + 2):
            if m >= n or not _adjacent(toks[m - 1], toks[m], quotes=True):
                return False
            head = toks[m].text.split("-")[0]  # SRL-D
            if head == "SA":
                if not caps_sentence[m]:  # in an all-caps sentence SA is usually "să"
                    return True
            elif head in ORG_MARKERS or fold(head) in _ORG_FOLDED:
                return True
            if m == b + 1 and not capital(m):
                return False
        return False

    spans: list[Span] = []
    i = 0
    while i < n:
        t = toks[i]
        found: tuple[int, int, str] | None = None
        nxt = i + 1
        if t.folded in TITLE_CUES or t.folded in KIN_CUES:
            j = i + 1
            if j < n and _adjacent(t, toks[j], after_cue=True) and capital(j, after_cue=True):
                k = j
                while k + 1 < n and k - j < 2 and _adjacent(toks[k], toks[k + 1]) and capital(k + 1):
                    k += 1
                # Weak cues: conf. (also "conform"), an abbreviation in capitals without its period (DNA is also the
                # anticorruption directorate), and office nouns. They need a known or suffixed name after them.
                weak_run = t.folded == "conf" or (t.folded in ABBREVIATION_CUES and _all_upper(t)
                                                  and not toks[j].gap.startswith("."))
                if (not weak_run or any(lexical(m) for m in range(j, k + 1))) \
                        and (t.folded not in OFFICE_CUES or lexical(j)):
                    found = (j, k, R_TITLE if t.folded in TITLE_CUES else R_KIN)
        elif t.folded in GENITIVE_CUES:
            j = i + 1
            if j < n and _adjacent(t, toks[j]) and capital(j) and lexical(j):
                k = j
                while k + 1 < n and k - j < 2 and _adjacent(toks[k], toks[k + 1]) and capital(k + 1) and lexical(k + 1):
                    k += 1
                found = (j, k, R_GENITIVE)
        elif t.initial:
            k = i
            while k + 1 < n and k - i < 2 and toks[k + 1].initial and _adjacent(toks[k], toks[k + 1]):
                k += 1
            if k + 1 < n and _adjacent(toks[k], toks[k + 1]) and capital(k + 1) and _surnamish(toks[k + 1].folded):
                found = (i, k + 1, R_INITIAL)
            else:
                nxt = k + 1  # never rescan a run of initials
        elif capital(i):
            if given(i):
                k = i
                while k + 1 < n and k - i < 1 and _adjacent(toks[k], toks[k + 1]) and capital(k + 1) and given(k + 1) \
                        and k + 2 < n and _adjacent(toks[k + 1], toks[k + 2]) and capital(k + 2):
                    k += 1  # a second given name, only when a surname-like word follows it
                ambiguous = any(_in(AMBIGUOUS, p) for p in t.folded.split("-"))
                if k + 1 < n and _adjacent(toks[k], toks[k + 1]) and capital(k + 1) \
                        and (not ambiguous or _surnamish(toks[k + 1].folded)):
                    found = (i, k + 1, R_GIVEN_SURNAME)
            if found is None and i + 1 < n and _adjacent(t, toks[i + 1]) and capital(i + 1) \
                    and _pair(t.folded, toks[i + 1].folded) \
                    and (not t.sentence_start or lexical(i) or _suffixed(t.folded)):
                found = (i, i + 1, R_SURNAME_PAIR)
            if found is None and given(i) and not any(_in(AMBIGUOUS, p) for p in t.folded.split("-")):
                prev_proper = i >= 1 and _adjacent(toks[i - 1], t) and capital(i - 1) and not lexical(i - 1) \
                    and not toks[i - 1].sentence_start
                if not prev_proper:
                    found = (i, i, R_GIVEN)
        if found is not None:
            a, b, rule = found
            if not blocked(a, b):
                spans.append(Span(KIND, toks[a].start, toks[b].end, rule))
            nxt = b + 1
        i = max(nxt, i + 1)
    return spans


def _given_part(part: str) -> bool:
    # The vocative -le belongs to masculine names (Radule): Sandale and Anale are not Sanda and Ana.
    return any(b in GIVEN_NAMES for b in candidate_bases(part)
               if not (part.endswith("le") and b == part[:-2] and b.endswith("a")))


def _given(folded: str) -> bool:
    """Every hyphenated part is a lexicon given name."""
    return all(_given_part(p) for p in folded.split("-"))


def _suffixed(folded: str, *, genitive: bool = True) -> bool:
    """A word (or hyphenated part) with a high-precision Romanian surname suffix. With ``genitive=False`` the base
    left after removing ``-lui`` does not count: many common nouns end in ``-oiului``/``-eanului`` (Războiului)."""
    return any(base.endswith(s) and len(base) > len(s) + 1
               for part in folded.split("-") for base in candidate_bases(part)
               if genitive or not (part.endswith("lui") and base == part[:-3])
               for s in SURNAME_SUFFIXES)


def _surnamish(folded: str) -> bool:
    """A lexicon surname, or a suffixed word."""
    return any(_in(SURNAMES, part) for part in folded.split("-")) or _suffixed(folded)


def _pair(left: str, right: str) -> bool:
    """Two adjacent capitalised words read as a name: one has a surname suffix, or one is a lexicon surname and the
    other a lexicon given name (a lexicon surname next to an arbitrary capitalised word is too weak). A suffix
    found only after removing the genitive ``-lui`` is not enough on its own (Războiului Rece, Oceanului Atlantic)."""
    if _suffixed(left, genitive=False) or _suffixed(right, genitive=False):
        return True
    return (_surnamish(left) and _given(right)) or (_surnamish(right) and _given(left))
