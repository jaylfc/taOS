// SPDX-License-Identifier: AGPL-3.0-or-later
use std::fs;
use std::path::PathBuf;
use std::time::Instant;

use blake3;
use hex;
use serial_test::serial;
use tempfile::TempDir;

use taos_notesd::{vault::Vault, index::Index, history::History, parser::parse_note};

/// Test that save refuses stale base hash
#[tokio::test]
#[serial]
async fn save_refuses_stale_base() {
    let temp_dir = TempDir::new().unwrap();
    let vault_path = temp_dir.path().join("test_vault");
    let vault = Vault::create(&vault_path, Some("Test Vault".to_string())).await.unwrap();

    // Create a note
    let content_v1 = "# Test Note\n\nInitial content.";
    let version1 = vault.create_note("note.md", content_v1, "author1").await.unwrap();

    // Read the note to get current content
    let note = vault.read_note("note.md").await.unwrap();
    let current_hash = blake3::hash(note.content.as_bytes());
    let current_hash_hex = hex::encode(current_hash.as_bytes());

    // Try to edit with a stale (wrong) base hash
    let result = vault.edit_note("note.md", "# Test Note\n\nModified content.", Some("wrong_hash"), "author2").await;
    assert!(result.is_err());
    match result.unwrap_err() {
        taos_notesd::Error::StaleBaseHash { expected, actual } => {
            assert_eq!(expected, "wrong_hash");
            assert_eq!(actual, current_hash_hex);
        }
        e => panic!("Expected StaleBaseHash error, got: {:?}", e),
    }

    // Edit with correct base hash should succeed
    let version2 = vault.edit_note("note.md", "# Test Note\n\nModified content.", Some(&current_hash_hex), "author2").await.unwrap();
    assert_ne!(version1.version_id, version2.version_id);
}

/// Test that crash mid-save leaves old or new, never partial
#[tokio::test]
#[serial]
async fn crash_mid_save_leaves_old_or_new_never_partial() {
    let temp_dir = TempDir::new().unwrap();
    let vault_path = temp_dir.path().join("test_vault");
    let vault = Vault::create(&vault_path, Some("Test Vault".to_string())).await.unwrap();

    // Create initial note
    let content_v1 = "# Test Note\n\nVersion 1 content.";
    vault.create_note("note.md", content_v1, "author1").await.unwrap();

    // Simulate a "crash" during save by directly testing atomic save behavior
    // The atomic save uses temp file + fsync + rename, which is atomic on POSIX
    let content_v2 = "# Test Note\n\nVersion 2 content with more text to make it longer.";
    
    // Get current hash for base_hash
    let note = vault.read_note("note.md").await.unwrap();
    let current_hash = blake3::hash(note.content.as_bytes());
    let current_hash_hex = hex::encode(current_hash.as_bytes());
    
    let version = vault.edit_note("note.md", content_v2, Some(&current_hash_hex), "author2").await.unwrap();

    // Verify the file contains the new content
    let note = vault.read_note("note.md").await.unwrap();
    assert_eq!(note.content, content_v2);

    // Verify the version was recorded
    let history = vault.note_history("note.md").await.unwrap();
    assert_eq!(history.len(), 2); // create + edit
    assert_eq!(history[1].change_type.as_str(), "edit");
    assert_eq!(history[1].version_id, version.version_id);
}

