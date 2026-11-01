/**
 * Calling hours window utility for India (Asia/Kolkata timezone).
 * Complies with TRAI/telephony calling window regulations (e.g. 09:00 to 21:00).
 * ENFORCE_CALLING_HOURS=false (config.enforceCallingHours) treats every time as inside the window.
 */
import { config } from "../config";

export interface CallingWindowCheck {
  isInside: boolean;
  currentKolkataTime: string; // HH:MM
  windowStart: string;
  windowEnd: string;
  nextWindowStart: Date;
  delayMsUntilNextWindow: number;
}

/**
 * Extracts current hours and minutes in Asia/Kolkata timezone.
 */
export function getKolkataTimeComponents(date: Date = new Date()): {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
} {
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
    hour12: false,
  });

  const parts = formatter.formatToParts(date);
  const partMap: Record<string, string> = {};
  for (const part of parts) {
    partMap[part.type] = part.value;
  }

  return {
    year: parseInt(partMap.year, 10),
    month: parseInt(partMap.month, 10),
    day: parseInt(partMap.day, 10),
    hour: parseInt(partMap.hour, 10),
    minute: parseInt(partMap.minute, 10),
  };
}

/**
 * Checks whether the specified date falls inside the calling window.
 * Default: 09:00 to 21:00 Asia/Kolkata.
 */
export function checkCallingWindow(
  now: Date = new Date(),
  startStr = "09:00",
  endStr = "21:00"
): CallingWindowCheck {
  const [startH, startM] = startStr.split(":").map(Number);
  const [endH, endM] = endStr.split(":").map(Number);

  const kTime = getKolkataTimeComponents(now);
  const currentMinutes = kTime.hour * 60 + kTime.minute;
  const startMinutes = startH * 60 + startM;
  const endMinutes = endH * 60 + endM;

  const isInside = !config.enforceCallingHours || (currentMinutes >= startMinutes && currentMinutes < endMinutes);

  // Compute next window start
  // Asia/Kolkata is fixed UTC+05:30 (+330 minutes)
  const kolkataOffsetMs = (5 * 60 + 30) * 60 * 1000;

  // UTC equivalent date of Kolkata today at startStr
  // Convert Kolkata (year, month, day, startH, startM) to UTC timestamp:
  const kolkataDateInUtc = Date.UTC(kTime.year, kTime.month - 1, kTime.day, startH, startM) - kolkataOffsetMs;
  let nextWindowDate = new Date(kolkataDateInUtc);

  if (currentMinutes >= endMinutes) {
    // Current time is after today's window, next window is tomorrow at startStr
    nextWindowDate = new Date(nextWindowDate.getTime() + 24 * 60 * 60 * 1000);
  } else if (currentMinutes >= startMinutes) {
    // Currently inside window. If asked for next window start, it would be tomorrow
    nextWindowDate = new Date(nextWindowDate.getTime() + 24 * 60 * 60 * 1000);
  }
  // If currentMinutes < startMinutes, today's window hasn't started yet, so nextWindowDate is today!

  const delayMs = Math.max(0, nextWindowDate.getTime() - now.getTime());

  const currentKolkataTime = `${String(kTime.hour).padStart(2, "0")}:${String(kTime.minute).padStart(2, "0")}`;

  return {
    isInside,
    currentKolkataTime,
    windowStart: startStr,
    windowEnd: endStr,
    nextWindowStart: nextWindowDate,
    delayMsUntilNextWindow: delayMs,
  };
}
