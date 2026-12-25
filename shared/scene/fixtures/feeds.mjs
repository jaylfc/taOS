// Recorded feeds. The people, names and pulses are invented for the tests.
// The core may draw only what is in the feed.

export var quiet = {
  options: { seed: 7, width: 1920, height: 1080, brightness: 1, speed: 1 },
  times: [3000, 3010, 3060, 3300, 3600],
  feed: {
    boot: "quiet-boot",
    seq: 1,
    time: 3000,
    view: "names",
    nodes: [
      { id: "agent:mina", kind: "agent", name: "Mina", colour: "#5CC8F5", mood: "idle", activity_shown: true, facts: [], last: 2900 },
      { id: "agent:omar", kind: "agent", name: "Omar", colour: "#B48CFF", mood: "paused", activity_shown: true, facts: [], last: 2800 },
      { id: "agent:ghost", kind: "agent", name: "Ghost", colour: "#FFFFFF", mood: "working", facts: [], last: 2990 },
      { id: "memory", kind: "memory", name: "Memory", facts: [], last: null }
    ],
    pulses: []
  }
};

export var busy = {
  options: { seed: 11, width: 1920, height: 1080, brightness: 1, speed: 1 },
  times: [2000, 2005, 2007, 2009, 2027],
  feed: {
    boot: "busy-boot",
    seq: 4,
    time: 2000,
    view: "names",
    nodes: [
      { id: "agent:ada", kind: "agent", name: "Ada", colour: "#3EE6C4", mood: "working", activity_shown: true, facts: [], last: 1990 },
      { id: "agent:ben", kind: "agent", name: "Ben", colour: "#F28C5A", mood: "working", activity_shown: true, facts: [], last: 1990 },
      { id: "agent:cy", kind: "agent", name: "Cy", colour: "#7FD962", mood: "idle", activity_shown: true, facts: [], last: 1990 },
      { id: "agent:hidden", kind: "agent", name: "Hidden", colour: "#FF7B7B", mood: "working", activity_shown: false, facts: [], last: 1990 },
      { id: "a2a", kind: "a2a", name: "A2A", facts: [], last: 1990 },
      { id: "memory", kind: "memory", name: "Memory", facts: [], last: 1990 },
      { id: "tasks", kind: "tasks", name: "Tasks", facts: [], last: 1990 },
      { id: "model:opus", kind: "model", name: "Opus", facts: [{ label: "", value: "3 answers in the last hour" }], last: 1980 }
    ],
    pulses: [
      { seq: 1, at: 2000, kind: "message", from: "agent:ada", via: "a2a", to: "agent:ben" },
      { seq: 2, at: 2020, kind: "message", from: "agent:ben", via: "memory", to: "agent:cy" },
      { seq: 3, at: 2002, kind: "message", from: "agent:ada", to: "agent:hidden" },
      { seq: 4, at: 2002, kind: "message", from: "agent:nobody", via: "a2a", to: "agent:ada" }
    ]
  }
};

export var asks = {
  options: { seed: 3, width: 1600, height: 900, brightness: 1, speed: 1 },
  times: [1000, 1005, 1007, 1009, 1040],
  feed: {
    boot: "ask-boot",
    seq: 2,
    time: 1000,
    view: "names",
    nodes: [
      { id: "agent:quinn", kind: "agent", name: "Quinn", colour: "#E879C9", mood: "needs_you", activity_shown: true, facts: [], last: 990 },
      { id: "agent:rio", kind: "agent", name: "Rio", colour: "#7C9BFF", mood: "idle", activity_shown: true, facts: [], last: 990 },
      { id: "a2a", kind: "a2a", name: "A2A", facts: [], last: 990 }
    ],
    pulses: [
      { seq: 1, at: 1000, kind: "request", from: "agent:quinn", via: "a2a", to: "agent:rio" }
    ],
    cards: [
      { seq: 2, at: 1000, node: "agent:quinn", kind: "asks" }
    ]
  }
};
