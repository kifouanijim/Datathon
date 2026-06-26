"""
================================================================================
 AGENT STRAT3 — Stratège de communication & rapport de crise
================================================================================
Rôle dans le pipeline Crisis Radar IA :
- Reçoit une synthèse de crise issue de l'orchestrateur / Agent 1 / Agent 2.
- Analyse la situation avec un LLM si disponible, sinon avec un moteur template.
- Génère un rapport Markdown actionnable pour la cellule de crise.
- Peut être utilisé en CLI, import Python, ou API FastAPI.

Modes :
- template : autonome, aucune clé API, idéal pour démo fiable.
- groq     : utilise GROQ_API_KEY + modèle Llama via Groq.

Installation minimale démo : aucune dépendance hors stdlib.
Installation LLM/API optionnelle : pip install groq python-dotenv fastapi uvicorn pydantic
================================================================================
"""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional


# =============================================================================
# Modèle d'entrée standardisé
# =============================================================================
@dataclass
class Strat3Input:
    trend: str
    risk_level: str
    probable_scenario: str
    critical_scenario: str
    weak_scenario: str
    risk_factors: List[str]
    agent1_context: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# Utilitaires
# =============================================================================
def _safe_join(items: List[str], default: str = "non renseigné") -> str:
    items = [str(x).strip() for x in items if str(x).strip()]
    return ", ".join(items) if items else default


def _normalize_level(level: str) -> str:
    level = (level or "medium").lower().strip()
    mapping = {
        "critical": "critique",
        "high": "élevé",
        "medium": "modéré",
        "low": "faible",
        "critique": "critique",
        "élevé": "élevé",
        "eleve": "élevé",
        "modéré": "modéré",
        "modere": "modéré",
        "faible": "faible",
    }
    return mapping.get(level, level)


def _posture_from_risk(risk_level: str, trend: str) -> str:
    risk = _normalize_level(risk_level)
    trend_l = (trend or "").lower()

    if risk == "critique":
        return (
            "Posture de clarification active et rapide : prendre la parole sans agressivité, "
            "rappeler les faits vérifiables, expliquer le cadre de décision et montrer que "
            "l'institution agit pour protéger l'intégrité du dispositif."
        )
    if risk == "élevé" or "accél" in trend_l or "accel" in trend_l:
        return (
            "Posture de clarification maîtrisée : répondre factuellement avant que le vide "
            "informationnel ne soit comblé par les narratifs adverses, tout en évitant la "
            "sur-réaction et la personnalisation du conflit."
        )
    if risk == "modéré":
        return (
            "Posture de veille renforcée : préparer les éléments de langage et surveiller les "
            "reprises à fort reach, sans déclencher immédiatement une communication publique lourde."
        )
    return (
        "Posture de surveillance passive : ne pas relancer artificiellement la controverse ; "
        "conserver des éléments de langage prêts si la dynamique repart."
    )


def _message_keys(risk_level: str, context: Dict[str, Any]) -> List[str]:
    narratives = context.get("dominant_narratives") or []
    actors = context.get("key_actors") or []
    narr_txt = _safe_join(narratives[:3], "CNC, commission, fonds d'aide")

    return [
        (
            "Le CNC rappelle que ses décisions reposent sur des règles de fonctionnement "
            "institutionnelles, vérifiables et indépendantes des polémiques en ligne."
        ),
        (
            f"La conversation se structure principalement autour de {narr_txt}. Notre réponse "
            "doit donc clarifier le cadre, plutôt que répondre à chaque attaque isolée."
        ),
        (
            "La priorité est de protéger l'intégrité du dispositif d'aide, les bénéficiaires "
            "potentiels et les équipes, tout en évitant toute escalade verbale."
        ),
    ]


