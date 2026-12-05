// SPDX-License-Identifier: AGPL-3.0-or-later
use std::path::PathBuf;

use clap::{Parser, Subcommand};
use serde::{Deserialize, Serialize};
use tokio::fs;
use tokio::io::{self, AsyncReadExt};

use crate::error::{Error, Result};
use crate::history::{HistoryEntry, NoteVersion as HistoryNoteVersion};
use crate::vault::Vault;

/// CLI for taos-notesd
#[derive(Parser, Debug)]
#[command(name = "taos-notes", version, about = "taOS Notes CLI")]
pub struct Cli {
    /// Vault path (default: ~/Notes)
    #[arg(short, long, global = true)]
    pub vault: Option<PathBuf>,

    /// Output as JSON
    #[arg(short, long, global = true)]
    pub json: bool,

    #[command(subcommand)]
    pub command: Commands,
}

#[derive(Subcommand, Debug)]
pub enum Commands {
    /// List vaults
    Vaults,
    /// List notes in vault
    Ls {
        /// Folder to list (relative to vault root)
        #[arg(short, long)]
        folder: Option<PathBuf>,
        /// Filter by tag
        #[arg(short, long)]
        tag: Option<String>,
        /// Show notes changed since timestamp (RFC3339)
        #[arg(long)]
        since: Option<String>,
    },
    /// Read a note
    Read {
        /// Note path or title
        note: String,
        /// Heading to read (optional)
        #[arg(short, long)]
        heading: Option<String>,
        /// Version to read (optional)
        #[arg(short, long)]
        version: Option<String>,
    },
    /// Create a new note
    New {
        /// Note path (relative to vault root)
        path: String,
        /// Note content (reads from stdin if not provided)
        #[arg(short, long)]
        content: Option<String>,
        /// Template to use
        #[arg(short, long)]
        template: Option<String>,
        /// Author name
        #[arg(short, long, default_value = "cli")]
        author: String,
    },
    /// Append to a note
    Append {
        /// Note path or "today" for daily note
        note: String,
        /// Text to append (reads from stdin if not provided)
        #[arg(short, long)]
        content: Option<String>,
        /// Heading to append under
        #[arg(short, long)]
        heading: Option<String>,
        /// Author name
        #[arg(short, long, default_value = "cli")]
        author: String,
    },
    /// Edit a note
    Edit {
        /// Note path
        note: String,
        /// New content (reads from stdin if not provided)
        #[arg(short, long)]
        content: Option<String>,
        /// Base version hash for optimistic locking
        #[arg(short, long)]
        base: Option<String>,
        /// Author name
        #[arg(short, long, default_value = "cli")]
        author: String,
    },
    /// Show note history
    Log {
        /// Note path
        note: String,
        /// Limit number of entries
        #[arg(short, long, default_value = "20")]
        limit: usize,
    },
    /// Search notes
    Search {
        /// Search query
        query: String,
        /// Search mode: text or meaning
        #[arg(short, long, default_value = "text")]
        mode: String,
        /// Filter by tag
        #[arg(short, long)]
        tag: Option<String>,
        /// Filter by path
        #[arg(short, long)]
        path: Option<String>,
        /// Filter by author
        #[arg(long)]
        by: Option<String>,
        /// Limit results
        #[arg(short, long, default_value = "20")]
        limit: usize,
    },
    /// Show links for a note
    Links {
        /// Note path
        note: String,
    },
    /// Show tasks
    Tasks {
        /// Show only open tasks
        #[arg(long)]
        open: bool,
        /// Show tasks due before date
        #[arg(long)]
        due: Option<String>,
        /// Filter by tag
        #[arg(short, long)]
        tag: Option<String>,
    },
    /// Move/rename a note
    Mv {
        /// Source path
        from: String,
        /// Destination path
        to: String,
        /// Author name
        #[arg(short, long, default_value = "cli")]
        author: String,
    },
    /// Delete a note (move to trash)
    Rm {
        /// Note path
        note: String,
        /// Author name
        #[arg(short, long, default_value = "cli")]
        author: String,
    },
    /// Revert a change
    Revert {
        /// Version ID to revert to
        version: String,
        /// Author name
        #[arg(short, long, default_value = "cli")]
        author: String,
    },
    /// Request access grant
    Request {
        /// Scope (vault, folder, or note)
        scope: String,
        /// Rights requested
        #[arg(short, long)]
        rights: Vec<String>,
        /// Reason
        #[arg(short, long)]
        reason: String,
    },
    /// Attach a file to a note
    Attach {
        /// Note path
        note: String,
        /// File to attach
        file: PathBuf,
    },
}

