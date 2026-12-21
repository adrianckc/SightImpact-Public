def describe(c, r, tr, stamp):
    a, b, d = r["baseline"], r["scenario"], r["alternative"]

    def money(n):
        return f"{n / 100:,.2f}"

    def mark(i):
        return tr("Yes", "是") if i else tr("No", "否")

    kept = a["coverage"] - b["lost"]
    combos = r["search"]["combinations"]
    aliases = {x["id"]: "A" + str(i + 1) for i, x in enumerate(c["assets"])}
    return dict(
        title=tr("Detection coverage and cost", "偵測覆蓋與成本"),
        status=tr("Meets modeled constraints", "符合模型限制")
        if b["passes"] and a["coverage"]
        else tr("Review coverage before proceeding", "請先覆核偵測缺口"),
        summary=tr(
            f"The proposal keeps {kept} of {a['coverage']} baseline asset and technique pair{'s' if a['coverage'] != 1 else ''}. "
            f"It leaves {b['critical_lost']} critical gap{'s' if b['critical_lost'] != 1 else ''}. "
            f"The cost comparison covers {combos} combination{'s' if combos != 1 else ''}.",
            f"建議方案保留原有 {a['coverage']} 組資產與技術配對中的 {kept} 組，造成 {b['critical_lost']} 個關鍵缺口。系統比較了 {combos} 個組合以找出每月成本最低的可行方案。",
        ),
        metrics=list(
            zip(
                tr(
                    ["Baseline HKD", "Proposed HKD", "Alternative HKD", "Lost pairs"],
                    ["原有港元", "建議港元", "替代港元", "失去配對"],
                ),
                [money(x["cost_cents"]) for x in (a, b, d)] + [b["lost"]],
            )
        ),
        checks={
            "CRITICAL": tr(
                "Validate every affected critical asset and its remaining detection path.",
                "核實受影響的關鍵資產及其剩餘偵測路徑。",
            ),
            "RULES": tr(
                "Replay representative events against the proposed fields, retention and sampling.",
                "用代表性事件重播新欄位、保留期及抽樣設定。",
            ),
            "COST": tr(
                "Confirm currency, contracted rates and available service tiers before budgeting.",
                "制訂預算前先核實幣別、合約價格及可用服務級別。",
            ),
        },
        limit=tr(
            "Dependency coverage does not measure detection accuracy. The minimum is restricted to supplied options, a 30-day model and the specified preservation constraints.",
            "依賴關係無法量度偵測準確度。最低成本只適用於所提供選項、30 天模型及指定保留要求。",
        ),
        tables=[
            (
                tr("Monthly plan comparison in HKD", "每月方案比較（港元）"),
                tr(
                    ["Plan", "Monthly", "Saved", "Covered", "Lost", "Critical loss"],
                    ["方案", "每月", "節省", "覆蓋", "失去", "關鍵損失"],
                ),
                [
                    (
                        title,
                        money(p["cost_cents"]),
                        money(p.get("savings_cents", 0)),
                        p["coverage"],
                        p.get("lost", 0),
                        p.get("critical_lost", 0),
                    )
                    for title, p in zip(
                        tr(["Current", "Proposed", "Alternative"], ["原有", "建議", "替代"]), (a, b, d)
                    )
                ],
            ),
            (
                tr("Capability paths by asset", "各項資產的偵測路徑"),
                tr(
                    ["Asset", "Critical", "Technique", "Current rules", "Proposed", "Alternative"],
                    ["資產", "關鍵", "技術", "原有規則數", "建議", "替代"],
                ),
                [
                    (
                        aliases[x["asset"]],
                        mark(x["critical"]),
                        x["technique"],
                        len(x["before"]),
                        len(x["after"]),
                        len(x["alternative"]),
                    )
                    for x in r["pairs"]
                ],
            ),
        ],
    )
