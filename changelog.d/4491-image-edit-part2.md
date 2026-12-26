### Added

- **Image Edit joins the Store**: the taOS image-edit service (#4491 part 2) is now a Store service with its own container, and the Images Studio erase route prefers it on the fast tier when it is installed. Existing IOPaint installs keep working exactly as before, and the no-backend message now names Image Edit. Pictures from a phone are uprighted from their EXIF orientation before an erase, so the mask you drew lines up with the picture the service receives.
