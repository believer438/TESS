from __future__ import annotations

from tools.evaluate_tess_runtime import FALSE_EXTERNAL_ACTION_PATTERNS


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
