/**
 * Typed telephony provider errors so the dialer can react per failure class.
 */
export class ProviderConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ProviderConfigError";
  }
}

/** Exotel rejected the request for low credit / payment (HTTP 402, or 403 with a balance message). */
export class ProviderCreditError extends Error {
  constructor(
    message: string,
    public readonly httpStatus: number
  ) {
    super(message);
    this.name = "ProviderCreditError";
  }
}

/** The API request timed out; the call may or may not have been placed. */
export class ProviderTimeoutError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ProviderTimeoutError";
  }
}

/** The carrier refused the call for a reason a retry cannot fix (e.g. Twilio 21219 unverified number). */
export class ProviderPermanentError extends Error {
  constructor(
    message: string,
    public readonly reason: string
  ) {
    super(message);
    this.name = "ProviderPermanentError";
  }
}
