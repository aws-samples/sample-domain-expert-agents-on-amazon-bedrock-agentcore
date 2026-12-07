"""The terminal client's parts (docs/architecture/host.md, 7): Cognito sign-in, the transports to a host, and the event cursor.

The client reaches a host only through a transport, over the host's payload contract (host design 1), so it imports no
kernel, host, adapter or evaluation module, and no module of the package imports it.
"""
