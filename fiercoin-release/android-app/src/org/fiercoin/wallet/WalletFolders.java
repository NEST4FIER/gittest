package org.fiercoin.wallet;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.channels.FileLock;
import java.nio.file.Files;
import java.text.SimpleDateFormat;
import java.util.Arrays;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;

/**
 * The wallets' folders, each with a wallet.dat. The node looks for them in its data folder, where this
 * app's first wallet ("phone") is. But if there is a folder "wallets" in there, it looks only in that one
 * (GetWalletDir() in the node's src/wallet/walletutil.cpp).
 * No Android code in this file, so tests/android-app/restore.sh can run it on a computer.
 */
final class WalletFolders {
    /** The node's own folders. If somebody gave a wallet one of these names, it is in there too. */
    private static final List<String> NODE_FOLDERS = Arrays.asList("wallets", "blocks", "chainstate", "indexes");
    /** This file is in the folder of each wallet that bringBack() has moved, with the name it had before. */
    private static final String OLD_NAME = "old-name.txt";

    private WalletFolders() {}

    /** Puts a backup next to the other wallets, in a folder of its own. Returns the new wallet's name. */
    static String restore(File data, byte[] backup) throws IOException {
        if (backup.length < 4096) throw new IOException("That file is too small to be a FierCoin wallet backup.");
        if (!isWallet(backup)) throw new IOException("That file is not a FierCoin wallet backup.");
        String name = "restored-" + new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date());
        File wallets = new File(data, "wallets");
        File folder = new File(wallets.isDirectory() ? wallets : data, name);
        if (!folder.mkdir()) throw new IOException("Could not make a folder for the restored wallet.");
        try (FileOutputStream out = new FileOutputStream(new File(folder, "wallet.dat"))) {
            out.write(backup);
        }
        return name;
    }

    /**
     * Versions up to 0.21.4.4-2 made the folder "wallets" when they restored a backup, so the node no longer
     * found the wallets from before. This moves those into "wallets" too. If a name is taken in there (those
     * versions then made a new, empty "phone"), the wallet comes back as "phone-original", or as
     * "phone-original-2" if another wallet has that name.
     * No wallet is ever overwritten or deleted. What doesn't work now, or is cut off, goes on at the next start.
     * The node's list of wallets to open by itself (settings.json) is put aside: one damaged wallet on it would
     * stop the node. The app opens the wallets, and that fills a new list. An empty or half-written list (the
     * phone was switched off, or its storage was full) would stop the node at every start, so that one goes too.
     * Does nothing while a node uses the folder.
     */
    static void bringBack(File data) {
        File wallets = new File(data, "wallets"), list = new File(data, "settings.json"), oldList = new File(data, "settings-old.json");
        File[] folders = data.listFiles();
        if (folders == null) return;
        Arrays.sort(folders);
        try (RandomAccessFile file = new RandomAccessFile(new File(data, ".lock"), "rw"); // the node locks this file
             FileLock lock = file.getChannel().tryLock()) {
            if (lock == null) return;
            for (File folder : wallets.isDirectory() ? folders : new File[0]) {
                if (!isWallet(new File(folder, "wallet.dat"))) continue;
                String name = folder.getName(), free = name;
                boolean shared = NODE_FOLDERS.contains(name);
                for (int n = 1; new File(wallets, shared ? free + "/wallet.dat" : free).exists() || n > 1 && new File(data, free).exists(); n++) {
                    free = name + "-original" + (n > 1 ? "-" + n : "");
                }
                File to = new File(wallets, free);
                if (shared) to.mkdir();
                try (FileOutputStream note = new FileOutputStream(new File(shared ? to : folder, OLD_NAME))) {
                    note.write(name.getBytes());
                    note.getFD().sync(); // really on the disk before the folder gets its new name
                }
                list.renameTo(oldList);
                if (shared) moveFiles(folder, to); else folder.renameTo(to);
            }
            if (list.exists() && !new String(Files.readAllBytes(list.toPath())).trim().endsWith("}")) list.renameTo(oldList);
        } catch (IOException e) {
            // The next start tries again.
        }
    }

    /**
     * Moves only the wallet's own files, because the node needs the rest of the folder. Its newest changes
     * (the files "log." in "database") go first: if the phone switches off in between, the next start goes on.
     */
    private static void moveFiles(File from, File to) {
        File changes = new File(from, "database"), there = new File(to, "database");
        String[] names = changes.list();
        for (String name : names == null ? new String[0] : names) {
            if (!name.startsWith("log.")) continue; // "database" can also be a wallet with that name
            there.mkdir();
            if (!new File(changes, name).renameTo(new File(there, name))) return;
        }
        new File(from, "wallet.dat").renameTo(new File(to, "wallet.dat"));
    }

    /** The wallets that bringBack() has moved on this phone, now or earlier: the old name and the new name of each. */
    static Map<String, String> cameBack(File data) {
        Map<String, String> back = new TreeMap<>();
        File[] folders = new File(data, "wallets").listFiles();
        for (File folder : folders == null ? new File[0] : folders) {
            if (!new File(folder, "wallet.dat").exists()) continue;
            try {
                back.put(new String(Files.readAllBytes(new File(folder, OLD_NAME).toPath())), folder.getName());
            } catch (IOException e) {
                // This one was never hidden.
            }
        }
        return back;
    }

    private static boolean isWallet(File file) {
        byte[] start = new byte[16];
        try (RandomAccessFile in = new RandomAccessFile(file, "r")) {
            in.readFully(start);
            return isWallet(start);
        } catch (IOException e) {
            return false; // no such file, or too short
        }
    }

    /** A wallet is a Berkeley DB file: it has the number 0x00053162 at offset 12, in either byte order. */
    private static boolean isWallet(byte[] start) {
        int magic = ByteBuffer.wrap(start).getInt(12);
        return magic == 0x00053162 || magic == 0x62310500;
    }
}
