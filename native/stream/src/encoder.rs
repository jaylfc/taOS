// SPDX-License-Identifier: AGPL-3.0-or-later
//! Which H.264 encoder the stream uses, and on which GPU.
//!
//! The rule (binding): encode on the GPU that drives the session's primary
//! output, preferring VA-API low power H.264 there. Another GPU, or software
//! x264, only when that adapter has no suitable encoder. An NVIDIA GPU, and
//! any GPU the owner has marked reserved for AI, is never used (and its
//! render node is never even opened) unless the owner opts in explicitly.
//!
//! `select` is a pure function over a list of adapters, so the rule is tested
//! with mocked machines. `discover` reads the real list from sysfs and asks a
//! probe which encoders each *eligible* adapter really offers.

use serde::Deserialize;
use std::fs;
use std::path::{Path, PathBuf};

/// Hardware H.264 encoder families, best first.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Kind {
    /// VA-API low power (`vah264lpenc`): the Intel iGPU's VDEnc engine.
    VaLowPower,
    /// VA-API full (`vah264enc`).
    Va,
    /// NVENC (`nvh264enc`).
    Nvenc,
    /// x264, on the CPU.
    Software,
}

impl Kind {
    pub fn element(self) -> &'static str {
        match self {
            Kind::VaLowPower => "vah264lpenc",
            Kind::Va => "vah264enc",
            Kind::Nvenc => "nvh264enc",
            Kind::Software => "x264enc",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Vendor {
    /// The vendor file could not be read or parsed: treated as reserved.
    Unknown,
    Intel,
    Amd,
    Nvidia,
    Other(u16),
}

impl Vendor {
    pub fn from_pci(id: u16) -> Vendor {
        match id {
            0x8086 => Vendor::Intel,
            0x1002 | 0x1022 => Vendor::Amd,
            0x10de => Vendor::Nvidia,
            o => Vendor::Other(o),
        }
    }
}

/// One GPU as the selector sees it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Adapter {
    /// `/dev/dri/renderD128`.
    pub render_node: String,
    /// PCI address, `0000:00:02.0` (empty when unknown).
    pub pci: String,
    pub vendor: Vendor,
    /// H.264 hardware encoders this adapter really offers. Empty for an
    /// adapter that was not probed (not eligible).
    pub encoders: Vec<Kind>,
}

#[derive(Clone, Debug, Default, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
    /// GPUs reserved for AI work: a render node (`/dev/dri/renderD130`) or a
    /// PCI address (`0000:01:00.0`) each.
    #[serde(default)]
    pub reserved_gpus: Vec<String>,
}

impl Config {
    pub fn load(path: &Path) -> Result<Config, String> {
        match fs::read_to_string(path) {
            Ok(s) => serde_json::from_str(&s).map_err(|e| format!("{}: {e}", path.display())),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Config::default()),
            Err(e) => Err(format!("{}: {e}", path.display())),
        }
    }
}

impl Config {
    /// An explicit `--config` must exist.
    pub fn load_required(path: &Path) -> Result<Config, String> {
        match fs::read_to_string(path) {
            Ok(s) => serde_json::from_str(&s).map_err(|e| format!("{}: {e}", path.display())),
            Err(e) => Err(format!("{}: {e}", path.display())),
        }
    }
}

/// Which VA-API element factories may be instantiated for `node`. Making an
/// element opens its device, so a factory that could belong to another GPU
/// (a reserved one, say) is never even tried. GStreamer names the first VA
/// device's elements plainly (`vah264lpenc`) and every further one with the
/// render node (`varenderD129h264lpenc`); the plain names are therefore only
/// candidates for the lowest render node on the machine.
pub fn va_factory_candidates(
    features: &[String],
    node: &str,
    all_nodes: &[String],
    suffix: &str,
) -> Vec<String> {
    let base = |n: &str| n.rsplit('/').next().unwrap_or(n).to_string();
    let mine = base(node);
    let lowest = all_nodes.iter().map(|n| base(n)).min();
    let owns_plain = lowest.as_deref() == Some(mine.as_str());
    features
        .iter()
        .filter(|f| f.starts_with("va") && f.ends_with(suffix))
        .filter(|f| {
            let middle = &f[2..f.len() - suffix.len()];
            if middle.is_empty() {
                owns_plain
            } else {
                middle == mine
            }
        })
        .cloned()
        .collect()
}

