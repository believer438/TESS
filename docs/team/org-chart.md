# Organigramme TESS — Agents par domaine

## Structure entreprise (Mermaid)

```mermaid
flowchart TB
    subgraph USER["Couche utilisateur"]
        MOB[TESS Mobile]
        WEB[TESS Web / Admin / Operator]
    end

    subgraph CORE["Squad Core / Platform"]
        REA[reasoning-agent]
        PLA[planning-agent]
        CTX[context-agent]
        MEM[memory-agent]
        SEC[security-agent]
        AUD[audit-agent]
        DET[detail-agent]
    end

    subgraph ORCH["Orchestration centrale"]
        O[TESS Orchestrator]
        POL[Policy Engine]
        PER[Permission Engine]
    end

    subgraph EMERG["Squad Urgence & Sécurité"]
        EA[emergency-agent]
        FA[fire-agent]
        MA[medical-agent]
        LA[location-agent]
        CA[communication-agent]
        CCA[crisis-communication-agent]
    end

    subgraph GEO["Squad Geo / Ville"]
        VO[ville-orchestrator]
        TA[traffic-agent]
        MO[mobility-agent]
        MP[mapping-agent]
        LK[local-knowledge-agent]
        IA[infrastructure-agent]
        WA[weather-agent]
    end

    subgraph COMM["Squad Voice / Communication"]
        CO[communication-orchestrator]
        CL[call-agent]
        MS[messaging-agent]
        TR[translation-agent]
        NT[notification-agent]
    end

    subgraph LEGAL["Squad Juridique"]
        JO[juridique-orchestrator]
        LG[legal-agent]
        CP[complaint-agent]
        CM[case-management-agent]
    end

    subgraph FIN["Squad Integrations / Finance"]
        FO[finance-orchestrator]
        BK[banking-agent]
        PY[payment-agent]
        FD[fraud-detection-agent]
    end

    subgraph HOME["Squad Home / IoT"]
        HO[maison-orchestrator]
        HM[home-agent]
        IO[iot-agent]
        DV[device-agent]
    end

    subgraph EDU["Squad Education"]
        EO[education-orchestrator]
        UN[university-agent]
        SC[school-agent]
        ST[student-agent]
        AC[academic-agent]
    end

    subgraph COM["Squad Commerce"]
        XO[commerce-orchestrator]
        MK[marketplace-agent]
        PS[product-search-agent]
        OR[order-agent]
        DL[delivery-agent]
    end

    subgraph SRE["Squad Security / Infra"]
        SO[surveillance-orchestrator]
        HM2[health-monitor-agent]
        SM[system-monitor-agent]
        MM[mission-monitor-agent]
        SEM[security-monitor-agent]
        WD[watchdog-agent]
    end

    MOB --> O
    WEB --> O
    O --> POL
    O --> PER
    O --> CORE
    O --> EA
    O --> VO
    O --> CO
    O --> JO
    O --> FO
    O --> HO
    O --> EO
    O --> XO
    O --> SO

    EA --> FA
    EA --> MA
    EA --> LA
    VO --> TA
    VO --> MO
    VO --> MP
    CO --> CL
    JO --> LG
    FO --> BK
    HO --> HM
    EO --> UN
    XO --> PS
    SO --> HM2
```

## Mini-orchestrateurs domaine

| Orchestrateur | Domaine | Membres |
|---------------|---------|---------|
| `emergency-agent` | Urgence | fire, medical, location, communication, crisis-communication |
| `ville-orchestrator` | Ville | traffic, mobility, mapping, local-knowledge, infrastructure, weather |
| `communication-orchestrator` | Communication | call, messaging, translation, notification |
| `juridique-orchestrator` | Juridique | legal, complaint, case-management |
| `finance-orchestrator` | Finance | banking, payment, fraud-detection |
| `maison-orchestrator` | Maison | home, iot, device |
| `education-orchestrator` | Education | university, school, student, academic |
| `commerce-orchestrator` | Commerce | marketplace, product-search, order, delivery |
| `surveillance-orchestrator` | Surveillance | health-monitor, system-monitor, mission-monitor, security-monitor, watchdog |

## Agents transverses (hors domaine métier)

- **mobile-agent** — interface TessSheet et routage UI mobile
- **analytics-agent** — métriques et tendances plateforme
- **agriculture-agent**, **transport-agent**, **government-agent**, **tourism-agent** — extensions domaine (Phase 2+)
- **tess-live-agent**, **edge-agent**, **drone-agent** — intelligence urbaine avancée (Phase 5+)