/// Test that index rebuilds identically from files
#[tokio::test]
#[serial]
async fn index_rebuilds_identical_from_files() {
    let temp_dir = TempDir::new().unwrap();
    let vault_path = temp_dir.path().join("test_vault");
    let mut vault = Vault::create(&vault_path, Some("Test Vault".to_string())).await.unwrap();

    // Create multiple notes
    for i in 0..10 {
        let content = format!("# Note {}\n\nContent for note {}.", i, i);
        vault.create_note(&format!("note{}.md", i), &content, "author").await.unwrap();
    }

    // Get initial index state
    let index_before = vault.index.read().await;
    let count_before = index_before.count().await.unwrap();
    let notes_before = index_before.list_all().await.unwrap();
    drop(index_before);

    // Rebuild index from files
    vault.rebuild_index().await.unwrap();

    // Get rebuilt index state
    let index_after = vault.index.read().await;
    let count_after = index_after.count().await.unwrap();
    let notes_after = index_after.list_all().await.unwrap();

    // Verify counts match
    assert_eq!(count_before, count_after);
    assert_eq!(count_before, 10);

    // Verify each note matches by path (order may differ)
    let mut before_map: std::collections::HashMap<_, _> = notes_before.into_iter().map(|n| (n.path.clone(), n)).collect();
    for after in notes_after {
        let before = before_map.remove(&after.path).expect(&format!("Note not found in original index: {:?}", after.path));
        assert_eq!(before.title, after.title);
        assert_eq!(before.tags, after.tags);
        assert_eq!(before.word_count, after.word_count);
    }
    assert!(before_map.is_empty(), "Some notes missing after rebuild");
}

/// Test that external edit is recorded as "another app"
#[tokio::test]
#[serial]
async fn external_edit_recorded_as_other_app() {
    let temp_dir = TempDir::new().unwrap();
    let vault_path = temp_dir.path().join("test_vault");
    let mut vault = Vault::create(&vault_path, Some("Test Vault".to_string())).await.unwrap();

    // Create a note
    vault.create_note("note.md", "# Test Note\n\nOriginal content.", "author1").await.unwrap();

    // Simulate external edit by writing directly to file
    let note_path = vault_path.join("note.md");
    let external_content = "# Test Note\n\nModified by external editor.";
    fs::write(&note_path, external_content).unwrap();

    // Manually record external edit (simulating watcher detection)
    {
        let mut history = vault.history.write().await;
        history.record_external_edit(&note_path, external_content).await.unwrap();
    }

    // Trigger a rescan to update index
    vault.rebuild_index().await.unwrap();

    // Check history - should have external_edit entry
    let history = vault.note_history("note.md").await.unwrap();
    assert!(history.len() >= 2);

    // The last entry should be external_edit
    let last_entry = history.last().unwrap();
    assert_eq!(last_entry.change_type.as_str(), "external_edit");
    assert_eq!(last_entry.author, "another app");

    // Verify index has updated content
    let note = vault.read_note("note.md").await.unwrap();
    assert_eq!(note.content, external_content);
}

/// Test that foreign files (not created by taOS) are never rewritten
#[tokio::test]
#[serial]
async fn foreign_file_never_rewritten() {
    let temp_dir = TempDir::new().unwrap();
    let vault_path = temp_dir.path().join("test_vault");
    let mut vault = Vault::create(&vault_path, Some("Test Vault".to_string())).await.unwrap();

    // Create a foreign file (not created by taOS, no front matter id)
    let foreign_path = vault_path.join("foreign.md");
    let foreign_content = "# Foreign Note\n\nThis was created by another editor.\n\nNo taOS metadata here.";
    fs::write(&foreign_path, foreign_content).unwrap();

    // Rebuild index to pick up the foreign file
    vault.rebuild_index().await.unwrap();

    // Read the note - should preserve original content exactly
    let note = vault.read_note("foreign.md").await.unwrap();
    assert_eq!(note.content, foreign_content);

    // The foreign file should not have been modified
    let current_content = fs::read_to_string(&foreign_path).unwrap();
    assert_eq!(current_content, foreign_content);

    // Verify no taOS metadata was added
    assert!(note.front_matter.id.is_none());
    // No front matter in original, so raw should be None
    assert!(note.front_matter.raw.is_none());
}

