package org.fiercoin.wallet;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;

/** Runs the app's own WalletFolders.java on a computer, for restore.sh and damaged.sh. */
public final class WalletFoldersCli {
    /** The app's data folder. The phone has just enough free storage, or 1 byte too little if there is a file "full" next to it. */
    static File data(String path) {
        return new File(path) {
            @Override
            public long getUsableSpace() {
                return (50 << 20) - (new File(getParentFile(), "full").exists() ? 1 : 0);
            }
        };
    }

    public static void main(String[] a) throws Exception {
        File data = data(a[1]);
        if (a[0].equals("restore")) {
            try {
                System.out.println(WalletFolders.restore(data, Files.readAllBytes(new File(a[2]).toPath())));
            } catch (IOException e) {
                System.out.println("ERROR: " + e.getMessage());
            }
        } else if (a[0].equals("save")) {
            try {
                WalletFolders.save(new File(a[2]), new File(a[3]));
                System.out.println("saved");
            } catch (IOException e) {
                System.out.println("ERROR: " + e.getMessage());
            }
        } else if (a[0].equals("names")) {
            System.out.println(WalletFolders.names(data));
        } else if (a[0].equals("aside")) {
            System.out.println(WalletFolders.putListAside(data));
        } else {
            WalletFolders.bringBack(data);
            System.out.println(WalletFolders.cameBack(data));
        }
    }
}
