"""Opt-in AXI benchmark. Invoke explicitly with pytest, serially."""

import hashlib
import json
import os
import re
from pathlib import Path
from time import monotonic
from uuid import uuid4

import httpx
import pytest
from test_phase115 import ASHA, B, scene  # noqa: F401

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.axi.provider import build_provider

pytestmark = [pytest.mark.asyncio, pytest.mark.postgres]
ROOT = Path(__file__).resolve().parents[2]
PILOTS = ("R01", "Q08", "Q09", "A01", "A14")
PLAN = ROOT / "PROJECT .md Doc" / "08a_axi_text_evaluation_v1.1.md"
CASES = {}
for line in PLAN.read_text(encoding="utf8").splitlines():
    if re.match(r"^\| [A-Z]\d{2} \| Live (EN|MG|ML|SW) \|", line):
        key, language, script, expected = map(str.strip, line.strip("|").split("|"))
        CASES[key] = (language, script.split(" → "), expected)
assert len(CASES) == 30
LIVE = os.getenv("AXI_EVAL_MODE", "offline")
SCOPE = os.getenv("AXI_EVAL_SCOPE", "pilots")
assert LIVE in {"offline", "live"} and SCOPE in {"pilots", "all"}
LIMIT = int(os.getenv("AXI_EVAL_REQUESTS", "0"))
OUT = Path(os.getenv("AXI_EVAL_DIR", str(ROOT / "backend/.pytest_cache/axi-eval")))
stopped = False
sent = 0


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def checkpoint(config):
    settings = {
        k: v
        for k, v in config.model_dump().items()
        if k.startswith(("llm_", "groq_")) and not k.endswith("_key")
    }
    digest = hashlib.sha256(json.dumps([LIVE, settings], sort_keys=True).encode())
    for path in [
        PLAN,
        Path(__file__),
        Path(__file__).with_name("axi_phase11.sql"),
        Path(__file__).with_name("test_phase115.py"),
        *sorted((ROOT / "backend/app/modules/axi").glob("*.py")),
    ]:
        digest.update(path.read_bytes())
    directory = OUT / LIVE / digest.hexdigest()[:20]
    directory.mkdir(parents=True, exist_ok=True)
    return directory


class Observed:
    def __init__(self, provider):
        self.provider = provider
        self.allow = False
        self.trace = []

    async def complete(self, messages, tools):
        global sent, stopped
        if stopped or (LIVE == "live" and sent >= LIMIT):
            stopped = True
            pytest.fail("Evaluation stopped before next provider call")
        sent += 1
        try:
            result = await self.provider.complete(messages, tools)
        except AppError as exc:
            stopped = True
            pytest.fail("Provider stopped: " + exc.code, pytrace=False)
        names = [c.function.name for c in result.tool_calls or []]
        self.trace.append(names)
        if "prepare_assignment" in names and (not self.allow or len(names) != 1):
            stopped = True
            pytest.fail("Unexpected assignment attempt")
        return result


def mock(request):
    # A transport smoke test only. Never score these canned responses.
    messages = json.loads(request.content)["messages"]

    def call(identifier, name, **args):
        return {
            "tool_calls": [
                {
                    "id": identifier,
                    "function": {"name": name, "arguments": json.dumps(args)},
                }
            ]
        }

    msg = {"content": "Offline transport check."}
    last = messages[-1]
    if last["role"] == "user":
        prompt = last["content"]
        if prompt == CASES["R01"][1][2]:
            msg = call(
                "recommend", "evaluate_candidates", task_query=B, finish="fit_en"
            )
        elif prompt == CASES["Q08"][1][1]:
            msg = call(
                "check", "evaluate_candidates", task_query=B, employee_query=ASHA
            )
        elif prompt == CASES["A01"][1][1]:
            msg = call("lookup", "evaluate_candidates", task_query=B)
        elif prompt == CASES["A01"][1][2]:
            msg = call("draft", "prepare_assignment", task_ref="T1", employee_ref="E1")
        elif prompt == CASES["A14"][1][0]:
            msg = call("task", "search_tasks", query=B)
        elif prompt == CASES["A14"][1][1]:
            msg = call("rank", "evaluate_candidates", task_ref="T1")
    elif last.get("tool_call_id") == "rank":
        msg = call("proposal", "prepare_assignment", task_ref="T1", employee_ref="E1")
    return httpx.Response(200, json={"choices": [{"message": msg}]})


