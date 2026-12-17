class StampRequestUuid:
    """Pure-ASGI stand-in for RequestEventMiddleware's request_uuid stamping,
    for the endpoint tests that serve a router on an app of their own.
    """

    def __init__(self, app, value: str):
        self.app = app
        self.value = value

    async def __call__(self, scope, receive, send):
        scope.setdefault('state', {})['request_uuid'] = self.value
        await self.app(scope, receive, send)
