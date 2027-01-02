from livestream_analyst.summarization import stock_dictionary


def test_finds_english_alias_case_insensitively():
    hits = stock_dictionary.find_mentions("RELIANCE shares gained today")
    assert ("Reliance Industries", "reliance") in hits


def test_finds_hindi_devanagari_alias():
    hits = stock_dictionary.find_mentions("आज रिलायंस के शेयर मे तेजी रही")
    assert ("Reliance Industries", "रिलायंस") in hits


def test_no_false_positive_on_unrelated_text():
    hits = stock_dictionary.find_mentions("आज मौसम बहुत अच्छा है")
    assert hits == []


def test_multiple_companies_each_reported_once():
    hits = stock_dictionary.find_mentions("TCS and Infosys both rallied; TCS led the gains")
    companies = [c for c, _alias in hits]
    assert companies.count("Tata Consultancy Services") == 1
    assert companies.count("Infosys") == 1


def test_does_not_match_substring_inside_another_word():
    hits = stock_dictionary.find_mentions("the hullabaloo continued")
    assert hits == []
