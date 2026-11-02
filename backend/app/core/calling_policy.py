"""
Platform-wide outbound retry policy.

Busy / Not Answered / Call Failed / Connection Issue calls:
Automatic auto-calling is disabled. Users manually initiate calls
via single-record Call buttons or multi-record checkbox selection.
"""

# Disabled: calls are manually initiated by users.
AUTO_RETRY_FAILED_ATTEMPTS = False

# Fixed cooldown before the next automatic attempt (unused when auto retry is disabled).
AUTO_RETRY_DELAY_MINUTES = 60

# Cap attempts per call chain to avoid endless loops.
AUTO_RETRY_MAX_ATTEMPTS = 3

