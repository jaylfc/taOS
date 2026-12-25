// News cards: which one, when and where. A pure function of the feed and the time, so every host shows the same.
// The behaviour and the times are those of the Pi 4B screensaver.

var PLAY_AFTER = 5;
var FRONT_AT_LEAST = 5;
var GONE_AFTER = 60;
var LOOK_BACK = 180;
var MOVE_SECONDS = 0.6;
var FADE_SECONDS = 0.45;
var PAST_LIGHT = 0.38;
// The front card's top, in parts of the height: never twice in a row at the same place.
var SPOTS = [0.49, 0.62, 0.43, 0.56, 0.69];
// On a tall screen the cards sit low on the left, so that the upper part stays with the web.
var TALL_SPOTS = [0.77, 0.8, 0.75, 0.79, 0.82];

function spotsFor(width, height) {
  return width >= height ? SPOTS : TALL_SPOTS;
}

// Control and direction override characters become spaces; long words of others are cut, never inside a letter pair.
function clean(value, most) {
  if (typeof value !== "string") return "";
  var text = value.slice(0, most * 4).replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029\u202a-\u202e\u2066-\u2069]+/g, " ").trim();
  if (text.length <= most) return text;
  var end = most - 1;
  var last = text.charCodeAt(end - 1);
  if (last >= 0xd800 && last <= 0xdbff) end -= 1;
  return text.slice(0, end) + "\u2026";
}

function level(value) {
  return value === "all" || value === "names" ? value : "none";
}

// The nodes that may be named: an agent only when its activity is shown, services and models always.
function known(feed) {
  var out = {};
  var nodes = feed && feed.nodes ? feed.nodes : [];
  var i;
  for (i = 0; i < nodes.length; i++) {
    var node = nodes[i];
    if (!node || node.id === undefined) continue;
    var agent = node.kind === "agent" || node.kind === "session" || /^(agent|session):/.test(String(node.id));
    if (!agent || node.activity_shown === true) out["$" + node.id] = node;
  }
  return out;
}

// The cards that have been in front by "time", oldest first: [{card, start}].
function shownCards(feed, time) {
  var cards = feed && feed.cards ? feed.cards : [];
  var nodes = known(feed);
  var waiting = [];
  var out = [];
  var i;
  var c;
  for (i = 0; i < cards.length; i++) {
    c = cards[i];
    if (!c || typeof c.at !== "number" || !nodes["$" + c.node]) continue;
    if (c.at + PLAY_AFTER > time || c.at + PLAY_AFTER < time - LOOK_BACK) continue;
    waiting.push(c);
  }
  waiting.sort(function (a, b) { return a.at - b.at || (a.seq || 0) - (b.seq || 0); });
  var free = -Infinity;
  while (waiting.length) {
    var now = Math.max(free, waiting[0].at + PLAY_AFTER);
    if (now > time) break;
    var pick = 0;
    for (i = 0; i < waiting.length && waiting[i].at + PLAY_AFTER <= now; i++) {
      if (waiting[i].kind === "asks") {
        pick = i;
        break;
      }
    }
    c = waiting.splice(pick, 1)[0];
    // News that waited a minute is no news.
    if (now - (c.at + PLAY_AFTER) >= GONE_AFTER) continue;
    out.push({ card: c, start: now });
    free = now + FRONT_AT_LEAST;
  }
  return out;
}

function measures(width, height) {
  var u = Math.min(width, height) / 720;
  var w = width >= height ? Math.min(380 * Math.max(1, u * 0.8), width * 0.21) : Math.min(300 * u, width * 0.38);
  var pad = 14 * u;
  var body = Math.max(12, 19 * u);
  return {
    u: u, w: w, pad: pad, body: body, title: Math.max(11, 17 * u), meta: Math.max(10, 14 * u), gap: 14 * u,
    full: pad * 2 + Math.max(11, 17 * u) * 1.4 + body * 1.35 * 3 + Math.max(10, 14 * u) * 1.8,
    small: pad * 2 + Math.max(11, 17 * u) * 1.4 + body * 1.35,
    left: Math.max(20, width * 0.03, 30 * u + 6), drift: (width >= height ? 30 : 18) * u,
    // Cards drift up and down further than sideways, and each new one starts a little to the side of the last.
    rise: (width >= height ? 48 : 30) * u, step: (width >= height ? 22 : 8) * u
  };
}

