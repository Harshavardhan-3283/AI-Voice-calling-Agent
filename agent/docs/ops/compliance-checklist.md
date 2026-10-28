# Indian Telecom Compliance Checklist (TRAI / DLT)

This document outlines regulatory requirements for outbound voice communications in India under Telecom Regulatory Authority of India (TRAI) regulations and Distributed Ledger Technology (DLT) frameworks.

## Official Sources Opened and Verified
- **Exotel TRAI Regulations Overview**: `https://developer.exotel.com/docs/faqs/trai-regulations`
- **Exotel Calling Hour Restrictions**: `https://developer.exotel.com/docs/faqs/calling-hours`
- **Exotel Number Types Overview**: `https://developer.exotel.com/docs/faqs/number-types`

---

## Compliance Requirements Checklist

### 1. Permitted Calling Hours
- **Statement**: Commercial calls categorized as promotional or unsolicited commercial communications (UCC) are strictly restricted to 9:00 AM to 9:00 PM Indian Standard Time (IST, UTC+05:30).
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/calling-hours` and `https://developer.exotel.com/docs/faqs/trai-regulations`)
- **Statement**: Transactional communications (such as OTPs, order updates, account alerts) and service communications are permitted 24/7.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/trai-regulations`)
- **Statement**: Calls explicitly requested by the customer (e.g., immediate callback requests) are not considered unsolicited and are not subject to the 9 AM to 9 PM restriction.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/calling-hours`)
- **Statement**: Exotel does not automatically enforce calling hour restrictions at the API level; the sending business is solely responsible for scheduling within compliant hours.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/calling-hours`)
- **Statement**: Setting campaign end times at least 15 to 30 minutes before 9:00 PM IST is recommended to prevent connected conversations from running past 9:00 PM.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/calling-hours`)

### 2. Commercial Communication Categories & DND
- **Statement**: TRAI classifies commercial communication into Transactional, Service - Implicit, Service - Explicit, and Promotional.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/trai-regulations`)
- **Statement**: Promotional voice calls must undergo National Do Not Call (NDNC / DND) scrubbing and cannot be placed to numbers registered on the DND registry.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/trai-regulations`)
- **Statement**: Explicit consent must be obtained and recorded with timestamps for promotional communications.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/trai-regulations`)
- **Statement**: TRAI penalties for DND violations and unauthorized commercial communications are assessed against the sender business, not against Exotel.
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/trai-regulations`)

### 3. DLT (Distributed Ledger Technology) Registration
- **Statement**: TRAI mandates business entity registration, sender header registration, and message template pre-approval on telecom DLT portals (Jio, Airtel, VI, BSNL).
  - **Status**: VERIFIED (`https://developer.exotel.com/docs/faqs/trai-regulations`)
- **Statement**: While DLT is explicitly mandated and implemented for SMS messaging, its specific applicability and template registration workflow for outbound voice calls requires direct verification with the telecom provider.
  - **Status**: UNVERIFIED - CONFIRM WITH EXOTEL OR A TELECOM ADVISOR

### 4. Telephony Number Series Rules
- **Statement**: Number series rules (such as 140 series for promotional telemarketing or 160 series for transactional/service voice calls) apply to specific categories of voice traffic.
  - **Status**: UNVERIFIED - CONFIRM WITH EXOTEL OR A TELECOM ADVISOR
  *(Note: Specific numbering plans for 140 and 160 series are not documented on the opened Exotel API documentation pages; confirm directly with Exotel support).*

---

## Mandatory Questions for Exotel Support

Submit the following questions verbatim to Exotel account support prior to initiating production outbound calling campaigns:

(a) Can this account place AI-voice calls to people who submitted a web form?
(b) Which number series applies?
(c) Which DLT entity and template registrations apply to voice calls?
(d) Does Exotel enforce calling hours and DND scrubbing, or only the customer?
(e) What are the billing pulse and the per-minute rate for outbound calls to Indian mobiles?
