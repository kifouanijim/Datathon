"""
================================================================================
 VIGIE DASHBOARD  —  Generateur de tableau de bord HTML (pour l'humain)
================================================================================
Genere un dashboard HTML autonome (thème sombre, type centre de supervision) a
partir de la sortie de l'agent Vigie. Fichier unique, s'ouvre dans tout
navigateur, aucune connexion requise (graphes embarques en base64).

C'est le livrable POUR L'HUMAIN. Le livrable POUR L'AGENT SUIVANT est le JSON
(vigie_output.json), genere separement par l'agent.

Dependances : pip install matplotlib
================================================================================
"""

import io
import base64
from collections import Counter
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

# ---- Palette thème sombre ---------------------------------------------------
BG = "#0F0E1A"; CARD = "#1A1830"; VIOLET = "#8B5CF6"; CORAL = "#FB923C"
MINT = "#34D399"; RED = "#F87171"; TXT = "#E5E7EB"; GREY = "#9CA3AF"; GRID = "#2A2740"

LEVEL_BADGE = {
    "CRITICAL": ("#7F1D1D", "#FCA5A5", "CRITIQUE"),
    "HIGH": ("#7C2D12", "#FDBA74", "ELEVE"),
    "MEDIUM": ("#4C1D95", "#C4B5FD", "MODERE"),
    "LOW": ("#374151", "#D1D5DB", "FAIBLE"),
}


def _setup_mpl():
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "text.color": TXT, "axes.labelcolor": TXT,
        "xtick.color": GREY, "ytick.color": GREY, "axes.edgecolor": GRID,
        "figure.facecolor": "none", "axes.facecolor": "none",
        "savefig.facecolor": "none", "font.size": 11, "axes.titlecolor": TXT,
    })


def _b64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight", transparent=True)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


# ==============================================================================
# Graphes
# ==============================================================================
def _build_charts(df, results, alerts):
    _setup_mpl()
    d = df.copy()
    d["ts"] = pd.to_datetime(d["Date"], errors="coerce")
    d = d.dropna(subset=["ts"])
    ts = d.set_index("ts").resample("1h").size()
    # fenêtre chaude auto (autour du pic) pour la lisibilité
    peak_t = ts.idxmax()
    lo = peak_t - pd.Timedelta(days=2)
    hi = peak_t + pd.Timedelta(days=16)
    hot = ts.loc[lo:hi] if len(ts.loc[lo:hi]) > 5 else ts

    charts = {}

    # 1. Timeline volume + alertes
    fig, ax = plt.subplots(figsize=(11, 3.4))
    ax.fill_between(hot.index, hot.values, color=VIOLET, alpha=0.25)
    ax.plot(hot.index, hot.values, color=VIOLET, lw=2)
    for a in alerts:
        t = pd.to_datetime(a["window"])
        if hot.index.min() <= t <= hot.index.max():
            c = RED if a["alert_level"] == "CRITICAL" else CORAL
            ax.axvline(t, color=c, ls="--", lw=1, alpha=0.55)
            ax.scatter([t], [hot.get(t, 0)], color=c, s=26, zorder=5)
    ax.set_ylabel("Messages / h", fontweight="bold")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color=GRID, alpha=0.5)
    charts["timeline"] = _b64(fig)

    # 2. Tension score
    tens = pd.Series({pd.to_datetime(r["window"]): r["tension_score"] for r in results})
    tens = tens.loc[lo:hi]
    fig, ax = plt.subplots(figsize=(5.4, 2.7))
    ax.fill_between(tens.index, tens.values, color=CORAL, alpha=0.3)
    ax.plot(tens.index, tens.values, color=CORAL, lw=1.6)
    ax.axhline(55, color=RED, ls="--", lw=1, alpha=0.7)
    ax.set_ylabel("Tension /100", fontweight="bold"); ax.set_ylim(0, 100)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=4))
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color=GRID, alpha=0.5)
    charts["tension"] = _b64(fig)

    # 3. Sentiment
    piv = d.pivot_table(index=d["ts"].dt.date, columns="Sentiment",
                        values="Author", aggfunc="count", fill_value=0)
    piv = piv.loc[piv.index <= hi.date()]
    piv = piv.div(piv.sum(axis=1), axis=0) * 100
    fig, ax = plt.subplots(figsize=(5.4, 2.7))
    ax.stackplot(piv.index, piv.get("negative", 0), piv.get("neutral", 0),
                 piv.get("positive", 0), colors=[RED, GREY, MINT], alpha=0.85)
    ax.set_ylabel("% sentiment", fontweight="bold"); ax.set_ylim(0, 100); ax.margins(x=0)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=4))
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    charts["sentiment"] = _b64(fig)

    # 4. Top narratifs
    narr = Counter()
    for a in alerts:
        narr.update(a["dominant_narratives"])
    top = dict(narr.most_common(8))
    fig, ax = plt.subplots(figsize=(5.4, 2.7))
    ax.barh(list(top.keys())[::-1], list(top.values())[::-1], color=VIOLET, height=0.72)
    ax.set_xlabel("Frequence dans les alertes", fontweight="bold")
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    ax.grid(axis="x", color=GRID, alpha=0.5)
    charts["narratifs"] = _b64(fig)

    # 5. Top acteurs
    act = Counter()
    for a in alerts:
        act.update(a["key_actors"])
    topa = dict(act.most_common(8))
    fig, ax = plt.subplots(figsize=(5.4, 2.7))
    ax.barh(list(topa.keys())[::-1], list(topa.values())[::-1], color=MINT, height=0.72)
    ax.set_xlabel("Presence dans les alertes", fontweight="bold")
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    ax.grid(axis="x", color=GRID, alpha=0.5)
    charts["acteurs"] = _b64(fig)

    return charts


