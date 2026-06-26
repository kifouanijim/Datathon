"""
================================================================================
 AGENT VIGIE  —  Analyste de crise (sortie JSON par fenetre temporelle)
================================================================================
Premier maillon du pipeline. Pour CHAQUE fenetre temporelle, l'agent repond aux
5 questions du cahier des charges et produit un JSON propre :

  1. Quand la crise accelere ?  -> volume, volume_growth_rate
  2. Quels narratifs dominent ? -> dominant_narratives, top_hashtags
  3. Qui amplifie ?             -> key_actors
  4. Quels signaux faibles ?    -> negative_ratio (+ variation), dominant_message
  5. Quel niveau d'alerte ?     -> tension_score (0-100), alert_level, diagnosis

Conception :
- 90 % des champs sont calcules par simple agregation (rapide, deterministe,
  explicable). Aucun LLM requis pour le fonctionnement de base.
- 2 champs en langage naturel (dominant_message, diagnosis) ont DEUX modes :
    * mode "template" (par defaut) : autonome, sans dependance, sans cout ;
    * mode "llm" (optionnel) : un appel Claude pour une formulation plus fine.

Reutilisabilite : aucun nom propre, aucun mot-cle code en dur. L'agent decouvre
narratifs / acteurs / hashtags dans les donnees. Fonctionne sur n'importe quel
corpus au meme format.
================================================================================
"""

import pandas as pd
import numpy as np
import json
import re
from collections import Counter
from dataclasses import dataclass


# ==============================================================================
# CONFIGURATION
# ==============================================================================
@dataclass
class VigieConfig:
    bucket: str = "1h"            # taille d'une fenetre temporelle
    baseline_window: int = 12     # nb de fenetres passees = "rythme normal"
    z_threshold: float = 3.0      # ecart-type au-dessus du normal = anomalie
    min_volume: int = 30          # garde-fou anti micro-volume
    top_n: int = 5                # nb d'elements dans les tops
    nlg_mode: str = "template"    # "template" (autonome) ou "llm" (Claude)


# ==============================================================================
# OUTILS DE CONTENU  (legers, sans modele externe)
# ==============================================================================
_STOP = set("""
le la les un une de des du et a au aux en que qui ne pas pour sur dans ce ses son
sa se est il elle on plus avec ou par mais tout vous nous je tu cette ces leur c d
l m n s t qu y si comme fait font ete etre sont avoir cela tres bien rien quand
votre notre vos nos ils elles lui me te ma mon mes ton tes son siens dont sans
aussi meme alors donc car ni or http https co rt amp via the to of and is it ca
cest plus fait faire dit dis tous toute toutes leurs
""".split())


def _tokens(series):
    text = " ".join(series.dropna().astype(str).str.lower())
    return [w for w in re.findall(r"[a-zàâçéèêëîïôûùüÿñæœ]{4,}", text) if w not in _STOP]


def _parse_hashtags(series):
    c = Counter()
    for cell in series.dropna():
        for h in re.split(r"[,\s;]+", str(cell)):
            h = h.strip().lower()
            if h.startswith("#") and len(h) > 2:
                c[h] += 1
    return c


def _repost_author(url):
    try:
        return url.split("twitter.com/")[1].split("/")[0]
    except Exception:
        return None


