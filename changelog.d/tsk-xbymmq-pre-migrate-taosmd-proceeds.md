### Fixed

- A taOSmd install that predates the `migrate` subcommand (the probe exits with argparse's "invalid choice" code) is now treated as an old memory store and startup proceeds, instead of refusing to boot. Only a genuinely unknown (11) or newer (12) store still refuses.
