// SPDX-License-Identifier: AGPL-3.0-or-later
use std::collections::HashMap;
use std::path::Path;

use chrono::{DateTime, Utc};
use pulldown_cmark::{Event, Parser, Tag, TagEnd};
use serde::{Deserialize, Serialize};
use yaml_rust2::{Yaml, YamlLoader};

use crate::error::{Error, Result};

/// Parsed note with front matter and content
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Note {
    pub path: std::path::PathBuf,
    pub front_matter: FrontMatter,
    pub content: String,
    pub headings: Vec<Heading>,
    pub links: Vec<Link>,
    pub tags: Vec<String>,
    pub tasks: Vec<Task>,
}

/// Front matter with known fields and unknown keys preserved byte-for-byte
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct FrontMatter {
    pub title: Option<String>,
    pub aliases: Vec<String>,
    pub tags: Vec<String>,
    pub created: Option<DateTime<Utc>>,
    pub id: Option<String>,
    /// Unknown keys preserved exactly as they appeared in the source
    #[serde(skip_serializing_if = "HashMap::is_empty")]
    pub unknown: HashMap<String, serde_json::Value>,
    /// Raw front matter text for byte-for-byte preservation
    #[serde(skip)]
    pub raw: Option<String>,
}

/// Heading in the note
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Heading {
    pub level: u32,
    pub text: String,
    pub start_offset: usize,
    pub end_offset: usize,
}

/// Link in the note (wiki-style or markdown)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Link {
    pub target: String,
    pub display: Option<String>,
    pub is_embed: bool,
    pub start_offset: usize,
    pub end_offset: usize,
}

/// Task (checkbox) in the note
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Task {
    pub text: String,
    pub done: bool,
    pub due: Option<DateTime<Utc>>,
    pub line_number: usize,
    pub start_offset: usize,
    pub end_offset: usize,
}

/// Parse a note from markdown content
pub fn parse_note(content: &str, path: &Path) -> Result<Note> {
    let (front_matter, content_start) = extract_front_matter(content)?;
    let (headings, links, tags, tasks) = parse_markdown_structure(&content[content_start..], content_start)?;

    // Combine front matter tags with inline tags
    let mut all_tags = front_matter.tags.clone();
    for tag in tags {
        if !all_tags.contains(&tag) {
            all_tags.push(tag);
        }
    }

    Ok(Note {
        path: path.to_path_buf(),
        front_matter,
        content: content.to_string(),
        headings,
        links,
        tags: all_tags,
        tasks,
    })
}

/// Extract front matter from content, returning (FrontMatter, content_start_offset)
fn extract_front_matter(content: &str) -> Result<(FrontMatter, usize)> {
    let trimmed = content.trim_start();

    if !trimmed.starts_with("---") {
        return Ok((FrontMatter::default(), 0));
    }

    // Find the closing ---
    let lines: Vec<&str> = trimmed.lines().collect();
    if lines.len() < 2 {
        return Ok((FrontMatter::default(), 0));
    }

    let mut end_idx = None;
    for (i, line) in lines.iter().enumerate().skip(1) {
        if line.trim() == "---" {
            end_idx = Some(i);
            break;
        }
    }

    let end_idx = match end_idx {
        Some(idx) => idx,
        None => return Ok((FrontMatter::default(), 0)),
    };

    // Extract front matter content (between the --- lines)
    let fm_lines = &lines[1..end_idx];
    let fm_content = fm_lines.join("\n");

    // Calculate byte offset of content after front matter
    let fm_text = &trimmed[..trimmed.lines().take(end_idx + 1).map(|l| l.len() + 1).sum::<usize>()];
    let content_start = content.len() - trimmed.len() + fm_text.len();

    // Parse YAML preserving unknown keys
    let mut front_matter = FrontMatter {
        raw: Some(fm_content.clone()),
        ..Default::default()
    };

    if !fm_content.trim().is_empty() {
        let docs = YamlLoader::load_from_str(&fm_content)?;
        if let Some(doc) = docs.first() {
            parse_front_matter_yaml(doc, &mut front_matter)?;
        }
    }

    Ok((front_matter, content_start))
}

