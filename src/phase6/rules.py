"""Traceable, deterministic Phase 6 monitoring and advisory rules."""
from __future__ import annotations

import pandas as pd

from .data import forecast_period_label

ELEVATED = {"High", "Very High"}
PRIORITY = {"Priority": 0, "Watch": 1, "Routine": 2}


def advisories(forward: pd.DataFrame, historical: pd.DataFrame) -> pd.DataFrame:
    latest = (historical.sort_values("date")
              .groupby("county_id", as_index=False).tail(1)
              .set_index("county_id"))
    rows = []
    for county_id, group in forward.groupby("county_id"):
        group = group.sort_values("horizon_months")
        elevated = group[group["dri_risk_category"].isin(ELEVATED)]
        current = latest.loc[county_id]
        trigger = elevated.iloc[0] if not elevated.empty else None
        if len(elevated) == 3:
            priority = "Priority"
            advisory = "Persistent elevated forward risk across all three forecast periods; review preparedness and contingency options."
            rationale = "All three forward DRI classifications are High or Very High."
        elif not elevated.empty:
            priority = "Watch"
            period = forecast_period_label(trigger.forecast_issue_month, int(trigger.horizon_months))
            advisory = f"Elevated forward risk first appears in {period}; increase monitoring and readiness review."
            rationale = f"{period} overall drought risk is {trigger.dri_risk_category}."
        elif current["dri_risk_category"] in ELEVATED:
            priority = "Watch"
            advisory = "Current DRI is elevated; maintain active monitoring while forward risk is reviewed."
            rationale = f"Latest historical DRI is {current.dri_risk_category}."
        else:
            priority = "Routine"
            advisory = "No configured elevated-risk trigger; continue routine monitoring."
            rationale = "Current and all three forecast-period DRI classifications are below the elevated threshold."
        rows.append({
            "county_id": county_id,
            "county_name": group.iloc[0].county_name,
            "priority": priority,
            "advisory": advisory,
            "rationale": rationale,
            "issue_date": group["forecast_issue_month"].max(),
            "triggering_horizon": f"H{int(trigger.horizon_months)}" if trigger is not None else "Current",
            "triggering_period": forecast_period_label(trigger.forecast_issue_month, int(trigger.horizon_months)) if trigger is not None else "Current conditions",
            "triggering_dri": trigger.dri if trigger is not None else current.dri,
            "triggering_classification": trigger.dri_risk_category if trigger is not None else current.dri_risk_category,
            "persistent_elevated": len(elevated) == 3,
        })
    result = pd.DataFrame(rows)
    return result.sort_values(
        ["priority", "county_name"],
        key=lambda col: col.map(PRIORITY) if col.name == "priority" else col,
    ).reset_index(drop=True)


def alerts(forward: pd.DataFrame, historical: pd.DataFrame) -> pd.DataFrame:
    """Return only deterministic Watch/Priority rows; no external notifications are sent."""
    return advisories(forward, historical).query("priority != 'Routine'").reset_index(drop=True)
