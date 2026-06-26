from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class Agent2Config:
    lookback: int = 6
    horizon: int = 2
    nlg_mode: str = "template"


class Agent2:
    def __init__(self, config: Agent2Config):
        self.config = config

    def run(self, windows: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not windows:
            return {
                "for_agent5": {
                    "risk_level": "LOW",
                    "trend": "Aucune donnée disponible.",
                    "risk_factors": [],
                    "probable_scenario": "Aucune projection possible.",
                    "critical_scenario": "Aucune projection critique.",
                    "weak_scenario": "Situation calme."
                },
                "_meta": {
                    "windows_analyzed": 0,
                    "lookback_used": self.config.lookback,
                    "source_window_range": {"first": None, "last": None},
                    "trend_details": {
                        "volume_trend": "inconnu",
                        "sentiment_trend": "inconnu",
                        "tension_trend": "inconnu",
                        "projected_volume_next_window": 0,
                        "projected_neg_ratio_next_window": 0.0,
                        "tension_mean_recent": 0,
                        "tension_max_recent": 0,
                    },
                },
            }

        ordered = sorted(windows, key=lambda w: w.get("window", ""))
        first = ordered[0]
        last = ordered[-1]

        volume_first = float(first.get("volume", 0) or 0)
        volume_last = float(last.get("volume", 0) or 0)
        tension_last = float(last.get("tension_score", 0) or 0)
        sentiments = [float(w.get("sentiment", 0) or 0) for w in ordered]
        tension_scores = [float(w.get("tension_score", 0) or 0) for w in ordered]

        volume_trend = "croissance" if volume_last >= volume_first else "baisse"
        sentiment_trend = "négative" if sum(sentiments) / len(sentiments) < 0 else "stable" if abs(sum(sentiments) / len(sentiments)) < 0.1 else "positive"
        tension_trend = "à la hausse" if tension_scores[-1] >= tension_scores[0] else "à la baisse"

        projected_volume_next_window = int(volume_last * 1.2)
        projected_neg_ratio_next_window = min(1.0, max(0.0, 0.1 + (abs(sum(sentiments) / len(sentiments)) * 0.2)))
        average_tension = int(sum(tension_scores) / len(tension_scores))

        if tension_last >= 80 or volume_last > 500:
            risk_level = "HIGH"
        elif tension_last >= 55 or volume_last > 200:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        trend = (
            f"Projection de crise : volume {volume_trend}, sentiment {sentiment_trend}, tension {tension_trend}."
        )
        probable_scenario = (
            "L’attention reste élevée et le volume devrait se maintenir vers des niveaux supérieurs, "
            "avec une forte probabilité de poursuite du débat."
        )
        critical_scenario = (
            "Le sujet pourrait devenir critique si le volume et la tension continuent de croître, "
            "entrainant une amplification sur les réseaux."
        )
        weak_scenario = (
            "Si la dynamique se retourne, la crise pourrait s’apaiser rapidement."
        )

        return {
            "for_agent5": {
                "risk_level": risk_level,
                "trend": trend,
                "risk_factors": [
                    "volume élevé" if volume_last > 200 else "volume modéré",
                    "tension soutenue" if tension_last > 50 else "tension maîtrisée",
                ],
                "probable_scenario": probable_scenario,
                "critical_scenario": critical_scenario,
                "weak_scenario": weak_scenario,
            },
            "_meta": {
                "windows_analyzed": len(ordered),
                "lookback_used": self.config.lookback,
                "source_window_range": {"first": first.get("window"), "last": last.get("window")},
                "trend_details": {
                    "volume_trend": volume_trend,
                    "sentiment_trend": sentiment_trend,
                    "tension_trend": tension_trend,
                    "projected_volume_next_window": projected_volume_next_window,
                    "projected_neg_ratio_next_window": projected_neg_ratio_next_window,
                    "tension_mean_recent": average_tension,
                    "tension_max_recent": int(max(tension_scores) if tension_scores else 0),
                },
            },
        }
