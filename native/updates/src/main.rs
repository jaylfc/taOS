use std::path::PathBuf;
use std::sync::Arc;
use clap::{Parser, Subcommand};
use tracing_subscriber::{EnvFilter, fmt};

use taos_updates::{Cache, Journal, FakeProvider, SocketApi, Config, Error, Result};
use taos_updates::model::{Group, HistoryRequest, ItemId, ListRequest, MachineId, Request, ShowRequest};
use tokio::net::UnixStream;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};

#[derive(Parser)]
#[command(name = "taos-update", version, about = "taOS Updates CLI")]
struct Cli {
    #[arg(long, global = true)]
    json: bool,

    #[arg(long, global = true)]
    cache: Option<PathBuf>,

    #[arg(long, global = true)]
    journal: Option<PathBuf>,

    #[arg(long, global = true)]
    socket: Option<PathBuf>,

    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    List {
        #[arg(long)]
        group: Option<Group>,

        #[arg(long)]
        machine: Option<String>,

        #[arg(long)]
        all_machines: bool,

        #[arg(long)]
        needs_me: bool,
    },
    Status,
    Show {
        item: String,
    },
    History {
        #[arg(long)]
        item: Option<String>,

        #[arg(long)]
        since: Option<String>,

        #[arg(long)]
        limit: Option<usize>,
    },
    Serve,
}

#[tokio::main]
async fn main() -> Result<()> {
    let cli = Cli::parse();
    
    let filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info"));
    fmt().with_env_filter(filter).init();

    let config = Config::from_env();
    let cache_path = cli.cache.unwrap_or(config.cache_dir);
    let journal_path = cli.journal.unwrap_or(config.journal_dir);
    let socket_path = cli.socket.unwrap_or(config.socket_path);

    let cache = Cache::new(&cache_path).await?;
    let journal = Journal::new(&journal_path).await?;

    match cli.command {
        Commands::Serve => {
            let provider = Arc::new(FakeProvider::new());
            let api = SocketApi::new(cache, journal, provider, socket_path);
            api.serve().await?;
        }
        Commands::List { group, machine, all_machines, needs_me } => {
            let response = send_request(&socket_path, Request::List(ListRequest {
                group,
                machine: machine.map(MachineId),
                all_machines,
                needs_me,
            })).await?;
            print_response(response, cli.json).await?;
        }
        Commands::Status => {
            let response = send_request(&socket_path, Request::Status).await?;
            print_response(response, cli.json).await?;
        }
        Commands::Show { item } => {
            let response = send_request(&socket_path, Request::Show(ShowRequest {
                item_id: ItemId(item),
            })).await?;
            print_response(response, cli.json).await?;
        }
        Commands::History { item, since, limit } => {
            let since_dt = since.and_then(|s| chrono::DateTime::parse_from_rfc3339(&s).ok().map(|dt| dt.with_timezone(&chrono::Utc)));
            let response = send_request(&socket_path, Request::History(HistoryRequest {
                item_id: item.map(ItemId),
                since: since_dt,
                limit,
            })).await?;
            print_response(response, cli.json).await?;
        }
    }

    Ok(())
}

async fn send_request(socket_path: &PathBuf, request: Request) -> Result<taos_updates::model::Response> {
    let mut stream = UnixStream::connect(socket_path).await
        .map_err(|e| Error::Socket(format!("Failed to connect to socket: {}", e)))?;
    
    let request_json = serde_json::to_string(&request)?;
    stream.write_all(request_json.as_bytes()).await?;
    stream.write_all(b"\n").await?;
    stream.flush().await?;

    let mut reader = BufReader::new(stream);
    let mut line = String::new();
    reader.read_line(&mut line).await?;
    
    let response: taos_updates::model::Response = serde_json::from_str(line.trim())?;
    Ok(response)
}

async fn print_response(response: taos_updates::model::Response, json: bool) -> Result<()> {
    if json {
        let value = match response {
            taos_updates::model::Response::List(r) => serde_json::to_value(r)?,
            taos_updates::model::Response::Status(r) => serde_json::to_value(r)?,
            taos_updates::model::Response::Show(r) => serde_json::to_value(r)?,
            taos_updates::model::Response::History(r) => serde_json::to_value(r)?,
            taos_updates::model::Response::Error { message } => serde_json::json!({"error": message}),
        };
        println!("{}", serde_json::to_string_pretty(&value)?);
    } else {
        match response {
            taos_updates::model::Response::List(r) => {
                for item in r.items {
                    println!("{} ({:?}) - {}", item.id.0, item.kind, item.name);
                }
            }
            taos_updates::model::Response::Status(r) => {
                println!("Total: {}", r.status.total);
                println!("Up to date: {}", r.status.up_to_date);
                println!("Needs update: {}", r.status.needs_update);
                println!("Unknown: {}", r.status.unknown);
            }
            taos_updates::model::Response::Show(r) => {
                println!("{}", serde_json::to_string_pretty(&r.item)?);
            }
            taos_updates::model::Response::History(r) => {
                for entry in r.entries {
                    println!("{} [{:?}] {} - {}", entry.timestamp, entry.action, entry.item_id.0, entry.details);
                }
            }
            taos_updates::model::Response::Error { message } => {
                eprintln!("Error: {}", message);
                std::process::exit(1);
            }
        }
    }
    Ok(())
}