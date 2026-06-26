"""
================================================================================
 DEMO — Orchestrateur + Agent 1 Vigie + Dashboard + Agent 3 Strat3
================================================================================
Objectif de la démo :
1) L'orchestrateur charge data.xlsx.
2) Il déclenche Agent 1 — Vigie.
3) Il génère le dashboard HTML des métriques.
4) Si la tension est suffisante, il déclenche Agent 3 — agent_strat3.
5) Agent 3 génère un rapport Markdown de riposte communicationnelle.

Fichiers attendus dans le même dossier :
- data.xlsx
- agent_vigie 1.py
- vigie_dashboard.py
- agent_strat3_ready.py

Installation démo :
pip install pandas numpy openpyxl matplotlib

Option LLM Groq :
pip install groq python-dotenv
export GROQ_API_KEY="..."

Lancement recommandé :
python demo_orchestrateur_vigie_strat3.py --file data.xlsx --start "2026-03-26" --end "2026-03-30" --open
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
from typing import Any, Dict, List

import pandas as pd


# -----------------------------------------------------------------------------
# Affichage
# -----------------------------------------------------------------------------
def banner(title: str) -> None:
    print("\n" + "=" * 94)
    print(f" {title}")
    print("=" * 94)


def step(n: int, text: str) -> None:
    print(f"\n[ORCHESTRATEUR · ÉTAPE {n}] {text}")


def ok(text: str) -> None:
    print(f"   ✅ {text}")


def warn(text: str) -> None:
    print(f"   ⚠️  {text}")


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
    df = pd.read_excel(file_path)
    if "Date" not in df.columns:
        raise ValueError("La colonne 'Date' est absente du fichier Excel.")
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.dropna(subset=["Date"]).copy()
    if start:
        df = df[df["Date"] >= pd.to_datetime(start)]
    if end:
        end_ts = pd.to_datetime(end)
        if len(end.strip()) <= 10:
            end_ts = end_ts + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
        df = df[df["Date"] <= end_ts]
    return df


# -----------------------------------------------------------------------------
# Décision orchestrateur
# -----------------------------------------------------------------------------
def build_orchestrator_summary(results: List[Dict[str, Any]], alerts: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not results:
        return {"status": "no_data", "next_routing_decision": "stop"}

    max_alert = max(results, key=lambda r: r.get("tension_score", 0))
    peak_volume = max(results, key=lambda r: r.get("volume", 0))
    first_alert = sorted(alerts, key=lambda r: r["window"])[0] if alerts else None

    score = int(max_alert.get("tension_score", 0) or 0)
    if score >= 75:
        decision = "trigger_agent_3_immediate"
    elif score >= 55:
        decision = "trigger_agent_3_watch"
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


def build_strat3_payload(summary: Dict[str, Any]) -> Dict[str, Any]:
    """Transforme la sortie Agent 1 en payload compatible Agent 3.
    Pour la démo, cette étape remplace l'Agent 2 si celui-ci n'est pas encore prêt.
    """
    a = summary.get("next_agent_payload") or {}
    score = int(a.get("tension_score", 0) or 0)
    growth = float(a.get("volume_growth_rate", 0) or 0)
    risk_level = "critical" if score >= 75 else "high" if score >= 55 else "medium" if score >= 35 else "low"

    if growth > 0.5:
        trend = "accélération forte"
    elif growth > 0.1:
        trend = "accélération modérée"
    elif growth < -0.2:
        trend = "décrue probable"
    else:
        trend = "stabilisation instable"

    risk_factors = []
    if a.get("volume"):
        risk_factors.append(f"pic de volume à {a.get('volume')} messages sur la fenêtre")
    if a.get("negative_ratio") is not None:
        risk_factors.append(f"ratio négatif à {float(a.get('negative_ratio', 0)):.0%}")
    if a.get("dominant_message"):
        risk_factors.append(a.get("dominant_message"))
    if a.get("dominant_narratives"):
        risk_factors.append("narratifs dominants : " + ", ".join(a.get("dominant_narratives", [])[:4]))

    return {
        "trend": trend,
        "risk_level": risk_level,
        "probable_scenario": (
            "La conversation poursuit son amplification à court terme si aucun cadrage factuel "
            "ne vient réduire l'incertitude sur les règles et la posture du CNC."
        ),
        "critical_scenario": (
            "La crise est reprise par de nouveaux comptes à fort reach ou des médias, puis se déplace "
            "vers une contestation plus large de l'utilisation des fonds publics."
        ),
        "weak_scenario": (
            "La dynamique se stabilise si aucun nouveau message institutionnel ou relais majeur ne relance la polémique."
        ),
        "risk_factors": risk_factors,
        "agent1_context": a,
    }


# -----------------------------------------------------------------------------
# Rapport HTML simple pour Agent 3
# -----------------------------------------------------------------------------
def markdown_to_html_simple(markdown: str, out_path: Path) -> None:
    body = html.escape(markdown)
    body = body.replace("\n", "<br>\n")
    body = body.replace("# Rapport de crise — CNC x Ultia", "<h1>Rapport de crise — CNC x Ultia</h1>")
    # Transformations légères après échappement
    for i in range(1, 10):
        body = body.replace(f"## {i}. ", f"<h2>{i}. ")
    body = body.replace("<br>\n<h2>", "<h2>").replace("<br>\n", "<br>\n")
    body = body.replace("<h2>", "</p><h2>").replace("<br>\n", "<br>\n")
    body = body.replace("**", "")

    doc = f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Agent Strat3 · Rapport de riposte</title>
<style>
body {{ background:#0F0E1A; color:#E5E7EB; font-family:-apple-system,Segoe UI,Roboto,sans-serif; padding:34px; line-height:1.55; }}
main {{ max-width:1050px; margin:auto; background:#1A1830; border:1px solid #2A2740; border-radius:18px; padding:34px; }}
h1 {{ color:#FB923C; font-size:32px; margin-bottom:20px; }}
h2 {{ color:#C4B5FD; font-size:20px; margin-top:26px; border-top:1px solid #2A2740; padding-top:18px; }}
.badge {{ display:inline-block; color:#FDBA74; border:1px solid #FB923C55; background:#FB923C22; padding:8px 14px; border-radius:999px; font-weight:800; margin-bottom:20px; }}
p {{ margin:0; }}
</style>
</head>
<body><main><div class="badge">AGENT STRAT3 · PLAN DE RIPOSTE</div><p>{body}</p></main></body></html>"""
    out_path.write_text(doc, encoding="utf-8")


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Démo orchestrateur + Agent 1 + dashboard + Agent 3")
    parser.add_argument("--file", default="data.xlsx")
    parser.add_argument("--agent1", default="agent_vigie 1.py")
    parser.add_argument("--dashboard", default="vigie_dashboard.py")
    parser.add_argument("--agent3", default="agent_strat3_ready.py")
    parser.add_argument("--outdir", default="demo_outputs_full_pipeline")
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--use-llm", action="store_true", help="Utiliser Groq pour Agent 3 si GROQ_API_KEY existe")
    parser.add_argument("--open", action="store_true", help="Ouvrir dashboard et rapport HTML")
    args = parser.parse_args()

    t0 = time.time()
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    banner("CRISIS RADAR IA — PIPELINE DÉMO COMPLET")

    step(1, "Chargement du corpus")
    df = load_dataset(Path(args.file), args.start, args.end)
    ok(f"Corpus chargé : {len(df):,} lignes".replace(",", " "))
    ok(f"Période : {df['Date'].min()} → {df['Date'].max()}")

    step(2, "Déclenchement Agent 1 — Vigie")
    vigie = import_from_file("agent_vigie_local", Path(args.agent1))
    agent1 = vigie.AgentVigie(vigie.VigieConfig(bucket="1h", baseline_window=12, z_threshold=3.0, min_volume=30, top_n=5, nlg_mode="template"))
    results = agent1.run(df)
    alerts = agent1.alerts_only(results)
    ok(f"Fenêtres analysées : {len(results)}")
    ok(f"Alertes détectées : {len(alerts)}")

    step(3, "Décision de routing orchestrateur")
    summary = build_orchestrator_summary(results, alerts)
    print(json.dumps({k: v for k, v in summary.items() if k != "next_agent_payload"}, ensure_ascii=False, indent=2))

    step(4, "Exports Agent 1 + Dashboard")
    (outdir / "vigie_output.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "vigie_alerts.json").write_text(json.dumps(alerts, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "orchestrator_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    dashboard_module = import_from_file("vigie_dashboard_local", Path(args.dashboard))
    dashboard_html = outdir / "vigie_dashboard.html"
    dashboard_module.generate_dashboard(results, alerts, df, str(dashboard_html))
    ok(f"Dashboard métriques : {dashboard_html}")

    step(5, "Construction du payload Agent 3")
    strat3_payload = build_strat3_payload(summary)
    strat3_input_path = outdir / "agent_strat3_input.json"
    strat3_input_path.write_text(json.dumps(strat3_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    ok(f"Payload Agent 3 : {strat3_input_path}")

    step(6, "Déclenchement Agent 3 — agent_strat3")
    strat3 = import_from_file("agent_strat3_ready_local", Path(args.agent3))
    strat3_result = strat3.run_agent_strat3(strat3_payload, use_llm=args.use_llm)
    report_md = outdir / "agent_strat3_report.md"
    report_json = outdir / "agent_strat3_output.json"
    report_html = outdir / "agent_strat3_report.html"
    report_md.write_text(strat3_result["plan_riposte_markdown"], encoding="utf-8")
    report_json.write_text(json.dumps(strat3_result, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_to_html_simple(strat3_result["plan_riposte_markdown"], report_html)
    ok(f"Agent 3 mode : {strat3_result.get('mode')}")
    ok(f"Rapport Markdown : {report_md}")
    ok(f"Rapport HTML : {report_html}")

    banner("EXTRAIT DÉMO — RÉSULTAT AGENT 3")
    print("Décision orchestrateur :", summary.get("next_routing_decision"))
    print("Score maximal :", summary.get("max_tension_score"), "/100")
    print("Fenêtre critique :", summary.get("max_tension_window"))
    print("Rapport généré :", report_md)

    if args.open:
        webbrowser.open(dashboard_html.resolve().as_uri())
        webbrowser.open(report_html.resolve().as_uri())
        ok("Dashboard + rapport ouverts dans le navigateur")

    banner("DÉMO TERMINÉE")
    print(f"Temps total : {time.time() - t0:.1f}s")
    print("Phrase de présentation :")
    print("L'orchestrateur déclenche Agent 1 pour objectiver la crise, génère un dashboard pour la cellule de crise, puis transmet la synthèse à Agent 3 qui produit une posture, des messages clés et un plan d'action.")


if __name__ == "__main__":
    main()
