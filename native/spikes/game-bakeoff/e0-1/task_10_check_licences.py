"""Task 10: Check licence compliance of all project assets.

Measure: time to complete (seconds), licence issues found.
Engine-agnostic structured operation: scan all project assets
(/assets, /library), report any unknown or non-compatible licences,
and output a summary count per licence class.
"""
TASK_NUMBER = 10
TASK_NAME = "check licences"
SUCCESS_MARKER = "licence_check_complete"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Scan /assets and /library directories, report licences, output summary."""
func _ready():
    licence_issues = scan_licences()
    licence_check_complete = true
    emit_signal("licence_check_complete", licence_issues)

# three.js (JavaScript) implementation
"""three.js JS: Scan /assets and /library directories with fs, report licences, output summary."""
const fs = require('fs');
path = ['/assets', '/library'];
function scanLicences() {
    const results = {};
    for (const p of paths) {
        const files = fs.readdirSync(p, {recursive: true});
        for (const f of files) {
            const licence = determineLicence(f);
            results[licence] = (results[licence] || 0) + 1;
        }
    }
    return results;
}

// Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Scan /assets and /library directories, report licences, output summary."""
LicenseScanner {
    id: licenceScanner
    paths: ["/assets", "/library"]
    onScanComplete: { dispatchEvent(new Event('licence_check_complete')); }
}
