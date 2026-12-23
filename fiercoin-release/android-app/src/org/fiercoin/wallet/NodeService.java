package org.fiercoin.wallet;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

import java.io.File;
import java.util.ArrayList;
import java.util.List;

/** Keeps the FierCoin node (and miner) running in the background with a notification. */
public class NodeService extends Service {
    static final String ACTION_STOP = "org.fiercoin.wallet.STOP";
    private static final String CHANNEL = "fiercoin";
    static volatile NodeProcess running; // null if FierCoin is off
    private PowerManager.WakeLock wakeLock;
    private int lastStart;

    static boolean isRunning() {
        return running != null;
    }

    static boolean isTurningOff() {
        NodeProcess node = running;
        return node != null && node.isStopping();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public synchronized int onStartCommand(Intent intent, int flags, int startId) {
        lastStart = startId;
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            new Thread(new StopTask(this)).start();
            return START_NOT_STICKY;
        }
        showNotification();
        startNode();
        return START_STICKY;
    }

    private void showNotification() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "FierCoin node", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        Notification n = new Notification.Builder(this, CHANNEL)
                .setContentTitle("FierCoin is running")
                .setContentText("Your node and miner are working. Tap to open.")
                .setSmallIcon(R.drawable.ic_stat)
                .setContentIntent(open)
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(1, n);
        }
    }

    private void startNode() {
        if (isRunning()) return;
        File dir = Node.dataDir(this);
        WalletFolders.bringBack(dir); // the wallets that an older version had hidden
        List<String> cmd = new ArrayList<>();
        cmd.add(getApplicationInfo().nativeLibraryDir + "/libfiercoind.so");
        cmd.add("-datadir=" + dir.getAbsolutePath());
        cmd.add("-server=1");
        cmd.add("-rpcbind=127.0.0.1");
        cmd.add("-rpcallowip=127.0.0.1");
        cmd.add("-rpcport=" + Node.RPC_PORT);
        cmd.add("-rpcuser=fier");
        cmd.add("-rpcpassword=" + Node.rpcPassword(this));
        cmd.add("-rpcthreads=4");
        cmd.add("-dbcache=32");
        cmd.add("-maxmempool=50");
        cmd.add("-maxconnections=16");
        cmd.add("-printtoconsole=0");
        cmd.add("-fallbackfee=0.0001");
        cmd.add("-txindex=1"); // lets the in-app explorer look up any transaction
        // Join the one shared FierCoin network, like Bitcoin wallets do: stay connected to the
        // always-on seed node(s) and learn about other FierCoin computers from them.
        for (String seed : Node.SEEDS) cmd.add("-addnode=" + seed);
        for (String node : Node.nodes(this)) cmd.add("-addnode=" + node);
        ProcessBuilder pb = new ProcessBuilder(cmd);
        pb.environment().put("LD_LIBRARY_PATH", getApplicationInfo().nativeLibraryDir);
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        if (wakeLock == null) {
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "FierCoin:node");
            wakeLock.setReferenceCounted(false);
        }
        wakeLock.acquire();
        running = new NodeProcess(pb, dir);
        new Thread(new RunTask(this, running)).start();
    }

    /** From now on nothing says that FierCoin is running. (If somebody has turned it on again already, that goes on.) */
    synchronized void nodeEnded(NodeProcess node, String problem) {
        if (node != running) return;
        if (problem != null) Node.prefs(this).edit().putString("lasterror", problem).apply();
        running = null;
        if (wakeLock != null) wakeLock.release();
        stopForeground(true);
        stopSelf(lastStart); // without the number, this would also stop a start that comes at this very moment
    }

    void stopAndExit() {
        stopNode();
        nodeEnded(null, null); // if no node was running
    }

    private void stopNode() {
        NodeProcess node = running;
        if (node != null) {
            node.stopping();
            Node.rpc(this, "/", "stop", "[]");
            node.waitForEnd();
            nodeEnded(node, null);
        }
    }

    @Override
    public void onDestroy() {
        stopNode();
        super.onDestroy();
    }
}
