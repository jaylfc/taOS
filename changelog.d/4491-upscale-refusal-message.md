### Fixed
- Image Edit upscale (#4491 part 3, PR #5270 review): when the image-edit service refuses a picture with a 413 (too large to upscale, with the reason and limit in its error text), the Images Studio controller now returns that refusal unchanged — status 413 and the service's own error text — instead of a generic 502 that hid the reason. Other backend errors keep the existing generic 502.
