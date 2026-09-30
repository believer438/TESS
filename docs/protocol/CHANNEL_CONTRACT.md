# TESS Channel Contract v0.1

Cette frontière normalise les messages entrants provenant du webchat, SMS,
WhatsApp ou voix avant leur passage par l'Orchestrator. Un fournisseur ne peut
jamais appeler directement un agent.

## Message canonique

```json
{
  "provider": "twilio",
  "channel": "sms",
  "external_message_id": "SM-123",
  "sender": "+243...",
  "text": "Bonjour TESS",
  "locale": "fr-FR",
  "metadata": {}
}
```

Les doublons sont rejetés par `provider + channel + external_message_id`.
Les webhooks doivent d'abord passer la vérification HMAC et l'anti-rejeu.

## Sortie Phase 0

Le message est routé vers TESS et reçoit une réponse orchestrée. La sortie
contient explicitement `outbound_delivery.status=NOT_SENT` tant qu'aucun
provider de sortie autorisé et confirmé n'est configuré. Une réponse TESS ne
doit donc jamais être interprétée comme un SMS, un appel ou un message
WhatsApp réellement livré.

Les formes Twilio (`MessageSid`, `From`, `Body`) et WhatsApp Cloud
(`entry[].changes[].value.messages[]`) sont supportées par le normaliseur.
