"""Foreground mutation gateway primitive. No retry, scheduler, or hidden work."""
from tools.mfx_writer_controller import Controller, require


class MutationGateway:
    def __init__(self, controller: Controller):
        self.controller = controller

    def execute(self, fence, kind, op_id, intent_digest, mutate, verify):
        """Reserve before the destination call; verify before clearing.

        Any exception or missing evidence leaves the durable reservation open.
        A caller must reconcile ambiguous outcomes before a new mutation.
        Callbacks must be supplied by the credential-owning gateway, not by an
        untrusted client. This library alone cannot revoke direct credentials.
        """
        require(callable(mutate) and callable(verify), "WRITER_GATEWAY_CALLBACK")
        self.controller.begin(fence, kind, op_id, intent_digest)
        result = mutate()
        evidence = verify(result)
        require(isinstance(evidence, str) and bool(evidence.strip()), "WRITER_READBACK")
        self.controller.finish(fence, op_id, intent_digest, evidence)
        return result
