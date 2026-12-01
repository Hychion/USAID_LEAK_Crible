from usaidviz import lexicon


def test_hits_carry_snippet_and_page():
    pages = ["intro", "GC would have concerns due to Hill sensitivities and litigation."]
    hits = lexicon.find_hits(pages)
    cats = {h.category for h in hits}
    assert "discretion" in cats
    h = next(h for h in hits if h.term.startswith("hill sens"))
    assert h.page == 2 and "litigation" in h.snippet


def test_acronyms_are_case_sensitive():
    assert lexicon.find_orgs("the fbi and CISA")["CISA"] == 1
    assert "FBI" not in lexicon.find_orgs("the fbi")


def test_score_monotonic_and_diversity_bonus():
    one = lexicon.score({"discretion": 1})
    many = lexicon.score({"discretion": 20})
    assert many > one and many <= 3.0 * 3.0          # plafond logarithmique
    diverse = lexicon.score({"discretion": 1, "politique": 1, "moderation": 1})
    assert diverse == round(3.0 + 2.0 + 2.0 + 2.0, 2)  # 3 catégories actives -> +2
    assert lexicon.score({}) == 0


def test_countries_ignore_ambiguous_names():
    c = lexicon.find_countries("Georgia and Jordan, but also Sri Lanka and Ukraine")
    assert "Sri Lanka" in c and "Ukraine" in c and len(c) == 2


def test_themes_detected_on_each_axis():
    t = lexicon.find_themes("Our COVID-19 vaccine hesitancy response and local activists in civil society")
    assert t.get("sante_covid", 0) >= 2   # covid-19 + vaccine (+ hesitancy)
    assert t.get("revolution", 0) >= 2     # activists + civil society


def test_themes_are_score_neutral():
    # un thème n'est PAS une catégorie d'attention : il ne doit pas peser sur l'indice
    assert "sante_covid" not in lexicon.CATEGORIES and "revolution" not in lexicon.CATEGORIES
    assert lexicon.score(lexicon.category_counts(["covid vaccine pandemic outbreak"])) == 0