#[derive(Clone, Debug, Default)]
pub struct Rules {
    pub reserved: Vec<String>,
    /// The explicit opt-in: NVIDIA and reserved GPUs may be used.
    pub allow_reserved: bool,
    pub force_software: bool,
    /// Whether the software encoder (`x264enc`) is installed.
    pub software_available: bool,
}

impl Rules {
    pub fn is_reserved(&self, a: &Adapter) -> bool {
        let same = |r: &str, x: &str| !x.is_empty() && r.trim().eq_ignore_ascii_case(x);
        // An adapter whose vendor cannot be read is not trusted to be free.
        a.vendor == Vendor::Nvidia
            || a.vendor == Vendor::Unknown
            || self
                .reserved
                .iter()
                .any(|r| same(r, &a.render_node) || same(r, &a.pci))
    }
    /// May this adapter be used (or even probed)?
    pub fn eligible(&self, a: &Adapter) -> bool {
        self.allow_reserved || !self.is_reserved(a)
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Choice {
    pub kind: Kind,
    /// The render node the encoder runs on; None for software.
    pub adapter: Option<String>,
    /// One line the owner can read in `status`.
    pub reason: String,
}

fn best(a: &Adapter) -> Option<Kind> {
    a.encoders
        .iter()
        .copied()
        .filter(|k| *k != Kind::Software)
        .min()
}

/// Pick the encoder. `primary` is the render node of the GPU that drives the
/// session's primary output, when known.
pub fn select(
    adapters: &[Adapter],
    primary: Option<&str>,
    rules: &Rules,
) -> Result<Choice, String> {
    let software = || {
        if rules.software_available {
            Ok(Choice {
                kind: Kind::Software,
                adapter: None,
                reason: "software x264".into(),
            })
        } else {
            Err("no usable H.264 encoder: no hardware encoder on an allowed GPU and x264enc is not installed".to_string())
        }
    };
    if rules.force_software {
        return software().map(|mut c| {
            c.reason = "software x264 (forced)".into();
            c
        });
    }
    let pick = |a: &Adapter, why: &str| {
        best(a).map(|k| Choice {
            kind: k,
            adapter: Some(a.render_node.clone()),
            reason: format!("{} on {} ({why})", k.element(), a.render_node),
        })
    };
    // 1. The adapter that drives the primary output.
    if let Some(p) = primary.and_then(|p| adapters.iter().find(|a| a.render_node == p)) {
        if rules.eligible(p) {
            if let Some(c) = pick(p, "drives the primary output") {
                return Ok(c);
            }
        }
    }
    // 2. Any other allowed GPU that is not reserved or NVIDIA, in node order.
    let mut rest: Vec<&Adapter> = adapters
        .iter()
        .filter(|a| Some(a.render_node.as_str()) != primary)
        .collect();
    rest.sort_by(|a, b| a.render_node.cmp(&b.render_node));
    for a in rest.iter().filter(|a| !rules.is_reserved(a)) {
        if let Some(c) = pick(a, "another GPU; the primary has no suitable encoder") {
            return Ok(c);
        }
    }
    // 3. Reserved or NVIDIA GPUs, only with the explicit opt-in.
    if rules.allow_reserved {
        for a in rest.iter().filter(|a| rules.is_reserved(a)) {
            if let Some(c) = pick(a, "reserved GPU, owner opted in") {
                return Ok(c);
            }
        }
    }
    software()
}

// ---- discovery -------------------------------------------------------

fn read_trim(p: &Path) -> Option<String> {
    fs::read_to_string(p).ok().map(|s| s.trim().to_string())
}

/// List the render nodes under a sysfs `class/drm` directory with their
/// vendor and PCI address. Nothing in /dev is opened: the vendor comes from
/// sysfs, so a reserved or NVIDIA node is never touched.
pub fn list_adapters(sysfs_drm: &Path) -> Vec<Adapter> {
    let mut out = vec![];
    let Ok(rd) = fs::read_dir(sysfs_drm) else {
        return out;
    };
    for e in rd.flatten() {
        let name = e.file_name().to_string_lossy().to_string();
        if !name.starts_with("renderD") || name[7..].parse::<u32>().is_err() {
            continue;
        }
        let dev = e.path().join("device");
        let vendor = read_trim(&dev.join("vendor"))
            .and_then(|v| u16::from_str_radix(v.trim_start_matches("0x"), 16).ok())
            .map(Vendor::from_pci)
            .unwrap_or(Vendor::Unknown);
        let pci = fs::canonicalize(&dev)
            .ok()
            .and_then(|p| p.file_name().map(|n| n.to_string_lossy().to_string()))
            .unwrap_or_default();
        out.push(Adapter {
            render_node: format!("/dev/dri/{name}"),
            pci,
            vendor,
            encoders: vec![],
        });
    }
    out.sort_by(|a, b| a.render_node.cmp(&b.render_node));
    out
}

/// Fill in the encoders of every adapter the rules allow, by asking `probe`.
/// A reserved or NVIDIA adapter that is not allowed is left empty and `probe`
/// is never called for it.
pub fn probe_eligible(
    adapters: &mut [Adapter],
    rules: &Rules,
    mut probe: impl FnMut(&Adapter) -> Vec<Kind>,
) {
    for a in adapters.iter_mut() {
        if rules.eligible(a) {
            a.encoders = probe(a);
        }
    }
}

/// The render node of the GPU behind a connector (`DP-1`, `HDMI-A-2`):
/// `card0-DP-1` in sysfs is on the same PCI device as `renderD128`.
pub fn render_node_of_connector(sysfs_drm: &Path, connector: &str) -> Option<String> {
    let suffix = format!("-{connector}");
    let rd = fs::read_dir(sysfs_drm).ok()?;
    for e in rd.flatten() {
        let name = e.file_name().to_string_lossy().to_string();
        let Some(card) = name.strip_suffix(&suffix) else {
            continue;
        };
        if !card.starts_with("card") || card[4..].parse::<u32>().is_err() {
            continue;
        }
        let want = fs::canonicalize(sysfs_drm.join(card).join("device")).ok()?;
        for a in fs::read_dir(sysfs_drm).ok()?.flatten() {
            let n = a.file_name().to_string_lossy().to_string();
            if n.starts_with("renderD")
                && fs::canonicalize(a.path().join("device")).ok().as_ref() == Some(&want)
            {
                return Some(format!("/dev/dri/{n}"));
            }
        }
    }
    None
}

/// A sway output as far as primary detection needs it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Head {
    pub name: String,
    pub active: bool,
    pub x: i64,
    pub y: i64,
}

fn is_virtual(name: &str) -> bool {
    ["HEADLESS-", "NOOP-", "WL-", "X11-"]
        .iter()
        .any(|p| name.starts_with(p))
}

/// The session's primary output: sway has no such flag, so it is the active
/// physical output at the layout origin (0,0), else the first active physical
/// one by name. Virtual outputs (headless, nested) never count.
pub fn primary_output(heads: &[Head]) -> Option<String> {
    let mut phys: Vec<&Head> = heads
        .iter()
        .filter(|h| h.active && !is_virtual(&h.name))
        .collect();
    phys.sort_by(|a, b| a.name.cmp(&b.name));
    phys.iter()
        .find(|h| h.x == 0 && h.y == 0)
        .or(phys.first())
        .map(|h| h.name.clone())
}

pub fn default_sysfs() -> PathBuf {
    PathBuf::from(std::env::var("TAOS_STREAM_SYSFS_DRM").unwrap_or("/sys/class/drm".into()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;

    fn gpu(node: &str, vendor: Vendor, enc: &[Kind]) -> Adapter {
        Adapter {
            render_node: node.into(),
            pci: format!("0000:0{}:00.0", &node[node.len() - 1..]),
            vendor,
            encoders: enc.to_vec(),
        }
    }
    fn rules() -> Rules {
        Rules {
            software_available: true,
            ..Default::default()
        }
    }
    const INTEL: &str = "/dev/dri/renderD128";
    const NV: &str = "/dev/dri/renderD129";

    #[test]
    fn intel_primary_with_low_power_uses_vah264lpenc() {
        let a = [
            gpu(INTEL, Vendor::Intel, &[Kind::VaLowPower]),
            gpu(NV, Vendor::Nvidia, &[]),
        ];
        let c = select(&a, Some(INTEL), &rules()).unwrap();
        assert_eq!(
            (c.kind, c.adapter.as_deref()),
            (Kind::VaLowPower, Some(INTEL))
        );
        assert_eq!(c.kind.element(), "vah264lpenc");
    }

    #[test]
    fn low_power_beats_full_va_on_the_same_adapter() {
        let a = [gpu(INTEL, Vendor::Intel, &[Kind::Va, Kind::VaLowPower])];
        assert_eq!(
            select(&a, Some(INTEL), &rules()).unwrap().kind,
            Kind::VaLowPower
        );
        let a = [gpu(INTEL, Vendor::Intel, &[Kind::Va])];
        assert_eq!(select(&a, Some(INTEL), &rules()).unwrap().kind, Kind::Va);
    }

    #[test]
    fn primary_without_encoder_and_reserved_nvidia_gives_software_unless_opted_in() {
        let a = [
            gpu(INTEL, Vendor::Intel, &[]),
            gpu(NV, Vendor::Nvidia, &[Kind::Nvenc]),
        ];
        let c = select(&a, Some(INTEL), &rules()).unwrap();
        assert_eq!(c.kind, Kind::Software);
        assert_eq!(c.adapter, None);
        let mut r = rules();
        r.allow_reserved = true;
        let c = select(&a, Some(INTEL), &r).unwrap();
        assert_eq!((c.kind, c.adapter.as_deref()), (Kind::Nvenc, Some(NV)));
        assert_eq!(c.kind.element(), "nvh264enc");
    }

    #[test]
    fn opt_in_does_not_override_a_primary_that_has_an_encoder() {
        let a = [
            gpu(INTEL, Vendor::Intel, &[Kind::VaLowPower]),
            gpu(NV, Vendor::Nvidia, &[Kind::Nvenc]),
        ];
        let mut r = rules();
        r.allow_reserved = true;
        assert_eq!(select(&a, Some(INTEL), &r).unwrap().kind, Kind::VaLowPower);
    }

    #[test]
    fn nvidia_primary_is_not_used_without_opt_in() {
        let a = [gpu(NV, Vendor::Nvidia, &[Kind::Nvenc])];
        assert_eq!(select(&a, Some(NV), &rules()).unwrap().kind, Kind::Software);
        let mut r = rules();
        r.allow_reserved = true;
        assert_eq!(select(&a, Some(NV), &r).unwrap().kind, Kind::Nvenc);
    }

    #[test]
    fn a_reserved_non_nvidia_gpu_is_excluded_by_node_or_pci_address() {
        let amd = "/dev/dri/renderD130";
        let a = [
            gpu(INTEL, Vendor::Intel, &[]),
            gpu(amd, Vendor::Amd, &[Kind::VaLowPower]),
        ];
        // not reserved: a secondary with an encoder beats software
        let c = select(&a, Some(INTEL), &rules()).unwrap();
        assert_eq!(
            (c.kind, c.adapter.as_deref()),
            (Kind::VaLowPower, Some(amd))
        );
        // reserved by node
        let mut r = rules();
        r.reserved = vec![amd.into()];
        assert_eq!(select(&a, Some(INTEL), &r).unwrap().kind, Kind::Software);
        // reserved by PCI address
        r.reserved = vec![a[1].pci.clone()];
        assert_eq!(select(&a, Some(INTEL), &r).unwrap().kind, Kind::Software);
        // and a reserved primary is skipped as well
        r.reserved = vec![INTEL.into()];
        let a = [gpu(INTEL, Vendor::Intel, &[Kind::VaLowPower])];
        assert_eq!(select(&a, Some(INTEL), &r).unwrap().kind, Kind::Software);
    }

    #[test]
    fn a_free_secondary_beats_an_opted_in_reserved_one() {
        let amd = "/dev/dri/renderD130";
        let a = [
            gpu(INTEL, Vendor::Intel, &[]),
            gpu(NV, Vendor::Nvidia, &[Kind::Nvenc]),
            gpu(amd, Vendor::Amd, &[Kind::Va]),
        ];
        let mut r = rules();
        r.allow_reserved = true;
        let c = select(&a, Some(INTEL), &r).unwrap();
        assert_eq!((c.kind, c.adapter.as_deref()), (Kind::Va, Some(amd)));
    }

    #[test]
    fn no_gpu_at_all_is_software_and_forced_software_wins() {
        assert_eq!(select(&[], None, &rules()).unwrap().kind, Kind::Software);
        let a = [gpu(INTEL, Vendor::Intel, &[Kind::VaLowPower])];
        let mut r = rules();
        r.force_software = true;
        assert_eq!(select(&a, Some(INTEL), &r).unwrap().kind, Kind::Software);
    }

    #[test]
    fn unknown_primary_still_picks_an_allowed_gpu_but_never_a_reserved_one() {
        let a = [
            gpu(NV, Vendor::Nvidia, &[Kind::Nvenc]),
            gpu(INTEL, Vendor::Intel, &[Kind::VaLowPower]),
        ];
        let c = select(&a, None, &rules()).unwrap();
        assert_eq!(
            (c.kind, c.adapter.as_deref()),
            (Kind::VaLowPower, Some(INTEL))
        );
    }

    #[test]
    fn without_x264_and_without_hardware_it_is_an_error() {
        let r = Rules::default();
        assert!(select(&[], None, &r).is_err());
        let a = [gpu(NV, Vendor::Nvidia, &[Kind::Nvenc])];
        assert!(select(&a, Some(NV), &r).is_err());
    }

    #[test]
    fn a_reserved_node_is_never_probed() {
        let mut a = vec![
            gpu(INTEL, Vendor::Intel, &[]),
            gpu(NV, Vendor::Nvidia, &[]),
            gpu("/dev/dri/renderD130", Vendor::Amd, &[]),
        ];
        let mut r = rules();
        r.reserved = vec!["/dev/dri/renderD130".into()];
        let probed = Cell::new(Vec::<String>::new());
        probe_eligible(&mut a, &r, |x| {
            let mut v = probed.take();
            v.push(x.render_node.clone());
            probed.set(v);
            vec![Kind::VaLowPower]
        });
        assert_eq!(probed.take(), vec![INTEL.to_string()]);
        assert!(a[1].encoders.is_empty() && a[2].encoders.is_empty());
        // with the opt-in the others are probed too
        r.allow_reserved = true;
        let n = Cell::new(0);
        probe_eligible(&mut a, &r, |_| {
            n.set(n.get() + 1);
            vec![]
        });
        assert_eq!(n.get(), 3);
    }

    #[test]
    fn primary_output_is_the_physical_head_at_the_origin() {
        let h = |n: &str, active, x, y| Head {
            name: n.into(),
            active,
            x,
            y,
        };
        let heads = [
            h("HEADLESS-1", true, 0, 0),
            h("DP-2", true, 2560, 0),
            h("DP-1", true, 0, 0),
        ];
        assert_eq!(primary_output(&heads).as_deref(), Some("DP-1"));
        let heads = [h("HDMI-A-1", true, 1920, 0), h("DP-1", true, 100, 0)];
        assert_eq!(primary_output(&heads).as_deref(), Some("DP-1"));
        assert_eq!(primary_output(&[h("HEADLESS-1", true, 0, 0)]), None);
        assert_eq!(primary_output(&[h("DP-1", false, 0, 0)]), None);
    }

    #[test]
    fn sysfs_discovery_reads_vendor_and_maps_connectors_without_opening_dev() {
        let root = std::env::temp_dir().join(format!("taos-stream-sysfs-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let drm = root.join("class/drm");
        fs::create_dir_all(&drm).unwrap();
        for (card, render, pci, vendor) in [
            ("card0", "renderD128", "0000:00:02.0", "0x8086"),
            ("card1", "renderD129", "0000:01:00.0", "0x10de"),
        ] {
            let dev = root.join("devices").join(pci);
            fs::create_dir_all(&dev).unwrap();
            fs::write(dev.join("vendor"), format!("{vendor}\n")).unwrap();
            for n in [card, render] {
                fs::create_dir_all(drm.join(n)).unwrap();
                std::os::unix::fs::symlink(&dev, drm.join(n).join("device")).unwrap();
            }
        }
        fs::create_dir_all(drm.join("card0-DP-1")).unwrap();
        fs::create_dir_all(drm.join("card1-HDMI-A-1")).unwrap();
        let l = list_adapters(&drm);
        assert_eq!(l.len(), 2);
        assert_eq!(
            (l[0].render_node.as_str(), l[0].vendor, l[0].pci.as_str()),
            ("/dev/dri/renderD128", Vendor::Intel, "0000:00:02.0")
        );
        assert_eq!(l[1].vendor, Vendor::Nvidia);
        assert_eq!(
            render_node_of_connector(&drm, "DP-1").as_deref(),
            Some("/dev/dri/renderD128")
        );
        assert_eq!(
            render_node_of_connector(&drm, "HDMI-A-1").as_deref(),
            Some("/dev/dri/renderD129")
        );
        assert_eq!(render_node_of_connector(&drm, "DP-9"), None);
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn config_reads_the_reserved_list_and_a_missing_file_is_empty() {
        let p = std::env::temp_dir().join(format!("taos-stream-cfg-{}.json", std::process::id()));
        fs::write(
            &p,
            r#"{"reserved_gpus":["0000:01:00.0","/dev/dri/renderD130"]}"#,
        )
        .unwrap();
        assert_eq!(Config::load(&p).unwrap().reserved_gpus.len(), 2);
        fs::write(&p, "{not json").unwrap();
        assert!(Config::load(&p).is_err());
        fs::remove_file(&p).unwrap();
        assert_eq!(Config::load(&p).unwrap(), Config::default());
    }

    #[test]
    fn an_explicit_config_that_is_missing_is_an_error_but_the_default_may_be_absent() {
        let p = std::env::temp_dir().join(format!("taos-stream-nocfg-{}.json", std::process::id()));
        let _ = fs::remove_file(&p);
        assert!(Config::load_required(&p).is_err());
        assert_eq!(Config::load(&p).unwrap(), Config::default());
    }

    #[test]
    fn a_misspelled_config_key_is_an_error_not_an_empty_reserved_list() {
        let p = std::env::temp_dir().join(format!("taos-stream-typo-{}.json", std::process::id()));
        fs::write(&p, r#"{"reserved_gpu":["0000:01:00.0"]}"#).unwrap();
        let e = Config::load(&p).unwrap_err();
        assert!(e.contains("reserved_gpu"), "{e}");
        fs::remove_file(&p).unwrap();
    }

    #[test]
    fn pci_addresses_match_whatever_the_case() {
        let a = Adapter {
            render_node: "/dev/dri/renderD130".into(),
            pci: "0000:0a:00.0".into(),
            vendor: Vendor::Amd,
            encoders: vec![],
        };
        let mut r = rules();
        for listed in ["0000:0A:00.0", "0000:0a:00.0", "/DEV/dri/renderd130"] {
            r.reserved = vec![listed.into()];
            assert!(r.is_reserved(&a), "{listed} should reserve it");
        }
    }

    #[test]
    fn a_gpu_whose_vendor_cannot_be_read_is_treated_as_reserved() {
        let root =
            std::env::temp_dir().join(format!("taos-stream-novendor-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let drm = root.join("class/drm");
        let dev = root.join("devices/0000:03:00.0");
        fs::create_dir_all(&dev).unwrap();
        fs::create_dir_all(drm.join("renderD131")).unwrap();
        std::os::unix::fs::symlink(&dev, drm.join("renderD131/device")).unwrap();
        // no vendor file, and a garbled one on a second node
        let dev2 = root.join("devices/0000:04:00.0");
        fs::create_dir_all(&dev2).unwrap();
        fs::write(dev2.join("vendor"), "garbage\n").unwrap();
        fs::create_dir_all(drm.join("renderD132")).unwrap();
        std::os::unix::fs::symlink(&dev2, drm.join("renderD132/device")).unwrap();
        let l = list_adapters(&drm);
        assert_eq!(l.len(), 2);
        for a in &l {
            assert!(
                rules().is_reserved(a),
                "{} must count as reserved",
                a.render_node
            );
            assert!(!rules().eligible(a));
        }
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn only_the_chosen_adapters_own_va_elements_may_be_made() {
        let f: Vec<String> = [
            "vah264lpenc",
            "vah264enc",
            "varenderD129h264lpenc",
            "varenderD129h264enc",
            "varenderD130h264lpenc",
            "vapostproc",
            "x264enc",
        ]
        .map(String::from)
        .to_vec();
        let all = vec![
            "/dev/dri/renderD128".to_string(),
            "/dev/dri/renderD129".into(),
            "/dev/dri/renderD130".into(),
        ];
        // a secondary: only its own named element, never the plain one or another node's
        assert_eq!(
            va_factory_candidates(&f, "/dev/dri/renderD129", &all, "h264lpenc"),
            vec!["varenderD129h264lpenc"]
        );
        assert_eq!(
            va_factory_candidates(&f, "/dev/dri/renderD130", &all, "h264lpenc"),
            vec!["varenderD130h264lpenc"]
        );
        assert!(va_factory_candidates(&f, "/dev/dri/renderD131", &all, "h264lpenc").is_empty());
        // the lowest node owns the plain (first device) names
        assert_eq!(
            va_factory_candidates(&f, "/dev/dri/renderD128", &all, "h264lpenc"),
            vec!["vah264lpenc"]
        );
        assert_eq!(
            va_factory_candidates(&f, "/dev/dri/renderD128", &all, "h264enc"),
            vec!["vah264enc"]
        );
    }
}
