from collections import Counter
from threading import Lock

DURATION_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0)

_lock = Lock()
_request_count = 0
_status_counts: Counter[str] = Counter()
_duration_bucket_counts: Counter[float] = Counter()
_duration_sum = 0.0
_duration_count = 0


def record_http_request(*, status_code: int, duration_seconds: float) -> None:
    global _duration_count, _duration_sum, _request_count
    status_class = f"{status_code // 100}xx"
    with _lock:
        _request_count += 1
        _status_counts[status_class] += 1
        _duration_sum += duration_seconds
        _duration_count += 1
        for bucket in DURATION_BUCKETS:
            if duration_seconds <= bucket:
                _duration_bucket_counts[bucket] += 1


def metrics_snapshot() -> dict[str, int | float]:
    with _lock:
        errors = sum(
            count for status_class, count in _status_counts.items() if status_class.startswith("5")
        )
        return {
            "requests_total": _request_count,
            "errors_total": errors,
            "duration_seconds_sum": _duration_sum,
            "duration_seconds_count": _duration_count,
        }


def prometheus_metrics(
    *,
    service_name: str,
    environment: str,
    version: str,
    prediction_rows: int,
) -> str:
    with _lock:
        request_count = _request_count
        status_counts = dict(_status_counts)
        bucket_counts = dict(_duration_bucket_counts)
        duration_sum = _duration_sum
        duration_count = _duration_count

    lines = [
        "# HELP mapbp_http_requests_total Total HTTP requests processed by this process.",
        "# TYPE mapbp_http_requests_total counter",
        f"mapbp_http_requests_total {request_count}",
        "# HELP mapbp_http_responses_total HTTP responses by status class.",
        "# TYPE mapbp_http_responses_total counter",
    ]
    for status_class in ("1xx", "2xx", "3xx", "4xx", "5xx"):
        lines.append(
            f'mapbp_http_responses_total{{status_class="{status_class}"}} '
            f"{status_counts.get(status_class, 0)}"
        )
    lines.extend(
        [
            "# HELP mapbp_http_request_duration_seconds HTTP request latency.",
            "# TYPE mapbp_http_request_duration_seconds histogram",
        ]
    )
    for bucket in DURATION_BUCKETS:
        lines.append(
            'mapbp_http_request_duration_seconds_bucket{le="'
            + str(bucket)
            + '"} '
            + str(bucket_counts.get(bucket, 0))
        )
    lines.append(f'mapbp_http_request_duration_seconds_bucket{{le="+Inf"}} {duration_count}')
    lines.append(f"mapbp_http_request_duration_seconds_sum {duration_sum}")
    lines.append(f"mapbp_http_request_duration_seconds_count {duration_count}")
    lines.extend(
        [
            "# HELP mapbp_service_info Static service build metadata.",
            "# TYPE mapbp_service_info gauge",
            "mapbp_service_info"
            f'{{service="{service_name}",environment="{environment}",version="{version}"}} 1',
            "# HELP mapbp_prediction_rows Current persisted prediction rows.",
            "# TYPE mapbp_prediction_rows gauge",
            f"mapbp_prediction_rows {prediction_rows}",
            "# HELP mapbp_liquipedia_external_calls_total External Liquipedia calls.",
            "# TYPE mapbp_liquipedia_external_calls_total counter",
            "mapbp_liquipedia_external_calls_total 0",
            "",
        ]
    )
    return "\n".join(lines)
