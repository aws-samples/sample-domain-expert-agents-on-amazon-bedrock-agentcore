"""The service host (docs/architecture/host.md): the kernel behind one entrypoint, one member act per call, each act's
member taken from a verified token. It imports the kernel and the adapters, never the evaluation."""
