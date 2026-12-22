// osu!'s own star rating for osu!mania, version 20241007.
//
// Ported from ppy/osu (osu.Game.Rulesets.Mania/Difficulty and MathUtils/LegacySortHelper).
// Copyright (c) 2025 ppy Pty Ltd <contact@ppy.sh>. MIT licence: see LICENSE-osu.txt.

const SECTION = 400;
const DECAY_WEIGHT = 0.9;
const MULTIPLIER = 0.018;
const INDIVIDUAL_DECAY = 0.125;
const OVERALL_DECAY = 0.30;
const RELEASE_THRESHOLD = 30;

// The notes of an osu!mania .osu, in the order they are written, or null for any other mode.
export function readNotes(text) {
    let section = "", mode = 0, size = 5;
    const raw = [];
    for (const stored of text.split(/\r?\n/)) {
        const line = stored.trim();
        if (!line || line.startsWith("//")) continue;
        if (line[0] === "[") { section = line.slice(1, line.indexOf("]")); continue; }
        if (section === "HitObjects") {
            const parts = line.split(",");
            if (parts.length < 4) continue;
            const type = Number(parts[3]);
            const start = Number(parts[2]);
            const end = type & 128 && parts.length > 5 ? Number(parts[5].split(":")[0]) : start;
            if (Number.isFinite(start) && Number.isFinite(end)) raw.push([Number(parts[0]), start, Math.max(start, end)]);
        } else {
            const at = line.indexOf(":"), key = line.slice(0, at).trim(), value = line.slice(at + 1).trim();
            if (section === "General" && key === "Mode") mode = Number(value);
            else if (section === "Difficulty" && key === "CircleSize") size = Number(value);
        }
    }
    if (mode !== 3) return null;
    const columns = Math.max(1, Math.round(size));
    return {
        columns,
        notes: raw.map(([x, start, end]) => ({
            column: Math.min(columns - 1, Math.max(0, Math.floor(x * columns / 512))), start, end,
        })),
    };
}

// Notes of a chord are weighed in the order .NET 4.0's unstable sort leaves them in, so
// getting osu!'s number means sorting exactly as it does.
function legacySort(keys, compare) {
    const swap = (a, b) => { const t = keys[a]; keys[a] = keys[b]; keys[b] = t; };
    const order = (a, b) => { if (a !== b && compare(keys[a], keys[b]) > 0) swap(a, b); };

    function downHeap(i, n, lo) {
        const d = keys[lo + i - 1];
        while (i <= n >> 1) {
            let child = 2 * i;
            if (child < n && compare(keys[lo + child - 1], keys[lo + child]) < 0) child++;
            if (!(compare(d, keys[lo + child - 1]) < 0)) break;
            keys[lo + i - 1] = keys[lo + child - 1];
            i = child;
        }
        keys[lo + i - 1] = d;
    }

    function sort(left, right, depth) {
        do {
            if (depth === 0) {
                const n = right - left + 1;
                for (let i = n >> 1; i >= 1; i--) downHeap(i, n, left);
                for (let i = n; i > 1; i--) { swap(left, left + i - 1); downHeap(1, i - 1, left); }
                return;
            }
            let i = left, j = right;
            const middle = i + ((j - i) >> 1);
            order(i, middle); order(i, j); order(middle, j);
            const x = keys[middle];
            do {
                while (compare(keys[i], x) < 0) i++;
                while (compare(x, keys[j]) < 0) j--;
                if (i > j) break;
                if (i < j) swap(i, j);
                i++; j--;
            } while (i <= j);
            depth--;
            if (j - left <= right - i) {
                if (left < j) sort(left, j, depth);
                left = i;
            } else {
                if (i < right) sort(i, right, depth);
                right = j;
            }
        } while (left < right);
    }

    if (keys.length) sort(0, keys.length - 1, 32);
    return keys;
}

// C#'s Math.Round: halves go to the even neighbour.
function roundEven(x) {
    const low = Math.floor(x);
    if (x - low !== 0.5) return Math.round(x);
    return low % 2 === 0 ? low : low + 1;
}

// `clock` is the speed a mod like Double Time plays the map at. For a difficulty that is
// written out faster, as this program does, scale the notes instead (see scaleNotes).
export function officialStars({ columns, notes }, clock = 1) {
    if (!notes.length) return 0;
    const sorted = legacySort(notes.map((n) => ({ ...n, at: roundEven(n.start) })), (a, b) => a.at - b.at);

    const individual = new Array(columns).fill(0);
    const lastStart = new Array(columns).fill(null);     //the last note of each column so far
    const lastEnd = new Array(columns).fill(0);
    let highest = 0, overall = 1, peak = 0, sectionEnd = 0;
    const peaks = [];

    for (let i = 1; i < sorted.length; i++) {
        const { column } = sorted[i];
        const start = sorted[i].start / clock, end = sorted[i].end / clock;
        const previous = sorted[i - 1].start / clock;
        const delta = (sorted[i].start - sorted[i - 1].start) / clock;

        if (i === 1) sectionEnd = Math.ceil(start / SECTION) * SECTION;
        while (start > sectionEnd) {
            peaks.push(peak);
            const gap = (sectionEnd - previous) / 1000;
            peak = highest * Math.pow(INDIVIDUAL_DECAY, gap) + overall * Math.pow(OVERALL_DECAY, gap);
            sectionEnd += SECTION;
        }

        let hold = 1, overlapping = false, closest = Math.abs(end - start);
        for (let c = 0; c < columns; c++) {
            if (lastStart[c] === null) continue;
            const before = start - 1 > lastStart[c];
            if (before && lastEnd[c] - 1 > end) hold = 1.25;
            if (before && lastEnd[c] - 1 > start && end - 1 > lastEnd[c]) overlapping = true;
            closest = Math.min(closest, Math.abs(end - lastEnd[c]));
        }

        const since = lastStart[column] === null ? start : start - lastStart[column];
        individual[column] = individual[column] * Math.pow(INDIVIDUAL_DECAY, since / 1000) + 2 * hold;
        highest = delta <= 1 ? Math.max(highest, individual[column]) : individual[column];

        const addition = overlapping ? 1 / (1 + Math.exp(0.27 * (RELEASE_THRESHOLD - closest))) : 0;
        overall = overall * Math.pow(OVERALL_DECAY, delta / 1000) + (1 + addition) * hold;

        peak = Math.max(peak, highest + overall);
        lastStart[column] = start;
        lastEnd[column] = end;
    }
    peaks.push(peak);

    let difficulty = 0, weight = 1;
    for (const p of peaks.filter((p) => p > 0).sort((a, b) => b - a)) {
        difficulty += p * weight;
        weight *= DECAY_WEIGHT;
    }
    return difficulty * MULTIPLIER;
}

// The notes as core.rate_osu() writes them: whole milliseconds, halves to even.
export function scaleNotes({ columns, notes }, rate) {
    return { columns, notes: notes.map((n) => ({ column: n.column, start: roundEven(n.start / rate), end: roundEven(n.end / rate) })) };
}
