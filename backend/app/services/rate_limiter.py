import threading
import time
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

# Sliding window rate limiter in memory (fallback when Redis is unavailable)
# Keys: (type, identifier) -> list of timestamps
_WINDOWS: Dict[str, List[float]] = defaultdict(list)
_LOCK = threading.Lock()


def check_rate_limit(
    key_prefix: str,
    identifier: str,
    limit: int,
    window_seconds: int,
) -> Tuple[bool, int]:
    """Check if identifier exceeded limit in window_seconds.
    Returns (allowed: bool, retry_after_seconds: int).
    """
    if limit <= 0:
        return True, 0

    now = time.time()
    bucket_key = f"{key_prefix}:{identifier}"
    with _LOCK:
        timestamps = _WINDOWS[bucket_key]
        cutoff = now - window_seconds
        valid = [ts for ts in timestamps if ts > cutoff]
        _WINDOWS[bucket_key] = valid

        if len(valid) >= limit:
            oldest = valid[0]
            retry_after = max(1, int(oldest + window_seconds - now))
            return False, retry_after

        valid.append(now)
        _WINDOWS[bucket_key] = valid
    return True, 0


def reset_rate_limit(key_prefix: str, identifier: str) -> None:
    bucket_key = f"{key_prefix}:{identifier}"
    with _LOCK:
        _WINDOWS.pop(bucket_key, None)


def check_lead_intake_rate_limits(
    api_key_id: str,
    ip_hash: str,
    phone: str,
) -> Tuple[bool, Optional[str], int]:
    """Enforce:
    - 60 requests/min per API key
    - 20 requests/min per IP
    - 3 submissions/hr per phone number
    """
    # 1. API key limit: 60/min
    allowed, retry_after = check_rate_limit("api_key", api_key_id, limit=60, window_seconds=60)
    if not allowed:
        return False, "Rate limit exceeded for API key (max 60/min).", retry_after

    # 2. IP limit: 20/min
    allowed, retry_after = check_rate_limit("ip", ip_hash, limit=20, window_seconds=60)
    if not allowed:
        return False, "Rate limit exceeded for IP address (max 20/min).", retry_after

    # 3. Phone limit: 3/hr
    allowed, retry_after = check_rate_limit("phone", phone, limit=3, window_seconds=3600)
    if not allowed:
        return False, "Submission limit exceeded for phone number (max 3/hour).", retry_after

    return True, None, 0
