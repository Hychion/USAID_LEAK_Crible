from usaidviz import parse

EMAIL = """Re: A/AID meeting readout Meta President of Global Affairs
press@usaid.gov USAID Press                                 Monday, June 17, 2024 at 3:22:15 PM Eastern Daylight Time
To: cayogu@usaid.gov Chioma Ayogu
Cc: vzakem@usaid.gov Vera Zakem, kamckenzie@usaid.gov Kayden McKenzie, bethompson@usaid.gov Benjamin
Thompson, drgbureautaskers@usaid.gov DRG Bureau Taskers

 Thanks all, we are not doing a readout for this one.
"""

FWD = EMAIL + "\n" * 45 + """ ---------- Forwarded message ---------
 From: Rowan Reid <           @internews.org>
 Date: Fri, Aug 5, 2022 at 2:46 AM
 Subject: RE: Potential synergies with YouTube
 To: Nils Mueller <nmueller@usaid.gov>
 Cc: Tinaflor Chaingam <tchaingam@usaid.gov>, Brian Hanley <        @internews.org>

 corps du message
"""


def test_date():
    assert parse.parse_date(EMAIL).isoformat() == "2024-06-17"


def test_doc_type():
    assert parse.doc_type("x.pdf", EMAIL) == "email"
    assert parse.doc_type("chatlog-a.pdf", "rien") == "chat"
    assert parse.doc_type("x.pdf", "Rapport\nSommaire") == "document"


def test_header_and_wrapped_cc():
    m = parse.parse_messages(EMAIL)[0]
    assert m["from"] == ("press@usaid.gov", "USAID Press")
    assert m["to"] == [("cayogu@usaid.gov", "Chioma Ayogu")]
    keys = [k for k, _ in m["cc"]]
    assert "bethompson@usaid.gov" in keys and "drgbureautaskers@usaid.gov" in keys
    assert dict(m["cc"])["bethompson@usaid.gov"] == "Benjamin Thompson"


def test_forwarded_and_redacted():
    msgs = parse.parse_messages(FWD)
    fwd = msgs[-1]
    assert fwd["from"] == ("rowan reid@internews.org", "Rowan Reid")  # caviardée -> nom@domaine
    assert ("nmueller@usaid.gov", "Nils Mueller") in fwd["to"]


def test_clean_removes_invisible():
    assert parse.clean("a​b‮c\x00d\n") == "abcd\n"


def test_org_of():
    assert parse.org_of("x@gov.usaid.gov") == "USAID"
    assert parse.org_of("x@internews.org") == "internews.org"
    assert parse.org_of("rowan reid") == ""
