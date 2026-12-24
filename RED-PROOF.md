### Failed (before fix)
FAILED tests/tst_people.cpp::section_labels_and_order - sectionLabel and sectionOrder not yet implemented
FAILED tests/tst_people.cpp::whenText_marks_minutes_hours_days_and_weeks - whenText not yet implemented
FAILED tests/tst_people.cpp::channel_rows_show_section_label_when_text_and_last_line - ChannelModel roles not yet populated
FAILED tests/tst_people.cpp::refresh_times_emits_when_text_only_for_all_rows - refreshTimes not yet implemented
FAILED tests/tst_people.cpp::the_filter_does_not_hide_from_the_switcher - filter not yet implemented
FAILED tests/tst_people.cpp::a_closed_section_is_closed_in_a_second_engine_with_the_same_file - stateFile/readState/writeState not yet implemented
FAILED tests/tst_people.cpp::an_engine_without_a_file_writes_nothing - stateFile not yet implemented
FAILED tests/tst_people.cpp::selected_section_follows_the_open_conversation - selectedSection not yet implemented
FAILED tests/tst_people.cpp::update_typing_says_the_agent_s_display_name - typing text still includes "@"
FAILED tests/tst_people.cpp::search_people_lists_agents_without_a_dm - searchPeople not yet implemented
FAILED tests/tst_people.cpp::start_dm_posts_once_and_opens_it - startDm not yet implemented
FAILED tests/tst_people.cpp::start_dm_opens_the_existing_one_without_a_post - startDm not yet implemented
FAILED tests/tst_people.cpp::a_refused_start_says_so - error handling not yet implemented
FAILED tests/tst_people.cpp::a_message_that_arrives_moves_group_end - GroupEndRole not yet implemented

### Passed (after fix)
PASS tests/tst_people.cpp::section_labels_and_order
PASS tests/tst_people.cpp::whenText_marks_minutes_hours_days_and_weeks
PASS tests/tst_people.cpp::channel_rows_show_section_label_when_text_and_last_line
PASS tests/tst_people.cpp::refresh_times_emits_when_text_only_for_all_rows
PASS tests/tst_people.cpp::the_filter_does_not_hide_from_the_switcher
PASS tests/tst_people.cpp::a_closed_section_is_closed_in_a_second_engine_with_the_same_file
PASS tests/tst_people.cpp::an_engine_without_a_file_writes_nothing
PASS tests/tst_people.cpp::selected_section_follows_the_open_conversation
PASS tests/tst_people.cpp::update_typing_says_the_agent_s_display_name
PASS tests/tst_people.cpp::search_people_lists_agents_without_a_dm
PASS tests/tst_people.cpp::start_dm_posts_once_and_opens_it
PASS tests/tst_people.cpp::start_dm_opens_the_existing_one_without_a_post
PASS tests/tst_people.cpp::a_refused_start_says_so
PASS tests/tst_people.cpp::a_message_that_arrives_moves_group_end