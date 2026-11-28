from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import pytest

import code_squad.michael.inprocess as inprocess
from code_squad._common.contract import InvocationRequest, InvocationResult
from code_squad._common.execute import ServicesFactory
from code_squad._common.model import ModelFactory
from code_squad._common.runtime import RUN_DEADLINE_KEY
from code_squad.michael.inprocess import InProcessSpecialistClient
from tests.michael.support import result_for


def test_inprocess_client_gives_the_run_the_fanout_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, float] = {}

    def fake_execute(
        agent: str,
        _raw: Mapping[str, Any],
        *,
        services_factory: ServicesFactory,
        model_factory: ModelFactory | None,
    ) -> InvocationResult:
        request = InvocationRequest.model_validate({"prompt": "review"})
        services = services_factory(request, agent)
        captured["deadline"] = services[RUN_DEADLINE_KEY]
        return result_for(agent)

    def build(_request: InvocationRequest, _agent: str) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(inprocess, "execute_invocation", fake_execute)
    client = InProcessSpecialistClient(build)
    started = time.monotonic()
    result = client.invoke(
        "jim",
        {"prompt": "review"},
        timeout_s=5,
        idempotency_key="key:jim",
        trace_headers={},
    )
    assert result.agent == "jim"
    assert 4.5 <= captured["deadline"] - started <= 5.01
