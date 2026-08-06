# Contributing

Contributions and hardware reports are welcome.

1. Open an issue describing the exact model, USB ID, Linux distribution, and kernel.
2. Do not publish arbitrary or fuzzed HID writes as safe commands.
3. Add a failing test before changing behavior.
4. Run `PYTHONPATH=src python3 -m unittest discover -s tests -v`.
5. Keep the userspace daemon dependency-free unless a dependency materially improves safety.

When reporting protocol discoveries, include the original USB capture or a
reproducible packet comparison and redact machine/user identifiers.
