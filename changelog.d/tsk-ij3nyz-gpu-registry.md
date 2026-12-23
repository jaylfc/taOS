### Added

- Hardware-agnostic GPU probe: detects NVIDIA (nvidia-smi/NVML), AMD (rocm-smi/amdgpu sysfs), Intel (sysfs/level-zero), Apple (Mac app agent), and RK3588 NPU at first run and on hardware change; no GPU = CPU mode with same queue
- Engine registry: installed engines register through Store/app install (kind: generic-openai, ollama, llama.cpp, vllm, strata-ctl, comfyui; control adapter: ctl service, systemd unit, container stop/start, or 'unmanaged'); editable in Settings > Graphics cards > Engines
- Per-card defaults: 'Default when idle/reset' engine + model, or None, chosen in first-run step with recommended pick from hardware templates and changeable later
- Queue timing, band and limit defaults have code defaults and Settings/taOStask controls under Advanced
- Migration: existing hand-written gpu_engines block imports into the registry unchanged
- Audit: broker, placement, reset and taOStask code audited for hardcoded names/UUIDs/indices; replaced with registry lookups
