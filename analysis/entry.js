// What analysis.py calls: strings in, JSON out. null for anything but osu!mania.
import { readNotes, officialStars, scaleNotes } from "./official.js";
import { analyzePatternFromText } from "mma/js/patterns/service.js";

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
