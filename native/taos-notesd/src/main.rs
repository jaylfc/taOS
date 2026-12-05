// SPDX-License-Identifier: AGPL-3.0-or-later
use clap::Parser;
use taos_notesd::cli::Cli;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let cli = Cli::parse();
    cli.run().await?;
    Ok(())
}