# ==============================================================================
# Assemblage HTML
# ==============================================================================
def generate_dashboard(results, alerts, df, out_path="vigie_dashboard.html"):
    charts = _build_charts(df, results, alerts)

    peak = max(results, key=lambda r: r["volume"]) if results else {"volume": 0}
    crit = sum(1 for a in alerts if a["alert_level"] == "CRITICAL")
    high = sum(1 for a in alerts if a["alert_level"] == "HIGH")
    max_tension = max((a["tension_score"] for a in alerts), default=0)
    first = alerts[0] if alerts else None
    gen_time = pd.Timestamp.now().strftime("%d/%m/%Y a %H:%M")

    # statut global
    if crit:
        status_txt, status_col = "CRISE CRITIQUE", RED
    elif high:
        status_txt, status_col = "EMBALLEMENT DETECTE", CORAL
    elif alerts:
        status_txt, status_col = "SIGNAUX A SURVEILLER", VIOLET
    else:
        status_txt, status_col = "SITUATION NORMALE", MINT

    # lignes du tableau d'alertes
    rows = ""
    for a in sorted(alerts, key=lambda x: x["window"]):
        bg, fg, lbl = LEVEL_BADGE.get(a["alert_level"], LEVEL_BADGE["LOW"])
        narr = ", ".join(a["dominant_narratives"][:4]) or "-"
        rows += f"""
        <tr>
          <td class="mono">{a['window']}</td>
          <td><span class="badge" style="background:{bg};color:{fg}">{lbl}</span></td>
          <td><div class="bar-wrap"><div class="bar" style="width:{a['tension_score']}%;background:{status_col}"></div><span>{a['tension_score']}</span></div></td>
          <td class="mono">{a['volume']}</td>
          <td class="grow">+{a['volume_growth_rate']:.0%}</td>
          <td class="narr">{narr}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vigie · Dashboard de crise</title>
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{ background:{BG}; color:{TXT}; font-family:-apple-system,'Segoe UI',Roboto,sans-serif;
         padding:28px; line-height:1.4; }}
  .top {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; }}
  .brand {{ font-size:13px; letter-spacing:3px; color:{CORAL}; font-weight:800; }}
  h1 {{ font-size:30px; font-weight:800; margin:2px 0; }}
  .sub {{ color:{GREY}; font-size:13px; }}
  .status {{ padding:10px 20px; border-radius:12px; font-weight:800; font-size:15px;
            letter-spacing:1px; background:{status_col}22; color:{status_col};
            border:1px solid {status_col}55; }}
  .pulse {{ display:inline-block; width:9px; height:9px; border-radius:50%;
           background:{status_col}; margin-right:8px;
           box-shadow:0 0 0 {status_col}; animation:p 1.8s infinite; }}
  @keyframes p {{ 0%{{box-shadow:0 0 0 0 {status_col}88}} 70%{{box-shadow:0 0 0 10px {status_col}00}} 100%{{box-shadow:0 0 0 0 {status_col}00}} }}
  .kpis {{ display:grid; grid-template-columns:repeat(5,1fr); gap:14px; margin:22px 0; }}
  .kpi {{ background:{CARD}; border:1px solid {GRID}; border-radius:14px; padding:18px 16px; }}
  .kpi .n {{ font-size:30px; font-weight:800; }}
  .kpi .l {{ color:{GREY}; font-size:12px; margin-top:4px; text-transform:uppercase; letter-spacing:.5px; }}
  .grid {{ display:grid; grid-template-columns:2fr 1fr; gap:14px; margin-bottom:14px; }}
  .grid2 {{ display:grid; grid-template-columns:repeat(2,1fr); gap:14px; margin-bottom:14px; }}
  .panel {{ background:{CARD}; border:1px solid {GRID}; border-radius:14px; padding:18px; }}
  .panel h3 {{ font-size:14px; margin-bottom:12px; color:{TXT}; font-weight:700; }}
  .panel h3 span {{ color:{GREY}; font-weight:400; font-size:12px; }}
  .panel img {{ width:100%; height:auto; display:block; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th {{ text-align:left; color:{GREY}; font-weight:600; padding:8px 10px;
       border-bottom:1px solid {GRID}; font-size:11px; text-transform:uppercase; letter-spacing:.5px; }}
  td {{ padding:9px 10px; border-bottom:1px solid {GRID}22; }}
  tr:hover td {{ background:#ffffff06; }}
  .mono {{ font-family:'SF Mono',Menlo,monospace; font-size:12px; color:{TXT}; }}
  .badge {{ padding:3px 10px; border-radius:20px; font-size:11px; font-weight:700; }}
  .grow {{ color:{CORAL}; font-weight:700; }}
  .narr {{ color:{GREY}; }}
  .bar-wrap {{ position:relative; background:{GRID}; border-radius:6px; height:18px; width:90px; }}
  .bar {{ height:100%; border-radius:6px; }}
  .bar-wrap span {{ position:absolute; right:6px; top:0; font-size:11px; line-height:18px; font-weight:700; }}
  .foot {{ color:{GREY}; font-size:11px; margin-top:20px; text-align:center; }}
</style></head>
<body>

  <div class="top">
    <div>
      <div class="brand">AGENT VIGIE</div>
      <h1>Dashboard de detection de crise</h1>
      <div class="sub">Surveillance du flux X / Twitter &middot; genere le {gen_time}</div>
    </div>
    <div class="status"><span class="pulse"></span>{status_txt}</div>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="n">{len(results)}</div><div class="l">Fenetres analysees</div></div>
    <div class="kpi"><div class="n" style="color:{CORAL}">{len(alerts)}</div><div class="l">Alertes levees</div></div>
    <div class="kpi"><div class="n" style="color:{RED}">{max_tension}</div><div class="l">Tension max /100</div></div>
    <div class="kpi"><div class="n">{peak['volume']}</div><div class="l">Pic (msg/h)</div></div>
    <div class="kpi"><div class="n" style="color:{status_col}">{first['window'][-5:] if first else '--'}</div><div class="l">1re alerte</div></div>
  </div>

  <div class="grid">
    <div class="panel"><h3>Volume &amp; alertes <span>· messages par heure, traits = detections</span></h3>
      <img src="data:image/png;base64,{charts['timeline']}"></div>
    <div class="panel"><h3>Score de tension <span>· seuil 55</span></h3>
      <img src="data:image/png;base64,{charts['tension']}"></div>
  </div>

  <div class="grid2">
    <div class="panel"><h3>Evolution du sentiment</h3>
      <img src="data:image/png;base64,{charts['sentiment']}"></div>
    <div class="panel"><h3>Narratifs dominants <span>· dans les fenetres en alerte</span></h3>
      <img src="data:image/png;base64,{charts['narratifs']}"></div>
  </div>

  <div class="panel" style="margin-bottom:14px;"><h3>Acteurs cles <span>· comptes recurrents dans les alertes</span></h3>
    <img src="data:image/png;base64,{charts['acteurs']}" style="max-width:560px;"></div>

  <div class="panel">
    <h3>Journal des alertes <span>· {len(alerts)} detections</span></h3>
    <table>
      <thead><tr><th>Fenetre</th><th>Niveau</th><th>Tension</th><th>Volume</th><th>Croissance</th><th>Narratifs</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </div>

  <div class="foot">
    Genere automatiquement par l'Agent Vigie &middot; detection par anomalie de rythme (z-score sur baseline glissante)<br>
    Le JSON destine a l'agent suivant est exporte separement (vigie_output.json)
  </div>

</body></html>"""

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path
