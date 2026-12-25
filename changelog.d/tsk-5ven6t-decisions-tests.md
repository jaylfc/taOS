### Added
- Tests 1-14 for the Decisions look page: one_question_at_a_time, a_half_typed_answer_survives_looking_at_another, the_count_has_requests_in_it, a_row_opens_its_question_with_a_click_and_with_return, the_next_one_after_an_answer, a_reload_keeps_the_choice, a_launch_for_an_item_opens_it, the_clock_shows_answered_and_withdrawn_tab_argument_still_works, searching_by_the_question, back_and_counter_on_a_phone, later_goes_back_and_the_question_is_still_there, arrows_reach_the_last_row_with_40_questions, try_again_after_an_error, no_qml_warnings_on_the_page
- Fault 15 fix: a_phone_starts_with_the_list - removed oweWidePick property and updated ensureSelection() to clear selectedKey when window becomes narrow and userSelected is false
- Fault 16 fix: the_time_in_a_row_is_short - updated shortTime() function to correctly shorten time strings from Format.relativeTime output

### Fixed
- Fault 15: a_phone_starts_with_the_list - removed oweWidePick property from Main.qml and updated ensureSelection() function to check narrow && !userSelected instead of narrow && !oweWidePick, so the list is shown when window narrows without a deliberate choice
- Fault 16: the_time_in_a_row_is_short - updated shortTime() function in Main.qml to use "m ago"/"h ago"/"d ago" patterns matching Logic.js relativeTime output, so time strings like "1m ago" are correctly shortened to "1 min"
