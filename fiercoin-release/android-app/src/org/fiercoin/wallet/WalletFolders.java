package org.fiercoin.wallet;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.channels.FileLock;
import java.nio.file.Files;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;

/**
 * The wallets' folders, each with a wallet.dat. The node looks for them in its data folder, where this
 * app's first wallet ("phone") is. But if there is a folder "wallets" in there, it looks only in that one
 * (GetWalletDir() in the node's src/wallet/walletutil.cpp).
 * No Android code in this file, so tests/android-app (restore.sh and damaged.sh) can run it on a computer.
 */
final class WalletFolders {
    /** The node's own folders. If somebody gave a wallet one of these names, it is in there too. */
    private static final List<String> NODE_FOLDERS = Arrays.asList("wallets", "blocks", "chainstate", "indexes");
    /** This file is in the folder of each wallet that bringBack() has moved, with the name it had before. */
    private static final String OLD_NAME = "old-name.txt";
    /** The node's list of wallets to open by itself, and where the app puts it if the node can't start with it. */
    private static final String LIST = "settings.json", OLD_LIST = "settings-old.json";

    private WalletFolders() {}

    /**
     * What to say if the phone's storage is full, or "". The node doesn't start with less than 50 MB, and with nothing left
     * at all it would even empty its list of wallets to open. If the storage gets full later, wallets can't be opened.
     */
    static String storageFull(File data) {
        return data.getUsableSpace() < 50 << 20 ? "This phone's storage is full. Make some room, then try again." : "";
    }

    /**
     * Saves a backup in this folder (the phone's Downloads), or a pay-me card in Pictures/FierCoin. It never overwrites
     * a file, and if something goes wrong, no half one stays behind that looks like a good backup.
     */
    static void save(File backup, File folder) throws IOException {
        File copy = new File(folder, backup.getName());
        folder.mkdirs();
        if (!copy.createNewFile()) throw new IOException("There is a file with this name already. Try again.");
        try (FileOutputStream out = new FileOutputStream(copy)) {
            Files.copy(backup.toPath(), out);
        } catch (IOException e) {
            copy.delete();
            throw e;
        }
    }

    /** Puts a backup next to the other wallets, in a folder of its own. Returns the new wallet's name. */
    static String restore(File data, byte[] backup) throws IOException {
        if (backup.length < 4096) throw new IOException("That file is too small to be a FierCoin wallet backup.");
        if (!isWallet(backup)) throw new IOException("That file is not a FierCoin wallet backup.");
        if (!storageFull(data).isEmpty()) throw new IOException(storageFull(data));
        String name = "restored-" + new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date());
        File folder = new File(home(data), name);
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
        File wallets = new File(data, "wallets"), list = new File(data, LIST);
        File[] folders = data.listFiles();
        if (folders == null) return;
        Arrays.sort(folders);
        try (RandomAccessFile file = new RandomAccessFile(new File(data, ".lock"), "rw"); // the node locks this file
             FileLock lock = file.getChannel().tryLock()) {
            if (lock == null) return;
            for (File folder : wallets.isDirectory() ? folders : new File[0]) {
                if (!new File(folder, "wallet.dat").isFile()) continue; // a damaged one comes back too, so the app can say so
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
                putAside(data);
                if (shared) moveFiles(folder, to); else folder.renameTo(to);
            }
            if (list.exists() && !new String(Files.readAllBytes(list.toPath())).trim().endsWith("}")) putAside(data);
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

    /**
     * The node couldn't start. Maybe that is because of a damaged wallet on its list of wallets to open, so this puts
     * the list aside. Returns false if that can't help: there is nothing on it, or another node uses the folder.
     */
    static boolean putListAside(File data) {
        File list = new File(data, LIST);
        try (RandomAccessFile file = new RandomAccessFile(new File(data, ".lock"), "rw");
             FileLock lock = file.getChannel().tryLock()) {
            String wallets = new String(Files.readAllBytes(list.toPath())).replaceAll("\\s", "");
            return lock != null && !wallets.equals("{}") && putAside(data);
        } catch (IOException e) {
            return false; // there is no list
        }
    }

    /** Nothing reads the old list any more. It stays only in case an expert wants to see what was on it. */
    private static boolean putAside(File data) {
        return new File(data, LIST).renameTo(new File(data, OLD_LIST));
    }

    /** Every wallet on this phone. (The node's own list of them leaves out one whose file is damaged at its beginning.) */
    static List<String> names(File data) {
        List<String> names = new ArrayList<>();
        String[] folders = home(data).list();
        for (String name : folders == null ? new String[0] : folders) {
            if (new File(home(data), name + "/wallet.dat").isFile()) names.add(name);
        }
        Collections.sort(names);
        return names;
    }

    /** The wallets that bringBack() has moved on this phone, now or earlier: the old name and the new name of each. */
    static Map<String, String> cameBack(File data) {
        Map<String, String> back = new TreeMap<>();
        for (String name : names(data)) {
            try {
                back.put(new String(Files.readAllBytes(new File(home(data), name + "/" + OLD_NAME).toPath())), name);
            } catch (IOException e) {
                // This one was never hidden.
            }
        }
        return back;
    }

    /** The folder where the node looks for wallets. */
    private static File home(File data) {
        File wallets = new File(data, "wallets");
        return wallets.isDirectory() ? wallets : data;
    }

    /** A wallet is a Berkeley DB file: it has the number 0x00053162 at offset 12, in either byte order. */
    private static boolean isWallet(byte[] start) {
        int magic = ByteBuffer.wrap(start).getInt(12);
        return magic == 0x00053162 || magic == 0x62310500;
    }
}