/// Parse YAML into FrontMatter, preserving unknown keys
fn parse_front_matter_yaml(yaml: &Yaml, fm: &mut FrontMatter) -> Result<()> {
    if let Yaml::Hash(map) = yaml {
        for (key, value) in map {
            let key_str = key.as_str().unwrap_or("").to_string();
            match key_str.as_str() {
                "title" => fm.title = value.as_str().map(|s| s.to_string()),
                "aliases" => {
                    if let Yaml::Array(arr) = value {
                        fm.aliases = arr.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect();
                    } else if let Some(s) = value.as_str() {
                        fm.aliases = vec![s.to_string()];
                    }
                }
                "tags" => {
                    if let Yaml::Array(arr) = value {
                        fm.tags = arr.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect();
                    } else if let Some(s) = value.as_str() {
                        fm.tags = vec![s.to_string()];
                    }
                }
                "created" => {
                    if let Some(s) = value.as_str() {
                        fm.created = DateTime::parse_from_rfc3339(s).ok().map(|dt| dt.with_timezone(&Utc));
                    }
                }
                "id" => fm.id = value.as_str().map(|s| s.to_string()),
                _ => {
                    // Preserve unknown keys as JSON values
                    fm.unknown.insert(key_str, yaml_to_json(value)?);
                }
            }
        }
    }
    Ok(())
}

/// Convert yaml_rust2::Yaml to serde_json::Value
fn yaml_to_json(yaml: &Yaml) -> Result<serde_json::Value> {
    Ok(match yaml {
        Yaml::Real(s) | Yaml::String(s) => serde_json::Value::String(s.clone()),
        Yaml::Integer(i) => serde_json::Value::Number((*i).into()),
        Yaml::Boolean(b) => serde_json::Value::Bool(*b),
        Yaml::Array(arr) => {
            let mut vec = Vec::new();
            for v in arr {
                vec.push(yaml_to_json(v)?);
            }
            serde_json::Value::Array(vec)
        }
        Yaml::Hash(map) => {
            let mut obj = serde_json::Map::new();
            for (k, v) in map {
                if let Some(key) = k.as_str() {
                    obj.insert(key.to_string(), yaml_to_json(v)?);
                }
            }
            serde_json::Value::Object(obj)
        }
        Yaml::Null => serde_json::Value::Null,
        Yaml::BadValue => serde_json::Value::Null,
        _ => serde_json::Value::Null,
    })
}

