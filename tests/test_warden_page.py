"""The Warden page must agree with the saved records and with the pipeline."""

import json

from fastapi.testclient import TestClient
import pytest

from api.main import app
from app_info import REPO_URL
from pipeline import process_pdf
from render import table_json
from rules import LayoutRules, RulePatch
from warden.gate import Baseline, Incident, gate, read
from warden.scenarios import initial_rules, load_scenario, load_statement
from web.warden import SAVED, warden_html


def saved(name: str) -> dict:
    return json.loads((SAVED / f"{name}.json").read_text(encoding="utf-8"))


def output(run: dict, name: str, index: int = -1) -> dict:
    return [step["output"] for step in run["steps"] if step["name"] == name][index]


def test_page_and_records_are_served():
    client = TestClient(app)
    page = client.get("/warden")
    assert page.status_code == 200
    assert "{{" not in page.text
    assert "Waiting for human approval" in page.text and "does not call a model" in page.text
    assert "switched off footnote recognition on purpose" in page.text
    assert "supplied by us as a control" in page.text
    for name in ("footnote_drift", "heading_rename"):
        assert client.get(f"/warden/{name}.json").json() == saved(name)
    assert client.get("/warden/other.json").status_code == 422
    assert 'href="/warden"' in client.get("/").text


def test_both_pages_link_to_the_source_and_name_the_license():
    client = TestClient(app)
    for path in ("/", "/warden"):
        text = client.get(path).text
        assert f'href="{REPO_URL}"' in text and "AGPL-3.0" in text and "{{" not in text


def test_records_end_at_the_human_gate_and_hold_no_local_paths():
    for name in ("footnote_drift", "heading_rename"):
        run = saved(name)
        assert run["stop_reason"] == "human_gate"
        assert run["steps"][-1]["output"]["status"] == "awaiting_approval"
        text = (SAVED / f"{name}.json").read_text(encoding="utf-8")
        assert not any(part in text for part in ("/Users/", "/home/", "/private/"))


@pytest.mark.parametrize("name", ["footnote_drift", "heading_rename"])
def test_current_gate_repeats_every_recorded_verdict(name):
    scenario, rules, run = load_scenario(name), initial_rules(name), saved(name)
    incident = Incident(scenario.target, rules, read(scenario.target, rules))
    baselines = tuple(Baseline(item, read(item, rules)) for item in scenario.references)
    proposals = [step["output"]["patch"] for step in run["steps"] if step["name"] == "Submit diagnosis"]
    verdicts = [step["output"] for step in run["steps"] if step["name"] == "Test the patch"]
    assert len(proposals) == len(verdicts) > 0
    for patch, recorded in zip(proposals, verdicts, strict=True):
        result = gate(incident, baselines, RulePatch.model_validate_json(json.dumps(patch)))
        assert list(result.reasons) == recorded["reasons"]
        assert {month: reading.counts() for month, reading in result.months} == recorded["months"]
    assert result.rules.model_dump(mode="json") == run["steps"][-1]["output"]["candidate"]


def test_shown_footnote_reading_matches_the_pipeline():
    run = saved("footnote_drift")
    rules = LayoutRules.model_validate_json(json.dumps(output(run, "Await human approval")["candidate"]))
    tables, _ = process_pdf(load_statement("202503").pdf, rules=rules)
    text = [json.loads(json.dumps(table_json(table), default=str)) for table in tables]
    found = []

    def walk(value):
        if isinstance(value, dict):
            if value.get("source_text") == "1222,704":
                found.append((value["value"], value["status"]))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(text)
    assert set(found) == {(222704, "arithmetic_checked")}


def test_first_heading_proposal_fails_every_month_except_the_target():
    months = output(saved("heading_rename"), "Test the patch", 0)["months"]
    assert {month for month, result in months.items() if result["rejection"]} == set(months) - {"202508"}
    html = warden_html()
    assert html.count(">Refused<") == 10 and "broke 5 months that used to work" in html