impl Cli {
    /// Run the CLI
    pub async fn run(self) -> Result<()> {
        let vault_path = self.vault.as_ref().map(|p| p.clone()).unwrap_or_else(Vault::default_path);
        let vault = Vault::open(&vault_path).await?;
        let json = self.json;

        let command = self.command;
        match command {
            Commands::Vaults => Self::cmd_vaults_static(&vault, json).await,
            Commands::Ls { folder, tag, since } => Self::cmd_ls_static(&vault, json, folder, tag, since).await,
            Commands::Read { note, heading, version } => Self::cmd_read_static(&vault, json, note, heading, version).await,
            Commands::New { path, content, template, author } => Self::cmd_new_static(&vault, json, path, content, template, author).await,
            Commands::Append { note, content, heading, author } => Self::cmd_append_static(&vault, json, note, content, heading, author).await,
            Commands::Edit { note, content, base, author } => Self::cmd_edit_static(&vault, json, note, content, base, author).await,
            Commands::Log { note, limit } => Self::cmd_log_static(&vault, json, note, limit).await,
            Commands::Search { query, mode, tag, path, by, limit } => Self::cmd_search_static(&vault, json, query, mode, tag, path, by, limit).await,
            Commands::Links { note } => Self::cmd_links_static(&vault, json, note).await,
            Commands::Tasks { open, due, tag } => Self::cmd_tasks_static(&vault, json, open, due, tag).await,
            Commands::Mv { from, to, author } => Self::cmd_mv_static(&vault, json, from, to, author).await,
            Commands::Rm { note, author } => Self::cmd_rm_static(&vault, json, note, author).await,
            Commands::Revert { version, author } => Self::cmd_revert_static(&vault, json, version, author).await,
            Commands::Request { scope, rights, reason } => Self::cmd_request_static(&vault, json, scope, rights, reason).await,
            Commands::Attach { note, file } => Self::cmd_attach_static(&vault, json, note, file).await,
        }
    }

