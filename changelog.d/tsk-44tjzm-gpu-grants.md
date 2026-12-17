### Fixed
- GPU grants now come from the install request (owner's choice), not the manifest. Manifests declare GPU need only via `gpu: {kind: "cuda", count: N}`. Install-time PCI addresses are validated against detected GPUs (PCI class 0x03xxxx) and format (DDDD:BB:DD.F).
