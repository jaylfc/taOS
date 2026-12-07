use std::path::PathBuf;
use std::sync::Arc;
use tokio::net::{UnixListener, UnixStream};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tracing::{info, error, debug};

use crate::{Error, Result};
use crate::model::{Group, HistoryRequest, HistoryResponse, ItemId, ListRequest, ListResponse, MachineId, Request, Response, ShowRequest, ShowResponse, StatusResponse};
use crate::provider::Provider;
use crate::cache::Cache;
use crate::journal::Journal;

pub struct SocketApi {
    cache: Arc<Cache>,
    journal: Arc<Journal>,
    provider: Arc<dyn Provider>,
    socket_path: PathBuf,
}

impl SocketApi {
    pub fn new(cache: Cache, journal: Journal, provider: Arc<dyn Provider>, socket_path: PathBuf) -> Self {
        Self {
            cache: Arc::new(cache),
            journal: Arc::new(journal),
            provider,
            socket_path,
        }
    }

    pub async fn serve(&self) -> Result<()> {
        if self.socket_path.exists() {
            tokio::fs::remove_file(&self.socket_path).await?;
        }

        let listener = UnixListener::bind(&self.socket_path)?;
        set_permissions_0600(&self.socket_path).await?;

        info!("Socket API listening on {:?}", self.socket_path);

        loop {
            match listener.accept().await {
                Ok((stream, _)) => {
                    let cache = self.cache.clone();
                    let journal = self.journal.clone();
                    let provider = self.provider.clone();
                    
                    tokio::spawn(async move {
                        if let Err(e) = handle_connection(stream, cache, journal, provider).await {
                            error!("Connection error: {}", e);
                        }
                    });
                }
                Err(e) => {
                    error!("Accept error: {}", e);
                }
            }
        }
    }
}

async fn set_permissions_0600(path: &PathBuf) -> Result<()> {
    use std::os::unix::fs::PermissionsExt;
    
    let mut perms = tokio::fs::metadata(path).await?.permissions();
    perms.set_mode(0o600);
    tokio::fs::set_permissions(path, perms).await?;
    Ok(())
}

async fn handle_connection(
    mut stream: UnixStream,
    cache: Arc<Cache>,
    journal: Arc<Journal>,
    _provider: Arc<dyn Provider>,
) -> Result<()> {
    let (rd, mut wr) = stream.split();
    let mut reader = BufReader::new(rd);
    let mut line = String::new();

    while reader.read_line(&mut line).await? > 0 {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            line.clear();
            continue;
        }

        debug!("Received: {}", trimmed);

        let request: Request = match serde_json::from_str(trimmed) {
            Ok(req) => req,
            Err(e) => {
                let response = Response::Error { message: format!("Invalid request: {}", e) };
                send_response(&mut wr, &response).await?;
                line.clear();
                continue;
            }
        };

        let response = match request {
            Request::List(params) => {
                let group = params.group;
                let machine = if params.all_machines { None } else { params.machine };
                let items = cache.list(group, machine, params.all_machines, params.needs_me).await?;
                Response::List(ListResponse { items })
            }
            Request::Status => {
                let status = cache.status().await?;
                Response::Status(StatusResponse { status })
            }
            Request::Show(params) => {
                let item = cache.get(&params.item_id.0).await?
                    .ok_or_else(|| Error::NotFound(params.item_id.0))?;
                Response::Show(ShowResponse { item })
            }
            Request::History(params) => {
                let entries = journal.get_history(
                    params.item_id.as_ref().map(|id| id.0.as_str()),
                    params.since,
                ).await?;
                let entries = if let Some(limit) = params.limit {
                    entries.into_iter().rev().take(limit).rev().collect()
                } else {
                    entries
                };
                Response::History(HistoryResponse { entries })
            }
        };

        send_response(&mut wr, &response).await?;
        line.clear();
    }

    Ok(())
}

async fn send_response(wr: &mut tokio::net::unix::WriteHalf<'_>, response: &Response) -> Result<()> {
    let json = serde_json::to_string(response)?;
    wr.write_all(json.as_bytes()).await?;
    wr.write_all(b"\n").await?;
    wr.flush().await?;
    Ok(())
}

pub async fn connect_socket(socket_path: &PathBuf) -> Result<UnixStream> {
    Ok(UnixStream::connect(socket_path).await?)
}