// Everywhere a card can be: balls and names stay out of it.
function cardArea(width, height) {
  var m = measures(width, height);
  var spots = spotsFor(width, height);
  var least = Math.min.apply(null, spots);
  var most = Math.max.apply(null, spots);
  return {
    left: m.left - m.drift,
    top: least * height - m.small - m.gap - m.rise,
    right: m.left + m.w + m.drift + 2 * m.step,
    bottom: most * height + m.full + m.rise
  };
}

// Back and forth at an even pace with soft turns, -1 to 1. A sine lingers at its ends and marks a panel there.
function sweep(turns) {
  return Math.asin(0.99 * Math.sin(turns * Math.PI * 2)) / Math.asin(0.99);
}

function soft(t) {
  var x = t < 0 ? 0 : t > 1 ? 1 : t;
  return x * x * (3 - 2 * x);
}

// The cards on the screen, the front one first:
// {seq, node, card, x, y, w, h, spot, place (0 front, 1 past, 2 leaving), alpha, small (0..1)}.
function cardViews(feed, time, options) {
  var width = options.width;
  var height = options.height;
  var list = shownCards(feed, time);
  var m = measures(width, height);
  var out = [];
  var x = m.left + m.drift * sweep(time / 97);
  var lift = m.rise * sweep(time / 131 + 0.25);
  var i;
  var newer = [];
  var front = null;
  for (i = list.length - 1; i >= 0 && out.length < 3; i--) {
    var item = list[i];
    var again = newer.indexOf(item.card.node) >= 0;
    var since = out.length ? time - newer.start : 0;
    var place = out.length === 0 ? 0 : out.length - 1 + soft(since / MOVE_SECONDS);
    var age = time - item.start;
    var alpha = soft(age / FADE_SECONDS) * (1 - soft((age - GONE_AFTER) / FADE_SECONDS));
    if (place <= 1) alpha *= 1 - (1 - PAST_LIGHT) * soft(place);
    else alpha *= PAST_LIGHT * (1 - (place - 1));
    newer.push(item.card.node);
    newer.start = item.start;
    // The same one again says something newer: its old words are not worth a place.
    if (again && since > FADE_SECONDS) continue;
    if (again) alpha *= 1 - soft(since / FADE_SECONDS);
    if (alpha <= 0.004) continue;
    var spots = spotsFor(width, height);
    var spot = spots[((item.card.seq || 0) % spots.length + spots.length) % spots.length] * height;
    var small = soft(place);
    var h = m.full + (m.small - m.full) * small;
    if (!front) front = spot;
    var y;
    if (place <= 1) {
      // From where it was in front to just above the new front card.
      y = spot + (front - m.gap - m.small - spot) * small;
    } else {
      y = front - m.gap - m.small - (place - 1) * (m.gap + m.small);
    }
    out.push({
      seq: item.card.seq, node: item.card.node, card: item.card, x: x + m.step * ((((item.card.seq || 0) % 3) + 3) % 3), y: y + lift, w: m.w, h: h, spot: spot,
      place: place, alpha: alpha, small: small
    });
  }
  return out;
}

// What may be written on one card. At "names" only the kind of news, none of its words.
function cardText(card, node, readable) {
  var all = level(readable) === "all";
  var asks = card.kind === "asks";
  var title = clean(node.name, 80) || clean(String(node.id), 80);
  var kind = asks ? "Asks a question" : "Has news";
  if (!all) return { title: title, text: kind, meta: asks ? "Needs you" : "" };
  var tool = clean(card.tool, 40);
  var machine = clean(card.machine, 40);
  var where = tool && machine ? tool + " on " + machine : tool + machine;
  return {
    title: title,
    text: clean(card.text, 240) || kind,
    meta: asks ? "Needs you" + (where ? ", " + where : "") : where
  };
}

export { sweep, clean, level, known, shownCards, cardViews, cardArea, cardText, measures };
