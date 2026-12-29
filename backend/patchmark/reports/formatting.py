"""How numbers and caveats are worded, wherever they are shown."""

from patchmark.analytics.metrics import MetricDefinition, MetricValue

UNKNOWN = "unknown"
CAVEATS = (
    "Passing tests is evidence, not proof, of a correct solution.",
    "Ranges are 95% Wilson confidence intervals. Overlapping ranges mean the runs do "
    "not show which model is better.",
)
SIMULATED_NOTE = "Models marked (simulated) replay stored patches. Their results are not real."


def format_value(definition: MetricDefinition, metric: MetricValue) -> str:
    if metric.value is None:
        return UNKNOWN if definition.unit == "usd" else "-"
    value = metric.value
    match definition.unit:
        case "ratio":
            text = f"{value:.0%}"
            if metric.low is not None and metric.high is not None:
                text += f" ({metric.low:.0%}–{metric.high:.0%})"
        case "ms":
            text = format_ms(value)
        case "usd":
            text = f"${value:.4f}"
        case _:
            text = f"{value:,.0f}"
    return text


def format_metric(definition: MetricDefinition, metric: MetricValue) -> str:
    text = format_value(definition, metric)
    return text if metric.value is None else f"{text}, n={metric.sample_size}"


def format_ms(value: float) -> str:
    return f"{value / 1000:.2f} s" if value >= 1000 else f"{value:.0f} ms"
