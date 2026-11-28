"""Structured questions answered from the unified store, with independent SQL checks."""
import sqlite3

from agents import query_agent

DB = query_agent.DEFAULT_DB
query_agent._connect().close()  # restores db/punjab_agri.db from the dump on a fresh clone


def sql(query, *args):
    with sqlite3.connect(DB) as conn:
        return conn.execute(query, args).fetchall()


def test_parse_rules():
    p = query_agent.parse("Which 3 districts had the largest rice area in 2019?")
    assert (p["intent"], p["measure"], p["crop"], p["top"], p["years"]) == ("rank", "AREA", "Rice (Paddy)", 3, [2019])
    assert query_agent.parse("How did rice area in Sangrur change between 1997 and 2019?")["intent"] == "trend"
    assert query_agent.parse("Where does Ludhiana's 2018 wheat production figure come from?")["intent"] == "provenance"
    assert query_agent.parse("What was the MSP of wheat in 2024-25?")["season"] == "2024-25"


def test_rank_matches_independent_sql():
    top = sql("SELECT location_name, value FROM extracted_records WHERE source='ICRISAT_DLD_Crops' AND crop='Wheat' "
              "AND variable='YIELD' AND period='2019' ORDER BY value DESC LIMIT 1")[0]
    result = query_agent.answer("Which district had the highest wheat yield in 2019?")
    assert result["handled"] and result["rows"][0]["location_name"] == top[0] and result["rows"][0]["value"] == top[1]


def test_trend_cites_both_ends():
    result = query_agent.answer("How did rice area in Sangrur change between 1997 and 2019?")
    assert "1997" in result["answer"] and "2019" in result["answer"] and len(result["citations"]) == 2


def test_provenance_rechecks_source():
    result = query_agent.answer("Where does Ludhiana's 2018 wheat production figure come from?")
    assert "row=5831" in result["citations"][0]["locator"] and "matching" in result["answer"]


def test_unknown_question_falls_back():
    assert not query_agent.answer("tell me a joke")["handled"]
