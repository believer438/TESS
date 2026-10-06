import pytest

from core.monitoring.metrics_store import MetricsStore


@pytest.mark.asyncio
async def test_llm_metrics_are_bounded_and_aggregate_without_prompt_content() -> None:
    store = MetricsStore()
    await store.record_llm_request({
        "request_id": "req-1",
        "user_id": "user-1",
        "provider": "openrouter",
        "input_tokens": 12,
        "output_tokens": 4,
        "latency_ms": 100,
        "estimated_cost": 0.0,
        "model_calls": 1,
        "status": "success",
        "prompt": "secret must not be stored",
    })

    summary = await store.llm_summary()
    assert summary["requests"] == 1
    assert summary["model_calls"] == 1
    assert summary["prompt_tokens"] == 12
    assert summary["average_latency_ms"] == 100.0
    assert "prompt" not in summary["recent"][0]


@pytest.mark.asyncio
async def test_llm_metrics_recent_window_is_bounded() -> None:
    store = MetricsStore()
    for index in range(205):
        await store.record_llm_request({"request_id": f"req-{index}", "status": "success"})

    summary = await store.llm_summary(recent_limit=500)
    assert summary["requests"] == 205
    assert len(summary["recent"]) == 200
    assert summary["recent"][0]["request_id"] == "req-5"
