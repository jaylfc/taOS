### Fixed

- **Memory check on AMD cards**: on a computer with only an AMD graphics card, taOS now looks at the card's free memory before a model loads, as it already did for NVIDIA. Two models that do not fit together are no longer let through at the same time. Graphics built into the processor, and cards below 6 GiB, are not checked, as before.