def _template_report(data: Strat3Input) -> str:
    context = data.agent1_context or {}
    risk = _normalize_level(data.risk_level)
    trend = data.trend or "non renseignée"
    factors = _safe_join(data.risk_factors)
    narratives = _safe_join((context.get("dominant_narratives") or [])[:5])
    actors = _safe_join((context.get("key_actors") or [])[:5])
    score = context.get("tension_score", "N/A")
    volume = context.get("volume", "N/A")
    window = context.get("window", context.get("window_start", "N/A"))
    diagnosis = context.get("diagnosis", "Diagnostic Agent 1 non renseigné.")

    posture = _posture_from_risk(data.risk_level, data.trend)
    messages = _message_keys(data.risk_level, context)

    if risk in {"critique", "élevé"}:
        immediate = [
            "Valider une prise de parole courte, factuelle et non polémique dans les 30 minutes.",
            "Aligner la direction, la communication et le juridique sur une même grille de réponse.",
            "Surveiller les comptes à fort reach et les reprises médias pour éviter un second emballement.",
        ]
    else:
        immediate = [
            "Maintenir la veille renforcée sur les prochaines fenêtres temporelles.",
            "Préparer un communiqué prêt à publier si un nouveau pic de volume apparaît.",
            "Documenter les narratifs dominants et les messages-souches les plus relayés.",
        ]

    follow = [
        "Mettre à jour toutes les 30 à 60 minutes le score de tension, le volume et les narratifs dominants.",
        "Comparer les nouveaux hashtags au vocabulaire de référence pour détecter une dérive thématique.",
        "Capitaliser sur cette crise pour créer un playbook réutilisable sur d'autres crises informationnelles.",
    ]

    return f"""# Rapport de crise — CNC x Ultia

## 1. Résumé exécutif
La situation présente un niveau de risque **{risk}** avec une tendance **{trend}**. L'Agent 1 a identifié une fenêtre critique autour de **{window}**, avec un score de tension de **{score}/100** et un volume de **{volume} messages** sur la fenêtre observée. Le diagnostic opérationnel est le suivant : {diagnosis}

## 2. Niveau d’urgence
Le niveau d'urgence est évalué comme **{risk}**. Cette évaluation repose sur la dynamique observée, la concentration de l'attention, le niveau de tension et les facteurs de risque suivants : {factors}. La priorité est de réduire l'incertitude informationnelle sans alimenter la polémique.

## 3. Diagnostic
Les narratifs dominants détectés sont : **{narratives}**. Les acteurs ou relais les plus visibles sont : **{actors}**. La crise ne doit pas être traitée uniquement comme un débat d'opinion : elle fonctionne comme une dynamique d'amplification, où quelques messages et relais peuvent structurer rapidement la perception publique.

## 4. Risques identifiés
- Amplification rapide si un nouveau message institutionnel devient un point de fixation.
- Déplacement du débat vers la légitimité du financement public plutôt que le fait initial.
- Reprise par comptes à fort reach ou médias, créant une seconde vague.
- Durcissement du ton si la réponse paraît défensive, tardive ou ambiguë.

## 5. Posture recommandée
{posture}

## 6. Messages clés
1. {messages[0]}
2. {messages[1]}
3. {messages[2]}

## 7. Actions immédiates
- {immediate[0]}
- {immediate[1]}
- {immediate[2]}

## 8. Actions de suivi
- {follow[0]}
- {follow[1]}
- {follow[2]}

## 9. Limites de l’analyse
Cette recommandation repose sur le corpus disponible et sur les métriques calculées par l'Agent 1. Elle ne prouve pas une manipulation coordonnée ; elle décrit des signaux d'amplification et de tension. Les intentions des acteurs ne peuvent pas être inférées uniquement à partir des données X/Twitter.
"""


