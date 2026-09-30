import { createAgentStub } from "../base/create-agent-stub.js";

export const emergencyAgent = createAgentStub({
  id: "emergency-agent",
  name: "Emergency Agent",
  domain: "emergency",
  description: "Gestion des urgences, coordination secours et alertes P0.",
  permissions: ["emergency:*"],
  tools: ["alert_services", "locate_incident", "dispatch_unit"],
  priority_handling: ["P0", "P1"],
  risk_level: "CRITICAL",
  has_mini_orchestrator: true,
  keywords: ["urgence", "emergency", "secours", "danger", "accident"],
  acceptMessage: "Urgence détectée — activation du protocole d'intervention.",
});

export const fireAgent = createAgentStub({
  id: "fire-agent",
  name: "Fire Agent",
  domain: "emergency",
  description: "Incendies, évacuation et coordination pompiers.",
  permissions: ["emergency:fire"],
  tools: ["report_fire", "evacuation_plan", "contact_fire_department"],
  priority_handling: ["P0"],
  risk_level: "CRITICAL",
  keywords: ["incendie", "fire", "feu", "pompier", "fumée"],
  acceptMessage: "Alerte incendie — localisation et contact services requis.",
});

export const medicalAgent = createAgentStub({
  id: "medical-agent",
  name: "Medical Agent",
  domain: "medical",
  description: "Urgences médicales, orientation santé et hôpitaux.",
  permissions: ["medical:*"],
  tools: ["triage", "find_hospital", "request_ambulance"],
  priority_handling: ["P0", "P1", "P2"],
  risk_level: "CRITICAL",
  keywords: ["médical", "medical", "ambulance", "hôpital", "hospital", "santé", "malade"],
  acceptMessage: "Demande médicale reçue — évaluation du niveau d'urgence.",
});