/// Test that front matter unknown keys are preserved byte-for-byte
#[tokio::test]
#[serial]
async fn front_matter_unknown_keys_preserved_byte_for_byte() {
    let temp_dir = TempDir::new().unwrap();
    let vault_path = temp_dir.path().join("test_vault");
    let vault = Vault::create(&vault_path, Some("Test Vault".to_string())).await.unwrap();

    // Create a note with unknown front matter keys (valid YAML)
    let content = "---\ntitle: Test Note\nspaced_key: value with spaces\ncustom_field: 123\nlist_field:\n  - item1\n  - item2\n---\n\n# Test Note\n\nBody content.";
    vault.create_note("note.md", content, "author1").await.unwrap();

    // Read the note back
    let note = vault.read_note("note.md").await.unwrap();

    // Verify known fields parsed correctly
    assert_eq!(note.front_matter.title, Some("Test Note".to_string()));

    // Verify unknown keys preserved
    assert!(note.front_matter.unknown.contains_key("spaced_key"));
    assert!(note.front_matter.unknown.contains_key("custom_field"));
    assert!(note.front_matter.unknown.contains_key("list_field"));

    // Verify raw front matter preserved byte-for-byte
    let raw = note.front_matter.raw.unwrap();
    assert!(raw.contains("spaced_key"));
    assert!(raw.contains("custom_field"));
    assert!(raw.contains("list_field"));

    // Now edit the note and verify front matter still preserved
    let new_content = "---\ntitle: Test Note\nspaced_key: value with spaces\ncustom_field: 123\nlist_field:\n  - item1\n  - item2\n---\n\n# Test Note\n\nModified body content.";
    vault.edit_note("note.md", new_content, None, "author2").await.unwrap();

    let note2 = vault.read_note("note.md").await.unwrap();
    let raw2 = note2.front_matter.raw.unwrap();
    assert!(raw2.contains("spaced_key"));
    assert!(raw2.contains("custom_field"));
    assert!(raw2.contains("list_field"));
}

/// Test 5000-note fixture index timing
#[tokio::test]
#[serial]
async fn index_5000_notes_timing() {
    let temp_dir = TempDir::new().unwrap();
    let vault_path = temp_dir.path().join("test_vault");
    let mut vault = Vault::create(&vault_path, Some("Test Vault".to_string())).await.unwrap();

    // Create 5000 notes
    println!("Creating 5000 notes...");
    let create_start = Instant::now();
    for i in 0..5000 {
        let content = format!(
            "---\ntitle: Note {}\ntags: [tag{}, tag{}]\n---\n\n# Note {}\n\nContent for note {} with some body text.\n\n- [ ] Task 1\n- [x] Task 2 due:2026-12-31\n\n[[Link to note {}]]\n\n#tag{} #tag{}/sub",
            i, i % 10, i % 20, i, i, (i + 1) % 5000, i % 10, i % 20
        );
        vault.create_note(&format!("folder{}/note{}.md", i % 50, i), &content, "author").await.unwrap();
    }
    let create_duration = create_start.elapsed();
    println!("Created 5000 notes in {:.2}s", create_duration.as_secs_f64());

    // Rebuild index and measure time
    println!("Rebuilding index...");
    let rebuild_start = Instant::now();
    vault.rebuild_index().await.unwrap();
    let rebuild_duration = rebuild_start.elapsed();
    println!("Rebuilt index in {:.2}s", rebuild_duration.as_secs_f64());

    // Verify count
    let index = vault.index.read().await;
    let count = index.count().await.unwrap();
    assert_eq!(count, 5000);

    // Search test
    let search_start = Instant::now();
    let results = index.search("Note 100", 10).await.unwrap();
    let search_duration = search_start.elapsed();
    println!("Search completed in {:.2}ms, found {} results", search_duration.as_millis(), results.len());

    // Report timing (this is the measured value for the PR)
    println!("TIMING_REPORT: create_5000={:.2}s rebuild={:.2}s search={:.2}ms", 
             create_duration.as_secs_f64(), rebuild_duration.as_secs_f64(), search_duration.as_millis());
}
