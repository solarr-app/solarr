### Fixed

- Disconnecting from `/api/v1/events` while events or keepalives are in flight no longer logs an unhandled `ExceptionGroup` (`anyio.BrokenResourceError`) or leaks the change-feed subscription.
