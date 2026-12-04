/** Calendar day (YYYY-MM-DD) in an IANA timezone: "today" for the user (research.md R6). */
export function todayIn(timeZone: string, now: Date = new Date()): string {
  // en-CA formats dates as YYYY-MM-DD.
  return new Intl.DateTimeFormat('en-CA', { timeZone }).format(now)
}
