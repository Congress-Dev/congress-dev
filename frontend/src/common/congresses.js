const FIRST_CONGRESS = 118;
const DAY = 24 * 60 * 60 * 1000;

// A new Congress starts on January 3 of odd years
export function congressOn(day) {
    const beforeStart = day.getUTCMonth() === 0 && day.getUTCDate() < 3;
    const year = day.getUTCFullYear() - (beforeStart ? 1 : 0);
    return Math.floor((year - 2001) / 2) + 107;
}

export function ordinal(value) {
    const teen = value % 100 >= 11 && value % 100 <= 13;
    const suffix = teen ? "th" : ["th", "st", "nd", "rd"][value % 10] || "th";
    return `${value}${suffix}`;
}

export const CURRENT_CONGRESS = congressOn(new Date());

// Newest first, as the strings that the searches use
export const CONGRESSES = [];
for (let number = CURRENT_CONGRESS; number >= FIRST_CONGRESS; number--) {
    CONGRESSES.push(`${number}`);
}

export const LAST_TWO_CONGRESSES = `${CURRENT_CONGRESS - 1},${CURRENT_CONGRESS}`;

// A Congress that just started has hardly any bills
const start = Date.UTC(2001 + (CURRENT_CONGRESS - 107) * 2, 0, 3);
export const DEFAULT_BILL_CONGRESSES =
    Date.now() - start < 90 * DAY ? LAST_TWO_CONGRESSES : `${CURRENT_CONGRESS}`;

// Adds the Congress to a list such as "118,119", or removes it
export function toggleCongress(selected, congress) {
    const congresses = selected.split(",").filter((value) => value !== "");
    return congresses.includes(congress)
        ? congresses.filter((value) => value !== congress).join(",")
        : [...congresses, congress].join(",");
}
