// Made by bundle.py; do not edit. Contains:
// ManiaMapAnalyser 448ed7c789af3d715acfb8370e41244cc3c00865
//   https://github.com/LeoBlackMT/osumania_map_analyser
//   Copyright (c) 2026 Leo_Black. MIT licence: see LICENSE-ManiaMapAnalyser.txt
// whose pattern analysis comes from https://github.com/YAVSRG/YAVSRG (prelude)
//   Copyright (c) 2024 percyqaz. MIT licence: see LICENSE-YAVSRG-prelude.txt
// osu!'s star rating, ported from https://github.com/ppy/osu
//   Copyright (c) 2025 ppy Pty Ltd. MIT licence: see LICENSE-osu.txt
(() => {
"use strict";
const module_0 = (() => { // official.js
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
function readNotes(text) {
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
function officialStars({ columns, notes }, clock = 1) {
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
function scaleNotes({ columns, notes }, rate) {
    return { columns, notes: notes.map((n) => ({ column: n.column, start: roundEven(n.start / rate), end: roundEven(n.end / rate) })) };
}
return { readNotes, officialStars, scaleNotes };
})();

const module_1 = (() => { // chart.js
const NoteType = Object.freeze({
    NOTHING: 0,
    NORMAL: 1,
    HOLDHEAD: 2,
    HOLDBODY: 3,
    HOLDTAIL: 4,
});

function createTimeItem(time, data) {
    return { Time: Number(time), Data: data };
}

function createBPM(meter, msPerBeat) {
    return { Meter: meter, MsPerBeat: msPerBeat };
}

function createChart(keys, notes, bpm, sv) {
    return {
    Keys: keys,
    Notes: notes,
    BPM: bpm,
    SV: sv,
    get FirstNote() {
            return this.Notes[0].Time;
    },
    get LastNote() {
            return this.Notes[this.Notes.length - 1].Time;
    },
    };
}
return { NoteType, createTimeItem, createBPM, createChart };
})();

const module_2 = (() => { // noteColumn.js
// Shared lane-mapping util for the two .osu parsers. osuFileParser feeds
// integer x (stringToInt) here; for integer x in [0, 512] both the
// `(x * keys) / 512` and `(x / 512.0) * keys` forms evaluate to the exact
// same dyadic rational, so the shared trunc-then-clamp formula is
// bit-identical for both callers.
function xToColumn(x, keys) {
    let col = Math.trunc((x / 512.0) * keys);
    if (col < 0) col = 0;
    if (col > keys - 1) col = keys - 1;
    return col;
}
return { xToColumn };
})();

const module_3 = (() => { // patternOsuParser.js
const { createBPM, createChart, createTimeItem, NoteType } = module_1;
const { xToColumn } = module_2;

function parseSections(lines) {
    let sec = null;
    const out = {};

    for (const raw of lines) {
        const line = raw.trim();
        if (!line || line.startsWith("//")) continue;

        if (line.startsWith("[") && line.endsWith("]")) {
            sec = line.slice(1, -1);
            if (!out[sec]) out[sec] = [];
        } else if (sec != null) {
            out[sec].push(line);
        }
    }
    return out;
}

function parseKV(sectionLines) {
    const out = {};
    for (const line of sectionLines) {
        const idx = line.indexOf(":");
        if (idx < 0) continue;
        out[line.slice(0, idx).trim()] = line.slice(idx + 1).trim();
    }
    return out;
}

function findEarliestUpcomingRelease(holdingUntil) {
    let earliest = Infinity;
    for (const h of holdingUntil) {
        if (h != null && h < earliest) earliest = h;
    }
    return earliest;
}

function convertHitObjects(objects, keys) {
    const output = [];
    const holdingUntil = Array.from({ length: keys }, () => null);
    let lastRow = createTimeItem(-Infinity, []);

    function finishHolds(time) {
        let earliest = findEarliestUpcomingRelease(holdingUntil);

        while (earliest < time) {
            for (let k = 0; k < keys; k += 1) {
                if (holdingUntil[k] === earliest) {
                    if (earliest > lastRow.Time) {
                        lastRow = createTimeItem(earliest, Array.from({ length: keys }, () => NoteType.NOTHING));
                        output.push(lastRow);
                        for (let kk = 0; kk < keys; kk += 1) {
                            if (holdingUntil[kk] != null) {
                                lastRow.Data[kk] = NoteType.HOLDBODY;
                            }
                        }
                    }

                    const cur = lastRow.Data[k];
                    if (cur === NoteType.NOTHING || cur === NoteType.HOLDBODY) {
                        lastRow.Data[k] = NoteType.HOLDTAIL;
                        holdingUntil[k] = null;
                    } else {
                        throw new Error("impossible (HOLDTAIL overwrite conflict)");
                    }
                }
            }
            earliest = findEarliestUpcomingRelease(holdingUntil);
        }
    }

    function addNote(column, time) {
        finishHolds(time);

        if (time > lastRow.Time) {
            lastRow = createTimeItem(time, Array.from({ length: keys }, () => NoteType.NOTHING));
            output.push(lastRow);
            for (let k = 0; k < keys; k += 1) {
                if (holdingUntil[k] != null) lastRow.Data[k] = NoteType.HOLDBODY;
            }
        }

        const cur = lastRow.Data[column];
        if (cur === NoteType.NOTHING) {
            lastRow.Data[column] = NoteType.NORMAL;
        } else if (cur === NoteType.NORMAL || cur === NoteType.HOLDHEAD) {
            // keep stacked note behavior
        } else {
            throw new Error(`Stacked note at ${time}, column ${column + 1}, coincides with ${cur}`);
        }
    }

    function startHold(column, time, endTime) {
        finishHolds(time);

        if (time > lastRow.Time) {
            lastRow = createTimeItem(time, Array.from({ length: keys }, () => NoteType.NOTHING));
            output.push(lastRow);
            for (let k = 0; k < keys; k += 1) {
                if (holdingUntil[k] != null) lastRow.Data[k] = NoteType.HOLDBODY;
            }
        }

        const cur = lastRow.Data[column];
        if (cur === NoteType.NOTHING || cur === NoteType.NORMAL) {
            lastRow.Data[column] = NoteType.HOLDHEAD;
            holdingUntil[column] = endTime;
        } else {
            throw new Error(`Stacked LN at ${time}, column ${column + 1}, head coincides with ${cur}`);
        }
    }

    for (const obj of objects) {
        if (obj.kind === "HitCircle") {
            addNote(xToColumn(obj.X, keys), Number(obj.Time));
        } else if (obj.kind === "Hold") {
            if (obj.EndTime > obj.Time) {
                startHold(xToColumn(obj.X, keys), Number(obj.Time), Number(obj.EndTime));
            } else {
                addNote(xToColumn(obj.X, keys), Number(obj.Time));
            }
        }
    }

    finishHolds(Infinity);
    return output;
}

function findBpmDurations(points, endTime) {
    const uninherited = points.filter((p) => p.kind === "Uninherited");
    if (!uninherited.length) {
        throw new Error("Beatmap has no BPM points set");
    }

    const data = new Map();
    let current = Number(uninherited[0].MsPerBeat);
    let time = Number(uninherited[0].Time);

    for (const b of uninherited.slice(1)) {
        if (!data.has(current)) data.set(current, 0);
        data.set(current, data.get(current) + (Number(b.Time) - time));
        time = Number(b.Time);
        current = Number(b.MsPerBeat);
    }

    if (!data.has(current)) data.set(current, 0);
    data.set(current, data.get(current) + Math.max(endTime - time, 0));

    return data;
}

function convertTimingPoints(points, endTime) {
    const durations = findBpmDurations(points, endTime);
    const mostCommonMspb = [...durations.entries()].sort((a, b) => b[1] - a[1])[0][0];

    const sv = [];
    const bpm = [];
    let currentBpmMult = 1;

    for (const p of points) {
        if (p.kind === "Uninherited") {
            const mspb = Number(p.MsPerBeat);
            bpm.push(createTimeItem(Number(p.Time), createBPM(Number(p.Meter), mspb)));
            currentBpmMult = mspb !== 0 ? Number(mostCommonMspb) / mspb : 1;
            sv.push(createTimeItem(Number(p.Time), currentBpmMult));
        } else {
            sv.push(createTimeItem(Number(p.Time), currentBpmMult * Number(p.Multiplier)));
        }
    }

    return [bpm, sv];
}

function cleanedSv(sv) {
    if (!sv.length) return [];

    const rev = [...sv].reverse();
    const seen = new Set();
    const dedupRev = [];
    for (const item of rev) {
        if (seen.has(item.Time)) continue;
        seen.add(item.Time);
        dedupRev.push(item);
    }
    const dedup = dedupRev.reverse();

    const out = [];
    let previousValue = 1;
    for (const s of dedup) {
        if (Math.abs(Number(s.Data) - previousValue) > 0.005) {
            out.push(s);
            previousValue = Number(s.Data);
        }
    }
    return out;
}

function parseTimingPoints(lines) {
    const out = [];
    for (const line of lines) {
        const parts = line.split(",").map((p) => p.trim());
        if (parts.length < 2) continue;

        const t = Number.parseFloat(parts[0]);
        const beatLen = Number.parseFloat(parts[1]);
        const meter = parts.length > 2 && parts[2] ? Number.parseInt(parts[2], 10) : 4;
        const uninherited = parts.length > 6 && parts[6] ? Number.parseInt(parts[6], 10) : 1;

        if (uninherited === 1) {
            out.push({ kind: "Uninherited", Time: t, MsPerBeat: Math.max(0, beatLen), Meter: meter });
        } else if (beatLen !== 0) {
            out.push({ kind: "Inherited", Time: t, Multiplier: (-100.0 / beatLen) });
        }
    }
    return out;
}

function parseHitObjects(lines) {
    const out = [];
    for (const line of lines) {
        const parts = line.split(",").map((p) => p.trim());
        if (parts.length < 5) continue;

        const x = Number.parseFloat(parts[0]);
        const time = Math.trunc(Number.parseFloat(parts[2]));
        const typ = Number.parseInt(parts[3], 10);

        const isHold = (typ & 128) !== 0;
        if (isHold) {
            let endTime = time;
            if (parts.length >= 6 && parts[5]) {
                const endPart = parts[5].split(":")[0];
                const parsed = Number.parseFloat(endPart);
                if (!Number.isNaN(parsed)) endTime = Math.trunc(parsed);
            }
            out.push({ kind: "Hold", X: x, Time: time, EndTime: endTime });
        } else {
            out.push({ kind: "HitCircle", X: x, Time: time });
        }
    }
    return out;
}

function parseOsuManiaFromText(osuText) {
    const lines = osuText.split(/\r?\n/);
    const sections = parseSections(lines);

    const diff = parseKV(sections.Difficulty || []);
    let keys = 4;
    try {
        keys = Math.trunc(Number.parseFloat(diff.CircleSize || "4"));
    } catch {
        keys = 4;
    }

    const timingPoints = parseTimingPoints(sections.TimingPoints || []);
    const hitObjects = parseHitObjects(sections.HitObjects || []);

    const snaps = convertHitObjects(hitObjects, keys);
    if (!snaps.length) {
        throw new Error("Beatmap has no hitobjects after conversion");
    }

    const endTime = snaps[snaps.length - 1].Time;
    let bpm = [];
    let sv = [];

    if (timingPoints.length) {
        [bpm, sv] = convertTimingPoints(timingPoints, endTime);
        sv = cleanedSv(sv);
    } else {
        bpm = [createTimeItem(0, createBPM(4, 500.0))];
        sv = [createTimeItem(0, 1.0)];
    }

    return createChart(keys, snaps, bpm, sv);
}
return { parseOsuManiaFromText };
})();

const module_4 = (() => { // config.js
const RC_SUBTYPE_BASE = {
    Rolls: 1.0 / 3.0,
    Trills: 1.0 / 3.0,
    Minitrills: 1.0 / 3.0,
    Handstream: 0.65,
    "Split Trill": 0.65,
    Jumptrill: 0.65,
    Jumpstream: 0.65,
    Brackets: 0.65,
    "Double Stream": 0.65,
    "Dense Chordstream": 0.65,
    "Light Chordstream": 0.65,
    "Chord Rolls": 0.65,
    Longjacks: 0.9,
    Quadstream: 0.9,
    Gluts: 0.9,
    Chordjacks: 0.9,
    Minijacks: 0.9,
};

const LN_SUBTYPE_BASE = {
    "Column Lock": 1.5,
    Release: 0.73,
    Shield: 0.8,
    "JS Density": 1.0,
    "HS Density": 1.0,
    "DS Density": 1.0,
    "LCS Density": 1.0,
    "DCS Density": 1.0,
    Inverse: 1.5,
    "Jacky WC": 0.55,
    "Speedy WC": 0.8,
};

const PATTERNS_CONFIG = {
    CORE_RATING_MULTIPLIER: {
    Stream: 1.0 / 3.0,
    Chordstream: 0.65,
    Jacks: 0.9,
    Coordination: 0.75,
    Density: 0.9,
    Wildcard: 1.0,
    },
        SUBTYPE_RATING_MULTIPLIER_BY_MODE: {
        RC: {
                ...RC_SUBTYPE_BASE,
                ...LN_SUBTYPE_BASE,
        },
        LN: {
            ...RC_SUBTYPE_BASE,
                "Column Lock": 1.5,
                Release: 1.0,
                Shield: 0.8,
                "JS Density": 0.9,
                "HS Density": 0.9,
                "DS Density": 0.9,
                "LCS Density": 0.9,
                "DCS Density": 0.9,
                Inverse: 1.5,
                "Jacky WC": 0.55,
                "Speedy WC": 0.8,
        },
        HB: {
            ...RC_SUBTYPE_BASE,
                "Column Lock": 1.5,
                Release: 0.3,
                Shield: 0.8,
                "JS Density": 0.9,
                "HS Density": 0.9,
                "DS Density": 0.9,
                "LCS Density": 0.9,
                "DCS Density": 0.9,
                Inverse: 0.0,
                "Jacky WC": 0.65,
                "Speedy WC": 0.45,
        },
        Mix: {
            ...RC_SUBTYPE_BASE,
                "Column Lock": 1.5,
                Release: 0.3,
                Shield: 0.8,
                "JS Density": 0.9,
                "HS Density": 0.9,
                "DS Density": 0.9,
                "LCS Density": 0.9,
                "DCS Density": 0.9,
                Inverse: 0.0,
                "Jacky WC": 0.45,
                "Speedy WC": 0.45,
        },
    },
    RC_CORE_LN_SCALE: 0.3,
    RC_LN_CORE_SCALE: 0.0,
    RELEASE_WITH_DW_MULTIPLIER: 0.8,
    LN_MODE_LOW_THRESHOLD: 0.15,
    LN_MODE_HIGH_THRESHOLD: 0.9,
    HB_ROW_RATIO_THRESHOLD: 0.1,
    BPM_CLUSTER_THRESHOLD: 5.0,
    PATTERN_STABILITY_THRESHOLD: 5.0,
    IMPORTANT_CLUSTER_RATIO: 0.5,
    CATEGORY_JS_HS_SECONDARY_RATIO: 0.4,
    SV_AMOUNT_THRESHOLD: 2000.0,
    SV_SPEED_EPS: 0.05,
    SV_EXTREME_BPM_MIN: 20.0,
    SV_EXTREME_BPM_MAX: 450.0,
    SV_EXTREME_BPM_RATIO: 4.0,
    LONGJACK_VIBRO_RATIO_THRESHOLD: 0.6,
    LONGJACK_VIBRO_MIN_BPM: 180,
    CLUSTER_SPECIFIC_NAME_MIN_RATIO: 0.0,
    ENABLE_MULTI_LABEL_SAME_WINDOW: true,
    COORDINATION_SPECIFIC_ORDER: ["Column Lock", "Shield", "Release"],
    DENSITY_SPECIFIC_ORDER: ["Inverse", "JS Density", "HS Density", "DS Density", "DCS Density", "LCS Density"],
    WILDCARD_SPECIFIC_ORDER: ["Speedy WC", "Jacky WC"],
    JACKY_MIN_BPM: 90.0,
    SHIELD_MAX_BEAT_RATIO: 0.25,
    INVERSE_GAP_TOLERANCE_MS: 5.0,
    INVERSE_MIN_FILLED_LANES: 3,
    RELEASE_SCAN_ROWS: 4,
    RELEASE_MIN_TAIL_ROWS: 4,
    RELEASE_ROLL_POINTS: 2,
    RELEASE_FULL_MATCH_ROWS: 5,
    JACKY_CONTEXT_WINDOW: 6,
    JACKY_FALLBACK_MAX_MSPB: 185.0,
};

// Shared mode-tag threshold logic. Browser side (js/app/modeLogic.js)
// re-exports this; estimator + patterns consumers import it directly.
function modeTagFromLnRatio(lnRatio) {
    if (!Number.isFinite(lnRatio)) {
        return "Mix";
    }
    if (lnRatio <= PATTERNS_CONFIG.LN_MODE_LOW_THRESHOLD) {
        return "RC";
    }
    if (lnRatio >= PATTERNS_CONFIG.LN_MODE_HIGH_THRESHOLD) {
        return "LN";
    }
    return "Mix";
}
return { PATTERNS_CONFIG, modeTagFromLnRatio };
})();

const module_5 = (() => { // primitives.js
const { NoteType } = module_1;
const { PATTERNS_CONFIG } = module_4;

const Direction = {
    NONE: "None",
    LEFT: "Left",
    RIGHT: "Right",
    OUTWARDS: "Outwards",
    INWARDS: "Inwards",
};

function keysOnLeftHand(keymode) {
    if (keymode === 3) return 2;
    if (keymode === 4) return 2;
    if (keymode === 5) return 3;
    if (keymode === 6) return 3;
    if (keymode === 7) return 4;
    if (keymode === 8) return 4;
    if (keymode === 9) return 5;
    if (keymode === 10) return 5;
    return Math.max(1, Math.floor(keymode / 2));
}

function beatLengthAt(chart, time) {
    if (!chart.BPM.length) return 500;
    let current = chart.BPM[0].Data.MsPerBeat;
    for (const item of chart.BPM) {
    if (item.Time > time) break;
    current = item.Data.MsPerBeat;
    }
    return current;
}

function detectDirection(previousRow, currentRow) {
    const pleftmost = previousRow[0];
    const prightmost = previousRow[previousRow.length - 1];
    const cleftmost = currentRow[0];
    const crightmost = currentRow[currentRow.length - 1];

    const leftmostChange = cleftmost - pleftmost;
    const rightmostChange = crightmost - prightmost;

    let direction = Direction.NONE;
    if (leftmostChange > 0) {
    direction = rightmostChange > 0 ? Direction.RIGHT : Direction.INWARDS;
    } else if (leftmostChange < 0) {
    direction = rightmostChange < 0 ? Direction.LEFT : Direction.OUTWARDS;
    } else if (rightmostChange < 0) {
    direction = Direction.INWARDS;
    } else if (rightmostChange > 0) {
    direction = Direction.OUTWARDS;
    }

    const isRoll = pleftmost > crightmost || prightmost < cleftmost;
    return [direction, isRoll];
}

function calculatePrimitives(chart) {
    const firstNote = chart.Notes[0].Time;
    const firstRow = chart.Notes[0].Data;

    let previousRow = [];
    for (let k = 0; k < chart.Keys; k += 1) {
    if (firstRow[k] === NoteType.NORMAL || firstRow[k] === NoteType.HOLDHEAD) {
            previousRow.push(k);
    }
    }

    if (!previousRow.length) return [];

    let previousTime = firstNote;
    let index = 0;
    const leftHandKeys = keysOnLeftHand(chart.Keys);
    const out = [];

    for (const item of chart.Notes.slice(1)) {
    const t = item.Time;
    const row = item.Data;
    index += 1;

    const currentRow = [];
    const normalNotes = [];
    const lnHeads = [];
    const lnBodies = [];
    const lnTails = [];

    for (let k = 0; k < chart.Keys; k += 1) {
            const n = row[k];
            if (n === NoteType.NORMAL || n === NoteType.HOLDHEAD) currentRow.push(k);
            if (n === NoteType.NORMAL) normalNotes.push(k);
            if (n === NoteType.HOLDHEAD) lnHeads.push(k);
            else if (n === NoteType.HOLDBODY) lnBodies.push(k);
            else if (n === NoteType.HOLDTAIL) lnTails.push(k);
    }

    if (!currentRow.length && !lnHeads.length && !lnBodies.length && !lnTails.length) {
            continue;
    }

    let direction = Direction.NONE;
    let isRoll = false;
    let jacks = 0;

    if (currentRow.length) {
            [direction, isRoll] = detectDirection(previousRow, currentRow);
            const prevSet = new Set(previousRow);
            jacks = currentRow.filter((x) => prevSet.has(x)).length;
    }

    out.push({
            Index: index,
            Time: t - firstNote,
            MsPerBeat: (t - previousTime) * 4.0,
            BeatLength: beatLengthAt(chart, t),
            Notes: currentRow.length,
            Jacks: jacks,
            Direction: direction,
            Roll: isRoll,
            Keys: chart.Keys,
            LeftHandKeys: leftHandKeys,
            LNHeads: lnHeads,
            LNBodies: lnBodies,
            LNTails: lnTails,
            NormalNotes: normalNotes,
            RawNotes: currentRow,
    });

    if (currentRow.length) previousRow = currentRow;
    previousTime = t;
    }

    return out;
}

function lnPercent(chart) {
    let notes = 0;
    let lnotes = 0;

    for (const item of chart.Notes) {
    for (const n of item.Data) {
            if (n === NoteType.NORMAL) notes += 1;
            else if (n === NoteType.HOLDHEAD) {
        notes += 1;
        lnotes += 1;
            }
    }
    }

    return notes > 0 ? lnotes / notes : 0;
}

function svTime(chart) {
    if (!chart.SV.length) return 0;

    let total = 0;
    let time = chart.FirstNote;
    let vel = 1;
    let nonOneIntervals = 0;
    let inNonOne = false;

    for (const sv of chart.SV) {
        const curVel = Number(sv.Data);
        const curNonOne = !Number.isFinite(curVel) || Math.abs(curVel - 1) > PATTERNS_CONFIG.SV_SPEED_EPS;

        if (!Number.isFinite(vel) || Math.abs(vel - 1) > PATTERNS_CONFIG.SV_SPEED_EPS) {
            total += (sv.Time - time);
        }

        if (curNonOne && !inNonOne) {
            nonOneIntervals += 1;
            inNonOne = true;
        } else if (!curNonOne) {
            inNonOne = false;
        }

        vel = curVel;
        time = sv.Time;
    }

    if (!Number.isFinite(vel) || Math.abs(vel - 1) > PATTERNS_CONFIG.SV_SPEED_EPS) {
    total += (chart.LastNote - time);
    }

    if (nonOneIntervals <= 1) {
        return 0;
    }

    let extreme = false;
    const bpms = chart.BPM || [];
    if (bpms.length >= 1) {
        let prevMsPerBeat = null;
        for (const item of bpms) {
            const msPerBeat = Number(item?.Data?.MsPerBeat);
            if (!Number.isFinite(msPerBeat) || msPerBeat <= 0) {
                extreme = true;
                break;
            }

            const bpm = 60000.0 / msPerBeat;
            if (bpm <= PATTERNS_CONFIG.SV_EXTREME_BPM_MIN || bpm >= PATTERNS_CONFIG.SV_EXTREME_BPM_MAX) {
                extreme = true;
                break;
            }

            if (Number.isFinite(prevMsPerBeat) && prevMsPerBeat > 0) {
                const ratio = Math.max(prevMsPerBeat / msPerBeat, msPerBeat / prevMsPerBeat);
                if (ratio >= PATTERNS_CONFIG.SV_EXTREME_BPM_RATIO) {
                    extreme = true;
                    break;
                }
            }

            prevMsPerBeat = msPerBeat;
        }
    }

    if (extreme) {
        return Math.max(total, PATTERNS_CONFIG.SV_AMOUNT_THRESHOLD + 1.0);
    }

    return total;
}
return { Direction, detectDirection, calculatePrimitives, lnPercent, svTime };
})();

const module_6 = (() => { // patternsDef.js
const { PATTERNS_CONFIG } = module_4;
const { detectDirection, Direction } = module_5;

const {
    COORDINATION_SPECIFIC_ORDER,
    CORE_RATING_MULTIPLIER,
    DENSITY_SPECIFIC_ORDER,
    INVERSE_GAP_TOLERANCE_MS,
    INVERSE_MIN_FILLED_LANES,
    JACKY_CONTEXT_WINDOW,
    JACKY_FALLBACK_MAX_MSPB,
    JACKY_MIN_BPM,
    RELEASE_FULL_MATCH_ROWS,
    RELEASE_MIN_TAIL_ROWS,
    RELEASE_ROLL_POINTS,
    RELEASE_SCAN_ROWS,
    RC_LN_CORE_SCALE,
    RC_CORE_LN_SCALE,
    SHIELD_MAX_BEAT_RATIO,
    SUBTYPE_RATING_MULTIPLIER_BY_MODE,
    WILDCARD_SPECIFIC_ORDER,
} = PATTERNS_CONFIG;

const CorePattern = {
    Stream: "Stream",
    Chordstream: "Chordstream",
    Jacks: "Jacks",
    Coordination: "Coordination",
    Density: "Density",
    Wildcard: "Wildcard",
};

const CORE_PATTERN_LIST = Object.values(CorePattern);

function ratingMultiplier(pattern) {
    return CORE_RATING_MULTIPLIER[pattern] ?? 1.0;
}

function resolveRatingMultiplier(pattern, specificType, modeTag = "Mix") {
    const lnCorePatterns = new Set([CorePattern.Coordination, CorePattern.Density, CorePattern.Wildcard]);
    const rcCorePatterns = new Set([CorePattern.Stream, CorePattern.Chordstream, CorePattern.Jacks]);

    const defaultMultiplier = ratingMultiplier(pattern);

    const subtypeMap = SUBTYPE_RATING_MULTIPLIER_BY_MODE[modeTag] || SUBTYPE_RATING_MULTIPLIER_BY_MODE.Mix || {};

    let value = specificType == null
        ? defaultMultiplier
        : (subtypeMap[specificType] ?? defaultMultiplier);

    if (modeTag === "RC" && lnCorePatterns.has(pattern)) {
        const mixMap = SUBTYPE_RATING_MULTIPLIER_BY_MODE.Mix || {};
        const base = specificType == null
            ? defaultMultiplier
            : (mixMap[specificType] ?? defaultMultiplier);
        value = base * RC_LN_CORE_SCALE;
    }

    if (modeTag === "LN" && rcCorePatterns.has(pattern)) {
        value *= RC_CORE_LN_SCALE;
    }

    return value;
}

function reorderSpecific(items, preferredOrder) {
    if (items.length <= 1 || preferredOrder.length === 0) return items;
    const orderRank = new Map(preferredOrder.map((name, idx) => [name, idx]));
    return items
    .map((item, index) => ({ item, index }))
    .sort((a, b) => {
            const ar = orderRank.has(a.item[0]) ? orderRank.get(a.item[0]) : orderRank.size;
            const br = orderRank.has(b.item[0]) ? orderRank.get(b.item[0]) : orderRank.size;
            if (ar !== br) return ar - br;
            return a.index - b.index;
    })
    .map((x) => x.item);
}

function asHeadPointRow(row, previousHeadCols) {
    const headCols = row.LNHeads;
    const jacks = headCols.length ? headCols.filter((c) => previousHeadCols.includes(c)).length : 0;

    let direction = Direction.NONE;
    let roll = false;
    if (previousHeadCols.length && headCols.length) {
    [direction, roll] = detectDirection(previousHeadCols, headCols);
    }

    return {
    Index: row.Index,
    Time: row.Time,
    MsPerBeat: row.MsPerBeat,
    BeatLength: row.BeatLength,
    Notes: headCols.length,
    Jacks: jacks,
    Direction: direction,
    Roll: roll,
    Keys: row.Keys,
    LeftHandKeys: row.LeftHandKeys,
    LNHeads: row.LNHeads,
    LNBodies: row.LNBodies,
    LNTails: row.LNTails,
    NormalNotes: [],
    RawNotes: headCols,
    };
}

function headRows(xs, n) {
    const rows = [];
    let prev = [];
    for (const row of xs.slice(0, n)) {
    const hr = asHeadPointRow(row, prev);
    rows.push(hr);
    if (hr.RawNotes.length) prev = hr.RawNotes;
    }
    return rows;
}

function isSameHandAdjacent(colA, colB, split) {
    if (Math.abs(colA - colB) !== 1) return false;
    return (colA < split) === (colB < split);
}

// Raw jack BPM formula (no f32 wrapper). Shared with interlude/noteDifficulty,
// which applies its own f32 rounding at the call site.
function jackBpm(deltaMs) {
    if (deltaMs <= 0) return 230;
    return Math.min(15000 / deltaMs, 230);
}

function isLnHeadContext(xs) {
    return xs.length > 0 && xs[0].LNHeads.length > 0;
}

function hasLnContext(xs, window) {
    for (const row of xs.slice(0, window)) {
    if (row.LNHeads.length || row.LNBodies.length || row.LNTails.length) return true;
    }
    return false;
}

function inverseReady(xs) {
    if (xs.length < 5) return false;
    const win = xs.slice(0, 5);
    if (win.some((r) => r.NormalNotes.length > 0)) return false;
    const maxBodies = Math.max(...win.map((r) => r.LNBodies.length));
    if (maxBodies < INVERSE_MIN_FILLED_LANES) return false;

    const gaps = [];
    for (let i = 0; i < win.length - 1; i += 1) {
    if (win[i].LNTails.length > 0 && win[i + 1].LNHeads.length > 0) {
            gaps.push(win[i + 1].Time - win[i].Time);
    }
    }
    if (gaps.length < 2) return false;
    return (Math.max(...gaps) - Math.min(...gaps)) <= INVERSE_GAP_TOLERANCE_MS;
}

function CORE_STREAM(xs) {
    if (xs.length < 5) return 0;
    const [a, b, c, d, e] = xs;
    if (
    a.Notes === 1 && a.Jacks === 0 &&
    b.Notes === 1 && b.Jacks === 0 &&
    c.Notes === 1 && c.Jacks === 0 &&
    d.Notes === 1 && d.Jacks === 0 &&
    e.Notes === 1 && e.Jacks === 0
    ) {
    if (a.RawNotes[0] !== e.RawNotes[0]) return 5;
    }
    return 0;
}

function CORE_JACKS(xs) {
    if (!xs.length) return 0;
    const x0 = xs[0];
    return x0.Jacks > 1 && x0.MsPerBeat < 2000 ? 1 : 0;
}

function CORE_CHORDSTREAM(xs) {
    if (xs.length < 4) return 0;
    const [a, b, c, d] = xs;
    if (a.Notes > 1 && a.Jacks === 0 && b.Jacks === 0 && c.Jacks === 0 && d.Jacks === 0) {
    if (b.Notes > 1 || c.Notes > 1 || d.Notes > 1) return 4;
    }
    return 0;
}

function CORE_COORDINATION(xs) {
    if (!xs.length) return 0;
    const a = xs[0];
    return a.LNHeads.length || a.LNBodies.length || a.LNTails.length ? 1 : 0;
}

function CORE_DENSITY(xs) {
    if (!xs.length) return 0;
    return isLnHeadContext(xs) ? 1 : 0;
}

function CORE_WILDCARD(xs) {
    if (!xs.length) return 0;
    return isLnHeadContext(xs) ? 1 : 0;
}

function JACKS_CHORDJACKS(xs) {
    if (xs.length < 2) return 0;
    const [a, b] = xs;
    if (a.Notes > 2 && b.Notes > 1 && b.Jacks >= 1 && ((b.Notes < a.Notes) || (b.Jacks < b.Notes))) {
    return 2;
    }
    return 0;
}

function JACKS_MINIJACKS(xs) {
    if (xs.length < 2) return 0;
    const [a, b] = xs;
    return a.Jacks > 0 && b.Jacks === 0 ? 2 : 0;
}

function JACKS_LONGJACKS(xs) {
    if (xs.length < 5) return 0;
    const [a, b, c, d, e] = xs;
    if (a.Jacks > 0 && b.Jacks > 0 && c.Jacks > 0 && d.Jacks > 0 && e.Jacks > 0) {
    for (const x of a.RawNotes) {
            if (b.RawNotes.includes(x) && c.RawNotes.includes(x) && d.RawNotes.includes(x) && e.RawNotes.includes(x)) {
        return 5;
            }
    }
    }
    return 0;
}

function JACKS_4K_QUADSTREAM(xs) {
    if (xs.length < 4) return 0;
    const [a, , c, d] = xs;
    return a.Notes === 4 && c.Jacks === 0 && d.Jacks === 0 ? 4 : 0;
}

function JACKS_4K_GLUTS(xs) {
    if (xs.length < 3) return 0;
    const [a, b, c] = xs;
    if (b.Jacks === 1 && c.Jacks === 1) {
    for (const x of a.RawNotes) {
            if (b.RawNotes.includes(x) && c.RawNotes.includes(x)) return 0;
    }
    return 3;
    }
    return 0;
}

function CHORDSTREAM_4K_HANDSTREAM(xs) {
    if (xs.length < 4) return 0;
    const [a, b, c, d] = xs;
    return a.Notes === 3 && a.Jacks === 0 && b.Jacks === 0 && c.Jacks === 0 && d.Jacks === 0 ? 4 : 0;
}

function CHORDSTREAM_4K_JUMPSTREAM(xs) {
    if (xs.length < 4) return 0;
    const [a, b, c, d] = xs;
    if (a.Notes === 2 && a.Jacks === 0 && b.Notes === 1 && b.Jacks === 0 && c.Jacks === 0 && d.Jacks === 0) {
    if (c.Notes < 3 && d.Notes < 3) return 4;
    }
    return 0;
}

function CHORDSTREAM_4K_DOUBLE_JUMPSTREAM(xs) {
    if (xs.length < 4) return 0;
    const [a, b, c, d] = xs;
    if (a.Notes === 1 && a.Jacks === 0 && b.Notes === 2 && b.Jacks === 0 && c.Notes === 2 && c.Jacks === 0 && d.Notes === 1 && d.Jacks === 0) {
    return 4;
    }
    return 0;
}

function CHORDSTREAM_4K_TRIPLE_JUMPSTREAM(xs) {
    if (xs.length < 5) return 0;
    const [a, b, c, d, e] = xs;
    if (a.Notes === 1 && a.Jacks === 0 && b.Notes === 2 && b.Jacks === 0 && c.Notes === 2 && c.Jacks === 0 && d.Notes === 2 && d.Jacks === 0 && e.Notes === 1 && e.Jacks === 0) {
    return 4;
    }
    return 0;
}

function CHORDSTREAM_4K_JUMPTRILL(xs) {
    if (xs.length < 4) return 0;
    const [a, b, c, d] = xs;
    return a.Notes === 2 && b.Notes === 2 && c.Notes === 2 && d.Notes === 2 && b.Roll && c.Roll && d.Roll ? 4 : 0;
}

function CHORDSTREAM_4K_SPLITTRILL(xs) {
    if (xs.length < 3) return 0;
    const [a, b, c] = xs;
    return a.Notes === 2 && b.Notes === 2 && c.Notes === 2 && b.Jacks === 0 && c.Jacks === 0 && !b.Roll && !c.Roll ? 3 : 0;
}

function STREAM_4K_ROLL(xs) {
    if (xs.length < 3) return 0;
    const [a, b, c] = xs;
    if (a.Notes === 1 && b.Notes === 1 && c.Notes === 1) {
    const left = a.Direction === Direction.LEFT && b.Direction === Direction.LEFT && c.Direction === Direction.LEFT;
    const right = a.Direction === Direction.RIGHT && b.Direction === Direction.RIGHT && c.Direction === Direction.RIGHT;
    if (left || right) return 3;
    }
    return 0;
}

function STREAM_4K_TRILL(xs) {
    if (xs.length < 4) return 0;
    const [a, b, c, d] = xs;
    if (b.Jacks === 0 && c.Jacks === 0 && d.Jacks === 0) {
    if (String(a.RawNotes) === String(c.RawNotes) && String(b.RawNotes) === String(d.RawNotes)) return 4;
    }
    return 0;
}

function STREAM_4K_MINITRILL(xs) {
    if (xs.length < 4) return 0;
    const [a, b, c, d] = xs;
    if (b.Jacks === 0 && c.Jacks === 0) {
    if (String(a.RawNotes) === String(c.RawNotes) && String(b.RawNotes) !== String(d.RawNotes)) return 4;
    }
    return 0;
}

function CHORDSTREAM_7K_DOUBLE_STREAMS(xs) {
    if (xs.length < 2) return 0;
    const [a, b] = xs;
    return a.Notes === 2 && b.Notes === 2 && b.Jacks === 0 && !b.Roll ? 2 : 0;
}

function CHORDSTREAM_7K_DENSE_CHORDSTREAM(xs) {
    if (xs.length < 2) return 0;
    const [a, b] = xs;
    return a.Notes > 1 && b.Notes > 1 && b.Jacks === 0 ? 2 : 0;
}

function CHORDSTREAM_7K_LIGHT_CHORDSTREAM(xs) {
    if (xs.length < 2) return 0;
    const [a, b] = xs;
    return a.Notes > 1 && b.Notes === 1 && b.Jacks === 0 ? 2 : 0;
}

function CHORDSTREAM_7K_CHORD_ROLL(xs) {
    if (xs.length < 3) return 0;
    const [a, b, c] = xs;
    if (a.Notes > 1 && b.Notes > 1 && c.Notes > 1 && b.Roll && c.Roll) {
    if ((b.Direction === Direction.LEFT && c.Direction === Direction.LEFT) || (b.Direction === Direction.RIGHT && c.Direction === Direction.RIGHT)) {
            return 3;
    }
    }
    return 0;
}

function CHORDSTREAM_7K_BRACKETS(xs) {
    if (xs.length < 3) return 0;
    const [a, b, c] = xs;
    if (a.Notes > 2 && b.Notes > 2 && c.Notes > 2 && !b.Roll && !c.Roll && b.Jacks === 0 && c.Jacks === 0) {
    if ((a.Notes + b.Notes + c.Notes) > 9) return 3;
    }
    return 0;
}

const CHORDSTREAM_OTHER_DOUBLE_STREAMS = CHORDSTREAM_7K_DOUBLE_STREAMS;
const CHORDSTREAM_OTHER_DENSE_CHORDSTREAM = CHORDSTREAM_7K_DENSE_CHORDSTREAM;
const CHORDSTREAM_OTHER_LIGHT_CHORDSTREAM = CHORDSTREAM_7K_LIGHT_CHORDSTREAM;
const CHORDSTREAM_OTHER_CHORD_ROLL = CHORDSTREAM_7K_CHORD_ROLL;

function COORDINATION_COLUMN_LOCK(xs) {
    if (xs.length < 3) return 0;
    const split = xs[0].LeftHandKeys;
    const lnCol = xs[0].LNHeads.length ? xs[0].LNHeads[0] : null;
    if (lnCol == null) return 0;

    const adjCols = [lnCol - 1, lnCol + 1].filter((c) => c >= 0 && c < xs[0].Keys && isSameHandAdjacent(lnCol, c, split));
    if (!adjCols.length) return 0;

    for (const adj of adjCols) {
    const hits = [];
    for (const row of xs.slice(0, 8)) {
            if (row.LNBodies.includes(lnCol) && row.NormalNotes.includes(adj)) {
        hits.push(row.Time);
            }
    }
    if (hits.length < 3) continue;

    const bpms = [];
    for (let i = 0; i < hits.length - 1; i += 1) {
            bpms.push(jackBpm(hits[i + 1] - hits[i]));
    }
    if (bpms.length && Math.max(...bpms) >= JACKY_MIN_BPM) return 3;
    }

    return 0;
}

function COORDINATION_SHIELD(xs) {
    if (xs.length < 2) return 0;
    const [a, b] = xs;
    const dt = b.Time - a.Time;
    const beatLimit = b.BeatLength * SHIELD_MAX_BEAT_RATIO;
    if (dt < 0 || dt > beatLimit) return 0;

    for (const col of a.NormalNotes) {
    if (b.LNHeads.includes(col)) return 2;
    }
    for (const col of a.LNTails) {
    if (b.NormalNotes.includes(col)) return 2;
    }
    return 0;
}

function COORDINATION_RELEASE(xs) {
    if (xs.length < RELEASE_MIN_TAIL_ROWS) return 0;
    if (COORDINATION_SHIELD(xs) !== 0) return 0;
    if (inverseReady(xs)) return 0;
    if (WILDCARD_JACK(xs) !== 0) return 0;

    const pickedRows = xs.slice(0, RELEASE_SCAN_ROWS).filter((r) => r.LNTails.length === 1);
    if (pickedRows.length < RELEASE_MIN_TAIL_ROWS) return 0;

    const useRows = Math.min(RELEASE_FULL_MATCH_ROWS, pickedRows.length);
    const tails = pickedRows.slice(0, useRows).map((r) => r.LNTails[0]);

    let prev = [tails[0]];
    const rows = [];
    for (let i = 0; i < useRows; i += 1) {
    const row = pickedRows[i];
    const cur = [tails[i]];
    const [direction, roll] = detectDirection(prev, cur);
    rows.push({
            Index: row.Index,
            Time: row.Time,
            MsPerBeat: row.MsPerBeat,
            BeatLength: row.BeatLength,
            Notes: 1,
            Jacks: cur[0] === prev[0] ? 1 : 0,
            Direction: direction,
            Roll: roll,
            Keys: row.Keys,
            LeftHandKeys: row.LeftHandKeys,
            LNHeads: row.LNHeads,
            LNBodies: row.LNBodies,
            LNTails: row.LNTails,
            NormalNotes: [],
            RawNotes: cur,
    });
    prev = cur;
    }

    const effectiveRows = rows.length > 1 ? rows.slice(1) : [];
    if (effectiveRows.length < RELEASE_ROLL_POINTS) return 0;

    let matched = false;
    if (RELEASE_ROLL_POINTS >= 3) {
    matched = STREAM_4K_ROLL(effectiveRows.slice(0, RELEASE_ROLL_POINTS)) !== 0;
    } else {
    const a = effectiveRows[0].RawNotes[0];
    const b = effectiveRows[1] ? effectiveRows[1].RawNotes[0] : a;
    const dt = effectiveRows[1] ? (effectiveRows[1].Time - effectiveRows[0].Time) : 0;
    matched = a !== b && dt > 0;
    }

    if (matched) {
    return useRows >= RELEASE_FULL_MATCH_ROWS ? 5 : 4;
    }
    return 0;
}

function DENSITY_4K_JUMPSTREAM(xs) {
    if (xs.length < 4 || !isLnHeadContext(xs)) return 0;
    return CHORDSTREAM_4K_JUMPSTREAM(headRows(xs, 4)) !== 0 ? 4 : 0;
}

function DENSITY_4K_HANDSTREAM(xs) {
    if (xs.length < 4 || !isLnHeadContext(xs)) return 0;
    return CHORDSTREAM_4K_HANDSTREAM(headRows(xs, 4)) !== 0 ? 4 : 0;
}

function DENSITY_4K_INVERSE(xs) {
    return inverseReady(xs) ? 5 : 0;
}

function DENSITY_7K_DOUBLE_STREAMS(xs) {
    if (xs.length < 2 || !isLnHeadContext(xs)) return 0;
    return CHORDSTREAM_7K_DOUBLE_STREAMS(headRows(xs, 2)) !== 0 ? 2 : 0;
}

function DENSITY_7K_DENSE_CHORDSTREAM(xs) {
    if (xs.length < 2 || !isLnHeadContext(xs)) return 0;
    return CHORDSTREAM_7K_DENSE_CHORDSTREAM(headRows(xs, 2)) !== 0 ? 2 : 0;
}

function DENSITY_7K_LIGHT_CHORDSTREAM(xs) {
    if (xs.length < 2 || !isLnHeadContext(xs)) return 0;
    return CHORDSTREAM_7K_LIGHT_CHORDSTREAM(headRows(xs, 2)) !== 0 ? 2 : 0;
}

const DENSITY_7K_INVERSE = DENSITY_4K_INVERSE;
const DENSITY_OTHER_DOUBLE_STREAMS = DENSITY_7K_DOUBLE_STREAMS;
const DENSITY_OTHER_DENSE_CHORDSTREAM = DENSITY_7K_DENSE_CHORDSTREAM;
const DENSITY_OTHER_LIGHT_CHORDSTREAM = DENSITY_7K_LIGHT_CHORDSTREAM;
const DENSITY_OTHER_INVERSE = DENSITY_7K_INVERSE;

function WILDCARD_JACK(xs) {
    if (xs.length < 2 || !hasLnContext(xs, JACKY_CONTEXT_WINDOW)) return 0;

    const rows = xs.slice(0, Math.max(4, JACKY_CONTEXT_WINDOW)).filter((r) => r.Notes > 0);
    if (rows.length < 2) return 0;

    if (JACKS_CHORDJACKS(rows) !== 0 || JACKS_MINIJACKS(rows) !== 0) return 4;

    const checkRows = rows.slice(0, Math.min(4, rows.length));
    const jackRows = checkRows.filter((r) => r.Jacks > 0).length;
    if (jackRows >= 2 && checkRows.some((r) => r.Notes >= 2)) return 3;

    const fastestMspb = Math.min(...checkRows.map((r) => r.MsPerBeat));
    if (jackRows >= 2 && fastestMspb <= JACKY_FALLBACK_MAX_MSPB) return 3;
    return 0;
}

function WILDCARD_SPEED(xs) {
    if (xs.length < 2 || !hasLnContext(xs, 4)) return 0;

    const rows = headRows(xs, Math.min(4, xs.length));
    if (xs[0].Keys === 4) {
    if (rows.length >= 3 && STREAM_4K_ROLL(rows.slice(0, 3)) !== 0) return 3;
    if (rows.length >= 2) {
            const sameDir = (rows[0].Direction === Direction.LEFT || rows[0].Direction === Direction.RIGHT)
        && rows[0].Direction === rows[1].Direction;
            if (sameDir || rows[0].MsPerBeat <= 180) return 3;
    }
    } else {
    if (rows.length >= 3 && CHORDSTREAM_7K_CHORD_ROLL(rows.slice(0, 3)) !== 0) return 3;
    if (rows.length >= 2) {
            const cond = rows[0].Notes >= 2 && rows[1].Notes >= 2
        && rows[0].Direction === rows[1].Direction
        && (rows[0].Direction === Direction.LEFT || rows[0].Direction === Direction.RIGHT);
            if (cond || rows[0].MsPerBeat <= 170) return 3;
    }
    }
    return 0;
}

function makeSpecificPatterns(stream, chordstream, jack, coordination, density, wildcard) {
    return {
    Stream: stream,
    Chordstream: chordstream,
    Jack: jack,
    Coordination: coordination,
    Density: density,
    Wildcard: wildcard,
    };
}

function SPECIFIC_4K() {
    const coordination = reorderSpecific([
    ["Column Lock", COORDINATION_COLUMN_LOCK],
    ["Release", COORDINATION_RELEASE],
    ["Shield", COORDINATION_SHIELD],
    ], COORDINATION_SPECIFIC_ORDER);

    const density = reorderSpecific([
    ["JS Density", DENSITY_4K_JUMPSTREAM],
    ["HS Density", DENSITY_4K_HANDSTREAM],
    ["Inverse", DENSITY_4K_INVERSE],
    ], DENSITY_SPECIFIC_ORDER);

    const wildcard = reorderSpecific([
    ["Jacky WC", WILDCARD_JACK],
    ["Speedy WC", WILDCARD_SPEED],
    ], WILDCARD_SPECIFIC_ORDER);

    return makeSpecificPatterns(
    [["Rolls", STREAM_4K_ROLL], ["Trills", STREAM_4K_TRILL], ["Minitrills", STREAM_4K_MINITRILL]],
    [["Handstream", CHORDSTREAM_4K_HANDSTREAM], ["Split Trill", CHORDSTREAM_4K_SPLITTRILL], ["Jumptrill", CHORDSTREAM_4K_JUMPTRILL], ["Jumpstream", CHORDSTREAM_4K_JUMPSTREAM]],
    [["Longjacks", JACKS_LONGJACKS], ["Quadstream", JACKS_4K_QUADSTREAM], ["Gluts", JACKS_4K_GLUTS], ["Chordjacks", JACKS_CHORDJACKS], ["Minijacks", JACKS_MINIJACKS]],
    coordination,
    density,
    wildcard,
    );
}

function SPECIFIC_7K() {
    const coordination = reorderSpecific([
    ["Column Lock", COORDINATION_COLUMN_LOCK],
    ["Release", COORDINATION_RELEASE],
    ["Shield", COORDINATION_SHIELD],
    ], COORDINATION_SPECIFIC_ORDER);

    const density = reorderSpecific([
    ["DS Density", DENSITY_7K_DOUBLE_STREAMS],
    ["DCS Density", DENSITY_7K_DENSE_CHORDSTREAM],
    ["LCS Density", DENSITY_7K_LIGHT_CHORDSTREAM],
    ["Inverse", DENSITY_7K_INVERSE],
    ], DENSITY_SPECIFIC_ORDER);

    const wildcard = reorderSpecific([
    ["Jacky WC", WILDCARD_JACK],
    ["Speedy WC", WILDCARD_SPEED],
    ], WILDCARD_SPECIFIC_ORDER);

    return makeSpecificPatterns(
    [],
    [["Brackets", CHORDSTREAM_7K_BRACKETS], ["Double Stream", CHORDSTREAM_7K_DOUBLE_STREAMS], ["Dense Chordstream", CHORDSTREAM_7K_DENSE_CHORDSTREAM], ["Light Chordstream", CHORDSTREAM_7K_LIGHT_CHORDSTREAM]],
    [["Longjacks", JACKS_LONGJACKS], ["Chordjacks", JACKS_CHORDJACKS], ["Minijacks", JACKS_MINIJACKS]],
    coordination,
    density,
    wildcard,
    );
}

function SPECIFIC_OTHER() {
    const coordination = reorderSpecific([
    ["Column Lock", COORDINATION_COLUMN_LOCK],
    ["Release", COORDINATION_RELEASE],
    ["Shield", COORDINATION_SHIELD],
    ], COORDINATION_SPECIFIC_ORDER);

    const density = reorderSpecific([
    ["DS Density", DENSITY_OTHER_DOUBLE_STREAMS],
    ["DCS Density", DENSITY_OTHER_DENSE_CHORDSTREAM],
    ["LCS Density", DENSITY_OTHER_LIGHT_CHORDSTREAM],
    ["Inverse", DENSITY_OTHER_INVERSE],
    ], DENSITY_SPECIFIC_ORDER);

    const wildcard = reorderSpecific([
    ["Jacky WC", WILDCARD_JACK],
    ["Speedy WC", WILDCARD_SPEED],
    ], WILDCARD_SPECIFIC_ORDER);

    return makeSpecificPatterns(
    [],
    [["Chord Rolls", CHORDSTREAM_OTHER_CHORD_ROLL], ["Double Stream", CHORDSTREAM_OTHER_DOUBLE_STREAMS], ["Dense Chordstream", CHORDSTREAM_OTHER_DENSE_CHORDSTREAM], ["Light Chordstream", CHORDSTREAM_OTHER_LIGHT_CHORDSTREAM]],
    [["Longjacks", JACKS_LONGJACKS], ["Chordjacks", JACKS_CHORDJACKS], ["Minijacks", JACKS_MINIJACKS]],
    coordination,
    density,
    wildcard,
    );
}
return { CorePattern, CORE_PATTERN_LIST, resolveRatingMultiplier, jackBpm, CORE_STREAM, CORE_JACKS, CORE_CHORDSTREAM, CORE_COORDINATION, CORE_DENSITY, CORE_WILDCARD, JACKS_CHORDJACKS, JACKS_MINIJACKS, JACKS_LONGJACKS, JACKS_4K_QUADSTREAM, JACKS_4K_GLUTS, CHORDSTREAM_4K_HANDSTREAM, CHORDSTREAM_4K_JUMPSTREAM, CHORDSTREAM_4K_DOUBLE_JUMPSTREAM, CHORDSTREAM_4K_TRIPLE_JUMPSTREAM, CHORDSTREAM_4K_JUMPTRILL, CHORDSTREAM_4K_SPLITTRILL, STREAM_4K_ROLL, STREAM_4K_TRILL, STREAM_4K_MINITRILL, CHORDSTREAM_7K_DOUBLE_STREAMS, CHORDSTREAM_7K_DENSE_CHORDSTREAM, CHORDSTREAM_7K_LIGHT_CHORDSTREAM, CHORDSTREAM_7K_CHORD_ROLL, CHORDSTREAM_7K_BRACKETS, CHORDSTREAM_OTHER_DOUBLE_STREAMS, CHORDSTREAM_OTHER_DENSE_CHORDSTREAM, CHORDSTREAM_OTHER_LIGHT_CHORDSTREAM, CHORDSTREAM_OTHER_CHORD_ROLL, COORDINATION_COLUMN_LOCK, COORDINATION_SHIELD, COORDINATION_RELEASE, DENSITY_4K_JUMPSTREAM, DENSITY_4K_HANDSTREAM, DENSITY_4K_INVERSE, DENSITY_7K_DOUBLE_STREAMS, DENSITY_7K_DENSE_CHORDSTREAM, DENSITY_7K_LIGHT_CHORDSTREAM, DENSITY_7K_INVERSE, DENSITY_OTHER_DOUBLE_STREAMS, DENSITY_OTHER_DENSE_CHORDSTREAM, DENSITY_OTHER_LIGHT_CHORDSTREAM, DENSITY_OTHER_INVERSE, WILDCARD_JACK, WILDCARD_SPEED, SPECIFIC_4K, SPECIFIC_7K, SPECIFIC_OTHER };
})();

const module_7 = (() => { // findPatterns.js
const { PATTERNS_CONFIG } = module_4;
const { calculatePrimitives } = module_5;
const { CorePattern, CORE_CHORDSTREAM, CORE_COORDINATION, CORE_DENSITY, CORE_JACKS, CORE_STREAM, CORE_WILDCARD, SPECIFIC_4K, SPECIFIC_7K, SPECIFIC_OTHER } = module_6;

function pickSpecificFirst(specificList, remaining) {
    for (const [name, p] of specificList) {
    const n = p(remaining);
    if (n !== 0) return [n, name];
    }
    return null;
}

function pickSpecificAll(specificList, remaining) {
    const matched = [];
    for (const [name, p] of specificList) {
    const n = p(remaining);
    if (n !== 0) matched.push([n, name]);
    }
    return matched;
}

function resolvedMspb(pattern, specificType, meanMspb) {
    if (pattern === CorePattern.Density && specificType === "Inverse") {
    return 0.0;
    }
    return meanMspb;
}

function appendFoundPattern(results, pattern, specificType, n2, remaining, lastNote) {
    const d = remaining.slice(0, n2);
    const meanMspb = d.reduce((sum, x) => sum + x.MsPerBeat, 0) / d.length;
    const mixed = !d.every((x) => Math.abs(x.MsPerBeat - meanMspb) < PATTERNS_CONFIG.PATTERN_STABILITY_THRESHOLD);

    const start = remaining[0].Time;
    let end;

    if (pattern === CorePattern.Jacks) {
    const endCandidate = n2 < remaining.length ? remaining[n2].Time : lastNote;
    end = Math.max(remaining[0].Time + remaining[0].MsPerBeat * 0.5, endCandidate);
    } else {
    end = n2 < remaining.length ? remaining[n2].Time : lastNote;
    }

    results.push({
    Pattern: pattern,
    SpecificType: specificType,
    Mixed: mixed,
    Start: start,
    End: end,
    MsPerBeat: resolvedMspb(pattern, specificType, meanMspb),
    });
}

function appendCoreMatches(results, pattern, coreN, specificList, remaining, lastNote) {
    if (coreN === 0) return;

    if (PATTERNS_CONFIG.ENABLE_MULTI_LABEL_SAME_WINDOW) {
    const matched = pickSpecificAll(specificList, remaining);
    if (!matched.length) {
            appendFoundPattern(results, pattern, null, coreN, remaining, lastNote);
            return;
    }

    for (const [m, specificType] of matched) {
            appendFoundPattern(results, pattern, specificType, Math.max(coreN, m), remaining, lastNote);
    }
    return;
    }

    const picked = pickSpecificFirst(specificList, remaining);
    if (picked == null) {
    appendFoundPattern(results, pattern, null, coreN, remaining, lastNote);
    return;
    }

    const [m, specificType] = picked;
    appendFoundPattern(results, pattern, specificType, Math.max(coreN, m), remaining, lastNote);
}

// ponytail: matchers only read a bounded head window (max 8: COORDINATION_COLUMN_LOCK
// slice(0,8), WILDCARD_JACK slice(0,6), RELEASE slice(0,4), inverseReady slice(0,5),
// headRows/destructures <= 5) and use xs.length only as a window guard; appendFoundPattern
// reads at most index 5 (n2 = max(coreN, specific) <= 5). So an 8-element head-window
// slice per iteration is bit-for-bit equivalent to the old full-tail view, while the
// old per-iteration full-tail copy (O(n) per iteration -> O(n^2)) is gone.
const MATCHER_WINDOW = 8;

function matches(specificPatterns, lastNote, primitives) {
    const results = [];
    let start = 0;

    while (start < primitives.length) {
    const remaining = primitives.slice(start, start + MATCHER_WINDOW);
    appendCoreMatches(results, CorePattern.Stream, CORE_STREAM(remaining), specificPatterns.Stream, remaining, lastNote);
    appendCoreMatches(results, CorePattern.Chordstream, CORE_CHORDSTREAM(remaining), specificPatterns.Chordstream, remaining, lastNote);
    appendCoreMatches(results, CorePattern.Jacks, CORE_JACKS(remaining), specificPatterns.Jack, remaining, lastNote);
    appendCoreMatches(results, CorePattern.Coordination, CORE_COORDINATION(remaining), specificPatterns.Coordination, remaining, lastNote);
    appendCoreMatches(results, CorePattern.Density, CORE_DENSITY(remaining), specificPatterns.Density, remaining, lastNote);
    appendCoreMatches(results, CorePattern.Wildcard, CORE_WILDCARD(remaining), specificPatterns.Wildcard, remaining, lastNote);

    start += 1;
    }

    return results;
}

function find(chart) {
    const primitives = calculatePrimitives(chart);
    let keymodePatterns;

    if (chart.Keys === 4) keymodePatterns = SPECIFIC_4K();
    else if (chart.Keys === 7) keymodePatterns = SPECIFIC_7K();
    else keymodePatterns = SPECIFIC_OTHER();

    return matches(keymodePatterns, chart.LastNote - chart.FirstNote, primitives);
}
return { find };
})();

const module_8 = (() => { // clustering.js
const { PATTERNS_CONFIG } = module_4;
const { resolveRatingMultiplier } = module_6;

function patternAmount(sortedStartsEnds) {
    let totalTime = 0;
    let [currentStart, currentEnd] = sortedStartsEnds[0];

    for (const [start, end] of sortedStartsEnds) {
    if (currentEnd < end) {
            totalTime += (currentEnd - currentStart);
            currentStart = start;
            currentEnd = end;
    } else {
            currentEnd = Math.max(currentEnd, end);
    }
    }

    totalTime += (currentEnd - currentStart);
    return totalTime;
}

function createClusterBuilder(value) {
    return {
    SumMs: value,
    OriginalMsPerBeat: value,
    Count: 1,
    BPM: null,
    add(v) {
            this.Count += 1;
            this.SumMs += v;
    },
    calculate() {
            const average = this.SumMs / this.Count;
            this.BPM = average <= 0 ? 0 : Math.round(60000.0 / average);
    },
    get Value() {
            return this.BPM;
    },
    };
}

function assignClusters(patterns) {
    const bpmsNonMixed = [];
    const bpmsMixed = new Map();

    function addToCluster(msPerBeat) {
    for (const c of bpmsNonMixed) {
            if (Math.abs(c.OriginalMsPerBeat - msPerBeat) < PATTERNS_CONFIG.BPM_CLUSTER_THRESHOLD) {
        c.add(msPerBeat);
        return c;
            }
    }
    const c = createClusterBuilder(msPerBeat);
    bpmsNonMixed.push(c);
    return c;
    }

    function addToMixedCluster(pattern, value) {
    if (bpmsMixed.has(pattern)) {
            const c = bpmsMixed.get(pattern);
            c.add(value);
            return c;
    }
    const c = createClusterBuilder(value);
    bpmsMixed.set(pattern, c);
    return c;
    }

    const patternsWithClusters = [];
    for (const p of patterns) {
    const c = p.Mixed ? addToMixedCluster(p.Pattern, p.MsPerBeat) : addToCluster(p.MsPerBeat);
    patternsWithClusters.push([p, c]);
    }

    for (const c of bpmsNonMixed) c.calculate();
    for (const c of bpmsMixed.values()) c.calculate();

    return patternsWithClusters;
}

function specificClusters(patternsWithClusters, options = {}) {
        const modeTag = options.modeTag || "Mix";
    const groups = new Map();

    for (const [p, c] of patternsWithClusters) {
    const key = `${p.Pattern}@@${p.Mixed ? 1 : 0}@@${c.Value}`;
    if (!groups.has(key)) {
            groups.set(key, { pattern: p.Pattern, mixed: p.Mixed, bpm: c.Value, data: [] });
    }
    groups.get(key).data.push([p, c]);
    }

    const out = [];
    for (const group of groups.values()) {
    const startsEnds = group.data.map(([m]) => [m.Start, m.End]).sort((a, b) => a[0] - b[0]);

    const dataCount = group.data.length;
    const counter = new Map();
    for (const [m] of group.data) {
            if (m.SpecificType != null) {
        counter.set(m.SpecificType, (counter.get(m.SpecificType) || 0) + 1);
            }
    }

    const specificTypes = [...counter.entries()]
            .map(([name, count]) => [name, count / dataCount])
            .sort((a, b) => b[1] - a[1]);

    const dominantSpecific = specificTypes.length ? specificTypes[0][0] : null;
    const amount = startsEnds.length ? patternAmount(startsEnds) : 0;

    out.push({
            Pattern: group.pattern,
            SpecificTypes: specificTypes,
            RatingMultiplier: resolveRatingMultiplier(group.pattern, dominantSpecific, modeTag),
            BPM: group.bpm,
            Mixed: group.mixed,
            Amount: amount,
            get Importance() {
        return this.Amount * this.RatingMultiplier * Number(this.BPM);
            },
            format(rate = 1.0) {
        const name = (this.SpecificTypes.length > 0 && this.SpecificTypes[0][1] >= PATTERNS_CONFIG.CLUSTER_SPECIFIC_NAME_MIN_RATIO)
                    ? this.SpecificTypes[0][0]
                    : this.Pattern;
        if (this.Mixed) {
                    return `~${Math.round(Number(this.BPM) * rate)}BPM Mixed ${name}`;
        }
        return `${Math.round(Number(this.BPM) * rate)}BPM ${name}`;
            },
    });
    }

        const hasDW = out.some((c) => c.Pattern === "Density" || c.Pattern === "Wildcard");
        if (hasDW && PATTERNS_CONFIG.RELEASE_WITH_DW_MULTIPLIER !== 1.0) {
        for (const c of out) {
                        if (c.SpecificTypes.some(([name, ratio]) => name === "Release" && ratio > 0)) {
                c.RatingMultiplier *= PATTERNS_CONFIG.RELEASE_WITH_DW_MULTIPLIER;
                        }
        }
        }

    return out;
}

function calculateClusteredPatterns(patterns, options = {}) {
    const pwc = assignClusters(patterns);
        return specificClusters(pwc, options);
}
return { calculateClusteredPatterns };
})();

const module_9 = (() => { // categorise.js
const { PATTERNS_CONFIG } = module_4;

function isHybridChart(primary, secondary) {
    void primary;
    void secondary;
    return false;
}

function categoriseChart(keys, orderedClusters, svAmount) {
    void keys;
    void svAmount;

    if (!orderedClusters.length) {
        return "Uncategorised";
    }

    const firstImportance = orderedClusters[0].Importance;
    const important = [];
    for (const cluster of orderedClusters) {
        if ((cluster.Importance / firstImportance) > PATTERNS_CONFIG.IMPORTANT_CLUSTER_RATIO) {
            important.push(cluster);
        } else {
            break;
        }
    }

    const cluster1 = important[0];
    const cluster2 = important.length > 1 ? important[1] : null;

    const hybrid = isHybridChart(cluster1, cluster2);
    const tech = cluster1.Mixed;

    let name;
    if (cluster1.SpecificTypes.length > 0 && cluster1.SpecificTypes[0][1] > 0.05) {
        name = cluster1.SpecificTypes[0][0];
    } else if (
        cluster1.SpecificTypes.length >= 2
        && cluster1.SpecificTypes[0][0] === "Jumpstream"
        && cluster1.SpecificTypes[1][0] === "Handstream"
    ) {
        const a1 = cluster1.SpecificTypes[0][1];
        const a2 = cluster1.SpecificTypes[1][1];
        name = (a2 / a1) > PATTERNS_CONFIG.CATEGORY_JS_HS_SECONDARY_RATIO
            ? "Jumpstream/Handstream"
            : cluster1.Pattern;
    } else {
        name = cluster1.Pattern;
    }

    return `${name}${hybrid ? " Hybrid" : ""}${tech ? " Tech" : ""}`;
}
return { categoriseChart };
})();

const module_10 = (() => { // summary.js
const { PATTERNS_CONFIG, modeTagFromLnRatio } = module_4;
const { find } = module_7;
const { calculateClusteredPatterns } = module_8;
const { CORE_PATTERN_LIST } = module_6;
const { lnPercent, svTime } = module_5;
const { NoteType } = module_1;
const { categoriseChart } = module_9;

const LN_CORE_PATTERNS = new Set(["Coordination", "Density", "Wildcard"]);

function hbRowRatio(chart) {
    const rows = chart?.Notes || [];
    if (!rows.length) return 0;

    let hbRows = 0;
    for (const row of rows) {
        const data = Array.isArray(row?.Data) ? row.Data : [];
        const hasHead = data.some((n) => n === NoteType.HOLDHEAD);
        const hasNormal = data.some((n) => n === NoteType.NORMAL);
        if (hasHead && hasNormal) {
            hbRows += 1;
        }
    }

    return hbRows / rows.length;
}

function resolveModeTag(lnRatio, hbRatio) {
    const tag = modeTagFromLnRatio(lnRatio);
    if (tag !== "Mix") return tag;
    if (hbRatio >= PATTERNS_CONFIG.HB_ROW_RATIO_THRESHOLD) return "HB";
    return "Mix";
}

function fromChart(chart) {
    const lnRatio = lnPercent(chart);
    const hbRatio = hbRowRatio(chart);
    const modeTag = resolveModeTag(lnRatio, hbRatio);

    let patterns = find(chart);
    if (modeTag === "RC") {
        patterns = patterns.filter((p) => !LN_CORE_PATTERNS.has(p.Pattern));
    }

    const clusters = calculateClusteredPatterns(patterns, { modeTag })
    .filter((c) => c.BPM > 25 || c.BPM === 0)
    .sort((a, b) => b.Amount - a.Amount);

    function canBePruned(cluster) {
    for (const other of clusters) {
            if (other.Pattern === cluster.Pattern && other.Amount * 0.5 > cluster.Amount && other.BPM > cluster.BPM) {
        return true;
            }
    }
    return false;
    }

    const filtered = clusters.filter((c) => !canBePruned(c));

    const prunedClusters = [];
    for (const pattern of CORE_PATTERN_LIST) {
    prunedClusters.push(...filtered.filter((c) => c.Pattern === pattern).slice(0, 3));
    }
    prunedClusters.sort((a, b) => b.Importance - a.Importance);

    const svAmount = svTime(chart);
    const category = categoriseChart(chart.Keys, prunedClusters, svAmount);

    return {
    Clusters: prunedClusters,
    Category: category,
    LNPercent: lnRatio,
    HBRowRatio: hbRatio,
    ModeTag: modeTag,
    SVAmount: svAmount,
    Duration: chart.LastNote - chart.FirstNote,
    get ImportantClusters() {
            if (!this.Clusters.length) return [];
            const importance = this.Clusters[0].Importance;
            const out = [];
            for (const c of this.Clusters) {
        if (c.Importance / importance > PATTERNS_CONFIG.IMPORTANT_CLUSTER_RATIO) out.push(c);
        else break;
            }
            return out;
    },
    };
}
return { fromChart };
})();

const module_11 = (() => { // service.js
const { parseOsuManiaFromText } = module_3;
const { fromChart } = module_10;

function analyzePatternFromText(osuText, rate = 1.0) {
    void rate;
    const chart = parseOsuManiaFromText(osuText);
    const report = fromChart(chart);

    return {
    report,
    topFiveClusters: report.Clusters.slice(0, 5),
    };
}
return { analyzePatternFromText };
})();

const module_12 = (() => { // entry.js
// What analysis.py calls: strings in, JSON out. null for anything but osu!mania.
const { readNotes, officialStars, scaleNotes } = module_0;
const { analyzePatternFromText } = module_11;

const BARS = 120;
let lastText = null, lastNotes = null;

function notesOf(text) {
    if (text !== lastText) { lastNotes = readNotes(text); lastText = text; }
    return lastNotes;
}

function soft(work) {
    try { return work(); } catch (error) { return null; }
}

function patterns(text) {
    const report = soft(() => analyzePatternFromText(text).report);
    if (!report) return { category: "", clusters: [] };
    const seen = new Set(), clusters = [];
    for (const c of report.Clusters) {
        const words = c.format(1).replace("~", "").match(/^(\d+)BPM (.*)$/);
        if (!words || seen.has(words[2])) continue;
        seen.add(words[2]);
        clusters.push({ name: words[2], bpm: Number(words[1]) });
    }
    return { category: report.Category === "Uncategorised" ? "" : report.Category, clusters };
}

// What reading the notes alone tells, which is quick.
globalThis.overview = function (text) {
    const map = notesOf(text);
    if (!map || !map.notes.length) return "null";
    let first = Infinity, last = 0, holds = 0;
    for (const n of map.notes) {
        first = Math.min(first, n.start); last = Math.max(last, n.end);
        if (n.end > n.start) holds++;
    }
    const length = Math.max(1000, last - first), bars = new Array(BARS).fill(0), seconds = new Map();
    for (const n of map.notes) {
        bars[Math.min(BARS - 1, Math.floor((n.start - first) / length * BARS))]++;
        const s = Math.floor((n.start - first) / 1000);
        seconds.set(s, (seconds.get(s) || 0) + 1);
    }
    return JSON.stringify({
        keys: map.columns, notes: map.notes.length, ln: holds / map.notes.length,
        nps: map.notes.length / (length / 1000), peak: [...seconds.values()].reduce((a, b) => Math.max(a, b), 0),
        density: bars.map((b) => b / (length / BARS / 1000)), stars: officialStars(map),
    });
};

// osu!'s star rating at each of `rates`, a JSON list.
globalThis.stars = function (text, rates) {
    const map = notesOf(text);
    if (!map || !map.notes.length) return "null";
    return JSON.stringify(JSON.parse(rates).map((rate) => officialStars(rate === 1 ? map : scaleNotes(map, rate))));
};

globalThis.patterns = function (text) { return JSON.stringify(patterns(text)); };

// No estimate, unless dan.js is there to replace this. See dan_entry.js.
globalThis.dan = function () { return '""'; };
return {  };
})();
})();