    async fn cmd_vaults_static(vault: &Vault, json: bool) -> Result<()> {
        let info = vault.info();
        let output = if json {
            serde_json::to_string_pretty(&info)?
        } else {
            format!("Vault: {} ({})\nPath: {}\nFormat: {}", info.name, info.id, info.root.display(), info.format_version)
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_ls_static(vault: &Vault, json: bool, folder: Option<PathBuf>, tag: Option<String>, since: Option<String>) -> Result<()> {
        let mut notes = vault.list_notes().await?;

        if let Some(folder) = folder {
            notes.retain(|n| n.path.starts_with(&folder));
        }

        if let Some(tag) = tag {
            notes.retain(|n| n.tags.contains(&tag));
        }

        if let Some(since_str) = since {
            if let Ok(since_dt) = chrono::DateTime::parse_from_rfc3339(&since_str) {
                notes.retain(|n| n.updated_at > since_dt.with_timezone(&chrono::Utc));
            }
        }

        let output = if json {
            serde_json::to_string_pretty(&notes)?
        } else {
            notes.iter()
                .map(|n| format!("{}  {}  {}", n.updated_at.format("%Y-%m-%d %H:%M"), n.path.display(), n.title))
                .collect::<Vec<_>>()
                .join("\n")
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_read_static(vault: &Vault, json: bool, note: String, _heading: Option<String>, _version: Option<String>) -> Result<()> {
        let note_obj = vault.read_note(&note).await?;
        let output = if json {
            serde_json::to_string_pretty(&note_obj)?
        } else {
            note_obj.content
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_new_static(vault: &Vault, json: bool, path: String, content: Option<String>, template: Option<String>, author: String) -> Result<()> {
        let content = if let Some(c) = content {
            c
        } else if let Some(template_name) = template {
            let template_path = vault.root.join("Templates").join(format!("{}.md", template_name));
            if template_path.exists() {
                fs::read_to_string(&template_path).await?
            } else {
                return Err(Error::InvalidArgument { reason: format!("Template not found: {}", template_name) });
            }
        } else {
            let mut stdin = io::stdin();
            let mut content = String::new();
            stdin.read_to_string(&mut content).await?;
            content
        };

        let version = vault.create_note(&path, &content, &author).await?;
        let output = if json {
            serde_json::to_string_pretty(&version)?
        } else {
            format!("Created note: {} (version: {})", path, version.version_id)
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_append_static(vault: &Vault, json: bool, note: String, content: Option<String>, _heading: Option<String>, author: String) -> Result<()> {
        let content = if let Some(c) = content {
            c
        } else {
            let mut stdin = io::stdin();
            let mut content = String::new();
            stdin.read_to_string(&mut content).await?;
            content
        };

        let version = vault.append_note(&note, &content, &author).await?;
        let output = if json {
            serde_json::to_string_pretty(&version)?
        } else {
            format!("Appended to note: {} (version: {})", note, version.version_id)
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_edit_static(vault: &Vault, json: bool, note: String, content: Option<String>, base: Option<String>, author: String) -> Result<()> {
        let content = if let Some(c) = content {
            c
        } else {
            let mut stdin = io::stdin();
            let mut content = String::new();
            stdin.read_to_string(&mut content).await?;
            content
        };

        let version = vault.edit_note(&note, &content, base.as_deref(), &author).await?;
        let output = if json {
            serde_json::to_string_pretty(&version)?
        } else {
            format!("Edited note: {} (version: {})", note, version.version_id)
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_log_static(vault: &Vault, json: bool, note: String, limit: usize) -> Result<()> {
        let history = vault.note_history(&note).await?;
        let limited = history.into_iter().rev().take(limit).collect::<Vec<_>>();

        let output = if json {
            serde_json::to_string_pretty(&limited)?
        } else {
            limited.iter()
                .map(|e: &HistoryEntry| format!("{}  {}  {}  {}", e.timestamp.format("%Y-%m-%d %H:%M:%S"), e.author, e.change_type.as_str(), e.version_id))
                .collect::<Vec<_>>()
                .join("\n")
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_search_static(vault: &Vault, json: bool, query: String, _mode: String, tag: Option<String>, path: Option<String>, _by: Option<String>, limit: usize) -> Result<()> {
        let index = vault.index.read().await;
        let mut results = index.search(&query, limit).await?;

        if let Some(tag) = tag {
            results.retain(|r| r.tags.contains(&tag));
        }

        if let Some(path_filter) = path {
            results.retain(|r| r.path.to_string_lossy().contains(&path_filter));
        }

        let output = if json {
            serde_json::to_string_pretty(&results)?
        } else {
            results.iter()
                .map(|r| format!("{}  {}  {}", r.updated_at.format("%Y-%m-%d %H:%M"), r.path.display(), r.snippet))
                .collect::<Vec<_>>()
                .join("\n")
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_links_static(vault: &Vault, json: bool, note: String) -> Result<()> {
        let note_obj = vault.read_note(&note).await?;
        let output = if json {
            serde_json::to_string_pretty(&note_obj.links)?
        } else {
            note_obj.links.iter()
                .map(|l| format!("{} -> {} ({})", note, l.target, if l.is_embed { "embed" } else { "link" }))
                .collect::<Vec<_>>()
                .join("\n")
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_tasks_static(vault: &Vault, json: bool, open_only: bool, _due: Option<String>, tag: Option<String>) -> Result<()> {
        let notes = vault.list_notes().await?;
        let mut all_tasks = Vec::new();

        for note_info in notes {
            if let Some(tag_filter) = &tag {
                if !note_info.tags.contains(tag_filter) {
                    continue;
                }
            }

            let note_obj = vault.read_note(&note_info.path).await?;
            for task in note_obj.tasks {
                if open_only && task.done {
                    continue;
                }
                all_tasks.push((note_info.path.clone(), task));
            }
        }

        let output = if json {
            serde_json::to_string_pretty(&all_tasks)?
        } else {
            all_tasks.iter()
                .map(|(path, task)| format!("{}  {}  [{}] {}", path.display(), if task.done { "x" } else { " " }, task.line_number, task.text))
                .collect::<Vec<_>>()
                .join("\n")
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_mv_static(vault: &Vault, json: bool, from: String, to: String, author: String) -> Result<()> {
        let from_path = vault.root.join(&from);
        let to_path = vault.root.join(&to);

        if !from_path.exists() {
            return Err(Error::NoteNotFound { path: from_path });
        }

        if to_path.exists() {
            return Err(Error::NoteAlreadyExists { path: to_path });
        }

        if let Some(parent) = to_path.parent() {
            fs::create_dir_all(parent).await?;
        }

        let content = fs::read_to_string(&from_path).await?;
        let version = vault.create_note(&to, &content, &author).await?;
        fs::remove_file(&from_path).await?;

        let output = if json {
            serde_json::to_string_pretty(&version)?
        } else {
            format!("Moved {} -> {} (version: {})", from, to, version.version_id)
        };
        println!("{}", output);
        Ok(())
    }

    async fn cmd_rm_static(vault: &Vault, json: bool, note: String, _author: String) -> Result<()> {
        let path = vault.root.join(&note);

        if !path.exists() {
            return Err(Error::NoteNotFound { path });
        }

        fs::remove_file(&path).await?;

        if json {
            println!("{}", serde_json::to_string(&serde_json::json!({ "deleted": note }))?);
        } else {
            println!("Deleted: {}", note);
        }
        Ok(())
    }

    async fn cmd_revert_static(_vault: &Vault, _json: bool, _version: String, _author: String) -> Result<()> {
        Err(Error::InvalidArgument { reason: "Not yet implemented".to_string() })
    }

    async fn cmd_request_static(_vault: &Vault, _json: bool, _scope: String, _rights: Vec<String>, _reason: String) -> Result<()> {
        Err(Error::InvalidArgument { reason: "Not yet implemented".to_string() })
    }

    async fn cmd_attach_static(vault: &Vault, json: bool, _note: String, file: PathBuf) -> Result<()> {
        if !file.exists() {
            return Err(Error::InvalidArgument { reason: format!("File not found: {}", file.display()) });
        }

        let file_name = file.file_name().unwrap().to_string_lossy().to_string();
        let dest = vault.attachments_dir.join(&file_name);

        fs::copy(&file, &dest).await?;

        if json {
            println!("{}", serde_json::to_string(&serde_json::json!({ "attachment": file_name }))?);
        } else {
            println!("Attached: {} -> attachments/{}", file.display(), file_name);
        }
        Ok(())
    }
}

/// JSON output for note version
#[derive(Serialize, Deserialize)]
pub struct VersionOutput {
    pub version_id: String,
    pub content_hash: String,
    pub timestamp: String,
    pub author: String,
}

impl From<HistoryNoteVersion> for VersionOutput {
    fn from(v: HistoryNoteVersion) -> Self {
        Self {
            version_id: v.version_id,
            content_hash: v.content_hash,
            timestamp: v.timestamp.to_rfc3339(),
            author: v.author,
        }
    }
}