# ==============================================================================
# AGENT
# ==============================================================================
class AgentVigie:
    def __init__(self, config: VigieConfig = None):
        self.cfg = config or VigieConfig()

    def _timeseries(self, df):
        d = df.copy()
        d["ts"] = pd.to_datetime(d["Date"], errors="coerce")
        d = d.dropna(subset=["ts"])
        d["neg"] = (d["Sentiment"].astype(str) == "negative").astype(int)
        d["reach_v"] = pd.to_numeric(d.get("Reach", 0), errors="coerce").fillna(0)
        g = d.set_index("ts").resample(self.cfg.bucket)
        ts = pd.DataFrame({
            "volume": g.size(),
            "reach": g["reach_v"].sum(),
            "neg_ratio": g["neg"].mean(),
        }).fillna(0)
        return ts, d

    def _zscore(self, s):
        w = self.cfg.baseline_window
        roll = s.shift(1).rolling(w, min_periods=max(3, w // 2))
        z = (s - roll.mean()) / roll.std().replace(0, np.nan)
        return z.fillna(0)

    def _tension(self, z_vol, z_reach, neg_ratio):
        accel = np.clip(z_vol / 8, 0, 1)
        spread = np.clip(z_reach / 8, 0, 1)
        negv = np.clip(neg_ratio / 0.5, 0, 1)
        return int(round(100 * (0.55 * accel + 0.20 * spread + 0.25 * negv)))

    @staticmethod
    def _level(tension):
        return ("CRITICAL" if tension >= 75 else
                "HIGH" if tension >= 55 else
                "MEDIUM" if tension >= 35 else
                "LOW")

    def _content(self, sub):
        hashtags = _parse_hashtags(sub["Hashtags"]) if "Hashtags" in sub else Counter()
        col = "message_normalizer" if "message_normalizer" in sub else "Full Text"
        words = Counter(_tokens(sub[col]))
        reposted = sub["X Repost of"].dropna().map(_repost_author) if "X Repost of" in sub else pd.Series([], dtype=str)
        actors = Counter(reposted.dropna())
        actors.update(sub["Author"].value_counts().head(self.cfg.top_n * 2).to_dict())
        dom_msg = ""
        if len(reposted.dropna()):
            top_src = reposted.value_counts().idxmax()
            dom_msg = f"Compte le plus relaye dans la fenetre : @{top_src}"
        return {
            "narratives": [w for w, _ in words.most_common(self.cfg.top_n)],
            "hashtags": [h for h, _ in hashtags.most_common(self.cfg.top_n)],
            "actors": [a for a, _ in actors.most_common(self.cfg.top_n)],
            "dominant_message": dom_msg,
        }

    def _diagnose(self, record):
        if self.cfg.nlg_mode == "llm":
            out = self._diagnose_llm(record)
            if out:
                return out
        lvl = record["alert_level"]
        gr = record["volume_growth_rate"]
        narr = ", ".join(record["dominant_narratives"][:3]) or "indetermines"
        dneg = record["negative_ratio"] - record["negative_ratio_previous"]
        if lvl in ("CRITICAL", "HIGH"):
            diag = (f"Acceleration forte (+{gr:.0%}) "
                    f"{'avec montee du negatif ' if dneg > 0.03 else ''}"
                    f"portee par les narratifs : {narr}.")
            step = "Preparer une reponse avant la fin de la fenetre suivante."
        elif lvl == "MEDIUM":
            diag = f"Fremissement a surveiller (+{gr:.0%}). Narratifs : {narr}."
            step = "Renforcer la veille ; communication pas encore necessaire."
        else:
            diag = "Activite dans la norme, pas de signal d'emballement."
            step = "Surveillance passive."
        return diag, step

    def _diagnose_llm(self, record):
        try:
            import anthropic
            client = anthropic.Anthropic()
            prompt = (
                "Tu es analyste de crise. A partir de ces metriques d'une fenetre "
                "temporelle, ecris un diagnostic factuel (1 phrase) et une action "
                "recommandee (1 phrase). Reponds en JSON {\"diagnosis\":..,\"step\":..}.\n"
                f"Donnees : {json.dumps(record, ensure_ascii=False)}"
            )
            msg = client.messages.create(
                model="claude-sonnet-4-6", max_tokens=300,
                messages=[{"role": "user", "content": prompt}],
            )
            txt = "".join(b.text for b in msg.content if b.type == "text")
            data = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
            return data["diagnosis"], data["step"]
        except Exception:
            return None

    def run(self, df):
        ts, d = self._timeseries(df)
        ts["z_vol"] = self._zscore(ts["volume"])
        ts["z_reach"] = self._zscore(ts["reach"])
        ts["growth"] = ts["volume"].pct_change().replace([np.inf, -np.inf], 0).fillna(0)

        results = []
        idx = list(ts.index)
        for i, t in enumerate(idx):
            row = ts.loc[t]
            if row["volume"] < 1:
                continue
            tension = self._tension(row["z_vol"], row["z_reach"], row["neg_ratio"])
            is_alert = (row["z_vol"] >= self.cfg.z_threshold) and (row["volume"] >= self.cfg.min_volume)
            sub = d[(d["ts"] >= t) & (d["ts"] < t + pd.Timedelta(self.cfg.bucket))]
            content = self._content(sub)
            prev_neg = ts.iloc[i - 1]["neg_ratio"] if i > 0 else row["neg_ratio"]

            record = {
                "window": t.strftime("%Y-%m-%d %H:%M"),
                "alert_level": self._level(tension),
                "is_alert": bool(is_alert),
                "tension_score": tension,
                "volume": int(row["volume"]),
                "volume_growth_rate": round(float(row["growth"]), 3),
                "negative_ratio": round(float(row["neg_ratio"]), 3),
                "negative_ratio_previous": round(float(prev_neg), 3),
                "dominant_narratives": content["narratives"],
                "top_hashtags": content["hashtags"],
                "key_actors": content["actors"],
                "dominant_message": content["dominant_message"],
            }
            diag, step = self._diagnose(record)
            record["diagnosis"] = diag
            record["recommended_next_step"] = step
            results.append(record)
        return results

    def alerts_only(self, results):
        return [r for r in results if r["is_alert"]]


# ==============================================================================
# DEMO
# ==============================================================================
if __name__ == "__main__":
    import os
    HERE = os.path.dirname(os.path.abspath(__file__))
    xlsx = next((f for f in os.listdir(HERE) if f.endswith(".xlsx")
                 and "dico" not in f.lower() and "dict" not in f.lower()), None)
    df = pd.read_excel(os.path.join(HERE, xlsx))

    vigie = AgentVigie(VigieConfig(nlg_mode="template"))
    results = vigie.run(df)
    alerts = vigie.alerts_only(results)

    print("=" * 70)
    print(f" AGENT VIGIE — {len(results)} fenetres analysees, {len(alerts)} en alerte")
    print("=" * 70)

    sample = next((r for r in results if r["window"] == "2026-03-26 16:00"), alerts[0])
    print("\nExemple — JSON produit pour la fenetre du pic (26/03 16h) :\n")
    print(json.dumps(sample, ensure_ascii=False, indent=2))

    # ========================================================================
    #  DEUX SORTIES, DEUX DESTINATAIRES
    # ========================================================================
    # 1) JSON  -> pour l'AGENT SUIVANT (machine). Structure, ré-ingérable.
    with open(os.path.join(HERE, "vigie_output.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "vigie_alerts.json"), "w", encoding="utf-8") as f:
        json.dump(alerts, f, ensure_ascii=False, indent=2)
    print(f"\n[Pour l'agent suivant]")
    print(f"  -> {len(results)} fenetres  -> vigie_output.json")
    print(f"  -> {len(alerts)} alertes   -> vigie_alerts.json")

    # 2) DASHBOARD HTML -> pour l'HUMAIN. Visuel, a projeter.
    print(f"\n[Pour l'humain]")
    if alerts:
        try:
            from vigie_dashboard import generate_dashboard
            dash = os.path.join(HERE, "vigie_dashboard.html")
            generate_dashboard(results, alerts, df, dash)
            print(f"  -> dashboard genere automatiquement -> vigie_dashboard.html")
        except ImportError:
            print("  [info] Pour le dashboard : pip install matplotlib")
    else:
        print("  [info] Aucune alerte -> pas de dashboard genere.")
