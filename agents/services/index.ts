import { createAgentStub } from "../base/create-agent-stub.js";

export const universityAgent = createAgentStub({ id: "university-agent", name: "University Agent", domain: "education", description: "Services universitaires.", keywords: ["université", "university"] });
export const commerceAgent = createAgentStub({ id: "commerce-agent", name: "Commerce Agent", domain: "commerce", description: "Services commerce.", keywords: ["achat", "commande", "commerce"] });
export const bankingAgent = createAgentStub({ id: "banking-agent", name: "Banking Agent", domain: "banking", description: "Services bancaires simulés.", permissions: ["banking:read"], keywords: ["banque", "solde", "compte"], risk_level: "HIGH" });
export const homeAgent = createAgentStub({ id: "home-agent", name: "Home Agent", domain: "home", description: "Services maison et IoT.", keywords: ["maison", "appareil", "lampe"] });
export const communicationAgent = createAgentStub({ id: "communication-agent", name: "Communication Agent", domain: "communication", description: "Notifications et communication.", keywords: ["message", "notification", "sms"] });
export const legalAgent = createAgentStub({ id: "legal-agent", name: "Legal Agent", domain: "legal", description: "Orientation juridique.", keywords: ["juridique", "droit", "avocat"] });
