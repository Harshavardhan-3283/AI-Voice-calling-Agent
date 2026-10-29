"""
Platform-wide outbound retry policy.

Busy / Not Answered / Call Failed / Connection Issue calls are always
re-dialed automatically after one hour for every organization.
These values are not client-configurable.
"""

# Always on for all client orgs — no Settings toggle.
AUTO_RETRY_FAILED_ATTEMPTS = True

# Fixed cooldown before the next automatic attempt.
AUTO_RETRY_DELAY_MINUTES = 60

# Cap attempts per call chain to avoid endless loops.
AUTO_RETRY_MAX_ATTEMPTS = 3
