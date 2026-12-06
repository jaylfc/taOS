// SPDX-License-Identifier: AGPL-3.0-or-later
// The icon paths of the web lock screen (tinyagentos/routes/auth.py: _VIEW_SPRITE, WEATHER_ICONS, the
// mic, torch and camera marks), each as a list of SVG path strings on a 24x24 grid, drawn as 1.7 strokes.
// Circles and rectangles are written out as paths so plain QtQuick.Shapes can draw them.
.pragma library

function rect(x, y, w, h, r) {
    return "M" + (x + r) + " " + y + "H" + (x + w - r) + "A" + r + " " + r + " 0 0 1 " + (x + w) + " " + (y + r)
        + "V" + (y + h - r) + "A" + r + " " + r + " 0 0 1 " + (x + w - r) + " " + (y + h)
        + "H" + (x + r) + "A" + r + " " + r + " 0 0 1 " + x + " " + (y + h - r)
        + "V" + (y + r) + "A" + r + " " + r + " 0 0 1 " + (x + r) + " " + y + "Z";
}
function circle(cx, cy, r) {
    return "M" + (cx - r) + " " + cy + "A" + r + " " + r + " 0 1 0 " + (cx + r) + " " + cy
        + "A" + r + " " + r + " 0 1 0 " + (cx - r) + " " + cy + "Z";
}

var views = {
    agents: [rect(3, 6, 14, 6, 3), rect(7, 13, 14, 6, 3)],
    projects: ["M12 3.2 21 7.6 12 12 3 7.6z", "M3.4 12 12 16.3 20.6 12", "M3.4 16.4 12 20.7l8.6-4.3"],
    alerts: [circle(12, 12, 8.5), "M12 7.5v5", "M12 16.2v0.01"],
    mailbox: [rect(3, 6, 18, 12, 2.5), "M3.8 7.6 12 13l8.2-5.4"],
    phone: ["M8.2 4.5c.7 0 1.3.4 1.5 1.1l.8 2.3c.2.6 0 1.3-.5 1.7l-1.1.9a11 11 0 0 0 4.6 4.6l.9-1.1c.4-.5 1.1-.7 1.7-.5l2.3.8c.7.2 1.1.8 1.1 1.5v2.1c0 .9-.8 1.6-1.7 1.5A14.5 14.5 0 0 1 4.6 6.2C4.5 5.3 5.2 4.5 6.1 4.5z"],
    stats: ["M4 20h16", "M7.5 20v-5.5", "M12 20V8", "M16.5 20v-8.5"],
    apps: [rect(4, 4, 6.5, 6.5, 1.8), rect(13.5, 4, 6.5, 6.5, 1.8), rect(4, 13.5, 6.5, 6.5, 1.8), rect(13.5, 13.5, 6.5, 6.5, 1.8)]
};

// The tab order and labels are the web's _LOCK_VIEWS.
var viewOrder = [
    {key: "agents", label: "Agents"},
    {key: "projects", label: "Projects"},
    {key: "alerts", label: "Alerts"},
    {key: "mailbox", label: "Mailbox"},
    {key: "phone", label: "Phone"},
    {key: "stats", label: "System"},
    {key: "apps", label: "Apps"}
];

var weather = {
    clear: [circle(12, 12, 4.1), "M12 2.6v2.3M12 19.1v2.3M4.3 4.3l1.6 1.6M18.1 18.1l1.6 1.6M2.6 12h2.3M19.1 12h2.3M4.3 19.7l1.6-1.6M18.1 5.9l1.6-1.6"],
    night: ["M20.2 14.4A8.3 8.3 0 0 1 9.6 3.8a8.5 8.5 0 1 0 10.6 10.6z"],
    partly: ["M8 6.2V4.4M4.3 7.9L3 6.6M12.4 7.9l1.3-1.3M3.2 12.2H1.4", "M11 10.4a4 4 0 1 0-6.4 3", "M17.5 20H8.4a3.9 3.9 0 0 1-.5-7.8 5.2 5.2 0 0 1 10 1 3.4 3.4 0 0 1-.4 6.8z"],
    cloud: ["M17.5 19.5H8.2a4.2 4.2 0 0 1-.5-8.4 5.6 5.6 0 0 1 10.7 1.1 3.7 3.7 0 0 1-.9 7.3z"],
    fog: ["M17.2 14.4H8.3a3.9 3.9 0 0 1-.5-7.7 5.2 5.2 0 0 1 10 1 3.4 3.4 0 0 1-.6 6.7z", "M4.5 18h15M7 21.3h10"],
    drizzle: ["M17.2 14.4H8.3a3.9 3.9 0 0 1-.5-7.7 5.2 5.2 0 0 1 10 1 3.4 3.4 0 0 1-.6 6.7z", "M9 17.6l-.8 2.2M13 17.6l-.8 2.2M17 17.6l-.8 2.2"],
    rain: ["M17.2 13.8H8.3a3.9 3.9 0 0 1-.5-7.7 5.2 5.2 0 0 1 10 1 3.4 3.4 0 0 1-.6 6.7z", "M8.6 16.6L7 21.4M12.8 16.6l-1.6 4.8M17 16.6l-1.6 4.8"],
    snow: ["M17.2 13.8H8.3a3.9 3.9 0 0 1-.5-7.7 5.2 5.2 0 0 1 10 1 3.4 3.4 0 0 1-.6 6.7z", "M8.4 17.6v3.6M6.8 18.5l3.2 1.8M10 18.5l-3.2 1.8M15.6 17.6v3.6M14 18.5l3.2 1.8M17.2 18.5L14 20.3"],
    storm: ["M17.2 13.4H8.3a3.9 3.9 0 0 1-.5-7.7 5.2 5.2 0 0 1 10 1 3.4 3.4 0 0 1-.6 6.7z", "M13.2 15.6l-3.4 4.1h3.2l-1.3 3.1"]
};

var mic = [rect(9, 3, 6, 11, 3), "M5.5 11.5a6.5 6.5 0 0 0 13 0", "M12 18v3"];
var torch = ["M9 2.6h6l-.7 3.2H9.7z", "M9.7 5.8h4.6l.5 2.6-1 1.4v11.6h-3.6V9.8l-1-1.4z"];
var camera = ["M3.4 8.2h3l1.3-2h6.6l1.3 2h3a1.4 1.4 0 0 1 1.4 1.4v8.6a1.4 1.4 0 0 1-1.4 1.4H3.4A1.4 1.4 0 0 1 2 18.2V9.6a1.4 1.4 0 0 1 1.4-1.4z", circle(12, 13.6, 3.4)];
var back = ["M20 5H9.5L3 12l6.5 7H20a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1z", "M17 9.5l-5 5M12 9.5l5 5"];
