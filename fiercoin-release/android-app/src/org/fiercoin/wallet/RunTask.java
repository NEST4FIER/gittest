package org.fiercoin.wallet;

/** Runs the node, and tells the service when it has stopped. */
final class RunTask implements Runnable {
    private final NodeService service;
    private final NodeProcess node;

    RunTask(NodeService service, NodeProcess node) {
        this.service = service;
        this.node = node;
    }

    @Override
    public void run() {
        service.nodeEnded(node, node.run());
    }
}
