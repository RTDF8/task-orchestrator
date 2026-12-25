"""Project one job's token usage and calibrate it using optional local aggregates."""

from decimal import Decimal, localcontext
from math import ceil


DEFAULT_MIN_VERIFIED = 10
UNDERFORECAST_RATIO = 2
UNDERFORECAST_SHORTFALL = 1000


def nonnegative_number(value, name):
    if type(value) not in (int, float, Decimal):
        raise ValueError(f"{name} must be a finite nonnegative number.")
    number = Decimal(str(value)) if type(value) is float else Decimal(value)
    if not number.is_finite() or number < 0:
        raise ValueError(f"{name} must be a finite nonnegative number.")
    return number


def forecast(work, *, steps=1, growth=0, reuse=0, history=None, min_verified=DEFAULT_MIN_VERIFIED):
    """Return the whole-job token estimate for one attempt and an extra-pass probability floor."""
    if not isinstance(work, (tuple, list)) or len(work) != 3:
        raise ValueError("Work must contain input, cached input, and output token counts.")
    if any(type(n) is not int or n < 0 for n in work) or work[1] > work[0]:
        raise ValueError("Expected integer tokens with 0 <= cached <= input and nonnegative output.")
    if type(steps) is not int or steps < 1:
        raise ValueError("Steps must be a positive integer.")
    if type(growth) is not int or growth < 0:
        raise ValueError("Growth must be a nonnegative integer.")
    if type(min_verified) is not int or min_verified < 1:
        raise ValueError("Minimum verified observations must be a positive integer.")
    reuse = nonnegative_number(reuse, "Reuse")
    if reuse > 1:
        raise ValueError("Reuse must be a fraction from 0 to 1.")

    initial_input, cached, output = work
    additional_steps = steps - 1
    preceding_input = additional_steps * initial_input + growth * additional_steps * (steps - 2) // 2
    total_input = preceding_input + initial_input + growth * additional_steps
    if preceding_input and reuse:
        preceding = Decimal(preceding_input)
        with localcontext() as context:
            context.prec = len(preceding.as_tuple().digits) + len(reuse.as_tuple().digits)
            cached += int(reuse * preceding)

    uncached = total_input - cached
    result = {
        "tokens": [total_input, cached, output],
        "retry_floor": 0.0,
        "source": "projected" if steps > 1 else "explicit",
        "verified": 0,
        "warnings": [],
    }
    if history is None:
        return result
    if not isinstance(history, dict):
        raise ValueError("History must be a statistics profile.")
    verified = history.get("verified")
    if type(verified) is not int or verified < 0:
        raise ValueError("Verified observations must be a nonnegative integer.")
    if verified == 0:
        return result

    mean_input = nonnegative_number(history.get("mean_input"), "Mean input")
    mean_cached = nonnegative_number(history.get("mean_cached"), "Mean cached input")
    mean_output = nonnegative_number(history.get("mean_output"), "Mean output")
    mean_retries = nonnegative_number(history.get("mean_retries"), "Mean retries")
    retry_rate = nonnegative_number(history.get("retry_rate"), "Retry rate")
    if mean_cached > mean_input or retry_rate > 1:
        raise ValueError("History must have cached input at most input and a retry rate at most 1.")

    passes = 1 + mean_retries
    observed_input = mean_input / passes
    observed_uncached = (mean_input - mean_cached) / passes
    observed_output = mean_output / passes
    shortfalls = [label for label, estimate, observation in (
        ("input", total_input, observed_input),
        ("uncached input", uncached, observed_uncached),
        ("output", output, observed_output),
    ) if observation >= UNDERFORECAST_RATIO * estimate and observation - estimate >= UNDERFORECAST_SHORTFALL]
    if shortfalls:
        result["warnings"].append("Measured tokens per attempt are much higher than estimated for "
                                  + ", ".join(shortfalls) + ".")

    if verified >= min_verified:
        total_input = max(total_input, ceil(observed_input))
        uncached = max(uncached, ceil(observed_uncached))
        output = max(output, ceil(observed_output))
        result.update(tokens=[total_input, total_input - uncached, output],
                      retry_floor=float(retry_rate), source="history", verified=verified)
    return result
