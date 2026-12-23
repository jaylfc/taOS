// SPDX-License-Identifier: AGPL-3.0-or-later
//! Tests run on parallel threads of one process, and two can read the same
//! clock value. Sharing a directory means two engines writing one log.
mod common;
use common::TmpDir;

#[test]
fn two_directories_made_at_the_same_clock_reading_are_distinct() {
    let a = TmpDir::at("same", 7);
    let b = TmpDir::at("same", 7);
    assert_ne!(a.path(), b.path());
}
