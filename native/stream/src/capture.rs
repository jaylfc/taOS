// SPDX-License-Identifier: AGPL-3.0-or-later
//! Capturing ONE output: `wf-recorder` (wlr-screencopy) writing raw I420
//! frames at a constant rate on stdout. The pieces here are pure so they can
//! be tested without a compositor.

use std::io::{self, BufRead};

/// `wf-recorder` arguments: only the named output, no dma-buf export (`-D`,
/// as taos-cast does), a constant frame rate (a static screen still yields
/// frames, which a WebRTC receiver needs), raw planar 4:2:0 on stdout.
pub fn args(output: &str, fps: u32) -> Vec<String> {
    [
        "-o",
        output,
        "-D",
        "-r",
        &fps.to_string(),
        "-c",
        "rawvideo",
        "-x",
        "yuv420p",
        "-m",
        "rawvideo",
        "-f",
        "/dev/stdout",
    ]
    .map(String::from)
    .to_vec()
}

/// Bytes in one I420 frame.
pub fn frame_bytes(w: u32, h: u32) -> usize {
    (w as usize) * (h as usize) * 3 / 2
}

/// GStreamer's I420 layout pads each row to a multiple of four bytes
/// (390 wide gives a 392 byte luma stride and 196 byte chroma strides), while
/// `wf-recorder` writes the planes tightly packed. Returns the buffer in
/// GStreamer's layout; a width that needs no padding is returned as it is.
pub fn repack_i420(src: Vec<u8>, w: u32, h: u32) -> Vec<u8> {
    let (w, h) = (w as usize, h as usize);
    let (ys, cs) = ((w + 3) & !3, (w / 2 + 3) & !3);
    if ys == w && cs == w / 2 {
        return src;
    }
    let (cw, ch) = (w / 2, h / 2);
    let mut out = vec![0u8; ys * h + 2 * cs * ch];
    for r in 0..h {
        out[r * ys..r * ys + w].copy_from_slice(&src[r * w..(r + 1) * w]);
    }
    for p in 0..2 {
        let (si, di) = (w * h + p * cw * ch, ys * h + p * cs * ch);
        for r in 0..ch {
            out[di + r * cs..di + r * cs + cw]
                .copy_from_slice(&src[si + r * cw..si + (r + 1) * cw]);
        }
    }
    out
}

/// Bytes in one frame in GStreamer's layout (what the appsrc caps imply).
pub fn gst_frame_bytes(w: u32, h: u32) -> usize {
    let (w, h) = (w as usize, h as usize);
    ((w + 3) & !3) * h + 2 * ((w / 2 + 3) & !3) * (h / 2)
}

/// Target bitrate in kbit/s for a small, text heavy screen at `fps`.
pub fn bitrate_kbps(w: u32, h: u32, fps: u32) -> u32 {
    let bits = u64::from(w) * u64::from(h) * u64::from(fps) / 10; // 0.1 bit per pixel
    ((bits / 1000) as u32).clamp(800, 8000)
}

const BANNER: &[u8] = b"selected region";

/// `wf-recorder` prints `selected region 0,0 0x0` on stdout before the first
/// frame. Drop that one line when it is there; anything else is video.
pub fn skip_banner<R: BufRead>(r: &mut R) -> io::Result<()> {
    let buf = r.fill_buf()?;
    if buf.len() >= BANNER.len() && buf.starts_with(BANNER) {
        let mut line = Vec::new();
        r.read_until(b'\n', &mut line)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufReader, Read};

    #[test]
    fn captures_only_the_named_output_at_a_constant_rate() {
        let a = args("HEADLESS-2", 30).join(" ");
        assert!(a.starts_with("-o HEADLESS-2 -D -r 30 -c rawvideo -x yuv420p"));
        assert!(a.ends_with("-m rawvideo -f /dev/stdout"));
    }

    #[test]
    fn frame_size_is_i420() {
        assert_eq!(frame_bytes(390, 844), 493_740);
    }

    #[test]
    fn rows_are_padded_to_gstreamers_stride_without_mixing_planes() {
        // 6x2 is already aligned for chroma? luma 6 -> 8, chroma 3 -> 4.
        let (w, h) = (6u32, 2u32);
        let mut src = vec![];
        src.extend((0..12).map(|i| 10 + i as u8)); // Y: two rows of 6
        src.extend([100, 101, 102]); // U: one row of 3
        src.extend([200, 201, 202]); // V
        let out = repack_i420(src, w, h);
        assert_eq!(out.len(), gst_frame_bytes(w, h));
        assert_eq!(&out[0..6], &[10, 11, 12, 13, 14, 15]);
        assert_eq!(&out[6..8], &[0, 0], "luma row padding");
        assert_eq!(&out[8..14], &[16, 17, 18, 19, 20, 21]);
        assert_eq!(
            &out[16..19],
            &[100, 101, 102],
            "U starts after the padded luma"
        );
        assert_eq!(&out[20..23], &[200, 201, 202], "V follows U");
        // aligned sizes are untouched
        let v = vec![1u8; frame_bytes(16, 16)];
        assert_eq!(repack_i420(v.clone(), 16, 16), v);
        assert_eq!(gst_frame_bytes(390, 844), 496_272);
    }

    #[test]
    fn bitrate_is_clamped() {
        assert_eq!(bitrate_kbps(16, 16, 1), 800);
        assert_eq!(bitrate_kbps(390, 844, 30), 987);
        assert_eq!(bitrate_kbps(3840, 2160, 60), 8000);
    }

    #[test]
    fn the_banner_line_is_dropped_and_video_is_kept() {
        let mut data = b"selected region 0,0 0x0\n".to_vec();
        data.extend_from_slice(&[7u8; 10]);
        let mut r = BufReader::new(&data[..]);
        skip_banner(&mut r).unwrap();
        let mut rest = vec![];
        r.read_to_end(&mut rest).unwrap();
        assert_eq!(rest, vec![7u8; 10]);
        // no banner: the bytes are untouched
        let data = vec![1u8; 40];
        let mut r = BufReader::new(&data[..]);
        skip_banner(&mut r).unwrap();
        let mut rest = vec![];
        r.read_to_end(&mut rest).unwrap();
        assert_eq!(rest, data);
    }
}
