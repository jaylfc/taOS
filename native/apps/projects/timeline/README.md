# Projects: Timeline tab

The Timeline tab shows the project's cards over time: when each card was made, when it was taken and
when it was finished. It is the past only. Cards carry no planned or due dates (`created_at`,
`claimed_at`, `closed_at` exist; there is nothing to plan against), so the timeline cannot show what
is coming: it shows what happened.

## What it shows

- A bar from the card's claim to its close. Open work runs to now. A card that was never claimed has
  no bar: it shows its marks only, and says so, rather than inventing a start.
- Marks for created, claimed and closed, in the same column as the bar.
- Rows are grouped by the person who holds the card, cards nobody holds last, newest activity first in
  each group. Pressing the head of a group closes it, and opens it again.
- Each row has the title, the person, and from and to in words.
- Ranges: Today (by the hour), This week, This month, This quarter. The arrows move the range, never
  past the current one; pressing a range again comes back to now. An earlier range shows only the cards of that range. On a phone the
  same rows are a plain list, one column, with no sideways scroll. Tapping a row opens the card on
  the board; on a phone a detail page opens with Back.

## Routes

    GET /api/projects/{project_id}/tasks?updated_since=<seconds>

`updated_since` is the start of the range in seconds since the epoch. The page sends one request per
range, with no `limit` and no `before`: `before` is a card id, and a limit without it gives the oldest
cards, so paging back with it would never reach the newer ones. If the answer holds more than 2000
cards, the page keeps the 2000 with the newest activity and says so in words ("This range has more
than 2000 cards. Showing the 2000 with the newest activity."). The route needs a person's session; it
is open to any member of the project.

## Keys

- Tab reaches every control, the range buttons, the retry button and the rows.
- Up/Down move between rows, skip closed groups and keep the row in view.
- Left/Right move the range.
- Enter opens the row (the card on the board, or the detail page on a phone).
- Esc closes the detail page and goes back to the list.

## Parity with the web

| Web feature | Native state | Note |
|---|---|---|
| Timeline button on the board (disabled on the web) | Timeline tab, ready, on desktop and phone | Beyond parity: the web has no timeline |
| Cards over time | The past only, from the task timestamps | The web has no such screen |
| Ranges, keyboard, phone list | Done | Web: not present |

## Known limits

- Past only: no planned or due dates exist on a card.
- The tab runs with a person's session. An agent reads the same rows through the same route with its own
  token when it holds the right to the project's tasks (`project_tasks`); without it the route refuses.
- The range is read in one request. Above 2000 cards only the 2000 with the newest activity are shown.

## Building and testing

    cmake -S native/apps -B <build> -G Ninja -DCMAKE_BUILD_TYPE=Release \
          -DTAOS_CARGO_OFFLINE=ON -DCMAKE_PREFIX_PATH="$QT_PREFIX"
    cmake --build <build> --target taos-projects tst_projects_timeline
    QT_QPA_PLATFORM=offscreen ctest --test-dir <build> --output-on-failure -j1 -R '^apps_tst_projects_timeline'

Screenshots: `native/apps/projects/tests/shots.sh "$B" <out> tab timeline` (desktop and phone, dark and light).
