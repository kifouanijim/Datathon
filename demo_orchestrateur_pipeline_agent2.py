"""
================================================================================
 DEMO — Orchestrateur + Agent 1 Vigie + Dashboard + Agent 2 + Agent 3 Strat3
================================================================================
Objectif de la démo :
1) L'orchestrateur charge data.xlsx.
2) Il déclenche Agent 1 — Vigie pour analyser les fenêtres temporelles.
3) Il génère le dashboard HTML des métriques Agent 1.
4) Il déclenche Agent 2 — Prédicteur d'évolution sur le contexte de crise.
5) Il transmet la projection Agent 2 à Agent 3 — Strat3.
6) Agent 3 génère un rapport Markdown/HTML de riposte communicationnelle.

Fichiers attendus dans le même dossier :
- data.xlsx
- agent_vigie 1.py
- vigie_dashboard.py
- agent_analyse2.py
- agent_strat3_ready.py

Installation démo :
pip install pandas numpy openpyxl matplotlib

Option LLM Agent 3 Groq :
pip install groq python-dotenv
export GROQ_API_KEY="..."

Lancement recommandé :
python demo_orchestrateur_pipeline_agent2.py --file data.xlsx --start "2026-03-26" --end "2026-03-30" --open
================================================================================
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd


# -----------------------------------------------------------------------------
# Affichage console
# -----------------------------------------------------------------------------
def banner(title: str) -> None:
    print("\n" + "=" * 98)
    print(f" {title}")
    print("=" * 98)


def step(n: int, text: str) -> None:
    print(f"\n[ORCHESTRATEUR · ÉTAPE {n}] {text}")


def ok(text: str) -> None:
    print(f"   ✅ {text}")


def warn(text: str) -> None:
    print(f"   ⚠️  {text}")


def fail(text: str) -> None:
    print(f"   ❌ {text}")


def import_from_file(module_name: str, file_path: Path):
    if not file_path.exists():
        raise FileNotFoundError(f"Fichier introuvable : {file_path}")
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Impossible d'importer le module : {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# -----------------------------------------------------------------------------
# Données
# -----------------------------------------------------------------------------
def load_dataset(file_path: Path, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    if not file_path.exists():
        raise FileNotFoundError(f"Fichier Excel introuvable : {file_path}")
    df = pd.read_excel(file_path)
    if "Date" not in df.columns:
        raise ValueError("La colonne 'Date' est absente du fichier Excel.")
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.dropna(subset=["Date"]).copy()
    if start:
        df = df[df["Date"] >= pd.to_datetime(start)]
    if end:
        end_ts = pd.to_datetime(end)
        # Si l'utilisateur fournit seulement YYYY-MM-DD, on inclut toute la journée.
        if len(end.strip()) <= 10:
            end_ts = end_ts + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
        df = df[df["Date"] <= end_ts]
    return df


# -----------------------------------------------------------------------------
# Décision orchestrateur
# -----------------------------------------------------------------------------
def level_rank(level: str) -> int:
    level = str(level or "").upper()
    return {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}.get(level, -1)


def build_orchestrator_summary(results: List[Dict[str, Any]], alerts: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not results:
        return {"orchestrator_status": "no_data", "next_routing_decision": "stop"}

    max_alert = max(results, key=lambda r: r.get("tension_score", 0))
    peak_volume = max(results, key=lambda r: r.get("volume", 0))
    first_alert = sorted(alerts, key=lambda r: r["window"])[0] if alerts else None

    score = int(max_alert.get("tension_score", 0) or 0)
    if score >= 55:
        decision = "trigger_agent_2"
    else:
        decision = "store_only"

    return {
        "orchestrator_status": "completed",
        "agent_1_triggered": "Agent 1 — Vigie / Analyste de crise",
        "windows_analyzed": len(results),
        "alerts_detected": len(alerts),
        "max_tension_score": score,
        "max_tension_window": max_alert.get("window"),
        "peak_volume": peak_volume.get("volume"),
        "peak_volume_window": peak_volume.get("window"),
        "first_alert_window": first_alert.get("window") if first_alert else None,
        "next_routing_decision": decision,
        "next_agent_payload": max_alert,
    }


def select_agent2_context(
    results: List[Dict[str, Any]],
    summary: Dict[str, Any],
    lookback: int,
    mode: str = "peak_volume",
) -> Tuple[List[Dict[str, Any]], str]:
    """Sélectionne les fenêtres transmises à Agent 2.

    - peak_volume : utilise les N fenêtres qui précèdent le pic de volume.
      C'est le meilleur mode de démo : Agent 2 projette l'évolution depuis le pic viral.
    - max_alert : utilise les N fenêtres qui précèdent la fenêtre de tension maximale.
    - end : utilise les N dernières fenêtres du corpus filtré.
    - full : utilise toutes les fenêtres disponibles, Agent 2 appliquera son lookback interne.
    """
    if not results:
        return [], "no_data"

    sorted_results = sorted(results, key=lambda r: r.get("window", ""))

    if mode == "end":
        return sorted_results[-lookback:], "last_windows"

    if mode == "full":
        return sorted_results, "full_results"

    target_window = summary.get("peak_volume_window") if mode == "peak_volume" else summary.get("max_tension_window")
    idx = next((i for i, r in enumerate(sorted_results) if r.get("window") == target_window), None)
    if idx is None:
        return sorted_results[-lookback:], "fallback_last_windows"

    start = max(0, idx - lookback + 1)
    label = "windows_until_peak_volume" if mode == "peak_volume" else "windows_until_max_alert"
    return sorted_results[start : idx + 1], label


def agent2_to_agent3_payload(agent2_result: Dict[str, Any], agent1_context: Dict[str, Any]) -> Dict[str, Any]:
    payload = dict(agent2_result.get("for_agent5") or {})
    payload["agent1_context"] = agent1_context or {}
    return payload


def should_trigger_agent3(agent2_result: Dict[str, Any]) -> bool:
    risk = str((agent2_result.get("for_agent5") or {}).get("risk_level", "LOW")).upper()
    return risk in {"MEDIUM", "HIGH", "CRITICAL"}


# -----------------------------------------------------------------------------
# Rapports HTML simples
# -----------------------------------------------------------------------------
def markdown_to_html_simple(markdown: str, out_path: Path, title: str = "Rapport") -> None:
    escaped = html.escape(markdown)
    lines = escaped.splitlines()
    out_lines = []
    for line in lines:
        if line.startswith("# "):
            out_lines.append(f"<h1>{line[2:]}</h1>")
        elif line.startswith("## "):
            out_lines.append(f"<h2>{line[3:]}</h2>")
        elif line.startswith("- "):
            out_lines.append(f"<li>{line[2:]}</li>")
        elif line.strip() == "":
            out_lines.append("<br>")
        else:
            out_lines.append(f"<p>{line}</p>")

    body = "\n".join(out_lines).replace("**", "")
    doc = f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
body {{ background:#0F0E1A; color:#E5E7EB; font-family:-apple-system,Segoe UI,Roboto,sans-serif; padding:34px; line-height:1.55; }}
main {{ max-width:1050px; margin:auto; background:#1A1830; border:1px solid #2A2740; border-radius:18px; padding:34px; }}
h1 {{ color:#FB923C; font-size:32px; margin-bottom:20px; }}
h2 {{ color:#C4B5FD; font-size:20px; margin-top:26px; border-top:1px solid #2A2740; padding-top:18px; }}
p, li {{ font-size:15px; }}
.badge {{ display:inline-block; color:#FDBA74; border:1px solid #FB923C55; background:#FB923C22; padding:8px 14px; border-radius:999px; font-weight:800; margin-bottom:20px; }}
pre {{ background:#0F0E1A; border:1px solid #2A2740; border-radius:12px; padding:16px; overflow:auto; }}
</style>
</head>
<body><main><div class="badge">CRISIS RADAR IA</div>{body}</main></body></html>"""
    out_path.write_text(doc, encoding="utf-8")


