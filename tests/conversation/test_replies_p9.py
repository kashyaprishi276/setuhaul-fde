"""P9: the D8 reply check in Hindi/Hinglish. Times must be 24-hour ASCII HH:MM digits, compared
exactly. Number-word times, Devanagari digits and AM/PM forms are rejected even when they mean
the supplied time (we require digits, by design).

Seed cases:
- L1 options reply for THR011 / SHP1017 / DRV001: Dock D4 at 13:00, reach the gate by 12:50.
- L6 DRV015 / SHP1015 (THR005): "ETA 6:30" means 18:30, the evening reefer arrival.
"""

from __future__ import annotations

import pytest

from setuhaul.agent import replies

# L1, THR011/SHP1017/DRV001: the code-supplied facts of an options reply.
L1_MUST = ("D4", "13:00", "12:50")


def _time_problems(problems: list[str]) -> list[str]:
    return [p for p in problems if p.startswith("time not in HH:MM digits")]


# ----------------------------------------------------------------- Devanagari digits


def test_devanagari_digits_rejected_even_for_supplied_time():
    # 11:30 supplied, reply writes it in Devanagari digits.
    p = replies.check("आपका स्लॉट D4 पर ११:३० बजे है।", must_include=("D4", "11:30"))
    assert _time_problems(p), p
    assert any("११:३०" in x for x in p)
    assert any("missing time 11:30" in x for x in p)


def test_devanagari_digit_anywhere_rejected():
    p = replies.check("D4 13:00, gate 12:50. विकल्प १", must_include=L1_MUST)
    assert _time_problems(p), p


# ----------------------------------------------------------------- number-word times


@pytest.mark.parametrize(
    "phrase",
    [
        "saade gyarah",
        "dedh baje",
        "paune ek",
        "sawa do",
        "gyarah baje",
        "11 baje",
        "साढ़े ग्यारह",
        "ग्यारह बजे",
        "11 am",
        "at 6 pm",
        "noon",
    ],
)
def test_word_and_bare_hour_times_rejected(phrase):
    # L1 THR011/SHP1017/DRV001: all supplied facts present, plus a non-digit time.
    text = f"Dock D4 13:00 pe aaiye, gate 12:50 tak. Ya {phrase}."
    p = replies.check(text, must_include=L1_MUST)
    assert _time_problems(p), (phrase, p)
    assert any(phrase.split()[-1] in x for x in _time_problems(p)), (phrase, p)


@pytest.mark.parametrize(
    "text",
    [
        "Dock D4 pe ek baje aaiye.",  # 13:00 as "ek baje"
        "Dock D4, 1 pm.",
        "डॉक D4 पर एक बजे आइए।",
        "Dock D4 at one o'clock.",
        "Dock D4 at 1:00 PM.",
    ],
)
def test_word_time_rejected_even_when_it_means_the_supplied_time(text):
    p = replies.check(text, must_include=("D4", "13:00"))
    assert _time_problems(p), (text, p)


# ----------------------------------------------------------------- exact 24h comparison


def test_12h_form_of_supplied_evening_time_rejected():
    # L6 DRV015/SHP1015 "ETA 6:30" is 18:30. A reply must say 18:30, not 6:30.
    must = ("D5", "18:30")
    p = replies.check("Reefer dock D5 par 6:30 tak pahunchiye.", must_include=must)
    assert any("missing time 18:30" in x for x in p), p
    assert any("unsupplied time 6:30" in x for x in p), p
    p = replies.check("Reefer dock D5 at 6:30 PM.", must_include=must)
    assert p, p
    assert replies.check("Reefer dock D5 par 18:30 tak pahunchiye.", must_include=must) == []


def test_12h_form_of_allowed_extra_rejected():
    # The driver's own 18:30 (allowed_extra) may be echoed only as 18:30.
    p = replies.check("D5 18:30. Aapne 6:30 kaha tha.", ("D5", "18:30"), ("18:30",))
    assert any("unsupplied time 6:30" in x for x in p), p