/// Parse markdown structure (headings, links, tags, tasks)
fn parse_markdown_structure(content: &str, base_offset: usize) -> Result<(Vec<Heading>, Vec<Link>, Vec<String>, Vec<Task>)> {
    let parser = Parser::new(content);
    let mut headings = Vec::new();
    let mut links = Vec::new();
    let mut tags = Vec::new();
    let mut tasks = Vec::new();
    let mut current_heading: Option<(u32, String, usize)> = None;
    let mut in_list_item = false;
    let mut list_item_text = String::new();
    let mut char_offset = 0;

    // Track line starts for line number calculation
    let mut line_starts = vec![0];
    for (i, c) in content.char_indices() {
        if c == '\n' {
            line_starts.push(i + 1);
        }
    }

    for event in parser {
        match event {
            Event::Start(Tag::Heading { level, .. }) => {
                current_heading = Some((level as u32, String::new(), char_offset));
            }
            Event::Start(Tag::Item) => {
                in_list_item = true;
                list_item_text.clear();
            }
            Event::End(TagEnd::Item) => {
                // Check if this list item is a task
                let text_str = list_item_text.clone();
                if text_str.starts_with("[ ]") || text_str.starts_with("[x]") || text_str.starts_with("[X]") {
                    let done = text_str.chars().nth(1) == Some('x') || text_str.chars().nth(1) == Some('X');
                    let task_text = text_str[3..].trim_start().to_string();

                    let due = extract_due_date(&task_text);

                    let line_idx = line_starts.binary_search(&(char_offset + base_offset)).unwrap_or_else(|x| x.saturating_sub(1));
                    let line_num = line_idx + 1;

                    tasks.push(Task {
                        text: task_text,
                        done,
                        due,
                        line_number: line_num,
                        start_offset: char_offset + base_offset,
                        end_offset: char_offset + base_offset + text_str.len(),
                    });
                }
                in_list_item = false;
            }
            Event::Text(text) => {
                let text_str = text.to_string();

                // Check for tags in text
                for tag_match in text_str.split_whitespace() {
                    if tag_match.starts_with('#') && tag_match.len() > 1 {
                        let tag = tag_match[1..].trim_end_matches(|c: char| !c.is_alphanumeric() && c != '/' && c != '-' && c != '_').to_string();
                        if !tags.contains(&tag) {
                            tags.push(tag);
                        }
                    }
                }

                if in_list_item {
                    list_item_text.push_str(&text_str);
                }

                if let Some((_, ref mut heading_text, _)) = current_heading {
                    heading_text.push_str(&text_str);
                }
                char_offset += text_str.len();
            }
            Event::End(TagEnd::Heading(_level)) => {
                if let Some((heading_level, heading_text, start_offset)) = current_heading.take() {
                    headings.push(Heading {
                        level: heading_level,
                        text: heading_text.clone(),
                        start_offset: start_offset + base_offset,
                        end_offset: char_offset + base_offset,
                    });
                }
            }
            Event::Start(Tag::Link { dest_url, .. }) => {
                links.push(Link {
                    target: dest_url.to_string(),
                    display: None,
                    is_embed: false,
                    start_offset: char_offset + base_offset,
                    end_offset: char_offset + base_offset,
                });
            }
            Event::Start(Tag::Image { dest_url, .. }) => {
                links.push(Link {
                    target: dest_url.to_string(),
                    display: None,
                    is_embed: true,
                    start_offset: char_offset + base_offset,
                    end_offset: char_offset + base_offset,
                });
            }
            _ => {}
        }
    }

    // Also parse wiki-style links [[...]]
    parse_wiki_links(content, base_offset, &mut links);

    Ok((headings, links, tags, tasks))
}

/// Parse wiki-style links [[target]] or [[target|display]]
fn parse_wiki_links(content: &str, base_offset: usize, links: &mut Vec<Link>) {
    let mut pos = 0;
    while let Some(start) = content[pos..].find("[[") {
        let abs_start = pos + start;
        if let Some(end) = content[abs_start + 2..].find("]]") {
            let abs_end = abs_start + 2 + end + 2;
            let link_content = &content[abs_start + 2..abs_start + 2 + end];

            let (target, display) = if let Some(pipe_pos) = link_content.find('|') {
                (&link_content[..pipe_pos], Some(link_content[pipe_pos + 1..].to_string()))
            } else {
                (link_content, None)
            };

            links.push(Link {
                target: target.to_string(),
                display,
                is_embed: false,
                start_offset: abs_start + base_offset,
                end_offset: abs_end + base_offset,
            });

            pos = abs_end;
        } else {
            break;
        }
    }
}

/// Extract due date from task text (format: due:YYYY-MM-DD)
fn extract_due_date(text: &str) -> Option<DateTime<Utc>> {
    if let Some(due_pos) = text.rfind("due:") {
        let date_str = &text[due_pos + 4..].split_whitespace().next().unwrap_or("");
        if let Ok(date) = chrono::NaiveDate::parse_from_str(date_str, "%Y-%m-%d") {
            return Some(date.and_hms_opt(23, 59, 59)?.and_utc());
        }
    }
    None
}