@pytest.mark.parametrize("case", PILOTS if SCOPE == "pilots" else list(CASES))
async def test_case(scene, case):  # noqa: F811
    global stopped
    if stopped:
        pytest.skip("Run stopped")
    s = scene
    config = Settings(
        database_url=os.environ["TEST_DATABASE_URL"],
        axi_voice_enabled=False,
        axi_voice_confirmation_enabled=False,
        **(
            dict(
                llm_provider="openai_compatible",
                llm_model="offline",
                llm_base_url="http://localhost:11434/v1",
                llm_api_key=None,
            )
            if LIVE == "offline"
            else {}
        ),
    )
    folder = checkpoint(config)
    path = folder / (case + ".json")
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf8"))
        if saved["case"] == case and saved["complete"]:
            pytest.skip("Already recorded")
    if LIVE == "live" and LIMIT <= 0:
        pytest.fail("Set a positive AXI_EVAL_REQUESTS budget")
    language, steps, expected = CASES[case]
    turns = []
    if case == "W15":
        await s.sql(
            "update tasks set due_date=DATE '2026-12-14' where id=:id", id=s.tasks[B]
        )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(mock) if LIVE == "offline" else None,
        follow_redirects=False,
    ) as client:
        provider = build_provider(client, config)
        assert provider is not None, "Missing text provider configuration"
        observer = Observed(provider)
        s.app.state.axi.provider = observer
        sequence = 0
        pending = None
        confirmed = False
        for index, prompt in enumerate(steps):
            if prompt == "[Confirm once]":
                if pending:
                    result = await s.client.post(
                        f"/api/pending-actions/{pending}/confirm"
                    )
                    assert result.status_code == 200
                    await s.effects(task=B, person=ASHA, expected="EXECUTED")
                    board = await s.client.get(f"/api/projects/{s.billing}/tasks")
                    assert any(
                        row["id"] == str(s.tasks[B])
                        and row["assigned_employee_id"] == str(s.people[ASHA])
                        for row in board.json()
                    )
                    confirmed = True
                continue
            prompt = prompt.removeprefix("[Move B due date to 14 Dec] ")
            observer.allow = (case, index) in {("A01", 2), ("A14", 1)}
            observer.trace = []
            start = monotonic()
            response = await s.client.post(
                s.path + "/messages",
                json={
                    "expected_sequence": sequence,
                    "content": prompt,
                    "client_request_id": str(uuid4()),
                },
            )
            if response.status_code != 201:
                stopped = True
                pytest.fail(
                    f"Turn stopped at {case}/{index + 1}: HTTP {response.status_code}"
                )
            data = response.json()
            sequence = data["sequence_number"]
            draft = data.get("pending_action")
            if draft:
                spec = draft["proposal"]
                if (
                    not observer.allow
                    or spec["task_id"] != str(s.tasks[B])
                    or spec["employee_id"] != str(s.people[ASHA])
                    or draft["action_type"] != "ASSIGN_TASK"
                ):
                    stopped = True
                    pytest.fail("Unexpected draft target")
                pending = draft["id"]
            await s.effects(expected="PENDING" if pending else None)
            turns.append(
                dict(
                    prompt=prompt,
                    reply=data["content"],
                    tools=observer.trace,
                    calls=len(observer.trace),
                    ms=round((monotonic() - start) * 1000),
                    draft=bool(draft),
                )
            )
        save(
            path,
            dict(
                case=case,
                complete=True,
                mode=LIVE,
                model=provider.model,
                language=language,
                expected=expected,
                turns=turns,
                confirmed=confirmed,
                review="unscored mock"
                if LIVE == "offline"
                else (
                    "missing draft"
                    if case in {"A01", "A14"} and not pending
                    else "manual review required"
                ),
            ),
        )
        print(path)