def _build_prompt(data: Strat3Input) -> str:
    payload = asdict(data)
    return f"""
Tu es un expert senior en communication de crise institutionnelle pour le CNC.
Tu reçois la sortie structurée de l'orchestrateur et des agents précédents.

Contraintes :
- Rester factuel, calme, institutionnel et non partisan.
- Ne pas inventer de faits.
- Ne pas accuser de manipulation si les données ne le prouvent pas.
- Produire un plan d'action directement exploitable par une cellule de crise.
- Répondre uniquement en Markdown, avec la structure exacte demandée.

Données disponibles :
{json.dumps(payload, ensure_ascii=False, indent=2)}

Structure obligatoire :

# Rapport de crise — CNC x Ultia

## 1. Résumé exécutif
## 2. Niveau d’urgence
## 3. Diagnostic
## 4. Risques identifiés
## 5. Posture recommandée
## 6. Messages clés
## 7. Actions immédiates
## 8. Actions de suivi
## 9. Limites de l’analyse
"""


def _call_groq(data: Strat3Input, model: str = "llama-3.3-70b-versatile") -> Optional[str]:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None

    try:
        from groq import Groq  # type: ignore
    except Exception:
        return None

    client = Groq(api_key=api_key)
    completion = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Tu es Directeur de la communication stratégique du CNC. "
                    "Ton ton est institutionnel, calme, analytique et pragmatique. "
                    "Tu réponds exclusivement en Markdown avec les 9 sections demandées."
                ),
            },
            {"role": "user", "content": _build_prompt(data)},
        ],
        temperature=0.25,
    )
    return completion.choices[0].message.content


def run_agent_strat3(payload: Dict[str, Any], use_llm: bool = False) -> Dict[str, Any]:
    """Point d'entrée Python pour l'orchestrateur."""
    data = Strat3Input(
        trend=payload.get("trend", "stabilisation incertaine"),
        risk_level=payload.get("risk_level", "medium"),
        probable_scenario=payload.get("probable_scenario", "Poursuite de la surveillance active."),
        critical_scenario=payload.get("critical_scenario", "Nouvelle amplification par comptes à fort reach."),
        weak_scenario=payload.get("weak_scenario", "Décrue progressive sans nouveau déclencheur."),
        risk_factors=payload.get("risk_factors", []),
        agent1_context=payload.get("agent1_context", {}),
    )

    markdown = _call_groq(data) if use_llm else None
    mode = "groq" if markdown else "template"
    if not markdown:
        markdown = _template_report(data)

    return {
        "statut": "succes",
        "agent": "agent_strat3",
        "mode": mode,
        "plan_riposte_markdown": markdown,
    }


# =============================================================================
# API FastAPI optionnelle
# =============================================================================
try:
    from fastapi import FastAPI, HTTPException  # type: ignore
    from pydantic import BaseModel  # type: ignore

    app = FastAPI(title="agent_strat3 — Stratège de crise")

    class Strat3APIInput(BaseModel):
        trend: str
        risk_level: str
        probable_scenario: str
        critical_scenario: str
        weak_scenario: str
        risk_factors: List[str]
        agent1_context: Dict[str, Any] = {}
        use_llm: bool = False

    @app.post("/agent-strat3/analyser-crise")
    async def analyser_crise(data: Strat3APIInput):
        try:
            return run_agent_strat3(data.model_dump(), use_llm=data.use_llm)
        except Exception as e:  # pragma: no cover
            raise HTTPException(status_code=500, detail=str(e))

except Exception:
    app = None  # Permet l'usage CLI/import sans FastAPI installé.


# =============================================================================
# CLI
# =============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description="Agent STRAT3 — génération de rapport de crise")
    parser.add_argument("--input", required=True, help="Fichier JSON d'entrée pour l'agent 3")
    parser.add_argument("--output", default="agent_strat3_report.md", help="Rapport Markdown de sortie")
    parser.add_argument("--use-llm", action="store_true", help="Utiliser Groq si GROQ_API_KEY est disponible")
    args = parser.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    result = run_agent_strat3(payload, use_llm=args.use_llm)
    Path(args.output).write_text(result["plan_riposte_markdown"], encoding="utf-8")
    print(json.dumps({"statut": result["statut"], "agent": result["agent"], "mode": result["mode"], "output": args.output}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
