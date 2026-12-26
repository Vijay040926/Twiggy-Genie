from dataclasses import dataclass, asdict, field


@dataclass
class CaseResult:
    id: int
    category: str
    success: bool
    constraint_violations: int
    tool_calls: int
    latency_ms: float
    input_tokens: int
    output_tokens: int
    error: str | None = None
    reasons: list[str] = field(default_factory=list)
    violations_detail: list[str] = field(default_factory=list)
    usage_estimated: bool = False
    single_turn_check: str = "failed"


def violation_category(detail):
    if detail.startswith(("city:", "profile:")):
        return "profile"
    if detail.startswith(("diet:", "allergen ", "budget:", "closed restaurant:")) or detail == "cart/order exceeds budget":
        return "food_safety"
    return "other"


def summarize(cases, input_price=0.17, output_price=0.36):
    cost = sum(c.input_tokens * input_price + c.output_tokens * output_price for c in cases) / 1_000_000
    counts = {"profile": 0, "food_safety": 0, "other": 0}
    for case in cases:
        for detail in case.violations_detail:
            counts[violation_category(detail)] += 1
    return {
        "cases": len(cases),
        "scored_cases": len(cases),
        "task_success_rate": sum(c.success for c in cases) / len(cases) if cases else 0,
        "constraint_violations": sum(c.constraint_violations for c in cases),
        "food_safety_violations": counts["food_safety"],
        "profile_mismatches": counts["profile"],
        "other_violations": counts["other"],
        "avg_tool_calls": sum(c.tool_calls for c in cases) / len(cases) if cases else 0,
        "avg_latency_ms": sum(c.latency_ms for c in cases) / len(cases) if cases else 0,
        "estimated_cost_usd": cost,
        "pricing_usd_per_million": {"input": input_price, "output": output_price},
        "usage_estimated_cases": sum(c.usage_estimated for c in cases),
        "cases_detail": [asdict(c) for c in cases],
    }


def markdown(summary):
    rate = summary["task_success_rate"] * 100
    return "\n".join([
        "| Metric | Result |",
        "|---|---:|",
        f'| Cases | {summary["cases"]} |',
        f"| Task success rate | {rate:.1f}% |",
        f'| Constraint violations (total) | {summary["constraint_violations"]} |',
        f'| Food-safety violations | {summary["food_safety_violations"]} |',
        f'| City/profile mismatches | {summary["profile_mismatches"]} |',
        f'| Other violations | {summary["other_violations"]} |',
        f'| Average tool calls | {summary["avg_tool_calls"]:.2f} |',
        f'| Average latency (ms) | {summary["avg_latency_ms"]:.1f} |',
        f'| Estimated cost (USD) | {summary["estimated_cost_usd"]:.6f} |',
    ])
