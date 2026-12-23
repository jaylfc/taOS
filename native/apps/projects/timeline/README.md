# Projects: Timeline tab

The Timeline tab shows the project's cards over time: when each card was made, when it was taken and
when it was finished. It is the past only. Cards carry no planned or due dates (`created_at`,
`claimed_at`, `closed_at` exist; there is nothing to plan against), so the timeline cannot show what
is coming: it shows what happened.

## What it shows

- A bar from the card's claim to its close. Open work runs to now. A card that was never claimed has
  no bar: it shows its marks only, and says so, rather than inventing a start.
- Marks for created, claimed and closed, in the same column as the bar.
- Rows newest activity first, with the title, the person, and from to in words.
- Ranges: This week, This month, This quarter and Today. The arrows move the range. On a phone the
  same rows are a plain list, one column, with no sideways scroll. Tapping a row opens the card on
  the board; on a phone a detail page opens with Back.

## Routes

    GET /api/projects/{project_id}/tasks?updated_since=<seconds>&before=<seconds>&limit=<n>

`updated_since` is the start of the range in seconds since the epoch; `before` is the end of the page
(omit it for the first page, then send the newest row's `updated_at` to go back); `limit` is at most
500, the card asks for 100 at a time and stops at 20 pages (2000 cards), and when that cap is reached
the page says so in words ("More cards may be in this range. Showing the first 20 pages."). The route
needs a person's session; it is open to any member of the project. The card asks only with
`updated_since` or `before`, so it never pulls the whole board.

## Keys

- Tab reaches every control, the range buttons, the retry button and the rows.
- Up/Down or Left/Right move between rows (Left/Right also move the range at the page level).
- Enter opens the row (the card on the board, or the detail page on a phone).
- Esc closes the detail page and goes back to the list.

## Parity with the web

| Web feature | Native state | Note |
|---|---|---|
| Timeline button on the board (disabled on the web) | Timeline tab, ready, on desktop and phone | Beyond parity: the web has no timeline |
| Cards over time | The past only, from the task timestamps | The web has no such screen |
| Ranges, paging, keyboard, phone list | Done | Web: not present |

## Known limits

- Past only: no planned or due dates exist on a card.
- The route is read with a person's session; an agent token does not get this route (it is not a
  task route). An agent reads the same rows through `GET /api/projects/{id}/tasks` with a scope the
  controller grants, or asks the owner to open the tab.
- The controller's list orders by creation; the card pages back by `updated_at` and stops when a page
  is short or the cap is reached, so a card whose timestamps are older than its update can sit on a
  page behind its own update.

## Building and testing

    cmake -S native/apps -B <build> -G Ninja -DCMAKE_BUILD_TYPE=Release \
          -DTAOS_CARGO_OFFLINE=ON -DCMAKE_PREFIX_PATH="$QT_PREFIX"
    cmake --build <build> --target taos-projects tst_projects_timeline
    QT_QPA_PLATFORM=offscreen ctest --test-dir <build> --output-on-failure -j1 -R '^apps_tst_projects_timeline'

Screenshots: `native/apps/projects/tests/shots.sh "$B" <out> tab timeline` (desktop and phone, dark and light).