def agent2_markdown(agent2_result: Dict[str, Any]) -> str:
    payload = agent2_result.get("for_agent5") or {}
    meta = agent2_result.get("_meta") or {}
    td = meta.get("trend_details") or {}
    factors = payload.get("risk_factors") or []

    return "\n".join([
        "# Agent 2 — Projection d'évolution de crise",
        "",
        "## Synthèse de tendance",
        payload.get("trend", "Tendance non disponible."),
        "",
        "## Niveau de risque",
        f"**{payload.get('risk_level', 'N/A')}**",
        "",
        "## Détails quantitatifs",
        f"- Fenêtres analysées : {meta.get('windows_analyzed')}",
        f"- Fenêtres utilisées en lookback : {meta.get('lookback_used')}",
        f"- Période : {meta.get('source_window_range', {}).get('first')} → {meta.get('source_window_range', {}).get('last')}",
        f"- Tendance volume : {td.get('volume_trend')}",
        f"- Tendance sentiment : {td.get('sentiment_trend')}",
        f"- Tendance tension : {td.get('tension_trend')}",
        f"- Projection volume N+1 : ~{td.get('projected_volume_next_window')} messages",
        f"- Projection négatif N+1 : {td.get('projected_neg_ratio_next_window', 0):.0%}",
        f"- Tension moyenne récente : {td.get('tension_mean_recent')}/100",
        f"- Tension max récente : {td.get('tension_max_recent')}/100",
        "",
        "## Facteurs de risque actifs",
        *[f"- {f}" for f in factors],
        "",
        "## Scénario probable",
        payload.get("probable_scenario", ""),
        "",
        "## Scénario critique",
        payload.get("critical_scenario", ""),
        "",
        "## Scénario faible",
        payload.get("weak_scenario", ""),
    ])


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Démo orchestrateur + Agent 1 + Agent 2 + Agent 3")
    parser.add_argument("--file", default="data.xlsx")
    parser.add_argument("--agent1", default="agent_vigie 1.py")
    parser.add_argument("--dashboard", default="vigie_dashboard.py")
    parser.add_argument("--agent2", default="agent_analyse2.py")
    parser.add_argument("--agent3", default="agent_strat3_ready.py")
    parser.add_argument("--outdir", default="demo_outputs_full_pipeline_agent2")
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--lookback", type=int, default=6)
    parser.add_argument("--agent2-context", choices=["peak_volume", "max_alert", "end", "full"], default="peak_volume")
    parser.add_argument("--use-llm-agent2", action="store_true", help="Utiliser le mode LLM Claude de l'Agent 2 si configuré")
    parser.add_argument("--use-llm-agent3", action="store_true", help="Utiliser Groq pour Agent 3 si GROQ_API_KEY existe")
    parser.add_argument("--open", action="store_true", help="Ouvrir dashboard et rapports HTML")
    args = parser.parse_args()

    t0 = time.time()
    base_dir = Path.cwd()
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    banner("CRISIS RADAR IA — PIPELINE AGENTIQUE COMPLET")

    step(1, "Chargement du corpus")
    df = load_dataset(base_dir / args.file, args.start, args.end)
    ok(f"Corpus chargé : {len(df):,} lignes".replace(",", " "))
    ok(f"Période : {df['Date'].min()} → {df['Date'].max()}")

    step(2, "Déclenchement Agent 1 — Vigie / Analyste de crise")
    vigie = import_from_file("agent_vigie_local", base_dir / args.agent1)
    agent1 = vigie.AgentVigie(
        vigie.VigieConfig(bucket="1h", baseline_window=12, z_threshold=3.0, min_volume=30, top_n=5, nlg_mode="template")
    )
    results = agent1.run(df)
    alerts = agent1.alerts_only(results)
    ok(f"Fenêtres analysées : {len(results)}")
    ok(f"Alertes détectées : {len(alerts)}")

    step(3, "Décision orchestrateur après Agent 1")
    summary = build_orchestrator_summary(results, alerts)
    print(json.dumps({k: v for k, v in summary.items() if k != "next_agent_payload"}, ensure_ascii=False, indent=2))

    step(4, "Exports Agent 1 + dashboard métriques")
    (outdir / "vigie_output.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "vigie_alerts.json").write_text(json.dumps(alerts, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "orchestrator_summary_agent1.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    dashboard_module = import_from_file("vigie_dashboard_local", base_dir / args.dashboard)
    dashboard_html = outdir / "vigie_dashboard.html"
    dashboard_module.generate_dashboard(results, alerts, df, str(dashboard_html))
    ok(f"Dashboard Agent 1 : {dashboard_html}")

    if summary.get("next_routing_decision") != "trigger_agent_2":
        warn("Seuil Agent 2 non atteint. Arrêt après Agent 1.")
        return

    step(5, "Préparation du contexte Agent 2")
    agent2_windows, context_label = select_agent2_context(results, summary, args.lookback, args.agent2_context)
    ok(f"Contexte Agent 2 : {context_label}")
    ok(f"Fenêtres transmises à Agent 2 : {len(agent2_windows)}")
    (outdir / "agent2_input_windows.json").write_text(json.dumps(agent2_windows, ensure_ascii=False, indent=2), encoding="utf-8")

    step(6, "Déclenchement Agent 2 — Prédicteur d'évolution")
    agent2_module = import_from_file("agent_analyse2_local", base_dir / args.agent2)
    mode2 = "llm" if args.use_llm_agent2 else "template"
    agent2 = agent2_module.Agent2(agent2_module.Agent2Config(lookback=args.lookback, horizon=2, nlg_mode=mode2))
    agent2_result = agent2.run(agent2_windows)
    agent2_json = outdir / "agent2_output.json"
    agent2_md = outdir / "agent2_projection.md"
    agent2_html = outdir / "agent2_projection.html"
    agent2_json.write_text(json.dumps(agent2_result, ensure_ascii=False, indent=2), encoding="utf-8")
    agent2_md.write_text(agent2_markdown(agent2_result), encoding="utf-8")
    markdown_to_html_simple(agent2_md.read_text(encoding="utf-8"), agent2_html, title="Agent 2 · Projection")

    payload2 = agent2_result.get("for_agent5") or {}
    meta2 = agent2_result.get("_meta") or {}
    td = meta2.get("trend_details") or {}
    ok(f"Risque Agent 2 : {payload2.get('risk_level')}")
    ok(f"Projection volume N+1 : ~{td.get('projected_volume_next_window')} messages")
    ok(f"Rapport Agent 2 : {agent2_html}")

    step(7, "Décision orchestrateur après Agent 2")
    trigger3 = should_trigger_agent3(agent2_result)
    decision2 = "trigger_agent_3" if trigger3 else "store_projection_only"
    routing2 = {
        "orchestrator_status": "agent2_completed",
        "agent_2_triggered": "Agent 2 — Prédicteur d'évolution de crise",
        "agent2_risk_level": payload2.get("risk_level"),
        "agent2_trend": payload2.get("trend"),
        "next_routing_decision": decision2,
    }
    (outdir / "orchestrator_summary_agent2.json").write_text(json.dumps(routing2, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(routing2, ensure_ascii=False, indent=2))

    if not trigger3:
        warn("Risque Agent 2 insuffisant : Agent 3 non déclenché.")
        return

    step(8, "Construction du payload Agent 3 depuis Agent 2")
    agent3_payload = agent2_to_agent3_payload(agent2_result, summary.get("next_agent_payload") or {})
    agent3_input_path = outdir / "agent_strat3_input_from_agent2.json"
    agent3_input_path.write_text(json.dumps(agent3_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    ok(f"Payload Agent 3 : {agent3_input_path}")

    step(9, "Déclenchement Agent 3 — agent_strat3")
    strat3 = import_from_file("agent_strat3_ready_local", base_dir / args.agent3)
    strat3_result = strat3.run_agent_strat3(agent3_payload, use_llm=args.use_llm_agent3)
    report_md = outdir / "agent_strat3_report.md"
    report_json = outdir / "agent_strat3_output.json"
    report_html = outdir / "agent_strat3_report.html"
    report_md.write_text(strat3_result["plan_riposte_markdown"], encoding="utf-8")
    report_json.write_text(json.dumps(strat3_result, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_to_html_simple(strat3_result["plan_riposte_markdown"], report_html, title="Agent Strat3 · Rapport de riposte")
    ok(f"Agent 3 mode : {strat3_result.get('mode')}")
    ok(f"Rapport Markdown : {report_md}")
    ok(f"Rapport HTML : {report_html}")

    banner("EXTRAIT DÉMO — PIPELINE COMPLET")
    print("Agent 1 — Score maximal       :", summary.get("max_tension_score"), "/100")
    print("Agent 1 — Fenêtre critique    :", summary.get("max_tension_window"))
    print("Agent 2 — Risque projeté      :", payload2.get("risk_level"))
    print("Agent 2 — Tendance            :", payload2.get("trend"))
    print("Agent 3 — Rapport généré      :", report_md)

    if args.open:
        webbrowser.open(dashboard_html.resolve().as_uri())
        webbrowser.open(agent2_html.resolve().as_uri())
        webbrowser.open(report_html.resolve().as_uri())
        ok("Dashboard Agent 1 + projection Agent 2 + rapport Agent 3 ouverts dans le navigateur")

    banner("DÉMO TERMINÉE")
    print(f"Temps total : {time.time() - t0:.1f}s")
    print("Phrase de présentation :")
    print("L'orchestrateur déclenche Agent 1 pour objectiver la crise, Agent 2 pour projeter l'évolution à court terme, puis Agent 3 pour transformer cette projection en plan de riposte communicationnel.")


if __name__ == "__main__":
    main()