/// Reconstruct front matter YAML from FrontMatter struct, preserving unknown keys byte-for-byte
pub fn reconstruct_front_matter(fm: &FrontMatter) -> String {
    if let Some(raw) = &fm.raw {
        // If we have the raw front matter, return it as-is for byte-for-byte preservation
        return format!("---\n{}\n---", raw.trim());
    }

    // Otherwise reconstruct from structured fields
    let mut lines = Vec::new();

    if let Some(title) = &fm.title {
        lines.push(format!("title: {}", escape_yaml_string(title)));
    }
    if !fm.aliases.is_empty() {
        lines.push("aliases:".to_string());
        for alias in &fm.aliases {
            lines.push(format!("  - {}", escape_yaml_string(alias)));
        }
    }
    if !fm.tags.is_empty() {
        lines.push("tags:".to_string());
        for tag in &fm.tags {
            lines.push(format!("  - {}", escape_yaml_string(tag)));
        }
    }
    if let Some(created) = &fm.created {
        lines.push(format!("created: {}", created.to_rfc3339()));
    }
    if let Some(id) = &fm.id {
        lines.push(format!("id: {}", escape_yaml_string(id)));
    }
    // Unknown keys would need the original YAML to preserve byte-for-byte
    // Since we don't have that without raw, we serialize as JSON
    for (key, value) in &fm.unknown {
        lines.push(format!("{}: {}", key, value));
    }

    if lines.is_empty() {
        String::new()
    } else {
        format!("---\n{}\n---", lines.join("\n"))
    }
}

/// Escape a string for YAML output
fn escape_yaml_string(s: &str) -> String {
    if s.contains(|c: char| c == ':' || c == '#' || c == '"' || c == '\'' || c == '[' || c == ']' || c == '{' || c == '}') {
        format!("\"{}\"", s.replace('"', "\\\""))
    } else {
        s.to_string()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    #[test]
    fn test_parse_simple_note() {
        let content = "# Hello\n\nThis is a note.";
        let note = parse_note(content, &PathBuf::from("test.md")).unwrap();
        assert_eq!(note.headings.len(), 1);
        assert_eq!(note.headings[0].text, "Hello");
    }

    #[test]
    fn test_front_matter_unknown_keys_preserved() {
        let content = "---\ntitle: Test\nunknown_key: value\ncustom_field: 123\n---\n\nBody";
        let note = parse_note(content, &PathBuf::from("test.md")).unwrap();
        assert_eq!(note.front_matter.title, Some("Test".to_string()));
        assert!(note.front_matter.unknown.contains_key("unknown_key"));
        assert!(note.front_matter.unknown.contains_key("custom_field"));
    }

    #[test]
    fn test_front_matter_byte_for_byte_preservation() {
        let content = "---\ntitle: Test\nspaced_key: value\n---\n\nBody";
        let note = parse_note(content, &PathBuf::from("test.md")).unwrap();
        // The raw front matter should be preserved
        assert!(note.front_matter.raw.is_some());
        let raw = note.front_matter.raw.unwrap();
        assert!(raw.contains("spaced_key"));
    }

    #[test]
    fn test_wiki_links() {
        let content = "See [[Other Note]] and [[Target|Display]]";
        let note = parse_note(content, &PathBuf::from("test.md")).unwrap();
        assert_eq!(note.links.len(), 2);
        assert_eq!(note.links[0].target, "Other Note");
        assert_eq!(note.links[1].target, "Target");
        assert_eq!(note.links[1].display, Some("Display".to_string()));
    }

    #[test]
    fn test_tasks() {
        let content = "- [ ] Task one\n- [x] Task two due:2026-12-10";
        let note = parse_note(content, &PathBuf::from("test.md")).unwrap();
        assert_eq!(note.tasks.len(), 2);
        assert!(!note.tasks[0].done);
        assert!(note.tasks[1].done);
        assert!(note.tasks[1].due.is_some());
    }

    #[test]
    fn test_tags() {
        let content = "---\ntags: [work, project]\n---\n\n# Meeting\n\nDiscuss #project/alpha and #beta";
        let note = parse_note(content, &PathBuf::from("test.md")).unwrap();
        assert!(note.tags.contains(&"work".to_string()));
        assert!(note.tags.contains(&"project".to_string()));
        assert!(note.tags.contains(&"project/alpha".to_string()));
        assert!(note.tags.contains(&"beta".to_string()));
    }
}
