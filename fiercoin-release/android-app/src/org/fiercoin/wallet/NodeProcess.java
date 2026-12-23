package org.fiercoin.wallet;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.concurrent.TimeUnit;

/**
 * The running node, and its second start if it needs one. The node opens the wallets on its list (settings.json) while
 * it starts, and if the file of one of them is damaged, it stops, every time. So if it stops before it has ever answered,
 * it is started once more without that list. The app's page then opens the wallets one by one, and finds the damaged one.
 * No Android code in this file, so tests/android-app/damaged.sh can run it on a computer.
 */
final class NodeProcess {
    private final ProcessBuilder command;
    private final File data, output;
    private Process process;
    private volatile boolean answered, stopping;

    NodeProcess(ProcessBuilder command, File data) {
        this.data = data;
        output = new File(data, "output.txt");
        this.command = command.directory(data).redirectErrorStream(true).redirectOutput(output);
    }

    /** The node has replied to a call. While it still starts, every reply is an error (HTTP 500). */
    void replied(int httpCode) {
        if (httpCode == 200) answered = true;
    }

    /** Somebody turns FierCoin off: no second start. */
    synchronized void stopping() {
        stopping = true;
    }

    boolean isStopping() {
        return stopping;
    }

    /** Waits until the node has stopped. If that takes too long, it is told once more, in another way. */
    void waitForEnd() {
        Process last;
        synchronized (this) {
            last = process;
        }
        if (last == null) return;
        try {
            if (!last.waitFor(30, TimeUnit.SECONDS)) last.destroy();
        } catch (InterruptedException e) {
            last.destroy();
        }
    }

    /** Runs the node until it has stopped for good. Returns why it couldn't start, or null. */
    String run() {
        String full = WalletFolders.storageFull(data);
        if (!full.isEmpty()) return full;
        try {
            for (int starts = 1; start(); starts++) {
                process.waitFor();
                if (answered || stopping) return null;
                if (starts == 2 || !WalletFolders.putListAside(data)) return reason();
            }
            return null;
        } catch (Exception e) {
            return "Could not start node: " + e.getMessage();
        }
    }

    private synchronized boolean start() throws IOException {
        if (!stopping) process = command.start();
        return !stopping;
    }

    /** The last error that the node has told. (It tells some of them without the word "Error".) */
    private String reason() throws IOException {
        String reason = "It stopped right after its start (code " + process.exitValue() + ").";
        for (String line : new String(Files.readAllBytes(output.toPath())).split("\n")) {
            if (line.startsWith("Error: ") || line.startsWith(": ")) reason = line.substring(line.indexOf(": ") + 2);
        }
        return reason;
    }
}
