package org.fiercoin.wallet;

import java.io.File;
import java.nio.file.Files;

/** Runs the app's own WalletFolders.java on a computer, for restore.sh. */
public final class WalletFoldersCli {
    public static void main(String[] a) throws Exception {
        File data = new File(a[1]);
        if (a[0].equals("restore")) {
            System.out.println(WalletFolders.restore(data, Files.readAllBytes(new File(a[2]).toPath())));
        } else {
            WalletFolders.bringBack(data);
            System.out.println(WalletFolders.cameBack(data));
        }
    }
}
