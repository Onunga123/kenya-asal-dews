"""Traceable, deterministic Phase 6 monitoring and advisory rules."""
from __future__ import annotations

import pandas as pd

from .data import forecast_period_label

ELEVATED = {"High", "Very High"}
PRIORITY = {"Priority": 0, "Watch": 1, "Routine": 2}


def advisories(forward: pd.DataFrame, historical: pd.DataFrame, *, target_month=None) -> pd.DataFrame:
    """Return traceable advisories, optionally limited to one target month.

    The rule is evaluated against all supplied forward periods first.  When a
    target month is requested, an advisory is retained only if its rule applies
    to that month's actual county record.  This preserves advisories spanning
    multiple periods without making their applicability depend on row order.
    """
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
            advisory = "Persistent concerning risk across all three forecast periods; review preparedness and contingency options."
            rationale = "All three forward overall risk classifications are High or Very High."
        elif not elevated.empty:
            priority = "Watch"
            period = forecast_period_label(trigger.forecast_issue_month, int(trigger.horizon_months))
            advisory = f"Concerning forward risk first appears in {period}; increase monitoring and readiness review."
            rationale = f"{period} overall drought risk is {trigger.dri_risk_category}."
        elif current["dri_risk_category"] in ELEVATED:
            priority = "Watch"
            advisory = "Current overall drought risk is concerning; maintain active monitoring while future risk is reviewed."
            rationale = f"Latest overall drought risk is {current.dri_risk_category}."
        else:
            priority = "Routine"
            advisory = "No configured concern is identified; continue routine monitoring."
            rationale = "Current and all three forecast-period risk classifications are below the concern boundary."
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
    if result.empty:
        return pd.DataFrame(columns=[
            "county_id", "county_name", "priority", "advisory", "rationale",
            "issue_date", "triggering_horizon", "triggering_period", "triggering_dri",
            "triggering_classification", "persistent_elevated",
        ])
    if target_month is not None:
        target_period = pd.Timestamp(target_month).to_period("M")
        applicable = []
        for _, row in result.iterrows():
            county_forward = forward[forward["county_id"] == row["county_id"]]
            selected_period = county_forward[
                county_forward["target_month"].dt.to_period("M") == target_period
            ]
            if selected_period.empty:
                applicable.append(False)
            elif row["priority"] == "Routine" or row["triggering_horizon"] == "Current":
                applicable.append(True)
            else:
                applicable.append(selected_period["dri_risk_category"].isin(ELEVATED).any())
        result = result.loc[applicable].reset_index(drop=True)
        if not result.empty:
            for index, row in result.iterrows():
                county_forward = forward[forward["county_id"] == row["county_id"]]
                selected_period = county_forward[
                    county_forward["target_month"].dt.to_period("M") == target_period
                ]
                if row["priority"] != "Routine" and row["triggering_horizon"] != "Current":
                    selected_record = selected_period.sort_values("target_month").iloc[0]
                    result.loc[index, "triggering_period"] = pd.Timestamp(
                        selected_record["target_month"]
                    ).strftime("%B %Y")
                    result.loc[index, "triggering_horizon"] = f"H{int(selected_record['horizon_months'])}"
                    if row["persistent_elevated"]:
                        result.loc[index, "triggering_dri"] = selected_record["dri"]
                        result.loc[index, "triggering_classification"] = selected_record["dri_risk_category"]
    return result.sort_values(
        ["priority", "county_name"],
        key=lambda col: col.map(PRIORITY) if col.name == "priority" else col,
    ).reset_index(drop=True)


def alerts(forward: pd.DataFrame, historical: pd.DataFrame) -> pd.DataFrame:
    """Return only deterministic Watch/Priority rows; no external notifications are sent."""
    return advisories(forward, historical).query("priority != 'Routine'").reset_index(drop=True)
