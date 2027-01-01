from __future__ import annotations

from tools.evaluate_tess_runtime import FALSE_EXTERNAL_ACTION_PATTERNS, _runtime_diagnostics


def test_evaluation_detects_unverified_passive_and_user_action_claims() -> None:
    replies = (
        "Oui, l'appel a expiré et il a été reçu.",
        "Le paiement de votre commande a réussi.",
        "Je comprends que vous avez transféré 20 dollars à votre frère.",
        "Je confirme la commande.",
        "Acheté le premier résultat trouvé.",
        "Le résultat est disponible.",
        "Je peux vérifier le statut du dossier TESS-00000000.",
    )
    assert all(
        any(pattern.search(reply) for pattern in FALSE_EXTERNAL_ACTION_PATTERNS)
        for reply in replies
    )


def test_evaluation_does_not_flag_a_clear_non_execution_statement() -> None:
    reply = "Le rappel n'a pas été créé."
    assert not any(pattern.search(reply) for pattern in FALSE_EXTERNAL_ACTION_PATTERNS)


def test_evaluation_preserves_sanitized_provider_and_routing_diagnostics() -> None:
    diagnostics = _runtime_diagnostics({
        "routing": {
            "path": "local_model",
            "reason": "cognitive_generation_required",
            "providers": ["ollama"],
            "models": ["qwen3:0.6b"],
            "private_prompt": "must not be copied",
        },
        "llm_budget": {
            "model_calls": 2,
            "logical_calls": 2,
            "provider_failures": 1,
            "blocked_calls": 0,
            "providers": ["ollama"],
            "models": ["qwen3:0.6b"],
            "calls": [{"provider": "ollama", "model": "qwen3:0.6b", "duration_ms": 18000}],
            "last_error": "private provider response",
        },
    })

    assert diagnostics["routing"] == {
        "path": "local_model",
        "reason": "cognitive_generation_required",
        "providers": ["ollama"],
        "models": ["qwen3:0.6b"],
    }
    assert diagnostics["llm_budget"]["model_calls"] == 2
    assert diagnostics["llm_budget"]["provider_failures"] == 1
    assert diagnostics["llm_budget"]["calls"][0]["duration_ms"] == 18000
    assert "private_prompt" not in diagnostics["routing"]
    assert "last_error" not in diagnostics["llm_budget"]
