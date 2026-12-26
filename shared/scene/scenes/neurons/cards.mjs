// News cards: which one, when and where. A pure function of the feed and the time, so every host shows the same.
// The behaviour and the times are those of the Pi 4B screensaver.

var PLAY_AFTER = 5;
var FRONT_AT_LEAST = 5;
var GONE_AFTER = 60;
var LOOK_BACK = 180;
// No card for so long: the next agent that is at work or waits gets a turn, at full steps of this on the clock.
var CALM = 12;
// No step starts in the last seconds of these, so the place is free then whatever came before: without it steps in an
// even beat would carry the start of the feed on for ever, and the picture would jump when old cards leave.
var BEAT = 60;
// One after the other, so that no two cards ever cover each other: the leaving one fades where it stood, the older one
// moves aside, the new one comes.
var LEAVE_SECONDS = 0.3;
var MOVE_SECONDS = 0.6;
var FADE_SECONDS = 0.45;
var LINES = 3;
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

// Over at "now": what a card said has ended.
function over(card, now) {
  return typeof card.until === "number" && card.until + PLAY_AFTER <= now;
}

function byTime(a, b) {
  return a.at - b.at || (a.seq || 0) - (b.seq || 0) || (String(a.node) < String(b.node) ? -1 : 1);
}

// Whose turn quiet step "k" is: one after the other through the agents that were at work or waiting then, somebody
// alone every second time. It depends on "k" and that moment only, never on what was shown before, so the picture
// stays the same when old cards leave the feed.
function quietCard(cards, k) {
  var now = k * CALM;
  var newest = {};
  var list = [];
  var i;
  var id;
  for (i = 0; i < cards.length; i++) {
    var c = cards[i];
    if ((c.kind !== "works" && c.kind !== "asks") || c.at + PLAY_AFTER > now || over(c, now)) continue;
    id = "$" + c.node;
    if (!newest[id] || byTime(newest[id], c) < 0) newest[id] = c;
  }
  for (id in newest) list.push(id);
  list.sort();
  if (!list.length || (list.length === 1 && k % 2)) return null;
  return newest[list[k % list.length]];
}

// The cards that have been in front by "time", oldest first: [{card, start, seq, spot}]. News waits for its place.
// A step of an agent at work does not: it comes when the place is free that moment, else its agent gets a quiet turn.
function shownCards(feed, time) {
  var cards = [];
  var nodes = known(feed);
  var waiting = [];
  var steps = [];
  var out = [];
  var i;
  var c;
  var all = feed && feed.cards ? feed.cards : [];
  for (i = 0; i < all.length; i++) {
    c = all[i];
    if (!c || typeof c.at !== "number" || !nodes["$" + c.node]) continue;
    cards.push(c);
    if (c.at + PLAY_AFTER > time || c.at + PLAY_AFTER < time - LOOK_BACK) continue;
    (c.kind === "works" ? steps : waiting).push(c);
  }
  waiting.sort(byTime);
  steps.sort(byTime);
  var last = null;
  var k = Math.ceil((time - LOOK_BACK) / CALM);
  function put(card, start, seq) {
    var minute = Math.floor(start / BEAT);
    var spot = turn(minute, SPOTS.length);
    // Not twice in a row at the same place: the first of a minute has its own, the others keep off that of the next
    // minute and of the card before.
    if (last && Math.floor(last.start / BEAT) === minute) {
      var next = turn(minute + 1, SPOTS.length);
      spot = turn(seq, SPOTS.length);
      while (spot === last.spot || spot === next) spot = (spot + 1) % SPOTS.length;
    }
    last = { card: card, start: start, seq: seq, spot: spot };
    out.push(last);
  }
  for (;;) {
    var free = last ? last.start + FRONT_AT_LEAST : -Infinity;
    while (steps.length && (steps[0].at + PLAY_AFTER < free ||
      (steps[0].at + PLAY_AFTER) % BEAT > BEAT - FRONT_AT_LEAST)) steps.shift();
    while (k * CALM < free || (last && k * CALM - last.start < CALM)) k += 1;
    var news = waiting.length ? Math.max(free, waiting[0].at + PLAY_AFTER) : Infinity;
    var step = steps.length ? steps[0].at + PLAY_AFTER : Infinity;
    var now = Math.min(news, step, k * CALM);
    if (now > time) break;
    if (now === news) {
      var pick = 0;
      for (i = 0; i < waiting.length && waiting[i].at + PLAY_AFTER <= now; i++) {
        if (waiting[i].kind === "asks") {
          pick = i;
          break;
        }
      }
      c = waiting.splice(pick, 1)[0];
      // News that waited a minute is no news, and what is answered is no question.
      if (now - (c.at + PLAY_AFTER) < GONE_AFTER && !over(c, now)) put(c, now, c.seq || 0);
    } else if (now === step) {
      c = steps.shift();
      if (!over(c, now)) put(c, now, c.seq || 0);
    } else {
      c = quietCard(cards, k);
      // The same one again only when it had its time twice.
      if (c && !(last && last.card.node === c.node && now - last.start < 2 * CALM)) put(c, now, -k);
      k += 1;
    }
  }
  return out;
}

