// SPDX-License-Identifier: AGPL-3.0-or-later
//! Argument parsing (hand written, like taos-cast's: the CLI is tiny).

use taos_cast::cli::valid_size;

#[derive(Debug, Clone, PartialEq)]
pub struct StartArgs {
    pub size: String,
    pub fps: u32,
    /// `auto` (this machine's home network address) or one IP.
    pub bind: String,
    pub port: u16,
    pub allow_net: Vec<String>,
    /// The explicit opt-in to NVIDIA and AI-reserved GPUs.
    pub allow_reserved_gpus: bool,
    pub software: bool,
    pub no_audio: bool,
    pub config: Option<String>,
    /// Runs the capture child instead of `wf-recorder` (tests only).
    pub capture_bin: Option<String>,
    /// Blank the physical monitors while streaming (NOT a session lock).
    pub blank: bool,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Cmd {
    Start(StartArgs),
    Supervise(StartArgs),
    Stop,
    Status,
    Restore,
    Pair,
    Devices,
    Revoke(Option<String>),
    Watchdog,
    Help,
}

#[derive(Debug, PartialEq)]
pub struct Cli {
    pub json: bool,
    pub cmd: Cmd,
}

pub const USAGE: &str = "usage: taos-stream [--json] start --size WxH [--fps N] [--bind auto|IP] [--port N] [--allow-net CIDR]...\n                          [--allow-reserved-gpus] [--software] [--no-audio] [--config FILE] [--blank]\n       taos-stream [--json] stop | status | restore | pair | devices | revoke <id>|--all";

pub fn parse(args: &[String]) -> Result<Cli, String> {
    let mut json = false;
    let mut rest: Vec<&str> = vec![];
    for a in args {
        if a == "--json" {
            json = true;
        } else {
            rest.push(a);
        }
    }
    let Some((&sub, flags)) = rest.split_first() else {
        return Ok(Cli {
            json,
            cmd: Cmd::Help,
        });
    };
    let cmd = match sub {
        "start" | "_supervise" => {
            let mut a = StartArgs {
                size: String::new(),
                fps: 30,
                bind: "auto".into(),
                port: 7982,
                allow_net: vec![],
                allow_reserved_gpus: false,
                software: false,
                no_audio: false,
                config: None,
                capture_bin: None,
                blank: false,
            };
            let mut it = flags.iter();
            while let Some(&f) = it.next() {
                let mut val = |name: &str| -> Result<String, String> {
                    it.next()
                        .map(|s| s.to_string())
                        .ok_or(format!("{name} needs a value"))
                };
                match f {
                    "--size" => a.size = val("--size")?,
                    "--fps" => {
                        a.fps = val("--fps")?
                            .parse()
                            .map_err(|_| "--fps must be a number")?
                    }
                    "--bind" => a.bind = val("--bind")?,
                    "--port" => {
                        a.port = val("--port")?
                            .parse()
                            .map_err(|_| "--port must be a number")?
                    }
                    "--allow-net" => a.allow_net.push(val("--allow-net")?),
                    "--allow-reserved-gpus" => a.allow_reserved_gpus = true,
                    "--software" => a.software = true,
                    "--no-audio" => a.no_audio = true,
                    "--config" => a.config = Some(val("--config")?),
                    "--capture-bin" => a.capture_bin = Some(val("--capture-bin")?),
                    "--blank" => a.blank = true,
                    other => return Err(format!("unknown option {other}")),
                }
            }
            if a.size.is_empty() {
                return Err("--size WxH is required (for example 390x844)".into());
            }
            if !valid_size(&a.size) {
                return Err("--size must look like 390x844".into());
            }
            let (w, h) = a.size.split_once('x').unwrap_or(("0", "0"));
            if w.parse::<u32>().unwrap_or(1) % 2 != 0 || h.parse::<u32>().unwrap_or(1) % 2 != 0 {
                return Err("--size must be even in both directions (H.264 4:2:0)".into());
            }
            if !(1..=60).contains(&a.fps) {
                return Err("--fps must be between 1 and 60".into());
            }
            if sub == "start" {
                Cmd::Start(a)
            } else {
                Cmd::Supervise(a)
            }
        }
        "stop" => Cmd::Stop,
        "status" => Cmd::Status,
        "restore" => Cmd::Restore,
        "pair" => Cmd::Pair,
        "devices" => Cmd::Devices,
        "revoke" => match flags.first() {
            Some(&"--all") => Cmd::Revoke(None),
            Some(id) => Cmd::Revoke(Some(id.to_string())),
            None => return Err("revoke needs a device id or --all".into()),
        },
        "_watchdog" => Cmd::Watchdog,
        "-h" | "--help" | "help" => Cmd::Help,
        other => return Err(format!("unknown command {other}")),
    };
    Ok(Cli { json, cmd })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn p(s: &str) -> Result<Cli, String> {
        parse(&s.split_whitespace().map(String::from).collect::<Vec<_>>())
    }

    #[test]
    fn start_needs_a_size_and_has_defaults() {
        assert!(p("start").is_err());
        let Cmd::Start(a) = p("start --size 390x844").unwrap().cmd else {
            panic!()
        };
        assert_eq!(
            (a.fps, a.bind.as_str(), a.allow_reserved_gpus),
            (30, "auto", false)
        );
    }

    #[test]
    fn options_and_json_anywhere() {
        let c = p("start --json --size 390x844 --fps 60 --software --allow-reserved-gpus --allow-net 10.0.0.0/8 --no-audio").unwrap();
        assert!(c.json);
        let Cmd::Start(a) = c.cmd else { panic!() };
        assert!(a.software && a.allow_reserved_gpus && a.no_audio);
        assert_eq!((a.fps, a.allow_net), (60, vec!["10.0.0.0/8".to_string()]));
    }

    #[test]
    fn blank_defaults_off_and_can_be_enabled() {
        let Cmd::Start(a) = p("start --size 390x844").unwrap().cmd else { panic!() };
        assert!(!a.blank);
        let Cmd::Start(a) = p("start --size 390x844 --blank").unwrap().cmd else { panic!() };
        assert!(a.blank);
    }

    #[test]
    fn refuses_bad_input() {
        assert!(p("start --size 391x844").is_err(), "odd width");
        assert!(p("start --size 390x843").is_err(), "odd height");
        assert!(p("start --size 0x0").is_err());
        assert!(p("start --size 390").is_err());
        assert!(p("start --size 390x844 --fps 0").is_err());
        assert!(p("start --size 390x844 --fps 120").is_err());
        assert!(p("start --size 390x844 --bogus").is_err());
        assert!(p("revoke").is_err());
        assert!(p("frobnicate").is_err());
    }

    #[test]
    fn simple_commands() {
        assert_eq!(p("stop").unwrap().cmd, Cmd::Stop);
        assert_eq!(p("--json status").unwrap().cmd, Cmd::Status);
        assert_eq!(p("revoke --all").unwrap().cmd, Cmd::Revoke(None));
        assert_eq!(
            p("revoke ab12").unwrap().cmd,
            Cmd::Revoke(Some("ab12".into()))
        );
        assert_eq!(p("").unwrap().cmd, Cmd::Help);
    }
}
