package org.fiercoin.wallet;

import java.io.File;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Runs the app's own NodeProcess.java on a computer, for damaged.sh, with what the app does around it. The app's page
 * asks the node every second: here fiercoin-cli does. A file "off" next to the data folder is "Turn FierCoin off".
 * Prints what the app gets to know.
 *
 *   NodeCli DATA-FOLDER fiercoin-cli OPTIONS... -- fiercoind OPTIONS...
 */
public final class NodeCli {
    private static volatile boolean ended;

    public static void main(String[] a) throws Exception {
        List<String> all = Arrays.asList(a), cli = all.subList(1, all.indexOf("--"));
        File data = WalletFoldersCli.data(a[0]), off = new File(data.getParentFile(), "off");
        WalletFolders.bringBack(data);
        NodeProcess node = new NodeProcess(new ProcessBuilder(all.subList(cli.size() + 2, a.length)), data);
        if (off.exists()) node.stopping();
        new Thread(() -> {
            String problem = node.run();
            System.out.println(problem == null ? "ended" : "failed: " + problem);
            ended = true;
        }).start();
        for (boolean answered = false; !ended; Thread.sleep(200)) {
            if (off.delete()) {
                node.stopping();
                System.out.println("turned off");
                ask(cli, "stop");
                node.waitForEnd();
            } else {
                boolean good = ask(cli, "getblockcount");
                node.replied(good ? 200 : 500); // while the node starts, it replies with an error
                if (good && !answered) System.out.println("answers");
                answered |= good;
            }
        }
    }

    private static boolean ask(List<String> cli, String what) throws Exception {
        List<String> command = new ArrayList<>(cli);
        command.add(what);
        return new ProcessBuilder(command).redirectErrorStream(true).redirectOutput(new File("/dev/null")).start().waitFor() == 0;
    }
}