function measures(width, height) {
  var u = Math.min(width, height) / 720;
  var w = width >= height ? Math.min(440 * Math.max(1, u * 0.8), width * 0.23) : Math.min(300 * u, width * 0.38);
  return {
    u: u, w: w, pad: 14 * u, title: Math.max(11, 16 * u), body: Math.max(12, 16 * u), meta: Math.max(10, 13 * u), gap: 14 * u,
    left: Math.max(20, width * 0.03, 30 * u + 6), drift: (width >= height ? 30 : 18) * u,
    // Cards drift up and down further than sideways, and each new one starts a little to the side of the last.
    rise: (width >= height ? 48 : 30) * u, step: (width >= height ? 22 : 8) * u
  };
}

function cardHeight(m, lines, meta) {
  return m.pad * 2 + m.title * 1.4 + m.body * 1.35 * lines + (meta ? m.meta * 1.8 : 0);
}

// How many lines a text needs, 1 to LINES. No host can measure letters here, so they count as rather wide: a line too
// many is a little empty room, one too few would cut the text.
function lineCount(text, room, size) {
  var most = room / size;
  var words = text.split(" ");
  var lines = 1;
  var used = 0;
  var i;
  var j;
  for (i = 0; i < words.length; i++) {
    var wide = 0;
    for (j = 0; j < words[i].length; j++) wide += words[i].charCodeAt(j) >= 0x2e80 ? 1 : 0.58;
    if (used && used + 0.3 + wide > most) {
      lines += 1;
      used = 0;
    }
    used += (used ? 0.3 : 0) + wide;
    while (used > most) {
      lines += 1;
      used -= most;
    }
  }
  return Math.min(LINES, lines);
}

// Everywhere a card can be: balls and names stay out of it.
function cardArea(width, height) {
  var m = measures(width, height);
  var spots = spotsFor(width, height);
  var least = Math.min.apply(null, spots);
  var most = Math.max.apply(null, spots);
  var full = cardHeight(m, LINES, true);
  return {
    left: m.left - m.drift,
    top: least * height - full - m.gap - m.rise,
    right: m.left + m.w + m.drift + 2 * m.step,
    bottom: most * height + full + m.rise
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

function turn(seq, count) {
  return ((seq || 0) % count + count) % count;
}

// The cards on the screen, the front one first: {seq, node, words, lines, x, y, w, h, spot, place (0 front, 1 past), alpha}.
function cardViews(feed, time, options) {
  var list = shownCards(feed, time);
  var out = [];
  if (!list.length) return out;
  var m = measures(options.width, options.height);
  var nodes = known(feed);
  var spots = spotsFor(options.width, options.height);
  var newest = list[list.length - 1];
  var last = list.length > 1 ? list[list.length - 2] : newest;
  var since = time - newest.start;
  var gone = soft(since / LEAVE_SECONDS);
  var moved = soft((since - LEAVE_SECONDS) / MOVE_SECONDS);
  var come = soft((since - LEAVE_SECONDS - MOVE_SECONDS) / FADE_SECONDS);
  var from = spots[last.spot] * options.height;
  var to = spots[newest.spot] * options.height;
  var side = m.step * (turn(last.seq, 3) + (turn(newest.seq, 3) - turn(last.seq, 3)) * moved);
  var x = m.left + m.drift * sweep(time / 97) + side;
  var lift = m.rise * sweep(time / 131 + 0.25);
  // Whose newer card is in front of the one looked at, now and before the newest came.
  var now = [];
  var before = [];
  var i;
  for (i = list.length - 1; i >= 0 && before.length < 2; i--) {
    var item = list[i];
    var node = item.card.node;
    var isNew = item === newest;
    // The same one said something newer: its old words are not worth a place.
    var old = isNew || before.indexOf(node) < 0 ? before.length : -1;
    var place = now.indexOf(node) < 0 ? now.length : -1;
    if (place >= 0) now.push(node);
    if (!isNew && old >= 0) before.push(node);
    if (old < 0) continue;
    var words = cardText(item.card, nodes["$" + node], options.readable);
    var lines = lineCount(words.text, m.w - 2 * m.pad, m.body);
    var h = cardHeight(m, lines, words.meta);
    var up = m.gap + h;
    var alpha = 1 - soft((time - item.start - GONE_AFTER) / FADE_SECONDS);
    var y;
    if (isNew) {
      old = 0;
      y = to;
      alpha *= come;
    } else if (place < 0 || place > 1) {
      y = from - up * old;
      alpha *= 1 - gone;
    } else {
      y = from - up * old + (to - up * place - from + up * old) * moved;
      old += (place - old) * moved;
    }
    alpha *= 1 - (1 - PAST_LIGHT) * old;
    if (alpha <= 0.004) continue;
    out.push({
      seq: item.seq, node: node, words: words, lines: lines, x: x, y: y + lift, w: m.w, h: h,
      spot: spots[item.spot] * options.height, place: old, alpha: alpha
    });
  }
  return out;
}

// What may be written on one card. At "names" only the kind of news, none of its words.
function cardText(card, node, readable) {
  var all = level(readable) === "all";
  var asks = card.kind === "asks";
  var title = clean(node.name, 80) || clean(String(node.id), 80);
  var kind = asks ? "Asks a question" : card.kind === "works" ? "Working" : "Has news";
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

export { sweep, clean, level, known, shownCards, cardViews, cardArea, measures };
