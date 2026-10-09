class MirrorClientException(Exception):
    pass


class ImproperlyConfigured(MirrorClientException):
    pass


class WSMsgTypeClosedException(MirrorClientException):
    def __init__(self, code=None, msg=None):
        self.status_code = code
        super().__init__(f'Connection was closed. \nCode - {code}\n{msg}')


class MirrorRestarting(MirrorClientException):
    def __init__(self, code=None, msg=None):
        self.status_code = code
        super().__init__(f'Connection was closed. \nCode - {code}\n{msg}')


class MirrorError(MirrorClientException):
    def __init__(self, code=None, msg=None):
        self.status_code = code
        super().__init__(f'Connection was closed. \nCode - {code}\n{msg}')


class BrokenClientConnection(MirrorClientException):
    def __init__(self, client, msg):
        super().__init__(f'Connection {client} was broken.\n{msg}')
