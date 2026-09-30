import { createAgentStub } from "../base/create-agent-stub.js";

export const trafficAgent = createAgentStub({
  id: "traffic-agent",
  name: "Traffic Agent",
  domain: "traffic",
  description: "Trafic routier, embouteillages et itinéraires alternatifs.",
  permissions: ["traffic:read", "traffic:report"],
  tools: ["get_traffic_status", "report_incident", "suggest_route"],
  keywords: ["trafic", "traffic", "embouteillage", "route", "circulation"],
  risk_level: "MEDIUM",
});

export const mappingAgent = createAgentStub({
  id: "mapping-agent",
  name: "Mapping Agent",
  domain: "mapping",
  description: "Cartographie, POI et données géographiques locales.",
  permissions: ["mapping:read"],
  tools: ["geocode", "search_poi", "get_map_tile"],
  keywords: ["carte", "map", "lieu", "adresse", "géolocalisation"],
  risk_level: "LOW",
});

export const locationAgent = createAgentStub({
  id: "location-agent",
  name: "Location Agent",
  domain: "mapping",
  description: "Localisation utilisateur, navigation et proximité.",
  permissions: ["location:read"],
  tools: ["get_user_location", "calculate_route", "nearby_search"],
  keywords: ["où", "navigation", "naviguer", "proximité", "localisation"],
  risk_level: "LOW",
});