def test_morning_time_does_not_match_evening():
    p = replies.check("D4 at 01:00", must_include=("D4", "13:00"))
    assert any("unsupplied time 01:00" in x for x in p), p


# ----------------------------------------------------------------- no false positives


def test_correct_hindi_devanagari_reply_accepted():
    text = (
        "आपके लिए एक स्लॉट खाली है: डॉक D4, 13:00 बजे। गेट पर 12:50 तक पहुँचिए।\n"
        "दो और विकल्प चाहिए तो बताइए। होल्ड करने के लिए 1 भेजिए।"
    )
    assert replies.check(text, must_include=L1_MUST) == []


def test_correct_hinglish_reply_accepted():
    text = (
        "Aapke liye ek slot free hai: Dock D4, 13:00 baje. Gate pe 12:50 tak pahunchiye.\n"
        "Do options aur chahiye? Teen number wala bhi dekh sakte hain. Hold ke liye 1 bhejiye."
    )
    assert replies.check(text, must_include=L1_MUST) == []


@pytest.mark.parametrize(
    "text",
    [
        "ek slot free hai: D4 13:00, gate 12:50",
        "do options hain: D4 13:00, gate 12:50",
        "teen number dabaiye. D4 13:00, gate 12:50",
        "एक स्लॉट: D4 13:00, गेट 12:50",
        "दो विकल्प: D4 13:00, गेट 12:50",
        "This afternoon: D4 13:00, gate by 12:50. I am holding nothing yet.",
        "D4 13:00, gate 12:50. Unloading takes about 2 hours.",
        "D4 13:00, gate 12:50. Aap dedh ghante late ho, koi baat nahi.",
        "Kitne baje pahunchoge? D4 13:00, gate 12:50.",
    ],
)
def test_counts_and_ordinary_words_are_not_times(text):
    assert replies.check(text, must_include=L1_MUST) == [], text


def test_hhmm_followed_by_baje_is_fine():
    assert replies.check("D4 13:00 baje, gate 12:50 tak", must_include=L1_MUST) == []
    assert replies.check("D4 13:00 बजे, गेट 12:50 तक", must_include=L1_MUST) == []


# ----------------------------------------------------------------- template regression


TEMPLATE_CONTENTS = [
    {
        "kind": "options",
        "options": [
            {"n": 1, "dock": "D4", "start": "13:00", "report_by": "12:50"},
            {"n": 2, "dock": "D1", "start": "15:00", "report_by": "14:50"},
        ],
    },
    {"kind": "held", "dock": "D4", "start": "13:00", "expires": "12:20"},
    {"kind": "confirmed", "dock": "D4", "start": "13:00", "report_by": "12:50"},
    {
        "kind": "taken",
        "dock": "D2",
        "start": "12:00",
        "reason": "it was just booked by another truck",
        "options": [{"n": 1, "dock": "D4", "start": "13:00", "report_by": "12:50"}],
    },
    {"kind": "taken"},
    {"kind": "escalated", "recipient": "Anita Joshi (shift manager)", "urgent": True},
    {
        "kind": "ask_shipment",
        "candidates": [
            {"n": 1, "shipment_id": "SHP1004", "facility": "Jaipur", "eta": "09:20"},
            {"n": 2, "shipment_id": "SHP1017", "facility": "Jaipur", "eta": "18:30"},
        ],
    },
    {"kind": "status", "dock": "D5", "start": "18:30", "status": "CONFIRMED"},
    {"kind": "status"},
    {"kind": "limit"},
    {"kind": "clarify"},
]


@pytest.mark.parametrize("content", TEMPLATE_CONTENTS, ids=lambda c: c["kind"])
@pytest.mark.parametrize("language", ["en", "hi", "hinglish"])
def test_every_template_still_passes_check(content, language):
    text = replies.template(content, language)
    assert replies.check(text, replies.required_facts(content)) == []
