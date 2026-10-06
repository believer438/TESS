from core.knowledge.gate import assess_grounding, requires_grounding, safe_unknown_answer


def test_technical_question_requires_grounding():
    assert requires_grounding("Quel port utilise l'API TESS ?")


def test_unrelated_chat_is_not_gated():
    assert not requires_grounding("Bonjour, comment vas-tu ?")
    assert not requires_grounding("Qui es-tu, TESS ?")
    assert not requires_grounding("Comment vous allez, TESS ?")


def test_general_capability_question_is_not_technical_grounding():
    assert not requires_grounding("Qu'est-ce que tu peux faire ?")


def test_verified_runtime_evidence_is_accepted():
    result = assess_grounding(
        "Quel modèle utilise TESS ?",
        [{
            "id": "runtime-model",
            "content": "Modèle actif",
            "metadata": {
                "knowledge_id": "tess.runtime.ai_gateway",
                "source_type": "runtime_authoritative",
                "verification_status": "verified",
                "knowledge_status": "active",
            },
        }],
    )
    assert result.has_authoritative_evidence
    assert not result.must_admit_unknown


def test_missing_evidence_forces_honest_unknown_answer():
    result = assess_grounding("Quel port utilise TESS ?", [])
    assert result.must_admit_unknown
    assert "ne peux pas confirmer" in safe_unknown_answer(result)
