### Security

- Pin cross-spawn to 7.1.2 via npm overrides, clearing the critical command injection and argument injection advisories in earlier 7.0.x versions.
- Bump dompurify to ^3.5.1 (tracked by the $dompurify override), clearing the high DOMPurify SAFE_FOR_TEMPLATES bypass advisories.
- Pin katex to 0.19.1 via npm overrides, clearing the high KaTeX prototype pollution finding in nested mermaid and remark-math copies.
- Pin es-toolkit to 1.53.1 and parse5 to 8.1.1 via npm overrides, clearing the high es-toolkit template injection and parse5 denial of service findings.
